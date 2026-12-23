"""Real localhost UDP BadBus v1 hardware simulator for BadEject + BadStep + BadArm + RallyPaw."""

from __future__ import annotations

import asyncio
from collections import deque
import math
import random
import time
from typing import Callable, Deque, Dict, List, Optional, Tuple

from .badbus import (
    DeviceType,
    EjectorEventCode,
    EjectorState,
    EstopAction,
    FaultBit,
    HEADER_SIZE,
    PacketType,
    TelemetryFlag,
    now_us,
    pack_armband_batch,
    pack_ejector_event,
    pack_ejector_telemetry,
    pack_insole_batch,
    pack_sync_packet,
    unpack_ejector_estop,
    unpack_ejector_fire,
    unpack_ejector_prepare,
    unpack_header,
    unpack_sync_payload,
)
from .ballistics import rpm_to_speed_mps, simulate_trajectory
from .config import (
    ARMING_COUNTDOWN_MS,
    COURT_LENGTH_M,
    COURT_WIDTH_M,
    FEED_DROP_DELAY_MS,
    GIMBAL_SLEW_DEG_PER_SEC,
    NET_Y_M,
    PROXIMITY_PAUSE_MM,
    RPM_RAMP_PER_SEC,
    WATCHDOG_TIMEOUT_MS,
)
from .incoming_predictor import (
    BodyCameraModel,
    _propagate_to_times,
    simulate_incoming_trajectory,
    upper_zone_info,
)


class _SimProtocol(asyncio.DatagramProtocol):
    def __init__(self, sim: "BadEjectHardwareSimulator") -> None:
        self._sim = sim

    def datagram_received(self, data: bytes, addr: Tuple[str, int]) -> None:
        self._sim._on_host_datagram(data)


class BadEjectHardwareSimulator:
    """Simulates a physical ESP32-S3 BadEject launcher & optional BadStep/BadArm/RallyPaw athlete."""

    def __init__(
        self,
        target_host: str = "127.0.0.1",
        target_port: int = 9000,
        arming_countdown_s: float = ARMING_COUNTDOWN_MS / 1000.0,
        watchdog_timeout_s: float = WATCHDOG_TIMEOUT_MS / 1000.0,
        on_vision_pose: Optional[Callable[[Dict[str, object]], None]] = None,
        on_simulated_landing: Optional[Callable[[Dict[str, object]], None]] = None,
        on_incoming_shuttle_frame: Optional[Callable[[Dict[str, object]], None]] = None,
    ) -> None:
        self.target_host = target_host
        self.target_port = target_port
        self.arming_countdown_s = arming_countdown_s
        self.watchdog_timeout_s = watchdog_timeout_s
        self.on_vision_pose = on_vision_pose
        self.on_simulated_landing = on_simulated_landing
        self.on_incoming_shuttle_frame = on_incoming_shuttle_frame

        # Simulator toggles
        self.running: bool = True
        self.enable_wearables: bool = True
        self.enable_vision_sim: bool = True
        self.enable_return_rally_sim: bool = True
        self.sim_camera_mode: str = "monocular_px"  # monocular_px | 3d
        self.athlete_profile: str = "novice_stiff"  # novice_stiff | varsity_agile | fatigued_player
        self.inject_hw_estop: bool = False
        self.inject_heartbeat_loss: bool = False
        self.inject_jam: bool = False
        self.inject_proximity_person: bool = False
        self._body_camera = BodyCameraModel()

        # Internal ejector hardware state
        self.state: EjectorState = EjectorState.DISARMED
        self.fault_mask: int = int(FaultBit.NONE)
        self.rpm_l: float = 0.0
        self.rpm_r: float = 0.0
        self.target_rpm_l: float = 0.0
        self.target_rpm_r: float = 0.0
        self.pitch_deg: float = 15.0
        self.yaw_deg: float = 0.0
        self.target_pitch_deg: float = 15.0
        self.target_yaw_deg: float = 0.0
        self.bus_mv: int = 12050
        self.shot_count: int = 0
        self.proximity_mm: int = 65535
        self._arming_until_s: float = 0.0
        self._last_host_hb_s: float = time.monotonic()
        self._start_s: float = time.monotonic()
        self._seq_eject: int = 0
        self._seq_arm: int = 0
        self._seq_ins_l: int = 0
        self._seq_ins_r: int = 0
        self._last_sync_s: float = 0.0
        self._clock_offset_us: int = 0
        self._rtt_us: int = 0

        # Active fire execution state
        self._active_fire_task: Optional[asyncio.Task[None]] = None
        self._loop_task: Optional[asyncio.Task[None]] = None
        self._transport: Optional[asyncio.DatagramTransport] = None

        # Virtual athlete kinematic state (lower court)
        self._px: float = COURT_WIDTH_M * 0.5
        self._py: float = 10.2
        self._vx: float = 0.0
        self._vy: float = 0.0
        self._goal_x: float = COURT_WIDTH_M * 0.5
        self._goal_y: float = 10.2
        self._pending_stroke_time_s: Optional[float] = None
        self._pending_split_time_s: Optional[float] = None
        self._stroke_pulse_until_s: float = 0.0
        self._split_pulse_until_s: float = 0.0
        self._incoming_frame_queue: Deque[Tuple[float, Dict[str, object]]] = deque()
        self._return_seq: int = 0

    def _next_seq(self, attr: str) -> int:
        val = (getattr(self, attr) + 1) & 0xFFFFFFFF
        setattr(self, attr, val)
        return val

    def _send(self, pkt: bytes) -> None:
        if self._transport is not None:
            self._transport.sendto(pkt, (self.target_host, self.target_port))

    def _emit_event(self, shot_id: int, code: EjectorEventCode, retry_cnt: int = 0, aux_val: int = 0) -> None:
        pkt = pack_ejector_event(
            device_id=1,
            seq=self._next_seq("_seq_eject"),
            device_timestamp_us=now_us(),
            shot_id=shot_id,
            event_code=int(code),
            retry_cnt=retry_cnt,
            aux_val=aux_val,
        )
        self._send(pkt)

    def _trip_fault(self, bit: FaultBit, ev: EjectorEventCode, shot_id: int = 0) -> None:
        if self._active_fire_task and not self._active_fire_task.done():
            self._active_fire_task.cancel()
        self.state = EjectorState.FAULT_ESTOP
        self.fault_mask |= int(bit)
        self.target_rpm_l = 0.0
        self.target_rpm_r = 0.0
        self.rpm_l = 0.0
        self.rpm_r = 0.0
        self._emit_event(shot_id, ev, aux_val=self.fault_mask)

    def update_config(self, **kwargs: object) -> Dict[str, object]:
        for k in (
            "running",
            "enable_wearables",
            "enable_vision_sim",
            "enable_return_rally_sim",
            "sim_camera_mode",
            "athlete_profile",
            "inject_hw_estop",
            "inject_heartbeat_loss",
            "inject_jam",
            "inject_proximity_person",
        ):
            if k in kwargs and kwargs[k] is not None:
                if k == "sim_camera_mode" and kwargs[k] not in ("monocular_px", "3d"):
                    continue
                setattr(self, k, kwargs[k])

        if self.inject_hw_estop and self.state != EjectorState.FAULT_ESTOP:
            self._trip_fault(FaultBit.HW_ESTOP_ACTIVE, EjectorEventCode.ESTOP_TRIGGERED)
        elif not self.inject_hw_estop and (self.fault_mask & FaultBit.HW_ESTOP_ACTIVE):
            self.fault_mask &= ~int(FaultBit.HW_ESTOP_ACTIVE)

        if self.inject_proximity_person:
            self.proximity_mm = 920
            if self.state in (EjectorState.IDLE_ARMED, EjectorState.PREPARING):
                self.state = EjectorState.PROXIMITY_PAUSE
                self._emit_event(0, EjectorEventCode.PROXIMITY_PAUSE, aux_val=self.proximity_mm)
        else:
            self.proximity_mm = 65535
            if self.state == EjectorState.PROXIMITY_PAUSE:
                self.state = EjectorState.IDLE_ARMED
                self._emit_event(0, EjectorEventCode.PROXIMITY_CLEAR)

        return self.config_dict()

    def config_dict(self) -> Dict[str, object]:
        return {
            "running": self.running,
            "enable_wearables": self.enable_wearables,
            "enable_vision_sim": self.enable_vision_sim,
            "enable_return_rally_sim": self.enable_return_rally_sim,
            "sim_camera_mode": self.sim_camera_mode,
            "athlete_profile": self.athlete_profile,
            "inject_hw_estop": self.inject_hw_estop,
            "inject_heartbeat_loss": self.inject_heartbeat_loss,
            "inject_jam": self.inject_jam,
            "inject_proximity_person": self.inject_proximity_person,
        }

    def _on_host_datagram(self, data: bytes) -> None:
        try:
            header = unpack_header(data)
            payload = data[HEADER_SIZE : HEADER_SIZE + header.payload_len]
        except ValueError:
            return

        if header.pkt_type == PacketType.SYNC_RESP:
            t4 = now_us()
            try:
                t1, t2, t3 = unpack_sync_payload(payload)
            except ValueError:
                return
            rtt = (t4 - t1) - (t3 - t2)
            if 0 <= rtt < 500_000:
                self._rtt_us = rtt
                self._clock_offset_us = ((t2 - t1) + (t3 - t4)) // 2
            return

        if header.pkt_type == PacketType.HEARTBEAT:
            if not self.inject_heartbeat_loss:
                self._last_host_hb_s = time.monotonic()
            return

        if header.pkt_type == PacketType.EJECTOR_ESTOP:
            try:
                cmd = unpack_ejector_estop(payload)
            except ValueError:
                return
            if cmd.action == EstopAction.ESTOP:
                self._trip_fault(FaultBit.HOST_ESTOP_ACTIVE, EjectorEventCode.ESTOP_TRIGGERED)
            elif cmd.action == EstopAction.DISARM:
                if self._active_fire_task and not self._active_fire_task.done():
                    self._active_fire_task.cancel()
                self.target_rpm_l = 0.0
                self.target_rpm_r = 0.0
                self.state = EjectorState.DISARMED
                self._emit_event(0, EjectorEventCode.DISARMED)
            elif cmd.action == EstopAction.ARM:
                if self.inject_hw_estop:
                    self._trip_fault(FaultBit.HW_ESTOP_ACTIVE, EjectorEventCode.ESTOP_TRIGGERED)
                elif self.state == EjectorState.FAULT_ESTOP:
                    self._emit_event(0, EjectorEventCode.ESTOP_TRIGGERED, aux_val=self.fault_mask)
                elif self.state == EjectorState.DISARMED:
                    self._last_host_hb_s = time.monotonic()
                    self._arming_until_s = time.monotonic() + self.arming_countdown_s
                    self.state = EjectorState.ARMING_COUNTDOWN
            elif cmd.action == EstopAction.RESET_FAULT:
                if self.inject_hw_estop:
                    return
                self.fault_mask = int(FaultBit.NONE)
                self.state = EjectorState.DISARMED
                self.rpm_l = 0.0
                self.rpm_r = 0.0
                self.target_rpm_l = 0.0
                self.target_rpm_r = 0.0
                self._emit_event(0, EjectorEventCode.FAULT_RESET)
            return

        if header.pkt_type == PacketType.EJECTOR_CMD_PREPARE:
            try:
                cmd = unpack_ejector_prepare(payload)
            except ValueError:
                return
            if self.state not in (EjectorState.IDLE_ARMED, EjectorState.PREPARING):
                return
            self.target_rpm_l = float(max(0, cmd.target_rpm_l))
            self.target_rpm_r = float(max(0, cmd.target_rpm_r))
            self.target_pitch_deg = cmd.pitch_deg
            self.target_yaw_deg = cmd.yaw_deg
            self.state = EjectorState.PREPARING
            return

        if header.pkt_type == PacketType.EJECTOR_CMD_FIRE:
            try:
                cmd = unpack_ejector_fire(payload)
            except ValueError:
                return
            if self.inject_proximity_person or self.proximity_mm < PROXIMITY_PAUSE_MM:
                self.state = EjectorState.PROXIMITY_PAUSE
                self._emit_event(cmd.shot_id, EjectorEventCode.PROXIMITY_PAUSE, aux_val=self.proximity_mm)
                return
            if self.state not in (EjectorState.IDLE_ARMED, EjectorState.PREPARING):
                return
            if self._active_fire_task and not self._active_fire_task.done():
                self._active_fire_task.cancel()
            self._active_fire_task = asyncio.create_task(
                self._execute_fire(cmd.shot_id, cmd.rpm_l, cmd.rpm_r, cmd.pitch_deg, cmd.yaw_deg)
            )

    async def _execute_fire(self, shot_id: int, rpm_l: int, rpm_r: int, pitch_deg: float, yaw_deg: float) -> None:
        self.target_rpm_l = float(rpm_l)
        self.target_rpm_r = float(rpm_r)
        self.target_pitch_deg = pitch_deg
        self.target_yaw_deg = yaw_deg
        self.state = EjectorState.FIRING

        try:
            # Wait briefly for virtual slew + escapement drop
            await asyncio.sleep(FEED_DROP_DELAY_MS / 1000.0)

            if self.inject_jam:
                for retry in (1, 2):
                    self.state = EjectorState.JAM_RECOVERY
                    self._emit_event(shot_id, EjectorEventCode.JAM_RETRY, retry_cnt=retry)
                    await asyncio.sleep(0.18)
                self._trip_fault(FaultBit.JAM_DETECTED, EjectorEventCode.JAM_DETECTED, shot_id=shot_id)
                return

            if self.state == EjectorState.FAULT_ESTOP:
                return

            self.shot_count += 1
            self._emit_event(shot_id, EjectorEventCode.FIRED, aux_val=int(rpm_l))
            self._emit_event(shot_id, EjectorEventCode.PHOTO_GATE_PASS, aux_val=1)

            # Compute simulated landed shuttle with modest realistic scatter
            v0 = rpm_to_speed_mps(0.5 * (rpm_l + rpm_r))
            scat_p = pitch_deg + random.gauss(0.0, 0.35)
            scat_y = yaw_deg + random.gauss(0.0, 0.45)
            scat_v = v0 * random.gauss(1.0, 0.015)
            tr = simulate_trajectory(scat_v, scat_p, scat_y, include_points=True)

            # Direct virtual athlete toward landed shuttle
            self._goal_x = max(0.5, min(COURT_WIDTH_M - 0.5, tr.landing_x))
            self._goal_y = max(NET_Y_M + 0.7, min(COURT_LENGTH_M - 0.6, tr.landing_y))
            now_s = time.monotonic()
            split_delay = {"novice_stiff": 0.39, "fatigued_player": 0.42, "varsity_agile": 0.21}.get(
                self.athlete_profile, 0.32
            )
            self._pending_split_time_s = now_s + split_delay
            self._pending_stroke_time_s = now_s + max(0.55, tr.flight_time_s - 0.06)

            if self.on_simulated_landing is not None:
                self.on_simulated_landing(
                    {
                        "shot_id": shot_id,
                        "actual_landing_x": round(tr.landing_x, 3),
                        "actual_landing_y": round(tr.landing_y, 3),
                        "trajectory": tr.to_dict(),
                    }
                )
            self.state = EjectorState.IDLE_ARMED
        except asyncio.CancelledError:
            return

    def _step_physics(self, dt: float, now_s: float) -> None:
        # Watchdog check (enforced whenever armed/countdown/preparing/firing)
        if self.state in (
            EjectorState.ARMING_COUNTDOWN,
            EjectorState.IDLE_ARMED,
            EjectorState.PREPARING,
            EjectorState.FIRING,
        ):
            if (now_s - self._last_host_hb_s) > self.watchdog_timeout_s:
                self._trip_fault(FaultBit.WATCHDOG_TIMEOUT, EjectorEventCode.WATCHDOG_TIMEOUT)

        # Countdown completion
        if self.state == EjectorState.ARMING_COUNTDOWN and now_s >= self._arming_until_s:
            self.state = EjectorState.IDLE_ARMED
            self._emit_event(0, EjectorEventCode.ARMED)

        # Slew Pitch/Yaw
        max_step = GIMBAL_SLEW_DEG_PER_SEC * dt
        for cur_attr, tgt_attr in (("pitch_deg", "target_pitch_deg"), ("yaw_deg", "target_yaw_deg")):
            cur = getattr(self, cur_attr)
            tgt = getattr(self, tgt_attr)
            diff = tgt - cur
            if abs(diff) <= max_step:
                setattr(self, cur_attr, tgt)
            else:
                setattr(self, cur_attr, cur + math.copysign(max_step, diff))

        # Ramp RPM
        max_rpm_step = RPM_RAMP_PER_SEC * dt
        for cur_attr, tgt_attr in (("rpm_l", "target_rpm_l"), ("rpm_r", "target_rpm_r")):
            cur = getattr(self, cur_attr)
            tgt = getattr(self, tgt_attr)
            diff = tgt - cur
            if abs(diff) <= max_rpm_step:
                setattr(self, cur_attr, tgt)
            else:
                setattr(self, cur_attr, cur + math.copysign(max_rpm_step, diff))

        # Transition PREPARING -> IDLE_ARMED once settled
        if (
            self.state == EjectorState.PREPARING
            and abs(self.pitch_deg - self.target_pitch_deg) < 0.4
            and abs(self.yaw_deg - self.target_yaw_deg) < 0.4
            and abs(self.rpm_l - self.target_rpm_l) < 120.0
        ):
            self.state = EjectorState.IDLE_ARMED
            self._emit_event(0, EjectorEventCode.PREPARE_DONE)

        # Virtual athlete movement
        dx = self._goal_x - self._px
        dy = self._goal_y - self._py
        dist = math.hypot(dx, dy)
        max_spd = 4.2 if self.athlete_profile == "varsity_agile" else (2.7 if self.athlete_profile == "fatigued_player" else 3.0)
        if dist > 0.12:
            spd = min(max_spd, dist * 3.0)
            self._vx = (dx / dist) * spd
            self._vy = (dy / dist) * spd
            self._px += self._vx * dt
            self._py += self._vy * dt
        else:
            self._vx *= 0.6
            self._vy *= 0.6
            # Drift gradually back toward base center
            if self._pending_stroke_time_s is None:
                self._goal_x = COURT_WIDTH_M * 0.5
                self._goal_y = 10.2

        if self._pending_split_time_s is not None and now_s >= self._pending_split_time_s:
            self._pending_split_time_s = None
            self._split_pulse_until_s = now_s + 0.16

        if self._pending_stroke_time_s is not None and now_s >= self._pending_stroke_time_s:
            self._pending_stroke_time_s = None
            self._stroke_pulse_until_s = now_s + 0.14
            if self.enable_return_rally_sim and self.on_incoming_shuttle_frame is not None:
                self._queue_return_shuttle(now_s)
            # Immediately initiate recovery toward base center for realistic anti-recovery prediction
            self._goal_x = COURT_WIDTH_M * 0.5
            self._goal_y = 10.2

    def _emit_telemetry(self, now_s: float) -> None:
        flags = 0
        if self.state in (EjectorState.IDLE_ARMED, EjectorState.PREPARING, EjectorState.FIRING):
            flags |= int(TelemetryFlag.ARMED)
        if not self.inject_hw_estop:
            flags |= int(TelemetryFlag.HW_ESTOP_CLOSED_OK)
        if (now_s - self._last_host_hb_s) <= self.watchdog_timeout_s:
            flags |= int(TelemetryFlag.HOST_HEARTBEAT_OK)
        if self.inject_proximity_person:
            flags |= int(TelemetryFlag.USONIC_PRESENT)
        flags |= int(TelemetryFlag.PHOTO_GATE_PRESENT)
        flags |= int(TelemetryFlag.SHUTTLE_IN_BREECH)

        uptime_ms = int((now_s - self._start_s) * 1000)
        bus_sag = int(12080 - (self.rpm_l + self.rpm_r) * 0.015)
        pkt = pack_ejector_telemetry(
            device_id=1,
            seq=self._next_seq("_seq_eject"),
            device_timestamp_us=now_us(),
            state=int(self.state),
            flags=flags,
            rpm_l=int(round(self.rpm_l)),
            rpm_r=int(round(self.rpm_r)),
            pitch_deg=self.pitch_deg,
            yaw_deg=self.yaw_deg,
            bus_mv=bus_sag,
            shot_count=self.shot_count,
            fault_mask=self.fault_mask,
            proximity_mm=self.proximity_mm,
            uptime_ms=uptime_ms,
        )
        self._send(pkt)

    def _emit_wearables(self, now_s: float) -> None:
        ts_us = now_us()
        in_stroke = now_s < self._stroke_pulse_until_s
        in_split = now_s < self._split_pulse_until_s

        # BadArm simulated packet
        if self.athlete_profile == "novice_stiff":
            flex_base, ext_base = 110.0, 95.0
            gyro_peak = 620.0 if in_stroke else 65.0
        elif self.athlete_profile == "fatigued_player":
            flex_base, ext_base = 135.0, 125.0
            gyro_peak = 720.0 if in_stroke else 80.0
        else:
            flex_base, ext_base = 55.0, 35.0
            gyro_peak = 1080.0 if in_stroke else 90.0

        emg = [
            (
                flex_base * (2.2 if in_stroke else 1.0) + random.gauss(0, 8),
                ext_base * (1.8 if in_stroke else 1.0) + random.gauss(0, 8),
                45.0 + random.gauss(0, 6),
                (140.0 if in_stroke else 30.0) + random.gauss(0, 6),
            )
            for _ in range(10)
        ]
        imu = [(0.1, 0.2, 1.0 + (2.5 if in_stroke else 0.0), 15.0, gyro_peak, 25.0) for _ in range(5)]
        self._send(pack_armband_batch(1, self._next_seq("_seq_arm"), ts_us, emg, imu))

        # BadStep simulated Left/Right insoles (heel bias reflects profile)
        if self.athlete_profile == "novice_stiff":
            fore, mid, heel = (32.0, 22.0, 88.0) if not in_split else (70.0, 28.0, 42.0)
        elif self.athlete_profile == "fatigued_player":
            fore, mid, heel = (42.0, 25.0, 74.0) if not in_split else (82.0, 30.0, 38.0)
        else:
            fore, mid, heel = (84.0, 24.0, 22.0) if not in_split else (120.0, 32.0, 16.0)

        zones = [[fore, fore * 0.9, fore * 0.7, mid, mid, heel * 0.9, heel, heel * 1.05] for _ in range(4)]
        ins_imu = [(0.0, 0.1, 1.0 + (1.8 if in_split else 0.0), 8.0, 12.0, 5.0) for _ in range(4)]
        self._send(pack_insole_batch(DeviceType.INSOLE_LEFT, 1, self._next_seq("_seq_ins_l"), ts_us, zones, ins_imu))
        self._send(pack_insole_batch(DeviceType.INSOLE_RIGHT, 1, self._next_seq("_seq_ins_r"), ts_us, zones, ins_imu))

    def _emit_vision_pose(self, now_s: float) -> None:
        if self.on_vision_pose is None:
            return
        in_stroke = now_s < self._stroke_pulse_until_s
        elbow = {"novice_stiff": 137.0, "fatigued_player": 149.0, "varsity_agile": 164.0}.get(
            self.athlete_profile, 152.0
        )
        prep_ok = self.athlete_profile == "varsity_agile" or random.random() > 0.35
        self.on_vision_pose(
            {
                "timestamp_us": now_us(),
                "player_x": round(self._px, 3),
                "player_y": round(self._py, 3),
                "vx": round(self._vx, 3),
                "vy": round(self._vy, 3),
                "elbow_deg": elbow,
                "preparation_ready": prep_ok,
                "stroke_event": in_stroke,
            }
        )

    async def start(self) -> None:
        loop = asyncio.get_running_loop()
        transport, _ = await loop.create_datagram_endpoint(
            lambda: _SimProtocol(self),
            local_addr=("127.0.0.1", 0),
        )
        self._transport = transport
        self._last_host_hb_s = time.monotonic()
        self._loop_task = asyncio.create_task(self._run_loop(), name="badeject_sim_loop")

    async def stop(self) -> None:
        if self._active_fire_task and not self._active_fire_task.done():
            self._active_fire_task.cancel()
            await asyncio.gather(self._active_fire_task, return_exceptions=True)
        if self._loop_task and not self._loop_task.done():
            self._loop_task.cancel()
            await asyncio.gather(self._loop_task, return_exceptions=True)
        if self._transport is not None:
            self._transport.close()
            self._transport = None

    def _queue_return_shuttle(self, now_s: float) -> None:
        """Synthesize 6 body-camera frames (30 FPS) of a trainee return shuttle."""
        p0 = (
            max(0.45, min(COURT_WIDTH_M - 0.45, self._px)),
            max(NET_Y_M + 0.55, min(COURT_LENGTH_M - 0.35, self._py)),
            1.15 if self._py < NET_Y_M + 2.2 else (1.55 if self._py < NET_Y_M + 4.4 else 2.05),
        )
        # Select plausible target upper zone based on court depth
        if p0[1] < NET_Y_M + 2.2:
            target_zid = random.choice([1, 2, 3, 7, 9])
            v_candidates = (11.0, 14.0, 21.0, 26.0)
            p_candidates = (22.0, 32.0, 42.0)
        elif p0[1] < NET_Y_M + 4.4:
            target_zid = random.choice([4, 5, 6, 7, 9, 1, 3])
            v_candidates = (14.0, 19.0, 24.0, 29.0)
            p_candidates = (12.0, 22.0, 32.0)
        else:
            target_zid = random.choice([7, 8, 9, 1, 3, 5])
            v_candidates = (18.0, 24.0, 29.0, 34.0)
            p_candidates = (18.0, 28.0, 38.0)

        tz = upper_zone_info(target_zid)
        tx = float(tz["target_x"]) + random.gauss(0.0, 0.25)
        ty = float(tz["target_y"]) + random.gauss(0.0, 0.25)
        yaw = math.atan2(tx - p0[0], max(0.5, p0[1] - ty))

        best_v0: Optional[Tuple[float, float, float]] = None
        best_cost = float("inf")
        for vm in v_candidates:
            for p_deg in p_candidates:
                pr = math.radians(p_deg)
                vh = vm * math.cos(pr)
                v0 = (vh * math.sin(yaw), -vh * math.cos(yaw), vm * math.sin(pr))
                tr = simulate_incoming_trajectory(p0, v0, include_points=False)
                err = math.hypot(tr.landing_x - tx, tr.landing_y - ty)
                net_pen = 0.0 if tr.clears_net else 5.0
                cost = err + net_pen
                if cost < best_cost:
                    best_cost = cost
                    best_v0 = v0

        if best_v0 is None:
            return

        self._return_seq += 1
        rel_times = [k / 30.0 for k in range(6)]
        pts = _propagate_to_times(p0, best_v0, rel_times)
        base_t = time.monotonic()
        self._incoming_frame_queue.clear()
        for k, (rt, pt) in enumerate(zip(rel_times, pts)):
            frame: Dict[str, object] = {
                "t_s": round(base_t + rt, 4),
                "reset": (k == 0),
                "player_x": round(self._px, 3),
                "player_y": round(self._py, 3),
                "vx": round(self._vx, 3),
                "vy": round(self._vy, 3),
                "rally_return_seq": self._return_seq,
            }
            if self.sim_camera_mode == "3d":
                frame["x"] = round(pt[0] + random.gauss(0.0, 0.015), 3)
                frame["y"] = round(pt[1] + random.gauss(0.0, 0.015), 3)
                frame["z"] = round(max(0.2, pt[2] + random.gauss(0.0, 0.015)), 3)
            else:
                proj = self._body_camera.project_3d_to_px(pt[0], pt[1], pt[2])
                if proj is None:
                    continue
                frame["u_px"] = round(proj[0] + random.gauss(0.0, 1.2), 1)
                frame["v_px"] = round(proj[1] + random.gauss(0.0, 1.2), 1)
            self._incoming_frame_queue.append((now_s + rt, frame))

    def _drain_incoming_frames(self, now_s: float) -> None:
        if self.on_incoming_shuttle_frame is None:
            return
        while self._incoming_frame_queue and self._incoming_frame_queue[0][0] <= now_s:
            _, frame = self._incoming_frame_queue.popleft()
            self.on_incoming_shuttle_frame(frame)

    async def _run_loop(self) -> None:
        dt = 1.0 / 30.0  # 30 Hz base loop for native camera timing
        last_tel_s = 0.0
        last_wear_s = 0.0
        prev_s = time.monotonic()
        try:
            while True:
                now_s = time.monotonic()
                step_dt = max(0.005, min(0.08, now_s - prev_s))
                prev_s = now_s
                if self.running:
                    self._step_physics(step_dt, now_s)
                    self._drain_incoming_frames(now_s)
                    if (now_s - last_tel_s) >= 0.048:  # ~20 Hz
                        last_tel_s = now_s
                        self._emit_telemetry(now_s)
                    if (now_s - self._last_sync_s) >= 2.0:
                        self._last_sync_s = now_s
                        off_u = self._clock_offset_us & 0xFFFFFFFFFFFFFFFF
                        pkt = pack_sync_packet(
                            PacketType.SYNC_REQ,
                            DeviceType.SHUTTLE_EJECTOR,
                            1,
                            self._next_seq("_seq_eject"),
                            now_us(),
                            t1_device_us=now_us(),
                            t2_host_rx_us=off_u,
                            t3_host_tx_us=self._rtt_us,
                        )
                        self._send(pkt)
                    if (now_s - last_wear_s) >= 0.098:  # ~10 Hz
                        last_wear_s = now_s
                        if self.enable_wearables:
                            self._emit_wearables(now_s)
                        if self.enable_vision_sim:
                            self._emit_vision_pose(now_s)
                await asyncio.sleep(dt)
        except asyncio.CancelledError:
            return
