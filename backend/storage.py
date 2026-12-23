"""Unified multi-modal session recorder (HDF5 when available, isomorphic JSONL fallback)."""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from .badbus import ArmbandBatch, DeviceType, EjectorTelemetry, InsoleBatch
from .config import RECORDINGS_DIR

try:
    import h5py  # type: ignore
    import numpy as np  # type: ignore

    HAS_H5PY = True
except ImportError:
    h5py = None  # type: ignore
    np = None  # type: ignore
    HAS_H5PY = False


class SessionRecorder:
    """Records BadEject, BadStep, BadArm, RallyPaw vision, AI decisions, and causal chains."""

    def __init__(self, base_dir: Path = RECORDINGS_DIR) -> None:
        self.base_dir = Path(base_dir)
        self.base_dir.mkdir(parents=True, exist_ok=True)
        self.active: bool = False
        self.session_id: Optional[str] = None
        self.session_dir: Optional[Path] = None
        self._meta: Dict[str, Any] = {}
        self._stream_fp = None
        self._buffers: Dict[str, List[Dict[str, Any]]] = {}
        self._counts: Dict[str, int] = self._zero_counts()

    @staticmethod
    def _zero_counts() -> Dict[str, int]:
        return {
            "ejector_telemetry": 0,
            "ejector_shots": 0,
            "ai_decisions": 0,
            "armband_emg": 0,
            "insole_left": 0,
            "insole_right": 0,
            "vision_pose": 0,
            "incoming_predictions": 0,
            "causal_chain": 0,
        }

    def status(self) -> Dict[str, Any]:
        return {
            "active": self.active,
            "session_id": self.session_id,
            "storage_backend": "hdf5" if HAS_H5PY else "jsonl_fallback",
            "counts": dict(self._counts),
        }

    def start_session(
        self,
        athlete_name: str = "社团精训队员",
        mode: str = "mode_a",
        notes: str = "",
    ) -> Dict[str, Any]:
        if self.active:
            self.stop_session()

        ts_str = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        self.session_id = f"badeject_{ts_str}_{int(time.monotonic() * 100) % 1000:03d}"
        self.session_dir = self.base_dir / self.session_id
        self.session_dir.mkdir(parents=True, exist_ok=True)

        self._meta = {
            "session_id": self.session_id,
            "athlete_name": athlete_name,
            "mode": mode,
            "notes": notes,
            "created_at_utc": datetime.now(timezone.utc).isoformat(),
            "format": "hdf5" if HAS_H5PY else "jsonl_fallback",
            "schema": "BadBus v1 / BadEject unified timeline",
        }
        self._counts = self._zero_counts()
        self._buffers = {k: [] for k in self._counts}
        if not HAS_H5PY:
            self._stream_fp = (self.session_dir / "stream.jsonl").open("w", encoding="utf-8")
        self.active = True
        return self.status()

    def _emit(self, key: str, stream_name: str, record: Dict[str, Any]) -> None:
        if not self.active:
            return
        self._counts[key] += 1
        if HAS_H5PY:
            self._buffers[key].append(record)
        elif self._stream_fp is not None:
            payload = {"stream": stream_name, **record}
            self._stream_fp.write(json.dumps(payload, ensure_ascii=False) + "\n")

    def append_ejector_telemetry(self, tel: EjectorTelemetry) -> None:
        self._emit("ejector_telemetry", "/ejector/telemetry", tel.to_dict())

    def append_shot(self, shot_record: Dict[str, Any]) -> None:
        self._emit("ejector_shots", "/ejector/shots", shot_record)

    def append_ai_decision(self, decision: Dict[str, Any]) -> None:
        self._emit("ai_decisions", "/ai/decisions", decision)

    def append_armband(self, batch: ArmbandBatch) -> None:
        self._emit(
            "armband_emg",
            "/armband/emg",
            {
                "t_us": batch.host_timestamp_us,
                "n_emg": len(batch.emg_uv),
                "n_imu": len(batch.imu),
                "lead_off_mask": batch.lead_off_mask,
                "battery_mv": batch.battery_mv,
            },
        )

    def append_insole(self, batch: InsoleBatch) -> None:
        is_left = batch.device_type == DeviceType.INSOLE_LEFT
        key = "insole_left" if is_left else "insole_right"
        stream = "/insole_left/pressure" if is_left else "/insole_right/pressure"
        avg_zones = [
            round(sum(frame[i] for frame in batch.zones_kpa) / max(1, len(batch.zones_kpa)), 2)
            for i in range(8)
        ]
        self._emit(key, stream, {"t_us": batch.host_timestamp_us, "zones_kpa": avg_zones})

    def append_vision_pose(self, pose: Dict[str, Any]) -> None:
        self._emit("vision_pose", "/vision/pose", pose)

    def append_incoming_prediction(self, pred: Dict[str, Any]) -> None:
        self._emit("incoming_predictions", "/vision/incoming_prediction", pred)

    def append_causal_chain(self, chain: Dict[str, Any]) -> None:
        self._emit("causal_chain", "/analysis/causal_chain", chain)

    def stop_session(self) -> Optional[Dict[str, Any]]:
        if not self.active or self.session_dir is None:
            return None
        if self._stream_fp is not None:
            self._stream_fp.flush()
            self._stream_fp.close()
            self._stream_fp = None

        self._meta["stopped_at_utc"] = datetime.now(timezone.utc).isoformat()
        self._meta["counts"] = dict(self._counts)

        if HAS_H5PY and h5py is not None and np is not None:
            h5_path = self.session_dir / f"{self.session_id}.h5"
            with h5py.File(h5_path, "w") as hf:
                meta_grp = hf.create_group("meta")
                for k, v in self._meta.items():
                    meta_grp.attrs[k] = json.dumps(v, ensure_ascii=False) if isinstance(v, dict) else str(v)
                for k, rows in self._buffers.items():
                    hf.create_dataset(k, data=np.bytes_(json.dumps(rows, ensure_ascii=False)))

        (self.session_dir / "session.json").write_text(
            json.dumps(self._meta, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        summary = dict(self._meta)
        self.active = False
        self.session_id = None
        self.session_dir = None
        return summary

    def list_sessions(self) -> List[Dict[str, Any]]:
        items: List[Dict[str, Any]] = []
        if not self.base_dir.is_dir():
            return items
        for child in sorted(self.base_dir.iterdir(), reverse=True):
            meta_file = child / "session.json"
            if meta_file.is_file():
                try:
                    items.append(json.loads(meta_file.read_text(encoding="utf-8")))
                except (OSError, ValueError):
                    continue
        return items
