"""BadBus v1 extended binary protocol codec and async UDP hub server.

100% backward-compatible with SFWWWW/BadArm and SFWWWW/BadStep:
  - 20-byte little-endian header: <2sBBBBHIQ (magic=b"BA", version=1)
  - Max packet size <= 250 bytes (Wi-Fi UDP & ESP-NOW ready)
  - NTP-style 4-timestamp clock sync (SYNC_REQ / SYNC_RESP)
  - Full support for 0x01..0x20 plus BadEject extension 0x30..0x34 (device_type=6)
"""

from __future__ import annotations

import asyncio
import logging
import struct
import time
from dataclasses import dataclass
from enum import IntEnum, IntFlag
from typing import Awaitable, Callable, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

BADBUS_MAGIC = b"BA"
BADBUS_VERSION = 1
MAX_PACKET_BYTES = 250

HEADER_STRUCT = struct.Struct("<2sBBBBHIQ")
HEADER_SIZE = HEADER_STRUCT.size  # 20 bytes

HEARTBEAT_STRUCT = struct.Struct("<HH")            # 4 B -> 24 B total
SYNC_STRUCT = struct.Struct("<QQQ")                # 24 B -> 44 B total
ARMBAND_META_STRUCT = struct.Struct("<BBHH")       # 6 B
EMG_SAMPLE_STRUCT = struct.Struct("<4i")           # 16 B
IMU_SAMPLE_STRUCT = struct.Struct("<6h")           # 12 B
INSOLE_META_STRUCT = struct.Struct("<BBHH")        # 6 B
PRESSURE_8_STRUCT = struct.Struct("<8H")           # 16 B

# BadEject 0x30..0x34 payloads
EJECTOR_TELEMETRY_STRUCT = struct.Struct("<BBhhhhHHHHI")  # 22 B -> 42 B total
EJECTOR_PREPARE_STRUCT = struct.Struct("<IhhhhH")         # 14 B -> 34 B total
EJECTOR_FIRE_STRUCT = struct.Struct("<IQhhhhBB")          # 22 B -> 42 B total
EJECTOR_EVENT_STRUCT = struct.Struct("<IBBHQ")            # 16 B -> 36 B total
EJECTOR_ESTOP_STRUCT = struct.Struct("<BBH")              # 4 B -> 24 B total


class PacketType(IntEnum):
    HEARTBEAT = 0x01
    SYNC_REQ = 0x02
    SYNC_RESP = 0x03
    ARMBAND_BATCH = 0x10
    INSOLE_BATCH = 0x20
    EJECTOR_TELEMETRY = 0x30
    EJECTOR_CMD_PREPARE = 0x31
    EJECTOR_CMD_FIRE = 0x32
    EJECTOR_EVENT = 0x33
    EJECTOR_ESTOP = 0x34


class DeviceType(IntEnum):
    ARMBAND_4CH_IMU = 1
    INSOLE_LEFT = 2
    INSOLE_RIGHT = 3
    RACKET_IMU = 4
    CAMERA_NODE = 5
    SHUTTLE_EJECTOR = 6


class EjectorState(IntEnum):
    DISARMED = 0
    ARMING_COUNTDOWN = 1
    IDLE_ARMED = 2
    PREPARING = 3
    FIRING = 4
    JAM_RECOVERY = 5
    FAULT_ESTOP = 6
    PROXIMITY_PAUSE = 7


class EjectorEventCode(IntEnum):
    ARMED = 1
    DISARMED = 2
    PREPARE_DONE = 3
    FIRED = 4
    PHOTO_GATE_PASS = 5
    JAM_RETRY = 6
    JAM_DETECTED = 7
    ESTOP_TRIGGERED = 8
    WATCHDOG_TIMEOUT = 9
    PROXIMITY_PAUSE = 10
    PROXIMITY_CLEAR = 11
    FAULT_RESET = 12


class EstopAction(IntEnum):
    ESTOP = 0
    DISARM = 1
    ARM = 2
    RESET_FAULT = 3


class FaultBit(IntFlag):
    NONE = 0
    HW_ESTOP_ACTIVE = 1 << 0
    WATCHDOG_TIMEOUT = 1 << 1
    JAM_DETECTED = 1 << 2
    PROXIMITY_BLOCKED = 1 << 3
    UNDERVOLTAGE_12V = 1 << 4
    OVERVOLTAGE_12V = 1 << 5
    HOST_ESTOP_ACTIVE = 1 << 6


class TelemetryFlag(IntFlag):
    ARMED = 1 << 0
    HW_ESTOP_CLOSED_OK = 1 << 1
    PHOTO_GATE_PRESENT = 1 << 2
    USONIC_PRESENT = 1 << 3
    HOST_HEARTBEAT_OK = 1 << 4
    SHUTTLE_IN_BREECH = 1 << 5


DEVICE_TYPE_NAMES = {
    DeviceType.ARMBAND_4CH_IMU: "BadArm 肌电手环",
    DeviceType.INSOLE_LEFT: "BadStep 左脚鞋垫",
    DeviceType.INSOLE_RIGHT: "BadStep 右脚鞋垫",
    DeviceType.RACKET_IMU: "球拍尾盖 IMU",
    DeviceType.CAMERA_NODE: "RallyPaw 视觉节点",
    DeviceType.SHUTTLE_EJECTOR: "BadEject 发球机",
}

STATE_LABELS_ZH = {
    EjectorState.DISARMED: "待机解除武装",
    EjectorState.ARMING_COUNTDOWN: "安全倒计时中",
    EjectorState.IDLE_ARMED: "已武装待命",
    EjectorState.PREPARING: "预偏/预热中",
    EjectorState.FIRING: "击发出球中",
    EjectorState.JAM_RECOVERY: "防卡脱困重试",
    EjectorState.FAULT_ESTOP: "急停/故障锁定",
    EjectorState.PROXIMITY_PAUSE: "近距安全暂停",
}


def now_us() -> int:
    """Monotonic host microsecond timestamp immune to wall-clock jumps."""
    return time.monotonic_ns() // 1000


def _assert_size(pkt: bytes) -> bytes:
    if len(pkt) > MAX_PACKET_BYTES:
        raise ValueError(f"BadBus packet size {len(pkt)} exceeds {MAX_PACKET_BYTES}B limit")
    return pkt


@dataclass(slots=True)
class BadBusHeader:
    magic: bytes
    version: int
    pkt_type: int
    device_type: int
    device_id: int
    payload_len: int
    seq: int
    timestamp_us: int


@dataclass(slots=True)
class ArmbandBatch:
    device_id: int
    seq: int
    device_timestamp_us: int
    host_timestamp_us: int
    lead_off_mask: int
    electrode_mode: str
    charging_lock: bool
    battery_mv: int
    emg_uv: List[Tuple[float, float, float, float]]
    imu: List[Tuple[float, float, float, float, float, float]]


@dataclass(slots=True)
class InsoleBatch:
    device_id: int
    device_type: int
    seq: int
    device_timestamp_us: int
    host_timestamp_us: int
    flags: int
    battery_mv: int
    zones_kpa: List[List[float]]
    imu: List[Tuple[float, float, float, float, float, float]]


@dataclass(slots=True)
class EjectorTelemetry:
    device_id: int
    seq: int
    device_timestamp_us: int
    host_timestamp_us: int
    state: int
    flags: int
    rpm_l: int
    rpm_r: int
    pitch_deg: float
    yaw_deg: float
    bus_mv: int
    shot_count: int
    fault_mask: int
    proximity_mm: int
    uptime_ms: int

    def to_dict(self) -> Dict[str, object]:
        st = EjectorState(self.state) if self.state in EjectorState._value2member_map_ else EjectorState.FAULT_ESTOP
        return {
            "device_id": self.device_id,
            "seq": self.seq,
            "host_timestamp_us": self.host_timestamp_us,
            "state": int(self.state),
            "state_name": st.name,
            "state_label_zh": STATE_LABELS_ZH.get(st, str(st.name)),
            "flags": self.flags,
            "armed": bool(self.flags & TelemetryFlag.ARMED),
            "hw_estop_closed_ok": bool(self.flags & TelemetryFlag.HW_ESTOP_CLOSED_OK),
            "photo_gate_present": bool(self.flags & TelemetryFlag.PHOTO_GATE_PRESENT),
            "usonic_present": bool(self.flags & TelemetryFlag.USONIC_PRESENT),
            "host_heartbeat_ok": bool(self.flags & TelemetryFlag.HOST_HEARTBEAT_OK),
            "rpm_l": self.rpm_l,
            "rpm_r": self.rpm_r,
            "pitch_deg": round(self.pitch_deg, 1),
            "yaw_deg": round(self.yaw_deg, 1),
            "bus_v": round(self.bus_mv / 1000.0, 2),
            "bus_mv": self.bus_mv,
            "shot_count": self.shot_count,
            "fault_mask": self.fault_mask,
            "faults": [b.name for b in FaultBit if b != FaultBit.NONE and (self.fault_mask & b)],
            "proximity_mm": self.proximity_mm,
            "uptime_ms": self.uptime_ms,
        }


@dataclass(slots=True)
class EjectorPrepareCmd:
    cmd_id: int
    target_rpm_l: int
    target_rpm_r: int
    pitch_deg: float
    yaw_deg: float
    slew_ms: int


@dataclass(slots=True)
class EjectorFireCmd:
    shot_id: int
    fire_host_ts_us: int
    rpm_l: int
    rpm_r: int
    pitch_deg: float
    yaw_deg: float
    mode: int
    speed_limit_pct: int


@dataclass(slots=True)
class EjectorEvent:
    device_id: int
    seq: int
    host_timestamp_us: int
    shot_id: int
    event_code: int
    retry_cnt: int
    aux_val: int
    event_device_ts_us: int

    def to_dict(self) -> Dict[str, object]:
        ev_name = (
            EjectorEventCode(self.event_code).name
            if self.event_code in EjectorEventCode._value2member_map_
            else f"UNKNOWN_{self.event_code}"
        )
        return {
            "shot_id": self.shot_id,
            "event_code": self.event_code,
            "event_name": ev_name,
            "retry_cnt": self.retry_cnt,
            "aux_val": self.aux_val,
            "host_timestamp_us": self.host_timestamp_us,
            "event_device_ts_us": self.event_device_ts_us,
        }


@dataclass(slots=True)
class EjectorEstopCmd:
    action: int
    reason_code: int = 0
    reserved: int = 0


# ==============================================================================
# Pure Binary Pack / Unpack Functions
# ==============================================================================
def pack_header(
    pkt_type: int,
    device_type: int,
    device_id: int,
    payload_len: int,
    seq: int,
    timestamp_us: int,
) -> bytes:
    return HEADER_STRUCT.pack(
        BADBUS_MAGIC,
        BADBUS_VERSION,
        int(pkt_type),
        int(device_type),
        int(device_id) & 0xFF,
        int(payload_len),
        int(seq) & 0xFFFFFFFF,
        int(timestamp_us) & 0xFFFFFFFFFFFFFFFF,
    )


def unpack_header(data: bytes) -> BadBusHeader:
    if len(data) < HEADER_SIZE:
        raise ValueError(f"Packet too short for header: {len(data)} < {HEADER_SIZE}")
    magic, version, pkt_type, dev_type, dev_id, payload_len, seq, ts_us = HEADER_STRUCT.unpack_from(data, 0)
    if magic != BADBUS_MAGIC:
        raise ValueError(f"Invalid BadBus magic: {magic!r}")
    if version != BADBUS_VERSION:
        raise ValueError(f"Unsupported BadBus version: {version}")
    if len(data) < HEADER_SIZE + payload_len:
        raise ValueError(f"Truncated payload: got {len(data) - HEADER_SIZE}, expected {payload_len}")
    if HEADER_SIZE + payload_len > MAX_PACKET_BYTES:
        raise ValueError(f"Packet exceeds max {MAX_PACKET_BYTES} bytes")
    return BadBusHeader(magic, version, pkt_type, dev_type, dev_id, payload_len, seq, ts_us)


def pack_heartbeat(device_type: int, device_id: int, seq: int, timestamp_us: int, flags: int = 0, battery_mv: int = 0) -> bytes:
    payload = HEARTBEAT_STRUCT.pack(flags & 0xFFFF, battery_mv & 0xFFFF)
    return _assert_size(pack_header(PacketType.HEARTBEAT, device_type, device_id, len(payload), seq, timestamp_us) + payload)


def unpack_heartbeat(payload: bytes) -> Tuple[int, int]:
    if len(payload) != HEARTBEAT_STRUCT.size:
        raise ValueError(f"Invalid HEARTBEAT size: {len(payload)}")
    return HEARTBEAT_STRUCT.unpack(payload)


def pack_sync_packet(
    pkt_type: int,
    device_type: int,
    device_id: int,
    seq: int,
    timestamp_us: int,
    t1_device_us: int,
    t2_host_rx_us: int = 0,
    t3_host_tx_us: int = 0,
) -> bytes:
    payload = SYNC_STRUCT.pack(
        t1_device_us & 0xFFFFFFFFFFFFFFFF,
        t2_host_rx_us & 0xFFFFFFFFFFFFFFFF,
        t3_host_tx_us & 0xFFFFFFFFFFFFFFFF,
    )
    return _assert_size(pack_header(pkt_type, device_type, device_id, len(payload), seq, timestamp_us) + payload)


def unpack_sync_payload(payload: bytes) -> Tuple[int, int, int]:
    if len(payload) != SYNC_STRUCT.size:
        raise ValueError(f"Invalid SYNC payload size: {len(payload)}")
    return SYNC_STRUCT.unpack(payload)


def pack_armband_batch(
    device_id: int,
    seq: int,
    device_timestamp_us: int,
    emg_uv: List[Tuple[float, float, float, float]],
    imu: List[Tuple[float, float, float, float, float, float]],
    lead_off_mask: int = 0,
    electrode_mode: str = "dry",
    charging_lock: bool = False,
    battery_mv: int = 3950,
) -> bytes:
    flags = (lead_off_mask & 0x0F) | (0x10 if electrode_mode == "wet" else 0) | (0x20 if charging_lock else 0)
    parts = [ARMBAND_META_STRUCT.pack(len(emg_uv), len(imu), flags, battery_mv & 0xFFFF)]
    for c0, c1, c2, c3 in emg_uv:
        parts.append(EMG_SAMPLE_STRUCT.pack(int(round(c0 * 10)), int(round(c1 * 10)), int(round(c2 * 10)), int(round(c3 * 10))))
    for ax, ay, az, gx, gy, gz in imu:
        parts.append(IMU_SAMPLE_STRUCT.pack(
            int(round(ax * 1000)), int(round(ay * 1000)), int(round(az * 1000)),
            int(round(gx * 10)), int(round(gy * 10)), int(round(gz * 10)),
        ))
    payload = b"".join(parts)
    return _assert_size(pack_header(PacketType.ARMBAND_BATCH, DeviceType.ARMBAND_4CH_IMU, device_id, len(payload), seq, device_timestamp_us) + payload)


def unpack_armband_batch(header: BadBusHeader, payload: bytes, host_timestamp_us: int) -> ArmbandBatch:
    if len(payload) < ARMBAND_META_STRUCT.size:
        raise ValueError("ARMBAND_BATCH too short")
    emg_count, imu_count, flags, batt_mv = ARMBAND_META_STRUCT.unpack_from(payload, 0)
    expected = ARMBAND_META_STRUCT.size + emg_count * EMG_SAMPLE_STRUCT.size + imu_count * IMU_SAMPLE_STRUCT.size
    if len(payload) != expected:
        raise ValueError(f"ARMBAND_BATCH length mismatch: {len(payload)} != {expected}")
    off = ARMBAND_META_STRUCT.size
    emg_uv: List[Tuple[float, float, float, float]] = []
    for _ in range(emg_count):
        c0, c1, c2, c3 = EMG_SAMPLE_STRUCT.unpack_from(payload, off)
        emg_uv.append((c0 * 0.1, c1 * 0.1, c2 * 0.1, c3 * 0.1))
        off += EMG_SAMPLE_STRUCT.size
    imu: List[Tuple[float, float, float, float, float, float]] = []
    for _ in range(imu_count):
        ax, ay, az, gx, gy, gz = IMU_SAMPLE_STRUCT.unpack_from(payload, off)
        imu.append((ax * 0.001, ay * 0.001, az * 0.001, gx * 0.1, gy * 0.1, gz * 0.1))
        off += IMU_SAMPLE_STRUCT.size
    return ArmbandBatch(
        device_id=header.device_id,
        seq=header.seq,
        device_timestamp_us=header.timestamp_us,
        host_timestamp_us=host_timestamp_us,
        lead_off_mask=flags & 0x0F,
        electrode_mode="wet" if (flags & 0x10) else "dry",
        charging_lock=bool(flags & 0x20),
        battery_mv=batt_mv,
        emg_uv=emg_uv,
        imu=imu,
    )


def pack_insole_batch(
    device_type: int,
    device_id: int,
    seq: int,
    device_timestamp_us: int,
    zones_kpa: List[List[float]],
    imu: List[Tuple[float, float, float, float, float, float]],
    flags: int = 0,
    battery_mv: int = 3980,
) -> bytes:
    if len(zones_kpa) != len(imu):
        raise ValueError("zones_kpa and imu frame counts must match")
    parts = [INSOLE_META_STRUCT.pack(len(zones_kpa), 8, flags & 0xFFFF, battery_mv & 0xFFFF)]
    for z in zones_kpa:
        if len(z) != 8:
            raise ValueError("INSOLE_BATCH requires 8 pressure zones")
        parts.append(PRESSURE_8_STRUCT.pack(*(max(0, min(65535, int(round(v * 10)))) for v in z)))
    for ax, ay, az, gx, gy, gz in imu:
        parts.append(IMU_SAMPLE_STRUCT.pack(
            int(round(ax * 1000)), int(round(ay * 1000)), int(round(az * 1000)),
            int(round(gx * 10)), int(round(gy * 10)), int(round(gz * 10)),
        ))
    payload = b"".join(parts)
    return _assert_size(pack_header(PacketType.INSOLE_BATCH, device_type, device_id, len(payload), seq, device_timestamp_us) + payload)


def unpack_insole_batch(header: BadBusHeader, payload: bytes, host_timestamp_us: int) -> InsoleBatch:
    if len(payload) < INSOLE_META_STRUCT.size:
        raise ValueError("INSOLE_BATCH too short")
    count, num_zones, flags, batt_mv = INSOLE_META_STRUCT.unpack_from(payload, 0)
    if num_zones != 8:
        raise ValueError(f"Unsupported num_zones={num_zones}, expected 8")
    expected = INSOLE_META_STRUCT.size + count * (PRESSURE_8_STRUCT.size + IMU_SAMPLE_STRUCT.size)
    if len(payload) != expected:
        raise ValueError(f"INSOLE_BATCH length mismatch: {len(payload)} != {expected}")
    off = INSOLE_META_STRUCT.size
    zones_kpa: List[List[float]] = []
    for _ in range(count):
        vals = PRESSURE_8_STRUCT.unpack_from(payload, off)
        zones_kpa.append([v * 0.1 for v in vals])
        off += PRESSURE_8_STRUCT.size
    imu: List[Tuple[float, float, float, float, float, float]] = []
    for _ in range(count):
        ax, ay, az, gx, gy, gz = IMU_SAMPLE_STRUCT.unpack_from(payload, off)
        imu.append((ax * 0.001, ay * 0.001, az * 0.001, gx * 0.1, gy * 0.1, gz * 0.1))
        off += IMU_SAMPLE_STRUCT.size
    return InsoleBatch(
        device_id=header.device_id,
        device_type=header.device_type,
        seq=header.seq,
        device_timestamp_us=header.timestamp_us,
        host_timestamp_us=host_timestamp_us,
        flags=flags,
        battery_mv=batt_mv,
        zones_kpa=zones_kpa,
        imu=imu,
    )


def pack_ejector_telemetry(
    device_id: int,
    seq: int,
    device_timestamp_us: int,
    state: int,
    flags: int,
    rpm_l: int,
    rpm_r: int,
    pitch_deg: float,
    yaw_deg: float,
    bus_mv: int,
    shot_count: int,
    fault_mask: int,
    proximity_mm: int,
    uptime_ms: int,
) -> bytes:
    payload = EJECTOR_TELEMETRY_STRUCT.pack(
        int(state) & 0xFF,
        int(flags) & 0xFF,
        max(-32768, min(32767, int(round(rpm_l)))),
        max(-32768, min(32767, int(round(rpm_r)))),
        max(-32768, min(32767, int(round(pitch_deg * 10)))),
        max(-32768, min(32767, int(round(yaw_deg * 10)))),
        max(0, min(65535, int(round(bus_mv)))),
        int(shot_count) & 0xFFFF,
        int(fault_mask) & 0xFFFF,
        max(0, min(65535, int(round(proximity_mm)))),
        int(uptime_ms) & 0xFFFFFFFF,
    )
    return _assert_size(pack_header(PacketType.EJECTOR_TELEMETRY, DeviceType.SHUTTLE_EJECTOR, device_id, len(payload), seq, device_timestamp_us) + payload)


def unpack_ejector_telemetry(header: BadBusHeader, payload: bytes, host_timestamp_us: int) -> EjectorTelemetry:
    if len(payload) != EJECTOR_TELEMETRY_STRUCT.size:
        raise ValueError(f"Invalid EJECTOR_TELEMETRY size: {len(payload)}")
    state, flags, rpm_l, rpm_r, pitch_ddeg, yaw_ddeg, bus_mv, shot_count, fault_mask, proximity_mm, uptime_ms = (
        EJECTOR_TELEMETRY_STRUCT.unpack(payload)
    )
    return EjectorTelemetry(
        device_id=header.device_id,
        seq=header.seq,
        device_timestamp_us=header.timestamp_us,
        host_timestamp_us=host_timestamp_us,
        state=state,
        flags=flags,
        rpm_l=rpm_l,
        rpm_r=rpm_r,
        pitch_deg=pitch_ddeg * 0.1,
        yaw_deg=yaw_ddeg * 0.1,
        bus_mv=bus_mv,
        shot_count=shot_count,
        fault_mask=fault_mask,
        proximity_mm=proximity_mm,
        uptime_ms=uptime_ms,
    )


def pack_ejector_prepare(
    seq: int,
    timestamp_us: int,
    cmd_id: int,
    target_rpm_l: int,
    target_rpm_r: int,
    pitch_deg: float,
    yaw_deg: float,
    slew_ms: int,
    device_id: int = 0,
) -> bytes:
    payload = EJECTOR_PREPARE_STRUCT.pack(
        int(cmd_id) & 0xFFFFFFFF,
        max(-32768, min(32767, int(round(target_rpm_l)))),
        max(-32768, min(32767, int(round(target_rpm_r)))),
        max(-32768, min(32767, int(round(pitch_deg * 10)))),
        max(-32768, min(32767, int(round(yaw_deg * 10)))),
        max(0, min(65535, int(round(slew_ms)))),
    )
    return _assert_size(pack_header(PacketType.EJECTOR_CMD_PREPARE, DeviceType.SHUTTLE_EJECTOR, device_id, len(payload), seq, timestamp_us) + payload)


def unpack_ejector_prepare(payload: bytes) -> EjectorPrepareCmd:
    if len(payload) != EJECTOR_PREPARE_STRUCT.size:
        raise ValueError(f"Invalid EJECTOR_CMD_PREPARE size: {len(payload)}")
    cmd_id, rpm_l, rpm_r, pitch_ddeg, yaw_ddeg, slew_ms = EJECTOR_PREPARE_STRUCT.unpack(payload)
    return EjectorPrepareCmd(cmd_id, rpm_l, rpm_r, pitch_ddeg * 0.1, yaw_ddeg * 0.1, slew_ms)


def pack_ejector_fire(
    seq: int,
    timestamp_us: int,
    shot_id: int,
    fire_host_ts_us: int,
    rpm_l: int,
    rpm_r: int,
    pitch_deg: float,
    yaw_deg: float,
    mode: int,
    speed_limit_pct: int,
    device_id: int = 0,
) -> bytes:
    payload = EJECTOR_FIRE_STRUCT.pack(
        int(shot_id) & 0xFFFFFFFF,
        int(fire_host_ts_us) & 0xFFFFFFFFFFFFFFFF,
        max(-32768, min(32767, int(round(rpm_l)))),
        max(-32768, min(32767, int(round(rpm_r)))),
        max(-32768, min(32767, int(round(pitch_deg * 10)))),
        max(-32768, min(32767, int(round(yaw_deg * 10)))),
        int(mode) & 0xFF,
        max(0, min(100, int(speed_limit_pct))),
    )
    return _assert_size(pack_header(PacketType.EJECTOR_CMD_FIRE, DeviceType.SHUTTLE_EJECTOR, device_id, len(payload), seq, timestamp_us) + payload)


def unpack_ejector_fire(payload: bytes) -> EjectorFireCmd:
    if len(payload) != EJECTOR_FIRE_STRUCT.size:
        raise ValueError(f"Invalid EJECTOR_CMD_FIRE size: {len(payload)}")
    shot_id, fire_host_ts_us, rpm_l, rpm_r, pitch_ddeg, yaw_ddeg, mode, speed_limit_pct = EJECTOR_FIRE_STRUCT.unpack(payload)
    return EjectorFireCmd(shot_id, fire_host_ts_us, rpm_l, rpm_r, pitch_ddeg * 0.1, yaw_ddeg * 0.1, mode, speed_limit_pct)


def pack_ejector_event(
    device_id: int,
    seq: int,
    device_timestamp_us: int,
    shot_id: int,
    event_code: int,
    retry_cnt: int = 0,
    aux_val: int = 0,
    event_device_ts_us: Optional[int] = None,
) -> bytes:
    ev_ts = device_timestamp_us if event_device_ts_us is None else event_device_ts_us
    payload = EJECTOR_EVENT_STRUCT.pack(
        int(shot_id) & 0xFFFFFFFF,
        int(event_code) & 0xFF,
        int(retry_cnt) & 0xFF,
        int(aux_val) & 0xFFFF,
        int(ev_ts) & 0xFFFFFFFFFFFFFFFF,
    )
    return _assert_size(pack_header(PacketType.EJECTOR_EVENT, DeviceType.SHUTTLE_EJECTOR, device_id, len(payload), seq, device_timestamp_us) + payload)


def unpack_ejector_event(header: BadBusHeader, payload: bytes, host_timestamp_us: int) -> EjectorEvent:
    if len(payload) != EJECTOR_EVENT_STRUCT.size:
        raise ValueError(f"Invalid EJECTOR_EVENT size: {len(payload)}")
    shot_id, event_code, retry_cnt, aux_val, ev_ts = EJECTOR_EVENT_STRUCT.unpack(payload)
    return EjectorEvent(header.device_id, header.seq, host_timestamp_us, shot_id, event_code, retry_cnt, aux_val, ev_ts)


def pack_ejector_estop(seq: int, timestamp_us: int, action: int, reason_code: int = 0, reserved: int = 0, device_id: int = 0) -> bytes:
    payload = EJECTOR_ESTOP_STRUCT.pack(int(action) & 0xFF, int(reason_code) & 0xFF, int(reserved) & 0xFFFF)
    return _assert_size(pack_header(PacketType.EJECTOR_ESTOP, DeviceType.SHUTTLE_EJECTOR, device_id, len(payload), seq, timestamp_us) + payload)


def unpack_ejector_estop(payload: bytes) -> EjectorEstopCmd:
    if len(payload) != EJECTOR_ESTOP_STRUCT.size:
        raise ValueError(f"Invalid EJECTOR_ESTOP size: {len(payload)}")
    action, reason_code, reserved = EJECTOR_ESTOP_STRUCT.unpack(payload)
    return EjectorEstopCmd(action, reason_code, reserved)


# ==============================================================================
# Device Registry & Async UDP Hub Server
# ==============================================================================
@dataclass(slots=True)
class DeviceStatus:
    device_key: str
    device_type: int
    device_type_name: str
    device_id: int
    last_seen_monotonic_s: float
    packet_count: int = 0
    lost_packets: int = 0
    last_seq: Optional[int] = None
    clock_offset_us: float = 0.0
    rtt_us: float = 0.0
    battery_mv: int = 0
    lead_off_mask: int = 0
    electrode_mode: str = "dry"
    charging_lock: bool = False
    addr: str = ""

    def to_dict(self, current_monotonic_s: Optional[float] = None) -> Dict[str, object]:
        now_s = current_monotonic_s if current_monotonic_s is not None else time.monotonic()
        age_ms = max(0.0, (now_s - self.last_seen_monotonic_s) * 1000.0)
        total = self.packet_count + self.lost_packets
        loss_pct = (self.lost_packets / total * 100.0) if total > 0 else 0.0
        return {
            "device_key": self.device_key,
            "device_type": self.device_type,
            "device_type_name": self.device_type_name,
            "device_id": self.device_id,
            "online": age_ms < 2000.0,
            "last_seen_ms_ago": round(age_ms, 1),
            "packet_count": self.packet_count,
            "lost_packets": self.lost_packets,
            "packet_loss_pct": round(loss_pct, 2),
            "clock_offset_ms": round(self.clock_offset_us / 1000.0, 2),
            "rtt_ms": round(self.rtt_us / 1000.0, 2),
            "battery_mv": self.battery_mv,
            "addr": self.addr,
        }


class _BadBusProtocol(asyncio.DatagramProtocol):
    def __init__(self, server: "BadBusUDPServer") -> None:
        self._server = server

    def datagram_received(self, data: bytes, addr: Tuple[str, int]) -> None:
        self._server._handle_datagram(data, addr)


class BadBusUDPServer:
    def __init__(
        self,
        host: str = "0.0.0.0",
        port: int = 9000,
        on_armband: Optional[Callable[[ArmbandBatch], Awaitable[None] | None]] = None,
        on_insole: Optional[Callable[[InsoleBatch], Awaitable[None] | None]] = None,
        on_ejector_telemetry: Optional[Callable[[EjectorTelemetry], Awaitable[None] | None]] = None,
        on_ejector_event: Optional[Callable[[EjectorEvent], Awaitable[None] | None]] = None,
    ) -> None:
        self.host = host
        self.port = port
        self.bound_port = port
        self.on_armband = on_armband
        self.on_insole = on_insole
        self.on_ejector_telemetry = on_ejector_telemetry
        self.on_ejector_event = on_ejector_event
        self._transport: Optional[asyncio.DatagramTransport] = None
        self._devices: Dict[str, DeviceStatus] = {}
        self._ejector_addr: Optional[Tuple[str, int]] = None
        self._host_seq: int = 0
        self._bg_tasks: set[asyncio.Task[object]] = set()

    @property
    def ejector_addr(self) -> Optional[Tuple[str, int]]:
        return self._ejector_addr

    def _next_seq(self) -> int:
        self._host_seq = (self._host_seq + 1) & 0xFFFFFFFF
        return self._host_seq

    async def start(self) -> int:
        loop = asyncio.get_running_loop()
        transport, _ = await loop.create_datagram_endpoint(
            lambda: _BadBusProtocol(self),
            local_addr=(self.host, self.port),
        )
        self._transport = transport
        sockname = transport.get_extra_info("sockname")
        if sockname:
            self.bound_port = int(sockname[1])
        return self.bound_port

    async def stop(self) -> None:
        for task in list(self._bg_tasks):
            task.cancel()
        if self._bg_tasks:
            await asyncio.gather(*self._bg_tasks, return_exceptions=True)
        self._bg_tasks.clear()
        if self._transport is not None:
            self._transport.close()
            self._transport = None

    def get_devices(self) -> List[Dict[str, object]]:
        now_s = time.monotonic()
        return [dev.to_dict(now_s) for dev in self._devices.values()]

    def _get_or_create_device(self, header: BadBusHeader, addr: Tuple[str, int]) -> DeviceStatus:
        key = f"{header.device_type}:{header.device_id}"
        dev = self._devices.get(key)
        now_s = time.monotonic()
        if dev is None:
            dev = DeviceStatus(
                device_key=key,
                device_type=header.device_type,
                device_type_name=DEVICE_TYPE_NAMES.get(header.device_type, f"未知节点({header.device_type})"),
                device_id=header.device_id,
                last_seen_monotonic_s=now_s,
                addr=f"{addr[0]}:{addr[1]}",
            )
            self._devices[key] = dev
        dev.last_seen_monotonic_s = now_s
        dev.addr = f"{addr[0]}:{addr[1]}"
        if dev.last_seq is not None:
            if header.seq > dev.last_seq + 1:
                dev.lost_packets += header.seq - dev.last_seq - 1
            elif header.seq < dev.last_seq:
                dev.last_seq = header.seq
                dev.packet_count += 1
                return dev
        dev.last_seq = header.seq
        dev.packet_count += 1
        return dev

    def _dispatch(self, cb, arg) -> None:
        if cb is None:
            return
        res = cb(arg)
        if asyncio.iscoroutine(res):
            task = asyncio.create_task(res)
            self._bg_tasks.add(task)
            task.add_done_callback(self._bg_tasks.discard)

    def _handle_datagram(self, data: bytes, addr: Tuple[str, int]) -> None:
        rx_us = now_us()
        try:
            header = unpack_header(data)
            payload = data[HEADER_SIZE : HEADER_SIZE + header.payload_len]
        except ValueError as exc:
            logger.debug("Dropped malformed BadBus packet from %s: %s", addr, exc)
            return

        dev = self._get_or_create_device(header, addr)
        if header.device_type == DeviceType.SHUTTLE_EJECTOR and header.device_id != 0:
            self._ejector_addr = addr

        if header.pkt_type == PacketType.SYNC_REQ:
            try:
                t1_dev, last_off_u, last_rtt_us = unpack_sync_payload(payload)
            except ValueError:
                return
            if 0 < last_rtt_us < 1_000_000:
                signed_off = last_off_u - (1 << 64) if last_off_u >= (1 << 63) else last_off_u
                dev.clock_offset_us = float(signed_off)
                dev.rtt_us = float(last_rtt_us)
            tx_us = now_us()
            resp = pack_sync_packet(
                PacketType.SYNC_RESP,
                header.device_type,
                header.device_id,
                header.seq,
                tx_us,
                t1_device_us=t1_dev,
                t2_host_rx_us=rx_us,
                t3_host_tx_us=tx_us,
            )
            if self._transport is not None:
                self._transport.sendto(resp, addr)
            if dev.rtt_us == 0.0:
                dev.clock_offset_us = float(rx_us - t1_dev)
            return

        if header.pkt_type == PacketType.HEARTBEAT:
            try:
                flags, batt_mv = unpack_heartbeat(payload)
            except ValueError:
                return
            dev.battery_mv = batt_mv
            dev.lead_off_mask = flags & 0x0F
            return

        est_host_ts_us = rx_us
        if dev.clock_offset_us != 0.0:
            cand = int(round(header.timestamp_us + dev.clock_offset_us))
            if abs(cand - rx_us) <= 200_000:
                est_host_ts_us = cand

        if header.pkt_type == PacketType.ARMBAND_BATCH:
            try:
                batch = unpack_armband_batch(header, payload, est_host_ts_us)
            except ValueError:
                return
            dev.battery_mv = batch.battery_mv
            dev.lead_off_mask = batch.lead_off_mask
            dev.electrode_mode = batch.electrode_mode
            dev.charging_lock = batch.charging_lock
            self._dispatch(self.on_armband, batch)
        elif header.pkt_type == PacketType.INSOLE_BATCH:
            try:
                batch = unpack_insole_batch(header, payload, est_host_ts_us)
            except ValueError:
                return
            dev.battery_mv = batch.battery_mv
            self._dispatch(self.on_insole, batch)
        elif header.pkt_type == PacketType.EJECTOR_TELEMETRY:
            try:
                tel = unpack_ejector_telemetry(header, payload, est_host_ts_us)
            except ValueError:
                return
            dev.battery_mv = tel.bus_mv
            self._dispatch(self.on_ejector_telemetry, tel)
        elif header.pkt_type == PacketType.EJECTOR_EVENT:
            try:
                ev = unpack_ejector_event(header, payload, est_host_ts_us)
            except ValueError:
                return
            self._dispatch(self.on_ejector_event, ev)

    def _send_to_ejector(self, pkt: bytes) -> bool:
        if self._transport is None or self._ejector_addr is None:
            return False
        self._transport.sendto(pkt, self._ejector_addr)
        return True

    def send_host_heartbeat(self, flags: int = 1) -> bool:
        pkt = pack_heartbeat(DeviceType.SHUTTLE_EJECTOR, 0, self._next_seq(), now_us(), flags=flags, battery_mv=0)
        return self._send_to_ejector(pkt)

    def send_prepare(
        self,
        cmd_id: int,
        target_rpm_l: int,
        target_rpm_r: int,
        pitch_deg: float,
        yaw_deg: float,
        slew_ms: int = 300,
    ) -> bool:
        pkt = pack_ejector_prepare(
            self._next_seq(), now_us(), cmd_id, target_rpm_l, target_rpm_r, pitch_deg, yaw_deg, slew_ms
        )
        return self._send_to_ejector(pkt)

    def send_fire(
        self,
        shot_id: int,
        rpm_l: int,
        rpm_r: int,
        pitch_deg: float,
        yaw_deg: float,
        mode: int = 0,
        speed_limit_pct: int = 75,
        fire_host_ts_us: int = 0,
    ) -> bool:
        pkt = pack_ejector_fire(
            self._next_seq(),
            now_us(),
            shot_id,
            fire_host_ts_us,
            rpm_l,
            rpm_r,
            pitch_deg,
            yaw_deg,
            mode,
            speed_limit_pct,
        )
        return self._send_to_ejector(pkt)

    def send_estop(self, action: int, reason_code: int = 0) -> bool:
        pkt = pack_ejector_estop(self._next_seq(), now_us(), action, reason_code)
        return self._send_to_ejector(pkt)
