"""BadEject FastAPI aggregation hub.

Integrates:
  - BadBus v1 async UDP server (0x01..0x34)
  - RK4 shuttlecock ballistics solver + 9-grid CalibrationLUT
  - Offline dual-mode AI engine (Mode A presets, Mode B RallyPaw diagnosis, Mode C predictive coach)
  - Real-time causal chain tracker (t_fire -> t_split -> t_stroke)
  - Multi-modal SessionRecorder (HDF5 or JSONL fallback)
  - Built-in real-UDP hardware simulator + zero-build responsive Web Console
"""

from __future__ import annotations

import asyncio
from collections import deque
from contextlib import asynccontextmanager
from pathlib import Path
import time
from typing import Any, Deque, Dict, List, Optional, Set

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .ai_engine import (
    DrillPlan,
    LocalRuleAIPlanner,
    PRESET_DRILLS,
    PredictiveCoachEngine,
    SAMPLE_RALLYPAW_PROFILES,
    VisionPoseFrame,
)
from .badbus import (
    ArmbandBatch,
    BadBusUDPServer,
    EjectorEvent,
    EjectorEventCode,
    EjectorState,
    EjectorTelemetry,
    EstopAction,
    InsoleBatch,
    now_us,
)
from .ballistics import CalibrationLUT, LaunchSolution, solve_launch_command, zone_id_to_xy
from .config import (
    ARMING_COUNTDOWN_MS,
    COURT_LENGTH_M,
    COURT_WIDTH_M,
    DEFAULT_LAUNCHER_XYZ,
    DEFAULT_SPEED_LIMIT_PCT,
    ENABLE_SIMULATOR_ON_START,
    HOST_HEARTBEAT_HZ,
    HW_SPEC_VERSION,
    MAX_SPEED_LIMIT_PCT,
    MIN_SPEED_LIMIT_PCT,
    NET_HEIGHT_M,
    NET_Y_M,
    NINE_GRID_ZONES,
    PROTOCOL_VERSION,
    RECORDINGS_DIR,
    SHOT_TYPE_LABELS_ZH,
    STATIC_DIR,
    SUPPORTED_HW_VERSIONS,
    SW_VERSION,
    UDP_HOST,
    UDP_PORT,
    WATCHDOG_TIMEOUT_MS,
)
from .incoming_predictor import (
    FewFrameShuttlePredictor,
    ShuttleFrameObservation,
    UPPER_GRID_ZONES,
)
from .opponent_engine import (
    OPPONENT_STYLES,
    OpponentDecision,
    SimulatedOpponentEngine,
    compute_timing_budget,
)
from .simulator import BadEjectHardwareSimulator
from .storage import HAS_H5PY, SessionRecorder


# ==============================================================================
# Request Models
# ==============================================================================
class SolveRequest(BaseModel):
    zone_id: Optional[int] = Field(default=None, ge=1, le=9)
    target_x: Optional[float] = Field(default=None, ge=0.0, le=COURT_WIDTH_M)
    target_y: Optional[float] = Field(default=None, ge=NET_Y_M, le=COURT_LENGTH_M)
    shot_type: str = Field(default="clear")
    speed_limit_pct: Optional[int] = Field(default=None, ge=MIN_SPEED_LIMIT_PCT, le=MAX_SPEED_LIMIT_PCT)


class FireRequest(SolveRequest):
    mode: int = Field(default=0, ge=0, le=2)


class EstopRequest(BaseModel):
    reason_code: int = Field(default=1, ge=0, le=255)


class LutUpdateRequest(BaseModel):
    zone_id: int = Field(ge=1, le=9)
    delta_rpm: float = Field(default=0.0, ge=-2000.0, le=2000.0)
    delta_pitch_deg: float = Field(default=0.0, ge=-8.0, le=8.0)
    delta_yaw_deg: float = Field(default=0.0, ge=-8.0, le=8.0)


class TrainingModeRequest(BaseModel):
    mode: str = Field(pattern=r"^(mode_a|mode_b|mode_c)$")
    running: bool = False
    preset_id: Optional[str] = None
    policy: Optional[str] = None
    opponent_style: Optional[str] = None
    style_adherence_pct: Optional[int] = Field(default=None, ge=0, le=100)
    min_predict_frames: Optional[int] = Field(default=None, ge=3, le=8)
    speed_limit_pct: Optional[int] = Field(default=None, ge=MIN_SPEED_LIMIT_PCT, le=MAX_SPEED_LIMIT_PCT)


class OpponentConfigRequest(BaseModel):
    style_id: Optional[str] = None
    style_adherence_pct: Optional[int] = Field(default=None, ge=0, le=100)
    min_predict_frames: Optional[int] = Field(default=None, ge=3, le=8)
    camera_fps: Optional[int] = Field(default=None, ge=15, le=120)
    pause_on_fault: Optional[bool] = None


class RallyPawImportRequest(BaseModel):
    sample_id: Optional[str] = None
    analytics: Optional[Dict[str, Any]] = None
    side: str = Field(default="lower", pattern=r"^(upper|lower)$")
    use_live_wearables: bool = True


class VisionFrameRequest(BaseModel):
    timestamp_us: Optional[int] = None
    player_x: float = Field(ge=0.0, le=COURT_WIDTH_M)
    player_y: float = Field(ge=0.0, le=COURT_LENGTH_M)
    vx: float = 0.0
    vy: float = 0.0
    elbow_deg: Optional[float] = None
    preparation_ready: bool = True
    stroke_event: bool = False


class ShuttleFrameRequest(BaseModel):
    t_s: Optional[float] = None
    x: Optional[float] = None
    y: Optional[float] = None
    z: Optional[float] = None
    u_px: Optional[float] = None
    v_px: Optional[float] = None
    player_x: Optional[float] = None
    player_y: Optional[float] = None
    vx: float = 0.0
    vy: float = 0.0
    reset: bool = False
    frames: Optional[List[Dict[str, Any]]] = None


class SimulatorConfigRequest(BaseModel):
    running: Optional[bool] = None
    enable_wearables: Optional[bool] = None
    enable_vision_sim: Optional[bool] = None
    enable_return_rally_sim: Optional[bool] = None
    sim_camera_mode: Optional[str] = Field(default=None, pattern=r"^(monocular_px|3d)$")
    athlete_profile: Optional[str] = None
    inject_hw_estop: Optional[bool] = None
    inject_heartbeat_loss: Optional[bool] = None
    inject_jam: Optional[bool] = None
    inject_proximity_person: Optional[bool] = None


class RecordingStartRequest(BaseModel):
    athlete_name: str = Field(default="社团精训队员", max_length=64)
    mode: str = Field(default="mode_a", max_length=32)
    notes: str = Field(default="", max_length=256)


# ==============================================================================
# Runtime Container
# ==============================================================================
class BadEjectRuntime:
    def __init__(
        self,
        udp_host: str = UDP_HOST,
        udp_port: int = UDP_PORT,
        recordings_dir: Path = RECORDINGS_DIR,
        enable_simulator_on_start: bool = ENABLE_SIMULATOR_ON_START,
        arming_countdown_s: float = ARMING_COUNTDOWN_MS / 1000.0,
        watchdog_timeout_s: float = WATCHDOG_TIMEOUT_MS / 1000.0,
    ) -> None:
        self.recordings_dir = Path(recordings_dir)
        self.enable_simulator_on_start = enable_simulator_on_start
        self.speed_limit_pct: int = DEFAULT_SPEED_LIMIT_PCT
        self.active_mode: str = "mode_a"
        self.drill_running: bool = False
        self.active_plan: DrillPlan = PRESET_DRILLS["drop_clear_triangle"]
        self._drill_cursor: int = 0
        self._shot_seq: int = 0
        self._cmd_seq: int = 0

        self.lut = CalibrationLUT(persist_path=self.recordings_dir / "calibration_lut.json")
        self.planner = LocalRuleAIPlanner()
        self.coach = PredictiveCoachEngine()
        self.incoming_predictor = FewFrameShuttlePredictor(min_frames=3)
        self.opponent = SimulatedOpponentEngine()
        self.recorder = SessionRecorder(base_dir=self.recordings_dir)

        self.latest_telemetry: Optional[EjectorTelemetry] = None
        self.latest_solution: Optional[LaunchSolution] = None
        self.latest_landing: Optional[Dict[str, object]] = None
        self.latest_events: Deque[Dict[str, object]] = deque(maxlen=25)
        self.recent_shots: Deque[Dict[str, object]] = deque(maxlen=30)
        self.recent_landings: Deque[Dict[str, object]] = deque(maxlen=40)
        self.latest_pose: Optional[Dict[str, object]] = None
        self.latest_incoming_prediction: Optional[Dict[str, Any]] = None
        self.latest_opponent_decision: Optional[Dict[str, Any]] = None
        self.latest_cue_zh: str = "系统就绪，请先点击【解锁上膛】"

        # Wearable summaries (updated live from BadArm & BadStep UDP streams)
        self.arm_summary: Dict[str, Any] = {
            "cci": 0.25,
            "cci_mean": 0.25,
            "pronation_peak_dps": 0.0,
            "mdf_drop_pct": 0.0,
            "last_stroke_ts_us": 0,
        }
        self.step_summary: Dict[str, Any] = {
            "heel_ratio": 0.30,
            "split_step_delay_ms": 280.0,
            "inversion_alerts": 0,
            "last_split_ts_us": 0,
        }
        # Causal chain tracking (shot_id -> timestamps)
        self._pending_chain: Optional[Dict[str, Any]] = None
        self.recent_chains: Deque[Dict[str, Any]] = deque(maxlen=15)

        # Simulated opponent rally scheduling state
        self._scheduled_rally_fire_task: Optional[asyncio.Task[None]] = None
        self._scheduled_fire_at_s: float = 0.0
        self._last_rally_activity_s: float = 0.0
        self._rally_return_seq: int = 0
        self._locked_rally_seq: int = -1
        self._locked_upper_zone_id: int = -1
        self._refined_rally_seq: int = -1

        self.ws_clients: Set[WebSocket] = set()
        self.udp_server = BadBusUDPServer(
            host=udp_host,
            port=udp_port,
            on_armband=self._handle_armband,
            on_insole=self._handle_insole,
            on_ejector_telemetry=self._handle_telemetry,
            on_ejector_event=self._handle_event,
        )
        self.simulator = BadEjectHardwareSimulator(
            target_host="127.0.0.1",
            target_port=udp_port,
            arming_countdown_s=arming_countdown_s,
            watchdog_timeout_s=watchdog_timeout_s,
            on_vision_pose=self._handle_vision_dict,
            on_simulated_landing=self._handle_sim_landing,
            on_incoming_shuttle_frame=self._handle_incoming_shuttle_frame,
        )

        self._broadcast_task: Optional[asyncio.Task[None]] = None
        self._heartbeat_task: Optional[asyncio.Task[None]] = None
        self._drill_task: Optional[asyncio.Task[None]] = None

    def _next_shot_id(self) -> int:
        self._shot_seq += 1
        return self._shot_seq

    def _next_cmd_id(self) -> int:
        self._cmd_seq += 1
        return self._cmd_seq

    # ---- Inbound callbacks ----
    def _handle_telemetry(self, tel: EjectorTelemetry) -> None:
        self.latest_telemetry = tel
        self.recorder.append_ejector_telemetry(tel)

    def _handle_event(self, ev: EjectorEvent) -> None:
        d = ev.to_dict()
        self.latest_events.appendleft(d)
        if ev.event_code == EjectorEventCode.FIRED:
            self._pending_chain = {
                "shot_id": ev.shot_id,
                "t_fire_us": ev.host_timestamp_us,
                "t_split_us": None,
                "t_stroke_us": None,
                "split_reaction_ms": None,
                "kinetic_chain_ms": None,
            }
        elif ev.event_code == EjectorEventCode.WATCHDOG_TIMEOUT:
            self.drill_running = False
            self._cancel_scheduled_rally_fire()
            self.latest_cue_zh = "警告：通信心跳超时 1.5s，已自动停轮急停锁定！"
        elif ev.event_code == EjectorEventCode.ESTOP_TRIGGERED:
            self.drill_running = False
            self._cancel_scheduled_rally_fire()
            self.latest_cue_zh = "已触发急停锁定，请确认现场安全后再复位。"
        elif ev.event_code == EjectorEventCode.JAM_DETECTED:
            self.drill_running = False
            self._cancel_scheduled_rally_fire()
            self.latest_cue_zh = "二期模拟防卡告警：重试 2 次未检测到过球，已自动停机。"
        elif ev.event_code == EjectorEventCode.PROXIMITY_PAUSE:
            self.latest_cue_zh = "二期近距保护：检测到前方 1.5m 内有人员，已暂停发球。"
        elif ev.event_code == EjectorEventCode.ARMED:
            self.latest_cue_zh = "倒计时完成，发球机已武装待命。"

    def _handle_armband(self, batch: ArmbandBatch) -> None:
        self.recorder.append_armband(batch)
        if not batch.emg_uv or not batch.imu:
            return
        flex_rms = sum(abs(s[0]) for s in batch.emg_uv) / len(batch.emg_uv)
        ext_rms = sum(abs(s[1]) for s in batch.emg_uv) / len(batch.emg_uv)
        cci = min(1.0, ext_rms / max(flex_rms, 1.0)) if flex_rms > 25.0 else 0.2
        gyro_y_peak = max(abs(s[4]) for s in batch.imu)

        # Smooth updates
        self.arm_summary["cci"] = round(0.85 * self.arm_summary["cci"] + 0.15 * cci, 3)
        self.arm_summary["cci_mean"] = self.arm_summary["cci"]
        self.arm_summary["pronation_peak_dps"] = round(max(gyro_y_peak, self.arm_summary["pronation_peak_dps"] * 0.92), 1)
        if self.simulator.athlete_profile == "fatigued_player":
            self.arm_summary["mdf_drop_pct"] = 18.5
        else:
            self.arm_summary["mdf_drop_pct"] = 4.0

        # Detect stroke peak to close causal chain
        if gyro_y_peak >= 520.0 and self._pending_chain and self._pending_chain["t_stroke_us"] is None:
            dt_ms = (batch.host_timestamp_us - self._pending_chain["t_fire_us"]) / 1000.0
            if dt_ms >= 220.0:
                self._pending_chain["t_stroke_us"] = batch.host_timestamp_us
                self.arm_summary["last_stroke_ts_us"] = batch.host_timestamp_us
                if self._pending_chain["t_split_us"] is not None:
                    self._pending_chain["kinetic_chain_ms"] = round(
                        (batch.host_timestamp_us - self._pending_chain["t_split_us"]) / 1000.0, 1
                    )
                chain_copy = dict(self._pending_chain)
                self.recent_chains.appendleft(chain_copy)
                self.recorder.append_causal_chain(chain_copy)
                self._pending_chain = None

    def _handle_insole(self, batch: InsoleBatch) -> None:
        self.recorder.append_insole(batch)
        if not batch.zones_kpa:
            return
        fore = sum(sum(f[0:3]) for f in batch.zones_kpa)
        heel = sum(sum(f[5:8]) for f in batch.zones_kpa)
        total = max(fore + heel, 1.0)
        heel_ratio = heel / total
        self.step_summary["heel_ratio"] = round(0.8 * self.step_summary["heel_ratio"] + 0.2 * heel_ratio, 3)

        az_peak = max(abs(s[2]) for s in batch.imu) if batch.imu else 1.0
        if az_peak >= 2.0 and self._pending_chain and self._pending_chain["t_split_us"] is None:
            dt_ms = (batch.host_timestamp_us - self._pending_chain["t_fire_us"]) / 1000.0
            if 80.0 <= dt_ms <= 900.0:
                self._pending_chain["t_split_us"] = batch.host_timestamp_us
                self._pending_chain["split_reaction_ms"] = round(dt_ms, 1)
                self.step_summary["split_step_delay_ms"] = round(dt_ms, 1)
                self.step_summary["last_split_ts_us"] = batch.host_timestamp_us

    def _handle_vision_dict(self, pose_dict: Dict[str, Any]) -> None:
        self.latest_pose = pose_dict
        frame = VisionPoseFrame(
            timestamp_us=int(pose_dict.get("timestamp_us") or now_us()),
            player_x=float(pose_dict["player_x"]),
            player_y=float(pose_dict["player_y"]),
            vx=float(pose_dict.get("vx", 0.0)),
            vy=float(pose_dict.get("vy", 0.0)),
            elbow_deg=pose_dict.get("elbow_deg"),
            preparation_ready=bool(pose_dict.get("preparation_ready", True)),
            stroke_event=bool(pose_dict.get("stroke_event", False)),
        )
        self.coach.update_pose(frame)
        self.recorder.append_vision_pose(pose_dict)

    def _handle_sim_landing(self, landing: Dict[str, object]) -> None:
        self.latest_landing = landing
        self.recent_landings.appendleft(
            {
                "shot_id": landing["shot_id"],
                "x": landing["actual_landing_x"],
                "y": landing["actual_landing_y"],
            }
        )

    def _cancel_scheduled_rally_fire(self) -> None:
        if self._scheduled_rally_fire_task is not None and not self._scheduled_rally_fire_task.done():
            self._scheduled_rally_fire_task.cancel()
        self._scheduled_rally_fire_task = None
        self._scheduled_fire_at_s = 0.0

    def _solve_opponent_solution(self, dec: OpponentDecision, pred_dict: Optional[Dict[str, Any]] = None) -> LaunchSolution:
        tx, ty = zone_id_to_xy(dec.zone_id)
        eff_limit = min(self.speed_limit_pct, dec.speed_limit_pct)
        sol = solve_launch_command(tx, ty, dec.shot_type, DEFAULT_LAUNCHER_XYZ, eff_limit, self.lut)
        if pred_dict is not None and self.incoming_predictor.last_prediction is not None:
            tel = self.latest_telemetry
            cur_p = tel.pitch_deg if tel else 15.0
            cur_y = tel.yaw_deg if tel else 0.0
            cur_rl = float(tel.rpm_l) if tel else 0.0
            cur_rr = float(tel.rpm_r) if tel else 0.0
            dec.timing = compute_timing_budget(
                self.incoming_predictor.last_prediction,
                sol,
                cur_pitch_deg=cur_p,
                cur_yaw_deg=cur_y,
                cur_rpm_l=cur_rl,
                cur_rpm_r=cur_rr,
            )
        return sol

    async def _run_scheduled_rally_fire(self, delay_s: float, sol: LaunchSolution, speed_limit_pct: int) -> None:
        try:
            await asyncio.sleep(max(0.0, delay_s))
            if not (self.drill_running and self.active_mode == "mode_c" and self.coach.policy == "simulated_opponent"):
                return
            if self.latest_telemetry is None or self.latest_telemetry.state not in (
                EjectorState.IDLE_ARMED,
                EjectorState.PREPARING,
            ):
                return
            self._dispatch_fire(sol, mode_int=2, speed_limit_pct=speed_limit_pct)
            self._last_rally_activity_s = time.monotonic()
        except asyncio.CancelledError:
            return
        finally:
            self._scheduled_rally_fire_task = None
            self._scheduled_fire_at_s = 0.0

    def _handle_incoming_shuttle_frame(
        self,
        frame_dict: Dict[str, Any],
        compute_decision_always: bool = False,
    ) -> Dict[str, Any]:
        """Ingest one body-camera shuttle observation, predict early, and drive Mode C opponent returns."""
        if frame_dict.get("reset"):
            self.incoming_predictor.reset()
            self._rally_return_seq += 1
        elif "rally_return_seq" in frame_dict:
            seq = int(frame_dict["rally_return_seq"])
            if seq != self._rally_return_seq:
                self._rally_return_seq = seq
                self.incoming_predictor.reset()

        px_hint: Optional[float] = None
        py_hint: Optional[float] = None
        if frame_dict.get("player_x") is not None and frame_dict.get("player_y") is not None:
            px_hint = float(frame_dict["player_x"])
            py_hint = float(frame_dict["player_y"])
            self._handle_vision_dict(
                {
                    "timestamp_us": int(frame_dict.get("timestamp_us") or now_us()),
                    "player_x": px_hint,
                    "player_y": py_hint,
                    "vx": float(frame_dict.get("vx", 0.0)),
                    "vy": float(frame_dict.get("vy", 0.0)),
                    "elbow_deg": frame_dict.get("elbow_deg"),
                    "preparation_ready": bool(frame_dict.get("preparation_ready", True)),
                    "stroke_event": bool(frame_dict.get("stroke_event", False)),
                }
            )
        elif self.coach.last_pose is not None:
            px_hint = self.coach.last_pose.player_x
            py_hint = self.coach.last_pose.player_y

        t_s = float(frame_dict["t_s"]) if frame_dict.get("t_s") is not None else time.monotonic()
        obs = ShuttleFrameObservation(
            t_s=t_s,
            x=float(frame_dict["x"]) if frame_dict.get("x") is not None else None,
            y=float(frame_dict["y"]) if frame_dict.get("y") is not None else None,
            z=float(frame_dict["z"]) if frame_dict.get("z") is not None else None,
            u_px=float(frame_dict["u_px"]) if frame_dict.get("u_px") is not None else None,
            v_px=float(frame_dict["v_px"]) if frame_dict.get("v_px") is not None else None,
            player_x_hint=px_hint,
            player_y_hint=py_hint,
        )
        pred = self.incoming_predictor.add_observation(obs)
        pred_dict = pred.to_dict()
        self.latest_incoming_prediction = pred_dict
        self.recorder.append_incoming_prediction(pred_dict)

        result: Dict[str, Any] = {"prediction": pred_dict, "decision": None, "solution": None}
        if pred.stage == "collecting":
            return result

        live_opponent = (
            self.active_mode == "mode_c"
            and self.coach.policy == "simulated_opponent"
            and self.drill_running
            and self.latest_telemetry is not None
            and self.latest_telemetry.state in (EjectorState.IDLE_ARMED, EjectorState.PREPARING)
        )

        seq = self._rally_return_seq
        now_s = time.monotonic()
        should_lock = (seq != self._locked_rally_seq)
        can_refine = (
            seq == self._locked_rally_seq
            and seq != self._refined_rally_seq
            and pred.stage == "refined"
            and pred.upper_zone_id != self._locked_upper_zone_id
            and self._scheduled_rally_fire_task is not None
            and (self._scheduled_fire_at_s - now_s) > 0.15
        )

        if not live_opponent and not compute_decision_always:
            return result

        if compute_decision_always and not live_opponent:
            dec = self.opponent.decide_return(
                prediction=pred,
                player_pose=self.coach.last_pose,
                base_speed_limit_pct=self.speed_limit_pct,
                step_state=self.step_summary,
                arm_state=self.arm_summary,
            )
            sol = self._solve_opponent_solution(dec, pred_dict)
            self.latest_opponent_decision = dec.to_dict()
            self.latest_solution = sol
            self.latest_cue_zh = dec.cue_zh
            result["decision"] = dec.to_dict()
            result["solution"] = sol.to_dict()
            return result

        if should_lock or can_refine:
            dec = self.opponent.decide_return(
                prediction=pred,
                player_pose=self.coach.last_pose,
                base_speed_limit_pct=self.speed_limit_pct,
                step_state=self.step_summary,
                arm_state=self.arm_summary,
            )
            sol = self._solve_opponent_solution(dec, pred_dict)
            self._locked_rally_seq = seq
            self._locked_upper_zone_id = pred.upper_zone_id
            if can_refine:
                self._refined_rally_seq = seq
            self._last_rally_activity_s = now_s

            self.latest_opponent_decision = dec.to_dict()
            self.latest_cue_zh = dec.cue_zh
            self.recorder.append_ai_decision({"type": "opponent_return", **dec.to_dict()})

            if dec.should_hold_fire:
                self._cancel_scheduled_rally_fire()
                self._last_rally_activity_s = now_s - 1.6  # restart new rally soon
            else:
                self.latest_solution = sol
                delay_ms = dec.timing.scheduled_fire_delay_ms if dec.timing else 400.0
                slew_ms = int(min(1200.0, max(120.0, delay_ms)))
                self.udp_server.send_prepare(
                    self._next_cmd_id(),
                    sol.cmd_rpm_l,
                    sol.cmd_rpm_r,
                    sol.cmd_pitch_deg,
                    sol.cmd_yaw_deg,
                    slew_ms=slew_ms,
                )
                self._cancel_scheduled_rally_fire()
                self._scheduled_fire_at_s = now_s + delay_ms / 1000.0
                self._scheduled_rally_fire_task = asyncio.create_task(
                    self._run_scheduled_rally_fire(delay_ms / 1000.0, sol, dec.speed_limit_pct),
                    name="badeject_rally_fire",
                )
            result["decision"] = dec.to_dict()
            result["solution"] = sol.to_dict()
        return result

    # ---- Lifecycle ----
    async def start(self) -> None:
        bound_port = await self.udp_server.start()
        self.simulator.target_port = bound_port
        self.simulator.running = self.enable_simulator_on_start
        await self.simulator.start()
        self._heartbeat_task = asyncio.create_task(self._heartbeat_loop(), name="badeject_host_hb")
        self._broadcast_task = asyncio.create_task(self._broadcast_loop(), name="badeject_ws_broadcast")
        self._drill_task = asyncio.create_task(self._drill_scheduler_loop(), name="badeject_drill_loop")

    async def stop(self) -> None:
        self._cancel_scheduled_rally_fire()
        for t in (self._drill_task, self._heartbeat_task, self._broadcast_task):
            if t is not None and not t.done():
                t.cancel()
        tasks = [t for t in (self._drill_task, self._heartbeat_task, self._broadcast_task) if t is not None]
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        await self.simulator.stop()
        if self.recorder.active:
            self.recorder.stop_session()
        await self.udp_server.stop()

    async def _heartbeat_loop(self) -> None:
        period = 1.0 / HOST_HEARTBEAT_HZ
        try:
            while True:
                if not self.simulator.inject_heartbeat_loss:
                    self.udp_server.send_host_heartbeat(flags=1)
                await asyncio.sleep(period)
        except asyncio.CancelledError:
            return

    async def _drill_scheduler_loop(self) -> None:
        try:
            while True:
                if not self.drill_running:
                    await asyncio.sleep(0.15)
                    continue
                if self.latest_telemetry is None or self.latest_telemetry.state not in (
                    EjectorState.IDLE_ARMED,
                    EjectorState.PREPARING,
                ):
                    await asyncio.sleep(0.2)
                    continue

                if self.active_mode == "mode_c" and self.coach.policy == "simulated_opponent":
                    now_s = time.monotonic()
                    busy = self._scheduled_rally_fire_task is not None and not self._scheduled_rally_fire_task.done()
                    if not busy and (now_s - self._last_rally_activity_s) >= 3.2:
                        dec = self.opponent.decide_rally_starter(
                            player_pose=self.coach.last_pose,
                            base_speed_limit_pct=self.speed_limit_pct,
                            step_state=self.step_summary,
                            arm_state=self.arm_summary,
                        )
                        sol = self._solve_opponent_solution(dec)
                        self.latest_opponent_decision = dec.to_dict()
                        self.latest_solution = sol
                        self.latest_cue_zh = dec.cue_zh
                        self.recorder.append_ai_decision({"type": "opponent_starter", **dec.to_dict()})
                        self.udp_server.send_prepare(
                            self._next_cmd_id(), sol.cmd_rpm_l, sol.cmd_rpm_r, sol.cmd_pitch_deg, sol.cmd_yaw_deg, slew_ms=360
                        )
                        await asyncio.sleep(0.38)
                        if not (self.drill_running and self.active_mode == "mode_c" and self.coach.policy == "simulated_opponent"):
                            continue
                        self._dispatch_fire(sol, mode_int=2, speed_limit_pct=dec.speed_limit_pct)
                        self._last_rally_activity_s = time.monotonic()
                    await asyncio.sleep(0.12)
                elif self.active_mode == "mode_c":
                    dec = self.coach.decide_next(
                        base_speed_limit_pct=self.speed_limit_pct,
                        step_state=self.step_summary,
                        arm_state=self.arm_summary,
                    )
                    self.latest_cue_zh = dec.cue_zh
                    self.recorder.append_ai_decision(dec.to_dict())
                    tx, ty = zone_id_to_xy(dec.zone_id)
                    sol = solve_launch_command(tx, ty, dec.shot_type, DEFAULT_LAUNCHER_XYZ, dec.speed_limit_pct, self.lut)
                    self.latest_solution = sol
                    # Two-stage pre-slew PREPARE -> lead window -> FIRE
                    self.udp_server.send_prepare(
                        self._next_cmd_id(), sol.cmd_rpm_l, sol.cmd_rpm_r, sol.cmd_pitch_deg, sol.cmd_yaw_deg, slew_ms=420
                    )
                    await asyncio.sleep(0.45)
                    if not self.drill_running:
                        continue
                    self._dispatch_fire(sol, mode_int=2, speed_limit_pct=dec.speed_limit_pct)
                    await asyncio.sleep(max(0.8, dec.interval_s - 0.45))
                else:
                    # Mode A / Mode B structured drill step execution
                    expanded: List[tuple[int, str, float, str]] = []
                    for st in self.active_plan.steps:
                        for _ in range(st.reps):
                            expanded.append((st.zone_id, st.shot_type, st.interval_s, st.note_zh))
                    if not expanded:
                        await asyncio.sleep(0.3)
                        continue
                    zone_id, shot_type, interval_s, note_zh = expanded[self._drill_cursor % len(expanded)]
                    self._drill_cursor += 1
                    tx, ty = zone_id_to_xy(zone_id)
                    eff_limit = min(self.speed_limit_pct, self.active_plan.safety_speed_limit_pct)
                    sol = solve_launch_command(tx, ty, shot_type, DEFAULT_LAUNCHER_XYZ, eff_limit, self.lut)
                    self.latest_solution = sol
                    if note_zh:
                        self.latest_cue_zh = note_zh
                    self.udp_server.send_prepare(
                        self._next_cmd_id(), sol.cmd_rpm_l, sol.cmd_rpm_r, sol.cmd_pitch_deg, sol.cmd_yaw_deg, slew_ms=320
                    )
                    await asyncio.sleep(0.32)
                    if not self.drill_running:
                        continue
                    mode_int = 1 if self.active_mode == "mode_b" else 0
                    self._dispatch_fire(sol, mode_int=mode_int, speed_limit_pct=eff_limit)
                    await asyncio.sleep(max(0.8, interval_s - 0.32))
        except asyncio.CancelledError:
            return

    def _resolve_target(self, req: SolveRequest) -> tuple[float, float]:
        if req.zone_id is not None:
            return zone_id_to_xy(req.zone_id)
        if req.target_x is not None and req.target_y is not None:
            return req.target_x, req.target_y
        return zone_id_to_xy(5)

    def _dispatch_fire(self, sol: LaunchSolution, mode_int: int, speed_limit_pct: int) -> Dict[str, object]:
        shot_id = self._next_shot_id()
        sent = self.udp_server.send_fire(
            shot_id=shot_id,
            rpm_l=sol.cmd_rpm_l,
            rpm_r=sol.cmd_rpm_r,
            pitch_deg=sol.cmd_pitch_deg,
            yaw_deg=sol.cmd_yaw_deg,
            mode=mode_int,
            speed_limit_pct=speed_limit_pct,
        )
        rec = {
            "shot_id": shot_id,
            "zone_id": sol.zone_id,
            "shot_type": sol.shot_type,
            "shot_label_zh": SHOT_TYPE_LABELS_ZH.get(sol.shot_type, sol.shot_type),
            "target_x": round(sol.target_x, 2),
            "target_y": round(sol.target_y, 2),
            "cmd_rpm": sol.cmd_rpm_l,
            "cmd_pitch_deg": round(sol.cmd_pitch_deg, 1),
            "cmd_yaw_deg": round(sol.cmd_yaw_deg, 1),
            "clears_net": sol.trajectory.clears_net,
            "net_clearance_m": sol.trajectory.net_clearance_m,
            "mode": mode_int,
            "sent_udp": sent,
        }
        self.recent_shots.appendleft(rec)
        self.recorder.append_shot(rec)
        return rec

    def snapshot(self) -> Dict[str, object]:
        return {
            "sw_version": SW_VERSION,
            "hw_spec_version": HW_SPEC_VERSION,
            "protocol_version": PROTOCOL_VERSION,
            "telemetry": self.latest_telemetry.to_dict() if self.latest_telemetry else None,
            "devices": self.udp_server.get_devices(),
            "active_mode": self.active_mode,
            "drill_running": self.drill_running,
            "speed_limit_pct": self.speed_limit_pct,
            "active_plan": self.active_plan.to_dict(),
            "latest_solution": self.latest_solution.to_dict() if self.latest_solution else None,
            "latest_landing": self.latest_landing,
            "recent_landings": list(self.recent_landings)[:20],
            "recent_shots": list(self.recent_shots)[:12],
            "latest_events": list(self.latest_events)[:10],
            "latest_pose": self.latest_pose,
            "coach_policy": self.coach.policy,
            "last_decision": self.coach.last_decision.to_dict() if self.coach.last_decision else None,
            "opponent_config": self.opponent.config_dict(),
            "latest_incoming_prediction": self.latest_incoming_prediction,
            "latest_opponent_decision": self.latest_opponent_decision,
            "latest_cue_zh": self.latest_cue_zh,
            "arm_summary": dict(self.arm_summary),
            "step_summary": dict(self.step_summary),
            "recent_chains": list(self.recent_chains)[:8],
            "recording": self.recorder.status(),
            "simulator": self.simulator.config_dict(),
            "court": {
                "width_m": COURT_WIDTH_M,
                "length_m": COURT_LENGTH_M,
                "net_y_m": NET_Y_M,
                "net_height_m": NET_HEIGHT_M,
                "launcher_xyz": list(DEFAULT_LAUNCHER_XYZ),
                "zones": NINE_GRID_ZONES,
                "upper_zones": UPPER_GRID_ZONES,
            },
        }

    async def _broadcast_loop(self) -> None:
        try:
            while True:
                if self.ws_clients:
                    payload = self.snapshot()
                    dead: List[WebSocket] = []
                    for ws in list(self.ws_clients):
                        try:
                            await ws.send_json(payload)
                        except Exception:
                            dead.append(ws)
                    for ws in dead:
                        self.ws_clients.discard(ws)
                await asyncio.sleep(0.05)  # 20 Hz
        except asyncio.CancelledError:
            return


# ==============================================================================
# FastAPI App Factory
# ==============================================================================
def create_app(
    udp_host: str = UDP_HOST,
    udp_port: int = UDP_PORT,
    recordings_dir: Path = RECORDINGS_DIR,
    enable_simulator_on_start: bool = ENABLE_SIMULATOR_ON_START,
    arming_countdown_s: float = ARMING_COUNTDOWN_MS / 1000.0,
    watchdog_timeout_s: float = WATCHDOG_TIMEOUT_MS / 1000.0,
) -> FastAPI:
    runtime = BadEjectRuntime(
        udp_host=udp_host,
        udp_port=udp_port,
        recordings_dir=recordings_dir,
        enable_simulator_on_start=enable_simulator_on_start,
        arming_countdown_s=arming_countdown_s,
        watchdog_timeout_s=watchdog_timeout_s,
    )

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        await runtime.start()
        try:
            yield
        finally:
            await runtime.stop()

    api = FastAPI(title="BadEject Control Hub", version=SW_VERSION, lifespan=lifespan)
    api.state.runtime = runtime

    if STATIC_DIR.is_dir():
        api.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    @api.get("/")
    async def index():
        return FileResponse(str(STATIC_DIR / "index.html"))

    @api.get("/favicon.ico")
    async def favicon() -> Response:
        return Response(status_code=204)

    @api.get("/api/v1/health")
    async def health() -> Dict[str, object]:
        devs = runtime.udp_server.get_devices()
        online_cnt = sum(1 for d in devs if d["online"])
        return {
            "status": "ok",
            "sw_version": SW_VERSION,
            "hw_spec_version": HW_SPEC_VERSION,
            "protocol_version": PROTOCOL_VERSION,
            "supported_hw_versions": SUPPORTED_HW_VERSIONS,
            "udp_port": runtime.udp_server.bound_port,
            "online_devices": online_cnt,
            "has_h5py": HAS_H5PY,
            "simulator_running": runtime.simulator.running,
        }

    @api.get("/api/v1/devices")
    async def devices() -> Dict[str, object]:
        return {
            "devices": runtime.udp_server.get_devices(),
            "telemetry": runtime.latest_telemetry.to_dict() if runtime.latest_telemetry else None,
            "arm_summary": dict(runtime.arm_summary),
            "step_summary": dict(runtime.step_summary),
        }

    @api.post("/api/v1/ejector/arm")
    async def ejector_arm() -> Dict[str, object]:
        sent = runtime.udp_server.send_estop(EstopAction.ARM, reason_code=0)
        runtime.latest_cue_zh = f"安全倒计时 {runtime.simulator.arming_countdown_s:.1f}s，请远离发射口！"
        return {"ok": sent, "action": "ARM", "countdown_s": runtime.simulator.arming_countdown_s}

    @api.post("/api/v1/ejector/disarm")
    async def ejector_disarm() -> Dict[str, object]:
        runtime.drill_running = False
        runtime._cancel_scheduled_rally_fire()
        sent = runtime.udp_server.send_estop(EstopAction.DISARM, reason_code=0)
        runtime.latest_cue_zh = "已安全解除武装并停轮。"
        return {"ok": sent, "action": "DISARM"}

    @api.post("/api/v1/ejector/estop")
    async def ejector_estop(req: EstopRequest = EstopRequest()) -> Dict[str, object]:
        runtime.drill_running = False
        runtime._cancel_scheduled_rally_fire()
        sent = runtime.udp_server.send_estop(EstopAction.ESTOP, reason_code=req.reason_code)
        runtime.latest_cue_zh = "急停指令已下发！"
        return {"ok": sent, "action": "ESTOP"}

    @api.post("/api/v1/ejector/reset_fault")
    async def ejector_reset_fault() -> Dict[str, object]:
        sent = runtime.udp_server.send_estop(EstopAction.RESET_FAULT, reason_code=0)
        runtime.latest_cue_zh = "已请求故障复位，请确认硬件急停旋起后重新上膛。"
        return {"ok": sent, "action": "RESET_FAULT"}

    @api.post("/api/v1/ejector/solve")
    async def ejector_solve(req: SolveRequest) -> Dict[str, object]:
        tx, ty = runtime._resolve_target(req)
        lim = req.speed_limit_pct if req.speed_limit_pct is not None else runtime.speed_limit_pct
        sol = solve_launch_command(tx, ty, req.shot_type, DEFAULT_LAUNCHER_XYZ, lim, runtime.lut)
        runtime.latest_solution = sol
        return sol.to_dict()

    @api.post("/api/v1/ejector/prepare")
    async def ejector_prepare(req: SolveRequest) -> Dict[str, object]:
        tx, ty = runtime._resolve_target(req)
        lim = req.speed_limit_pct if req.speed_limit_pct is not None else runtime.speed_limit_pct
        sol = solve_launch_command(tx, ty, req.shot_type, DEFAULT_LAUNCHER_XYZ, lim, runtime.lut)
        runtime.latest_solution = sol
        sent = runtime.udp_server.send_prepare(
            runtime._next_cmd_id(), sol.cmd_rpm_l, sol.cmd_rpm_r, sol.cmd_pitch_deg, sol.cmd_yaw_deg, slew_ms=320
        )
        return {"ok": sent, "solution": sol.to_dict()}

    @api.post("/api/v1/ejector/fire")
    async def ejector_fire(req: FireRequest) -> Dict[str, object]:
        tx, ty = runtime._resolve_target(req)
        lim = req.speed_limit_pct if req.speed_limit_pct is not None else runtime.speed_limit_pct
        sol = solve_launch_command(tx, ty, req.shot_type, DEFAULT_LAUNCHER_XYZ, lim, runtime.lut)
        runtime.latest_solution = sol
        rec = runtime._dispatch_fire(sol, mode_int=req.mode, speed_limit_pct=lim)
        return {"ok": rec["sent_udp"], "shot": rec, "solution": sol.to_dict()}

    @api.get("/api/v1/calibration/lut")
    async def get_lut() -> Dict[str, object]:
        return {"lut": runtime.lut.to_dict()}

    @api.post("/api/v1/calibration/lut")
    async def update_lut(req: LutUpdateRequest) -> Dict[str, object]:
        entry = runtime.lut.update_zone(req.zone_id, req.delta_rpm, req.delta_pitch_deg, req.delta_yaw_deg)
        return {"zone_id": req.zone_id, "entry": entry, "lut": runtime.lut.to_dict()}

    @api.post("/api/v1/calibration/lut/reset")
    async def reset_lut() -> Dict[str, object]:
        runtime.lut.reset()
        return {"lut": runtime.lut.to_dict()}

    @api.get("/api/v1/training/presets")
    async def get_presets() -> Dict[str, object]:
        return {
            "presets": {k: v.to_dict() for k, v in PRESET_DRILLS.items()},
            "rallypaw_samples": list(SAMPLE_RALLYPAW_PROFILES.keys()),
            "zones": NINE_GRID_ZONES,
            "upper_zones": UPPER_GRID_ZONES,
        }

    @api.get("/api/v1/opponent/styles")
    async def get_opponent_styles() -> Dict[str, object]:
        return {
            "styles": [
                {
                    "style_id": st["style_id"],
                    "name_zh": st["name_zh"],
                    "description_zh": st["description_zh"],
                    "tempo_factor": st["tempo_factor"],
                    "speed_scale": st["speed_scale"],
                    "signature_zones": st["signature_zones"],
                }
                for st in OPPONENT_STYLES.values()
            ],
            "active_config": runtime.opponent.config_dict(),
        }

    @api.post("/api/v1/opponent/config")
    async def set_opponent_config(req: OpponentConfigRequest) -> Dict[str, object]:
        if req.style_id is not None and req.style_id not in OPPONENT_STYLES:
            raise HTTPException(status_code=404, detail=f"Unknown style_id: {req.style_id}")
        cfg = runtime.opponent.update_config(**req.model_dump())
        if req.min_predict_frames is not None:
            runtime.incoming_predictor.set_min_frames(req.min_predict_frames)
        return {"opponent_config": cfg}

    @api.post("/api/v1/training/mode")
    async def set_training_mode(req: TrainingModeRequest) -> Dict[str, object]:
        runtime.active_mode = req.mode
        runtime.drill_running = req.running
        runtime._drill_cursor = 0
        if not req.running or req.mode != "mode_c":
            runtime._cancel_scheduled_rally_fire()
        if req.speed_limit_pct is not None:
            runtime.speed_limit_pct = req.speed_limit_pct
        if req.preset_id:
            if req.preset_id not in PRESET_DRILLS:
                raise HTTPException(status_code=404, detail=f"Unknown preset_id: {req.preset_id}")
            runtime.active_plan = PRESET_DRILLS[req.preset_id]
        if req.policy in ("anti_recovery", "weakness_attack", "corrective_feed", "simulated_opponent"):
            runtime.coach.policy = req.policy
            if req.policy != "simulated_opponent":
                runtime._cancel_scheduled_rally_fire()
            elif req.running:
                runtime._last_rally_activity_s = 0.0  # kick off opening rally ball immediately
        if req.opponent_style is not None:
            if req.opponent_style not in OPPONENT_STYLES:
                raise HTTPException(status_code=404, detail=f"Unknown opponent_style: {req.opponent_style}")
            runtime.opponent.update_config(style_id=req.opponent_style)
        if req.style_adherence_pct is not None:
            runtime.opponent.update_config(style_adherence_pct=req.style_adherence_pct)
        if req.min_predict_frames is not None:
            runtime.opponent.update_config(min_predict_frames=req.min_predict_frames)
            runtime.incoming_predictor.set_min_frames(req.min_predict_frames)
        return {
            "active_mode": runtime.active_mode,
            "drill_running": runtime.drill_running,
            "speed_limit_pct": runtime.speed_limit_pct,
            "coach_policy": runtime.coach.policy,
            "opponent_config": runtime.opponent.config_dict(),
            "active_plan": runtime.active_plan.to_dict(),
        }

    @api.post("/api/v1/import/rallypaw")
    async def import_rallypaw(req: RallyPawImportRequest) -> Dict[str, object]:
        if req.analytics is not None:
            payload = req.analytics
        elif req.sample_id and req.sample_id in SAMPLE_RALLYPAW_PROFILES:
            payload = SAMPLE_RALLYPAW_PROFILES[req.sample_id]
        else:
            payload = SAMPLE_RALLYPAW_PROFILES["novice_backhand_weak"]

        step_s = runtime.step_summary if req.use_live_wearables else None
        arm_s = runtime.arm_summary if req.use_live_wearables else None
        plan = runtime.planner.diagnose_and_build_plan(payload, side=req.side, step_summary=step_s, arm_summary=arm_s)
        runtime.active_plan = plan
        runtime.active_mode = "mode_b"
        runtime._drill_cursor = 0
        runtime.latest_cue_zh = f"已生成 Mode B 纠错套餐：{len(plan.diagnoses)} 项诊断 / {sum(s.reps for s in plan.steps)} 球"
        runtime.recorder.append_ai_decision({"type": "mode_b_plan", **plan.to_dict()})
        return {"plan": plan.to_dict()}

    @api.post("/api/v1/vision/frame")
    async def ingest_vision_frame(req: VisionFrameRequest) -> Dict[str, object]:
        runtime._handle_vision_dict(req.model_dump())
        dec = runtime.coach.decide_next(
            base_speed_limit_pct=runtime.speed_limit_pct,
            step_state=runtime.step_summary,
            arm_state=runtime.arm_summary,
        )
        return {"ok": True, "decision": dec.to_dict()}

    @api.post("/api/v1/vision/shuttle_frame")
    async def ingest_shuttle_frame(req: ShuttleFrameRequest) -> Dict[str, object]:
        try:
            if req.frames:
                last_res: Dict[str, Any] = {"prediction": None, "decision": None, "solution": None}
                for idx, item in enumerate(req.frames):
                    payload = dict(item)
                    if req.reset and idx == 0:
                        payload["reset"] = True
                    last_res = runtime._handle_incoming_shuttle_frame(payload, compute_decision_always=True)
                return {"ok": True, **last_res}
            res = runtime._handle_incoming_shuttle_frame(req.model_dump(), compute_decision_always=True)
            return {"ok": True, **res}
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @api.websocket("/ws/v1/vision/rallypaw")
    async def ws_vision_rallypaw(ws: WebSocket) -> None:
        await ws.accept()
        try:
            while True:
                msg = await ws.receive_json()
                has_shuttle = ("u_px" in msg and "v_px" in msg) or ("x" in msg and "y" in msg and "z" in msg) or ("shuttle_x" in msg)
                if has_shuttle:
                    if "shuttle_x" in msg and "x" not in msg:
                        msg = {**msg, "x": msg["shuttle_x"], "y": msg.get("shuttle_y"), "z": msg.get("shuttle_z")}
                    res = runtime._handle_incoming_shuttle_frame(msg, compute_decision_always=True)
                    await ws.send_json({"ok": True, **res})
                elif "player_x" in msg and "player_y" in msg:
                    runtime._handle_vision_dict(msg)
                    dec = runtime.coach.decide_next(
                        base_speed_limit_pct=runtime.speed_limit_pct,
                        step_state=runtime.step_summary,
                        arm_state=runtime.arm_summary,
                    )
                    await ws.send_json({"ok": True, "decision": dec.to_dict()})
        except WebSocketDisconnect:
            return

    @api.post("/api/v1/simulator/config")
    async def sim_config(req: SimulatorConfigRequest) -> Dict[str, object]:
        cfg = runtime.simulator.update_config(**req.model_dump())
        return {"simulator": cfg}

    @api.post("/api/v1/recording/start")
    async def rec_start(req: RecordingStartRequest = RecordingStartRequest()) -> Dict[str, object]:
        return runtime.recorder.start_session(athlete_name=req.athlete_name, mode=req.mode, notes=req.notes)

    @api.post("/api/v1/recording/stop")
    async def rec_stop() -> Dict[str, object]:
        res = runtime.recorder.stop_session()
        return {"stopped": res is not None, "session": res, "status": runtime.recorder.status()}

    @api.get("/api/v1/recording/list")
    async def rec_list() -> Dict[str, object]:
        return {"sessions": runtime.recorder.list_sessions(), "active": runtime.recorder.status()}

    @api.websocket("/ws/v1/stream")
    async def ws_stream(ws: WebSocket) -> None:
        await ws.accept()
        runtime.ws_clients.add(ws)
        try:
            await ws.send_json(runtime.snapshot())
            while True:
                await ws.receive_text()
        except WebSocketDisconnect:
            runtime.ws_clients.discard(ws)
        except Exception:
            runtime.ws_clients.discard(ws)

    return api


app = create_app()
