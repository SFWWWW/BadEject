"""RK4 quadratic-drag 3D shuttlecock ballistics solver and 9-grid CalibrationLUT.

Physics model is 1:1 aligned with SFWWWW/RallyPaw MonoTrack:
    dv/dt = (0, 0, -g) - (|v| / L_drag) * v,  L_drag = 4.60 m
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from .config import (
    COURT_LENGTH_M,
    COURT_WIDTH_M,
    DEFAULT_LAUNCHER_XYZ,
    DRAG_LENGTH_M,
    GRAVITY_MPS2,
    GRID_DEPTH_FRONT_MAX_M,
    GRID_DEPTH_MID_MAX_M,
    MAX_RPM,
    MIN_NET_CLEARANCE_M,
    MIN_RPM,
    NET_HEIGHT_M,
    NET_Y_M,
    NINE_GRID_ZONES,
    PITCH_MAX_DEG,
    PITCH_MIN_DEG,
    SLIP_EFFICIENCY,
    WHEEL_DIAMETER_M,
    YAW_MAX_DEG,
    YAW_MIN_DEG,
)


def _clamp(val: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, val))


def rpm_to_speed_mps(rpm: float) -> float:
    return SLIP_EFFICIENCY * math.pi * WHEEL_DIAMETER_M * (rpm / 60.0)


def speed_mps_to_rpm(v0_mps: float) -> int:
    raw = v0_mps * 60.0 / (SLIP_EFFICIENCY * math.pi * WHEEL_DIAMETER_M)
    return int(round(_clamp(raw, MIN_RPM, MAX_RPM)))


def xy_to_zone_id(x: float, y: float) -> int:
    """Map court landing coordinate (x, y) to RallyPaw-aligned 9-grid zone ID (1..9)."""
    depth = abs(y - NET_Y_M)
    if depth < GRID_DEPTH_FRONT_MAX_M:
        row = 0
    elif depth < GRID_DEPTH_MID_MAX_M:
        row = 1
    else:
        row = 2
    if x < COURT_WIDTH_M / 3.0:
        col = 0
    elif x <= COURT_WIDTH_M * 2.0 / 3.0:
        col = 1
    else:
        col = 2
    return row * 3 + col + 1


def zone_id_to_xy(zone_id: int) -> Tuple[float, float]:
    for z in NINE_GRID_ZONES:
        if int(z["zone_id"]) == int(zone_id):
            return float(z["target_x"]), float(z["target_y"])
    raise ValueError(f"Invalid zone_id: {zone_id} (expected 1..9)")


@dataclass(slots=True)
class TrajectoryResult:
    points_3d: List[Dict[str, float]]
    landing_x: float
    landing_y: float
    flight_time_s: float
    apex_height_m: float
    net_y_z_m: Optional[float]
    net_clearance_m: Optional[float]
    clears_net: bool
    in_doubles_court: bool
    in_singles_court: bool

    def to_dict(self) -> Dict[str, object]:
        return {
            "points_3d": self.points_3d,
            "landing_x": round(self.landing_x, 3),
            "landing_y": round(self.landing_y, 3),
            "flight_time_s": round(self.flight_time_s, 3),
            "apex_height_m": round(self.apex_height_m, 3),
            "net_y_z_m": None if self.net_y_z_m is None else round(self.net_y_z_m, 3),
            "net_clearance_m": None if self.net_clearance_m is None else round(self.net_clearance_m, 3),
            "clears_net": self.clears_net,
            "in_doubles_court": self.in_doubles_court,
            "in_singles_court": self.in_singles_court,
            "zone_id": xy_to_zone_id(self.landing_x, self.landing_y),
        }


@dataclass(slots=True)
class LaunchSolution:
    target_x: float
    target_y: float
    zone_id: int
    shot_type: str
    v0_mps: float
    pitch_deg: float
    yaw_deg: float
    rpm_l: int
    rpm_r: int
    cmd_pitch_deg: float
    cmd_yaw_deg: float
    cmd_rpm_l: int
    cmd_rpm_r: int
    speed_limit_pct: int
    speed_clamped: bool
    landing_error_m: float
    lut_applied: bool
    trajectory: TrajectoryResult

    def to_dict(self) -> Dict[str, object]:
        return {
            "target_x": round(self.target_x, 3),
            "target_y": round(self.target_y, 3),
            "zone_id": self.zone_id,
            "shot_type": self.shot_type,
            "v0_mps": round(self.v0_mps, 2),
            "v0_kmh": round(self.v0_mps * 3.6, 1),
            "pitch_deg": round(self.pitch_deg, 2),
            "yaw_deg": round(self.yaw_deg, 2),
            "rpm_l": self.rpm_l,
            "rpm_r": self.rpm_r,
            "cmd_pitch_deg": round(self.cmd_pitch_deg, 2),
            "cmd_yaw_deg": round(self.cmd_yaw_deg, 2),
            "cmd_rpm_l": self.cmd_rpm_l,
            "cmd_rpm_r": self.cmd_rpm_r,
            "speed_limit_pct": self.speed_limit_pct,
            "speed_clamped": self.speed_clamped,
            "landing_error_m": round(self.landing_error_m, 3),
            "lut_applied": self.lut_applied,
            "trajectory": self.trajectory.to_dict(),
        }


def _accel(vx: float, vy: float, vz: float, drag_length_m: float) -> Tuple[float, float, float]:
    speed = math.sqrt(vx * vx + vy * vy + vz * vz)
    k = speed / drag_length_m
    return (-k * vx, -k * vy, -GRAVITY_MPS2 - k * vz)


def simulate_trajectory(
    v0_mps: float,
    pitch_deg: float,
    yaw_deg: float,
    launcher_xyz: Tuple[float, float, float] = DEFAULT_LAUNCHER_XYZ,
    drag_length_m: float = DRAG_LENGTH_M,
    dt: float = 0.004,
    max_time_s: float = 3.5,
    include_points: bool = True,
) -> TrajectoryResult:
    """Integrate 3D shuttlecock flight from launcher muzzle (+Y forward) via RK4."""
    pitch = math.radians(pitch_deg)
    yaw = math.radians(yaw_deg)
    x, y, z = launcher_xyz
    vh = v0_mps * math.cos(pitch)
    vx = vh * math.sin(yaw)
    vy = vh * math.cos(yaw)
    vz = v0_mps * math.sin(pitch)

    t = 0.0
    apex = z
    net_z: Optional[float] = None
    raw_pts: List[Tuple[float, float, float, float]] = [(x, y, z, t)] if include_points else []

    steps = int(max_time_s / dt)
    for _ in range(steps):
        px, py, pz, pt = x, y, z, t

        ax1, ay1, az1 = _accel(vx, vy, vz, drag_length_m)
        vx2, vy2, vz2 = vx + 0.5 * dt * ax1, vy + 0.5 * dt * ay1, vz + 0.5 * dt * az1
        ax2, ay2, az2 = _accel(vx2, vy2, vz2, drag_length_m)
        vx3, vy3, vz3 = vx + 0.5 * dt * ax2, vy + 0.5 * dt * ay2, vz + 0.5 * dt * az2
        ax3, ay3, az3 = _accel(vx3, vy3, vz3, drag_length_m)
        vx4, vy4, vz4 = vx + dt * ax3, vy + dt * ay3, vz + dt * az3
        ax4, ay4, az4 = _accel(vx4, vy4, vz4, drag_length_m)

        x += (dt / 6.0) * (vx + 2.0 * vx2 + 2.0 * vx3 + vx4)
        y += (dt / 6.0) * (vy + 2.0 * vy2 + 2.0 * vy3 + vy4)
        z += (dt / 6.0) * (vz + 2.0 * vz2 + 2.0 * vz3 + vz4)
        vx += (dt / 6.0) * (ax1 + 2.0 * ax2 + 2.0 * ax3 + ax4)
        vy += (dt / 6.0) * (ay1 + 2.0 * ay2 + 2.0 * ay3 + ay4)
        vz += (dt / 6.0) * (az1 + 2.0 * az2 + 2.0 * az3 + az4)
        t += dt

        if z > apex:
            apex = z

        if net_z is None and py < NET_Y_M <= y and (y - py) > 1e-9:
            frac = (NET_Y_M - py) / (y - py)
            net_z = pz + frac * (z - pz)

        if z <= 0.0:
            frac = pz / max(pz - z, 1e-9)
            x = px + frac * (x - px)
            y = py + frac * (y - py)
            t = pt + frac * dt
            z = 0.0
            if include_points:
                raw_pts.append((x, y, z, t))
            break

        if include_points:
            raw_pts.append((x, y, z, t))

    net_clearance = None if net_z is None else (net_z - NET_HEIGHT_M)
    clears_net = net_clearance is not None and net_clearance >= MIN_NET_CLEARANCE_M
    in_doubles = (0.0 <= x <= COURT_WIDTH_M) and (NET_Y_M <= y <= COURT_LENGTH_M)
    in_singles = (0.46 <= x <= COURT_WIDTH_M - 0.46) and (NET_Y_M <= y <= COURT_LENGTH_M)

    sampled_pts: List[Dict[str, float]] = []
    if include_points:
        target_n = 36
        stride = max(1, len(raw_pts) // target_n)
        for i in range(0, len(raw_pts), stride):
            px, py, pz, pt = raw_pts[i]
            sampled_pts.append({"x": round(px, 3), "y": round(py, 3), "z": round(pz, 3), "t": round(pt, 3)})
        lx, ly, lz, lt = raw_pts[-1]
        if sampled_pts[-1]["t"] != round(lt, 3):
            sampled_pts.append({"x": round(lx, 3), "y": round(ly, 3), "z": round(lz, 3), "t": round(lt, 3)})

    return TrajectoryResult(
        points_3d=sampled_pts,
        landing_x=x,
        landing_y=y,
        flight_time_s=t,
        apex_height_m=apex,
        net_y_z_m=net_z,
        net_clearance_m=net_clearance,
        clears_net=clears_net,
        in_doubles_court=in_doubles,
        in_singles_court=in_singles,
    )


@dataclass
class CalibrationLUT:
    """9-grid per-zone empirical calibration offsets (delta RPM / Pitch / Yaw)."""

    entries: Dict[int, Dict[str, float]] = field(default_factory=dict)
    persist_path: Optional[Path] = None

    def __post_init__(self) -> None:
        if self.persist_path and self.persist_path.is_file():
            try:
                raw = json.loads(self.persist_path.read_text(encoding="utf-8"))
                for k, v in raw.items():
                    self.entries[int(k)] = {
                        "delta_rpm": float(v.get("delta_rpm", 0.0)),
                        "delta_pitch_deg": float(v.get("delta_pitch_deg", 0.0)),
                        "delta_yaw_deg": float(v.get("delta_yaw_deg", 0.0)),
                    }
            except (OSError, ValueError):
                pass
        for z in range(1, 10):
            self.entries.setdefault(z, {"delta_rpm": 0.0, "delta_pitch_deg": 0.0, "delta_yaw_deg": 0.0})

    def get_offset(self, zone_id: int) -> Tuple[float, float, float]:
        e = self.entries.get(int(zone_id), {"delta_rpm": 0.0, "delta_pitch_deg": 0.0, "delta_yaw_deg": 0.0})
        return e["delta_rpm"], e["delta_pitch_deg"], e["delta_yaw_deg"]

    def update_zone(
        self,
        zone_id: int,
        delta_rpm: float = 0.0,
        delta_pitch_deg: float = 0.0,
        delta_yaw_deg: float = 0.0,
    ) -> Dict[str, float]:
        zid = int(zone_id)
        if zid < 1 or zid > 9:
            raise ValueError("zone_id must be 1..9")
        entry = {
            "delta_rpm": round(_clamp(float(delta_rpm), -2000.0, 2000.0), 1),
            "delta_pitch_deg": round(_clamp(float(delta_pitch_deg), -8.0, 8.0), 2),
            "delta_yaw_deg": round(_clamp(float(delta_yaw_deg), -8.0, 8.0), 2),
        }
        self.entries[zid] = entry
        self._save()
        return dict(entry)

    def reset(self) -> None:
        for z in range(1, 10):
            self.entries[z] = {"delta_rpm": 0.0, "delta_pitch_deg": 0.0, "delta_yaw_deg": 0.0}
        self._save()

    def _save(self) -> None:
        if self.persist_path is None:
            return
        self.persist_path.parent.mkdir(parents=True, exist_ok=True)
        self.persist_path.write_text(json.dumps(self.entries, indent=2) + "\n", encoding="utf-8")

    def to_dict(self) -> Dict[str, Dict[str, float]]:
        return {str(z): dict(self.entries[z]) for z in range(1, 10)}


# Shot-type elevation/speed bands tuned for Phase-1 launcher at (3.05, 4.70, 1.18)
_SHOT_SPECS: Dict[str, Tuple[float, float, float, float, float]] = {
    # (pitch_lo, pitch_hi, pitch_pref, v0_lo, v0_hi)
    "net_shot": (18.0, 32.0, 24.0, 8.0, 18.0),
    "drop": (20.0, 36.0, 27.0, 10.0, 22.0),
    "drive": (9.0, 22.0, 14.0, 15.0, 30.0),
    "clear": (28.0, 44.5, 37.0, 20.0, 32.0),
    "lift": (33.0, 45.0, 40.0, 19.0, 32.0),
    "flat_clear": (20.0, 33.0, 26.0, 20.0, 32.0),
}


def solve_launch_command(
    target_x: float,
    target_y: float,
    shot_type: str = "clear",
    launcher_xyz: Tuple[float, float, float] = DEFAULT_LAUNCHER_XYZ,
    speed_limit_pct: int = 100,
    lut: Optional[CalibrationLUT] = None,
) -> LaunchSolution:
    """Solve (v0, pitch, yaw, rpm_l, rpm_r) via RK4 coarse grid + local zoom refinement."""
    tx = _clamp(float(target_x), 0.35, COURT_WIDTH_M - 0.35)
    ty = _clamp(float(target_y), NET_Y_M + 0.70, COURT_LENGTH_M - 0.25)
    lx, ly, _ = launcher_xyz
    dx = tx - lx
    dy = max(0.5, ty - ly)
    yaw_deg = _clamp(math.degrees(math.atan2(dx, dy)), YAW_MIN_DEG, YAW_MAX_DEG)
    zone_id = xy_to_zone_id(tx, ty)

    style = shot_type if shot_type in _SHOT_SPECS else "clear"
    p_lo, p_hi, p_pref, v_lo, v_hi = _SHOT_SPECS[style]
    speed_limit_pct = int(_clamp(speed_limit_pct, 40, 100))
    rpm_cap = int(round(MAX_RPM * (speed_limit_pct / 100.0)))
    v_cap = rpm_to_speed_mps(rpm_cap)
    v_max_hw = rpm_to_speed_mps(MAX_RPM)
    v_hi_eff = min(v_hi, v_max_hw)

    def _search(pitch_lo: float, pitch_hi: float, vel_lo: float, vel_hi: float) -> Tuple[float, float, float, TrajectoryResult]:
        best_cost = float("inf")
        best_v = vel_lo
        best_p = pitch_lo
        best_err = float("inf")
        best_traj: Optional[TrajectoryResult] = None

        # Stage 1: coarse grid
        n_p = 12
        n_v = 16
        for ip in range(n_p + 1):
            p = pitch_lo + (pitch_hi - pitch_lo) * (ip / n_p)
            for iv in range(n_v + 1):
                v = vel_lo + (vel_hi - vel_lo) * (iv / n_v)
                tr = simulate_trajectory(v, p, yaw_deg, launcher_xyz, include_points=False)
                err = math.hypot(tr.landing_x - tx, tr.landing_y - ty)
                net_pen = 0.0 if tr.clears_net else (4.0 + abs((tr.net_clearance_m or -1.5)) * 10.0)
                style_pen = 0.008 * abs(p - p_pref)
                cost = err + net_pen + style_pen
                if cost < best_cost:
                    best_cost, best_v, best_p, best_err, best_traj = cost, v, p, err, tr

        # Stage 2: 3-pass zoom refinement around coarse optimum
        step_p = max(1.5, (pitch_hi - pitch_lo) / 6.0)
        step_v = max(1.0, (vel_hi - vel_lo) / 8.0)
        for _ in range(3):
            cur_p, cur_v = best_p, best_v
            for dp in (-1.0, -0.5, 0.0, 0.5, 1.0):
                p = _clamp(cur_p + dp * step_p, max(PITCH_MIN_DEG, pitch_lo), min(PITCH_MAX_DEG, pitch_hi))
                for dv in (-1.0, -0.5, 0.0, 0.5, 1.0):
                    v = _clamp(cur_v + dv * step_v, max(rpm_to_speed_mps(MIN_RPM), vel_lo), min(v_max_hw, vel_hi))
                    tr = simulate_trajectory(v, p, yaw_deg, launcher_xyz, include_points=False)
                    err = math.hypot(tr.landing_x - tx, tr.landing_y - ty)
                    net_pen = 0.0 if tr.clears_net else (4.0 + abs((tr.net_clearance_m or -1.5)) * 10.0)
                    style_pen = 0.008 * abs(p - p_pref)
                    cost = err + net_pen + style_pen
                    if cost < best_cost:
                        best_cost, best_v, best_p, best_err, best_traj = cost, v, p, err, tr
            step_p *= 0.45
            step_v *= 0.45

        assert best_traj is not None
        return best_v, best_p, best_err, best_traj

    # Search full preferred band first, then widen if target distance demands more arc/speed
    best_v, best_p, best_err, _ = _search(p_lo, p_hi, max(rpm_to_speed_mps(MIN_RPM), v_lo), v_hi_eff)
    check_tr = simulate_trajectory(best_v, best_p, yaw_deg, launcher_xyz, include_points=False)
    if not check_tr.clears_net or best_err > 0.35:
        alt_v, alt_p, alt_err, _ = _search(max(8.0, PITCH_MIN_DEG), PITCH_MAX_DEG, rpm_to_speed_mps(MIN_RPM), v_max_hw)
        alt_tr = simulate_trajectory(alt_v, alt_p, yaw_deg, launcher_xyz, include_points=False)
        if (alt_tr.clears_net and not check_tr.clears_net) or (alt_tr.clears_net == check_tr.clears_net and alt_err < best_err):
            best_v, best_p, best_err = alt_v, alt_p, alt_err

    # Apply novice speed fence clamping to physical velocity & RPM
    unclamped_rpm = speed_mps_to_rpm(best_v)
    speed_clamped = False
    if unclamped_rpm > rpm_cap:
        speed_clamped = True
        best_v = v_cap
        nom_rpm = rpm_cap
    else:
        nom_rpm = unclamped_rpm

    # Full-resolution final trajectory with sampled 3D points
    final_traj = simulate_trajectory(best_v, best_p, yaw_deg, launcher_xyz, include_points=True)
    final_err = math.hypot(final_traj.landing_x - tx, final_traj.landing_y - ty)

    # Apply 9-grid empirical CalibrationLUT bias onto hardware command outputs
    d_rpm, d_pitch, d_yaw = lut.get_offset(zone_id) if lut is not None else (0.0, 0.0, 0.0)
    lut_applied = abs(d_rpm) > 1e-6 or abs(d_pitch) > 1e-6 or abs(d_yaw) > 1e-6
    cmd_rpm = int(round(_clamp(nom_rpm + d_rpm, MIN_RPM, rpm_cap)))
    cmd_pitch = _clamp(best_p + d_pitch, PITCH_MIN_DEG, PITCH_MAX_DEG)
    cmd_yaw = _clamp(yaw_deg + d_yaw, YAW_MIN_DEG, YAW_MAX_DEG)

    return LaunchSolution(
        target_x=tx,
        target_y=ty,
        zone_id=zone_id,
        shot_type=style,
        v0_mps=best_v,
        pitch_deg=best_p,
        yaw_deg=yaw_deg,
        rpm_l=nom_rpm,
        rpm_r=nom_rpm,
        cmd_pitch_deg=cmd_pitch,
        cmd_yaw_deg=cmd_yaw,
        cmd_rpm_l=cmd_rpm,
        cmd_rpm_r=cmd_rpm,
        speed_limit_pct=speed_limit_pct,
        speed_clamped=speed_clamped,
        landing_error_m=final_err,
        lut_applied=lut_applied,
        trajectory=final_traj,
    )
