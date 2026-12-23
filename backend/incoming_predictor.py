"""Few-frame body-mounted camera early shuttlecock landing predictor.

Uses pure Python stdlib and the same quadratic-drag RK4 physics model as
backend/ballistics.py (and SFWWWW/RallyPaw MonoTrack):
    dv/dt = (0, 0, -g) - (|v| / L_drag) * v,  L_drag = 4.60 m

Supports both:
  1. Direct 3D shuttlecock observations (x, y, z)
  2. Monocular body-camera pixel observations (u_px, v_px) with optional
     player contact depth hint (player_y_hint)
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .config import (
    COURT_LENGTH_M,
    COURT_WIDTH_M,
    DRAG_LENGTH_M,
    GRAVITY_MPS2,
    GRID_DEPTH_FRONT_MAX_M,
    GRID_DEPTH_MID_MAX_M,
    NET_HEIGHT_M,
    NET_Y_M,
)


def _clamp(val: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, val))


# Upper-half 9-grid mirroring NINE_GRID_ZONES on opponent half (y in [0.0, NET_Y_M]).
# depth = NET_Y_M - y: row 0=front (<2.20m), 1=mid (2.20..4.60m), 2=back (>=4.60m)
UPPER_GRID_ZONES: List[Dict[str, object]] = [
    {"zone_id": 1, "row": 0, "col": 0, "code": "U1", "name_zh": "对方左前", "target_x": 1.25, "target_y": 5.55},
    {"zone_id": 2, "row": 0, "col": 1, "code": "U2", "name_zh": "对方中前", "target_x": 3.05, "target_y": 5.55},
    {"zone_id": 3, "row": 0, "col": 2, "code": "U3", "name_zh": "对方右前", "target_x": 4.85, "target_y": 5.55},
    {"zone_id": 4, "row": 1, "col": 0, "code": "U4", "name_zh": "对方左中", "target_x": 1.25, "target_y": 3.30},
    {"zone_id": 5, "row": 1, "col": 1, "code": "U5", "name_zh": "对方中场", "target_x": 3.05, "target_y": 3.30},
    {"zone_id": 6, "row": 1, "col": 2, "code": "U6", "name_zh": "对方右中", "target_x": 4.85, "target_y": 3.30},
    {"zone_id": 7, "row": 2, "col": 0, "code": "U7", "name_zh": "对方左后", "target_x": 1.25, "target_y": 1.05},
    {"zone_id": 8, "row": 2, "col": 1, "code": "U8", "name_zh": "对方中后", "target_x": 3.05, "target_y": 1.05},
    {"zone_id": 9, "row": 2, "col": 2, "code": "U9", "name_zh": "对方右后", "target_x": 4.85, "target_y": 1.05},
]

INCOMING_SHOT_LABELS_ZH: Dict[str, str] = {
    "tight_net": "贴网小球",
    "short_loose": "半场机会球",
    "flat_drive": "快速平抽",
    "deep_clear": "深区高远",
    "drop_push": "吊压过渡",
    "out_or_net": "预测出界/下网",
}


def xy_to_upper_zone_id(x: float, y: float) -> int:
    """Map opponent-half coordinate (x, y) to upper 9-grid zone ID (1..9)."""
    depth = max(0.0, NET_Y_M - y)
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


def upper_zone_info(zone_id: int) -> Dict[str, object]:
    for z in UPPER_GRID_ZONES:
        if int(z["zone_id"]) == int(zone_id):
            return z
    return UPPER_GRID_ZONES[4]


@dataclass(slots=True)
class BodyCameraModel:
    """Pinhole camera mounted on top of the launcher shroud facing +Y (lower court)."""

    cam_xyz: Tuple[float, float, float] = (3.05, 4.70, 1.32)
    pitch_deg: float = 14.0
    yaw_deg: float = 0.0
    fx: float = 620.0
    fy: float = 620.0
    cx: float = 320.0
    cy: float = 240.0
    width: int = 640
    height: int = 480

    def _basis(self) -> Tuple[Tuple[float, float, float], Tuple[float, float, float], Tuple[float, float, float]]:
        p = math.radians(self.pitch_deg)
        yw = math.radians(self.yaw_deg)
        cp, sp = math.cos(p), math.sin(p)
        cy, sy = math.cos(yw), math.sin(yw)
        fwd = (sy * cp, cy * cp, sp)
        right = (cy, -sy, 0.0)
        # down = fwd x right (points downward in world +Z up)
        down = (
            fwd[1] * right[2] - fwd[2] * right[1],
            fwd[2] * right[0] - fwd[0] * right[2],
            fwd[0] * right[1] - fwd[1] * right[0],
        )
        return right, down, fwd

    def project_3d_to_px(self, x: float, y: float, z: float) -> Optional[Tuple[float, float, float]]:
        right, down, fwd = self._basis()
        rx = x - self.cam_xyz[0]
        ry = y - self.cam_xyz[1]
        rz = z - self.cam_xyz[2]
        z_cam = rx * fwd[0] + ry * fwd[1] + rz * fwd[2]
        if z_cam <= 0.25:
            return None
        x_cam = rx * right[0] + ry * right[1] + rz * right[2]
        y_cam = rx * down[0] + ry * down[1] + rz * down[2]
        u = self.cx + self.fx * (x_cam / z_cam)
        v = self.cy + self.fy * (y_cam / z_cam)
        return (u, v, z_cam)

    def pixel_to_world_ray(self, u: float, v: float) -> Tuple[Tuple[float, float, float], Tuple[float, float, float]]:
        right, down, fwd = self._basis()
        xn = (u - self.cx) / self.fx
        yn = (v - self.cy) / self.fy
        dx = right[0] * xn + down[0] * yn + fwd[0]
        dy = right[1] * xn + down[1] * yn + fwd[1]
        dz = right[2] * xn + down[2] * yn + fwd[2]
        norm = math.sqrt(dx * dx + dy * dy + dz * dz)
        if norm < 1e-9:
            return self.cam_xyz, fwd
        return self.cam_xyz, (dx / norm, dy / norm, dz / norm)

    def pixel_to_3d_at_y(self, u: float, v: float, y_plane: float) -> Optional[Tuple[float, float, float]]:
        origin, d = self.pixel_to_world_ray(u, v)
        if abs(d[1]) < 1e-6:
            return None
        s = (y_plane - origin[1]) / d[1]
        if s <= 0.25:
            return None
        return (origin[0] + s * d[0], y_plane, origin[2] + s * d[2])

    def to_dict(self) -> Dict[str, object]:
        return {
            "cam_xyz": list(self.cam_xyz),
            "pitch_deg": self.pitch_deg,
            "yaw_deg": self.yaw_deg,
            "fx": self.fx,
            "fy": self.fy,
            "cx": self.cx,
            "cy": self.cy,
            "width": self.width,
            "height": self.height,
        }


def _accel(vx: float, vy: float, vz: float, drag_length_m: float) -> Tuple[float, float, float]:
    speed = math.sqrt(vx * vx + vy * vy + vz * vz)
    k = speed / drag_length_m
    return (-k * vx, -k * vy, -GRAVITY_MPS2 - k * vz)


def _rk4_step(
    x: float,
    y: float,
    z: float,
    vx: float,
    vy: float,
    vz: float,
    dt: float,
    drag_length_m: float,
) -> Tuple[float, float, float, float, float, float]:
    ax1, ay1, az1 = _accel(vx, vy, vz, drag_length_m)
    vx2, vy2, vz2 = vx + 0.5 * dt * ax1, vy + 0.5 * dt * ay1, vz + 0.5 * dt * az1
    ax2, ay2, az2 = _accel(vx2, vy2, vz2, drag_length_m)
    vx3, vy3, vz3 = vx + 0.5 * dt * ax2, vy + 0.5 * dt * ay2, vz + 0.5 * dt * az2
    ax3, ay3, az3 = _accel(vx3, vy3, vz3, drag_length_m)
    vx4, vy4, vz4 = vx + dt * ax3, vy + dt * ay3, vz + dt * az3
    ax4, ay4, az4 = _accel(vx4, vy4, vz4, drag_length_m)

    nx = x + (dt / 6.0) * (vx + 2.0 * vx2 + 2.0 * vx3 + vx4)
    ny = y + (dt / 6.0) * (vy + 2.0 * vy2 + 2.0 * vy3 + vy4)
    nz = z + (dt / 6.0) * (vz + 2.0 * vz2 + 2.0 * vz3 + vz4)
    nvx = vx + (dt / 6.0) * (ax1 + 2.0 * ax2 + 2.0 * ax3 + ax4)
    nvy = vy + (dt / 6.0) * (ay1 + 2.0 * ay2 + 2.0 * ay3 + ay4)
    nvz = vz + (dt / 6.0) * (az1 + 2.0 * az2 + 2.0 * az3 + az4)
    return nx, ny, nz, nvx, nvy, nvz


def _propagate_to_times(
    p0: Tuple[float, float, float],
    v0: Tuple[float, float, float],
    rel_times: Sequence[float],
    drag_length_m: float = DRAG_LENGTH_M,
    max_dt: float = 0.008,
) -> List[Tuple[float, float, float]]:
    """Fast RK4 propagation returning predicted 3D positions at non-decreasing rel_times."""
    x, y, z = p0
    vx, vy, vz = v0
    t = 0.0
    out: List[Tuple[float, float, float]] = []
    for target_t in rel_times:
        target_t = max(t, float(target_t))
        while target_t - t > 1e-9:
            step = min(max_dt, target_t - t)
            x, y, z, vx, vy, vz = _rk4_step(x, y, z, vx, vy, vz, step, drag_length_m)
            t += step
        out.append((x, y, z))
    return out


@dataclass(slots=True)
class IncomingTrajectoryResult:
    points_3d: List[Dict[str, float]]
    landing_x: float
    landing_y: float
    flight_time_s: float
    apex_height_m: float
    net_y_z_m: Optional[float]
    clears_net: bool
    in_doubles_court: bool
    strike_x: float
    strike_y: float
    strike_z: float
    strike_t_s: float

    def to_dict(self) -> Dict[str, object]:
        return {
            "points_3d": self.points_3d,
            "landing_x": round(self.landing_x, 3),
            "landing_y": round(self.landing_y, 3),
            "flight_time_s": round(self.flight_time_s, 3),
            "apex_height_m": round(self.apex_height_m, 3),
            "net_y_z_m": None if self.net_y_z_m is None else round(self.net_y_z_m, 3),
            "clears_net": self.clears_net,
            "in_doubles_court": self.in_doubles_court,
            "strike_x": round(self.strike_x, 3),
            "strike_y": round(self.strike_y, 3),
            "strike_z": round(self.strike_z, 3),
            "strike_t_s": round(self.strike_t_s, 3),
        }


def simulate_incoming_trajectory(
    p0: Tuple[float, float, float],
    v0: Tuple[float, float, float],
    drag_length_m: float = DRAG_LENGTH_M,
    dt: float = 0.005,
    max_time_s: float = 3.2,
    include_points: bool = True,
) -> IncomingTrajectoryResult:
    """Integrate incoming shuttlecock flight from player toward upper half (vy < 0)."""
    x, y, z = float(p0[0]), float(p0[1]), float(p0[2])
    vx, vy, vz = float(v0[0]), float(v0[1]), float(v0[2])
    t = 0.0
    apex = z
    net_z: Optional[float] = None
    strike: Optional[Tuple[float, float, float, float]] = None
    raw_pts: List[Tuple[float, float, float, float]] = [(x, y, z, t)] if include_points else []

    steps = int(max_time_s / dt)
    for _ in range(steps):
        px, py, pz, pt = x, y, z, t
        x, y, z, vx, vy, vz = _rk4_step(x, y, z, vx, vy, vz, dt, drag_length_m)
        t += dt

        if z > apex:
            apex = z

        if net_z is None and py > NET_Y_M >= y and (py - y) > 1e-9:
            frac = (py - NET_Y_M) / (py - y)
            net_z = pz + frac * (z - pz)

        # Record realistic earliest opponent strike intercept on upper half
        if strike is None and y < NET_Y_M - 0.15 and z >= 0.45:
            if (vz < 0.0 and z <= 2.35) or (y <= 3.60 and z <= 2.55) or (z <= 1.25):
                strike = (x, y, z, t)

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

    clears_net = net_z is not None and net_z >= (NET_HEIGHT_M + 0.02)
    in_doubles = (0.0 <= x <= COURT_WIDTH_M) and (0.0 <= y <= NET_Y_M)

    if strike is None:
        if include_points and raw_pts:
            idx = min(len(raw_pts) - 1, max(0, int(len(raw_pts) * 0.85)))
            sx, sy, sz, st = raw_pts[idx]
            strike = (sx, sy, max(0.45, sz), st)
        else:
            strike = (x, y, max(0.45, z), max(0.0, t * 0.85))

    sampled_pts: List[Dict[str, float]] = []
    if include_points and raw_pts:
        target_n = 32
        stride = max(1, len(raw_pts) // target_n)
        for i in range(0, len(raw_pts), stride):
            rx, ry, rz, rt = raw_pts[i]
            sampled_pts.append({"x": round(rx, 3), "y": round(ry, 3), "z": round(rz, 3), "t": round(rt, 3)})
        lx, ly, lz, lt = raw_pts[-1]
        if sampled_pts[-1]["t"] != round(lt, 3):
            sampled_pts.append({"x": round(lx, 3), "y": round(ly, 3), "z": round(lz, 3), "t": round(lt, 3)})

    return IncomingTrajectoryResult(
        points_3d=sampled_pts,
        landing_x=x,
        landing_y=y,
        flight_time_s=t,
        apex_height_m=apex,
        net_y_z_m=net_z,
        clears_net=clears_net,
        in_doubles_court=in_doubles,
        strike_x=strike[0],
        strike_y=strike[1],
        strike_z=strike[2],
        strike_t_s=strike[3],
    )


def _solve_linear(a_in: List[List[float]], b_in: List[float]) -> Optional[List[float]]:
    """Gaussian elimination with partial pivoting for small dense systems."""
    n = len(b_in)
    a = [list(row) for row in a_in]
    b = list(b_in)
    for col in range(n):
        pivot = col
        best = abs(a[col][col])
        for row in range(col + 1, n):
            v = abs(a[row][col])
            if v > best:
                best = v
                pivot = row
        if best < 1e-12:
            return None
        if pivot != col:
            a[col], a[pivot] = a[pivot], a[col]
            b[col], b[pivot] = b[pivot], b[col]
        diag = a[col][col]
        for row in range(col + 1, n):
            factor = a[row][col] / diag
            if factor == 0.0:
                continue
            for k in range(col, n):
                a[row][k] -= factor * a[col][k]
            b[row] -= factor * b[col]
    x = [0.0] * n
    for row in range(n - 1, -1, -1):
        s = b[row]
        for k in range(row + 1, n):
            s -= a[row][k] * x[k]
        x[row] = s / a[row][row]
    return x


def _drag_corrected_velocity_seed(
    p0: Tuple[float, float, float],
    p1: Tuple[float, float, float],
    dt_span: float,
    drag_length_m: float,
) -> Tuple[float, float, float]:
    dt_span = max(0.02, dt_span)
    dx = p1[0] - p0[0]
    dy = p1[1] - p0[1]
    dz = p1[2] - p0[2]
    vax = dx / dt_span
    vay = dy / dt_span
    vaz = (dz + 0.5 * GRAVITY_MPS2 * dt_span * dt_span) / dt_span
    s_avg = math.sqrt(vax * vax + vay * vay + vaz * vaz)
    if s_avg < 1e-6:
        return (0.0, -12.0, 4.0)
    exponent = min(3.0, s_avg * dt_span / drag_length_m)
    v0_mag = (drag_length_m / dt_span) * (math.exp(exponent) - 1.0)
    v0_mag = _clamp(v0_mag, 5.0, 48.0)
    scale = v0_mag / s_avg
    vx0 = vax * scale
    vy0 = min(-1.5, vay * scale)
    vz0 = vaz * scale
    return (vx0, vy0, vz0)


@dataclass(slots=True)
class ShuttleFrameObservation:
    t_s: float
    x: Optional[float] = None
    y: Optional[float] = None
    z: Optional[float] = None
    u_px: Optional[float] = None
    v_px: Optional[float] = None
    player_x_hint: Optional[float] = None
    player_y_hint: Optional[float] = None

    @property
    def has_3d(self) -> bool:
        return self.x is not None and self.y is not None and self.z is not None

    @property
    def has_px(self) -> bool:
        return self.u_px is not None and self.v_px is not None


@dataclass(slots=True)
class IncomingShotPrediction:
    stage: str  # collecting | early_lock | refined | out_of_bounds | into_net
    frames_used: int
    observation_window_ms: float
    observation_mode: str  # 3d | monocular_px
    upper_zone_id: int
    upper_zone_code: str
    upper_zone_name_zh: str
    predicted_landing_x: float
    predicted_landing_y: float
    predicted_strike_x: float
    predicted_strike_y: float
    predicted_strike_z: float
    estimated_arrival_s: float
    flight_time_s: float
    apex_height_m: float
    net_y_z_m: Optional[float]
    clears_net: bool
    in_doubles_court: bool
    fitted_v0_mps: float
    incoming_shot_class: str
    incoming_shot_label_zh: str
    confidence: float
    uncertainty_m: float
    fit_residual_rms: float
    zone_probabilities: Dict[str, float] = field(default_factory=dict)
    observed_points: List[Dict[str, float]] = field(default_factory=list)
    predicted_points_3d: List[Dict[str, float]] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "stage": self.stage,
            "frames_used": self.frames_used,
            "observation_window_ms": round(self.observation_window_ms, 1),
            "observation_mode": self.observation_mode,
            "upper_zone_id": self.upper_zone_id,
            "upper_zone_code": self.upper_zone_code,
            "upper_zone_name_zh": self.upper_zone_name_zh,
            "predicted_landing_x": round(self.predicted_landing_x, 3),
            "predicted_landing_y": round(self.predicted_landing_y, 3),
            "predicted_strike_x": round(self.predicted_strike_x, 3),
            "predicted_strike_y": round(self.predicted_strike_y, 3),
            "predicted_strike_z": round(self.predicted_strike_z, 3),
            "estimated_arrival_s": round(self.estimated_arrival_s, 3),
            "flight_time_s": round(self.flight_time_s, 3),
            "apex_height_m": round(self.apex_height_m, 3),
            "net_y_z_m": None if self.net_y_z_m is None else round(self.net_y_z_m, 3),
            "clears_net": self.clears_net,
            "in_doubles_court": self.in_doubles_court,
            "fitted_v0_mps": round(self.fitted_v0_mps, 2),
            "incoming_shot_class": self.incoming_shot_class,
            "incoming_shot_label_zh": self.incoming_shot_label_zh,
            "confidence": round(self.confidence, 3),
            "uncertainty_m": round(self.uncertainty_m, 3),
            "fit_residual_rms": round(self.fit_residual_rms, 4),
            "zone_probabilities": dict(self.zone_probabilities),
            "observed_points": list(self.observed_points),
            "predicted_points_3d": list(self.predicted_points_3d),
        }


class FewFrameShuttlePredictor:
    """Drag-aware RK4 Levenberg-Marquardt predictor operating on as few as 3 camera frames."""

    def __init__(
        self,
        min_frames: int = 3,
        max_buffer: int = 10,
        camera: Optional[BodyCameraModel] = None,
        drag_length_m: float = DRAG_LENGTH_M,
    ) -> None:
        self.min_frames = max(3, int(min_frames))
        self.max_buffer = max(self.min_frames, int(max_buffer))
        self.camera = camera or BodyCameraModel()
        self.drag_length_m = float(drag_length_m)
        self._buffer: List[ShuttleFrameObservation] = []
        self.last_prediction: Optional[IncomingShotPrediction] = None

    def reset(self) -> None:
        self._buffer.clear()

    def set_min_frames(self, min_frames: int) -> int:
        self.min_frames = int(_clamp(int(min_frames), 3, 8))
        if self.max_buffer < self.min_frames + 4:
            self.max_buffer = self.min_frames + 4
        return self.min_frames

    def _clamp_state(self, state: List[float]) -> List[float]:
        px = _clamp(state[0], -1.0, COURT_WIDTH_M + 1.0)
        py = _clamp(state[1], NET_Y_M - 0.5, COURT_LENGTH_M + 1.0)
        pz = _clamp(state[2], 0.15, 4.0)
        vx, vy, vz = state[3], state[4], state[5]
        vy = min(-1.2, vy)
        speed = math.sqrt(vx * vx + vy * vy + vz * vz)
        if speed > 50.0:
            s = 50.0 / speed
            vx, vy, vz = vx * s, vy * s, vz * s
        elif speed < 4.0:
            s = 4.0 / max(speed, 1e-6)
            vx, vy, vz = vx * s, min(-1.2, vy * s), vz * s
        return [px, py, pz, vx, vy, vz]

    def _fit_3d(self, obs_list: Sequence[ShuttleFrameObservation]) -> Tuple[Tuple[float, float, float], Tuple[float, float, float], float]:
        t0 = obs_list[0].t_s
        rel_times = [o.t_s - t0 for o in obs_list]
        p0_raw = (float(obs_list[0].x), float(obs_list[0].y), float(obs_list[0].z))  # type: ignore[arg-type]
        p1_raw = (float(obs_list[-1].x), float(obs_list[-1].y), float(obs_list[-1].z))  # type: ignore[arg-type]
        v0_seed = _drag_corrected_velocity_seed(p0_raw, p1_raw, rel_times[-1], self.drag_length_m)
        state = self._clamp_state([p0_raw[0], p0_raw[1], p0_raw[2], v0_seed[0], v0_seed[1], v0_seed[2]])

        sigma_pos = 0.03
        sigma_anchor = 0.04
        eps = [0.008, 0.008, 0.008, 0.12, 0.12, 0.12]
        max_step = [0.15, 0.15, 0.15, 6.0, 6.0, 6.0]

        def residuals(st: List[float]) -> List[float]:
            preds = _propagate_to_times((st[0], st[1], st[2]), (st[3], st[4], st[5]), rel_times, self.drag_length_m)
            r: List[float] = []
            for pr, ob in zip(preds, obs_list):
                r.append((pr[0] - float(ob.x)) / sigma_pos)  # type: ignore[arg-type]
                r.append((pr[1] - float(ob.y)) / sigma_pos)  # type: ignore[arg-type]
                r.append((pr[2] - float(ob.z)) / sigma_pos)  # type: ignore[arg-type]
            # Weak anchor on initial contact point
            r.append((st[0] - p0_raw[0]) / sigma_anchor)
            r.append((st[1] - p0_raw[1]) / sigma_anchor)
            r.append((st[2] - p0_raw[2]) / sigma_anchor)
            return r

        r_cur = residuals(state)
        cost_cur = sum(v * v for v in r_cur)
        lam = 1e-2

        for _ in range(6):
            m = len(r_cur)
            cols: List[List[float]] = []
            for j in range(6):
                st_p = list(state)
                st_p[j] += eps[j]
                rp = residuals(st_p)
                cols.append([(rp[i] - r_cur[i]) / eps[j] for i in range(m)])

            jtj = [[0.0] * 6 for _ in range(6)]
            jtr = [0.0] * 6
            for i in range(6):
                ci = cols[i]
                jtr[i] = -sum(ci[k] * r_cur[k] for k in range(m))
                for j in range(i, 6):
                    cj = cols[j]
                    val = sum(ci[k] * cj[k] for k in range(m))
                    jtj[i][j] = val
                    jtj[j][i] = val
            for i in range(6):
                jtj[i][i] += lam * max(1.0, jtj[i][i])

            delta = _solve_linear(jtj, jtr)
            if delta is None:
                lam = min(1e4, lam * 10.0)
                continue
            cand = list(state)
            for j in range(6):
                cand[j] += _clamp(delta[j], -max_step[j], max_step[j])
            cand = self._clamp_state(cand)
            r_cand = residuals(cand)
            cost_cand = sum(v * v for v in r_cand)
            if cost_cand < cost_cur:
                state, r_cur, cost_cur = cand, r_cand, cost_cand
                lam = max(1e-4, lam * 0.35)
                if sum(d * d for d in delta) < 1e-5:
                    break
            else:
                lam = min(1e4, lam * 6.0)

        preds = _propagate_to_times((state[0], state[1], state[2]), (state[3], state[4], state[5]), rel_times, self.drag_length_m)
        sq = 0.0
        for pr, ob in zip(preds, obs_list):
            sq += (pr[0] - float(ob.x)) ** 2 + (pr[1] - float(ob.y)) ** 2 + (pr[2] - float(ob.z)) ** 2  # type: ignore[arg-type]
        rms_m = math.sqrt(sq / max(1, len(obs_list)))
        return (state[0], state[1], state[2]), (state[3], state[4], state[5]), rms_m

    def _fit_monocular(
        self, obs_list: Sequence[ShuttleFrameObservation]
    ) -> Tuple[Tuple[float, float, float], Tuple[float, float, float], float]:
        t0 = obs_list[0].t_s
        rel_times = [o.t_s - t0 for o in obs_list]
        dt_span = max(0.03, rel_times[-1])
        y_hint = obs_list[0].player_y_hint if obs_list[0].player_y_hint is not None else 10.2
        y_hint = _clamp(float(y_hint), NET_Y_M + 0.5, COURT_LENGTH_M - 0.1)

        p0_ray = self.camera.pixel_to_3d_at_y(float(obs_list[0].u_px), float(obs_list[0].v_px), y_hint)  # type: ignore[arg-type]
        if p0_ray is None:
            px_def = obs_list[0].player_x_hint if obs_list[0].player_x_hint is not None else COURT_WIDTH_M * 0.5
            p0_ray = (float(px_def), y_hint, 1.85)
        p0_seed = (_clamp(p0_ray[0], 0.0, COURT_WIDTH_M), y_hint, _clamp(p0_ray[2], 0.35, 3.6))

        sigma_px = 2.0
        sigma_y0 = 0.25
        sigma_xz0 = 0.30
        eps = [0.01, 0.015, 0.01, 0.15, 0.20, 0.15]
        max_step = [0.18, 0.22, 0.18, 6.0, 6.0, 6.0]

        def residuals(st: List[float]) -> List[float]:
            preds = _propagate_to_times((st[0], st[1], st[2]), (st[3], st[4], st[5]), rel_times, self.drag_length_m)
            r: List[float] = []
            for pr, ob in zip(preds, obs_list):
                proj = self.camera.project_3d_to_px(pr[0], pr[1], pr[2])
                if proj is None:
                    r.append(50.0)
                    r.append(50.0)
                else:
                    r.append((proj[0] - float(ob.u_px)) / sigma_px)  # type: ignore[arg-type]
                    r.append((proj[1] - float(ob.v_px)) / sigma_px)  # type: ignore[arg-type]
            # Contact depth prior from launcher's player position hint
            r.append((st[1] - y_hint) / sigma_y0)
            r.append((st[0] - p0_seed[0]) / sigma_xz0)
            r.append((st[2] - p0_seed[2]) / sigma_xz0)
            # Gentle height/speed regularization to avoid degenerate monocular rays
            if st[2] > 3.2:
                r.append((st[2] - 3.2) / 0.25)
            elif st[2] < 0.35:
                r.append((0.35 - st[2]) / 0.20)
            else:
                r.append(0.0)
            spd = math.sqrt(st[3] * st[3] + st[4] * st[4] + st[5] * st[5])
            r.append((spd - 18.0) / 14.0)
            return r

        best_state: Optional[List[float]] = None
        best_cost = float("inf")
        best_r: List[float] = []

        for vy_guess in (-10.0, -17.0, -25.0, -34.0):
            y_end = max(NET_Y_M - 0.3, p0_seed[1] + vy_guess * dt_span * 0.82)
            p_end = self.camera.pixel_to_3d_at_y(float(obs_list[-1].u_px), float(obs_list[-1].v_px), y_end)  # type: ignore[arg-type]
            if p_end is not None:
                v_seed = _drag_corrected_velocity_seed(p0_seed, p_end, dt_span, self.drag_length_m)
            else:
                v_seed = (0.0, vy_guess, 5.0)
            state = self._clamp_state([p0_seed[0], p0_seed[1], p0_seed[2], v_seed[0], v_seed[1], v_seed[2]])
            r_cur = residuals(state)
            cost_cur = sum(v * v for v in r_cur)
            lam = 5e-2

            for _ in range(5):
                m = len(r_cur)
                cols: List[List[float]] = []
                for j in range(6):
                    st_p = list(state)
                    st_p[j] += eps[j]
                    rp = residuals(st_p)
                    cols.append([(rp[i] - r_cur[i]) / eps[j] for i in range(m)])

                jtj = [[0.0] * 6 for _ in range(6)]
                jtr = [0.0] * 6
                for i in range(6):
                    ci = cols[i]
                    jtr[i] = -sum(ci[k] * r_cur[k] for k in range(m))
                    for j in range(i, 6):
                        cj = cols[j]
                        val = sum(ci[k] * cj[k] for k in range(m))
                        jtj[i][j] = val
                        jtj[j][i] = val
                for i in range(6):
                    jtj[i][i] += lam * max(1.0, jtj[i][i])

                delta = _solve_linear(jtj, jtr)
                if delta is None:
                    lam = min(1e4, lam * 10.0)
                    continue
                cand = list(state)
                for j in range(6):
                    cand[j] += _clamp(delta[j], -max_step[j], max_step[j])
                cand = self._clamp_state(cand)
                r_cand = residuals(cand)
                cost_cand = sum(v * v for v in r_cand)
                if cost_cand < cost_cur:
                    state, r_cur, cost_cur = cand, r_cand, cost_cand
                    lam = max(1e-4, lam * 0.4)
                    if sum(d * d for d in delta) < 1e-4:
                        break
                else:
                    lam = min(1e4, lam * 6.0)

            if cost_cur < best_cost:
                best_cost = cost_cur
                best_state = state
                best_r = r_cur

        assert best_state is not None
        # Compute pixel reprojection RMS across actual observations
        n_obs = len(obs_list)
        sq_px = 0.0
        for i in range(n_obs):
            ru = best_r[2 * i] * sigma_px
            rv = best_r[2 * i + 1] * sigma_px
            sq_px += ru * ru + rv * rv
        rms_px = math.sqrt(sq_px / max(1, n_obs))
        return (best_state[0], best_state[1], best_state[2]), (best_state[3], best_state[4], best_state[5]), rms_px

    @staticmethod
    def _compute_zone_probabilities(landing_x: float, landing_y: float, sigma_m: float) -> Dict[str, float]:
        s = max(0.45, sigma_m)
        inv_2s2 = 1.0 / (2.0 * s * s)
        raw: Dict[str, float] = {}
        total = 0.0
        for z in UPPER_GRID_ZONES:
            dx = landing_x - float(z["target_x"])
            dy = landing_y - float(z["target_y"])
            w = math.exp(-(dx * dx + dy * dy) * inv_2s2)
            code = str(z["code"])
            raw[code] = w
            total += w
        if total < 1e-12:
            return {str(z["code"]): round(1.0 / 9.0, 4) for z in UPPER_GRID_ZONES}
        return {k: round(v / total, 4) for k, v in raw.items()}

    @staticmethod
    def _classify_incoming(
        clears_net: bool,
        in_doubles: bool,
        upper_zone_id: int,
        strike_z: float,
        apex_height_m: float,
        v0_mps: float,
    ) -> str:
        if not clears_net or not in_doubles:
            return "out_or_net"
        if upper_zone_id in (1, 2, 3) and (apex_height_m <= 2.05 or strike_z <= 1.85):
            return "tight_net"
        if upper_zone_id in (4, 5, 6) and apex_height_m >= 2.25:
            return "short_loose"
        if apex_height_m < 2.25 and v0_mps >= 17.5:
            return "flat_drive"
        if upper_zone_id in (7, 8, 9) and apex_height_m >= 2.65:
            return "deep_clear"
        return "drop_push"

    def add_observation(self, obs: ShuttleFrameObservation) -> IncomingShotPrediction:
        if not (obs.has_3d or obs.has_px):
            raise ValueError("ShuttleFrameObservation must contain either (x, y, z) or (u_px, v_px)")

        if self._buffer:
            dt_gap = obs.t_s - self._buffer[-1].t_s
            if dt_gap > 0.45 or dt_gap < -0.05:
                self._buffer.clear()

        self._buffer.append(obs)
        if len(self._buffer) > self.max_buffer:
            self._buffer = self._buffer[-self.max_buffer :]

        n = len(self._buffer)
        obs_mode = "3d" if all(o.has_3d for o in self._buffer) else "monocular_px"
        obs_window_ms = max(0.0, (self._buffer[-1].t_s - self._buffer[0].t_s) * 1000.0)
        obs_pts: List[Dict[str, float]] = []
        for o in self._buffer:
            if o.has_3d:
                obs_pts.append({"x": round(float(o.x), 3), "y": round(float(o.y), 3), "z": round(float(o.z), 3), "t": round(o.t_s, 3)})  # type: ignore[arg-type]
            elif o.has_px:
                obs_pts.append({"u_px": round(float(o.u_px), 1), "v_px": round(float(o.v_px), 1), "t": round(o.t_s, 3)})  # type: ignore[arg-type]

        if n < self.min_frames:
            px = float(obs.x) if obs.x is not None else float(obs.player_x_hint or COURT_WIDTH_M * 0.5)
            py = float(obs.y) if obs.y is not None else float(obs.player_y_hint or 10.2)
            pred = IncomingShotPrediction(
                stage="collecting",
                frames_used=n,
                observation_window_ms=obs_window_ms,
                observation_mode=obs_mode,
                upper_zone_id=5,
                upper_zone_code="U5",
                upper_zone_name_zh="对方中场",
                predicted_landing_x=COURT_WIDTH_M * 0.5,
                predicted_landing_y=3.30,
                predicted_strike_x=COURT_WIDTH_M * 0.5,
                predicted_strike_y=3.30,
                predicted_strike_z=1.60,
                estimated_arrival_s=0.60,
                flight_time_s=0.80,
                apex_height_m=max(1.8, float(obs.z) if obs.z is not None else 1.8),
                net_y_z_m=None,
                clears_net=True,
                in_doubles_court=True,
                fitted_v0_mps=0.0,
                incoming_shot_class="drop_push",
                incoming_shot_label_zh="采集首帧预测中",
                confidence=round(0.15 * n, 3),
                uncertainty_m=1.8,
                fit_residual_rms=0.0,
                zone_probabilities={str(z["code"]): round(1.0 / 9.0, 4) for z in UPPER_GRID_ZONES},
                observed_points=obs_pts,
                predicted_points_3d=[{"x": round(px, 3), "y": round(py, 3), "z": round(float(obs.z or 1.5), 3), "t": 0.0}],
            )
            self.last_prediction = pred
            return pred

        if obs_mode == "3d":
            p0_fit, v0_fit, rms = self._fit_3d(self._buffer)
            uncertainty = _clamp((0.55 / math.sqrt(n)) + rms * 8.0, 0.22, 1.8)
            conf = _clamp(0.95 - uncertainty * 0.35, 0.25, 0.96)
        else:
            p0_fit, v0_fit, rms = self._fit_monocular(self._buffer)
            uncertainty = _clamp((0.88 / math.sqrt(n)) + rms * 0.06, 0.35, 2.2)
            conf = _clamp(0.90 - uncertainty * 0.32, 0.20, 0.92)

        traj = simulate_incoming_trajectory(p0_fit, v0_fit, drag_length_m=self.drag_length_m, include_points=True)
        uz_id = xy_to_upper_zone_id(traj.landing_x, traj.landing_y)
        uz = upper_zone_info(uz_id)
        v0_mag = math.sqrt(v0_fit[0] ** 2 + v0_fit[1] ** 2 + v0_fit[2] ** 2)

        shot_class = self._classify_incoming(
            traj.clears_net,
            traj.in_doubles_court,
            uz_id,
            traj.strike_z,
            traj.apex_height_m,
            v0_mag,
        )

        if not traj.clears_net:
            stage = "into_net"
        elif not traj.in_doubles_court:
            stage = "out_of_bounds"
        elif n == self.min_frames:
            stage = "early_lock"
        else:
            stage = "refined"

        zone_probs = self._compute_zone_probabilities(traj.landing_x, traj.landing_y, uncertainty)
        pred = IncomingShotPrediction(
            stage=stage,
            frames_used=n,
            observation_window_ms=obs_window_ms,
            observation_mode=obs_mode,
            upper_zone_id=uz_id,
            upper_zone_code=str(uz["code"]),
            upper_zone_name_zh=str(uz["name_zh"]),
            predicted_landing_x=traj.landing_x,
            predicted_landing_y=traj.landing_y,
            predicted_strike_x=traj.strike_x,
            predicted_strike_y=traj.strike_y,
            predicted_strike_z=traj.strike_z,
            estimated_arrival_s=traj.strike_t_s,
            flight_time_s=traj.flight_time_s,
            apex_height_m=traj.apex_height_m,
            net_y_z_m=traj.net_y_z_m,
            clears_net=traj.clears_net,
            in_doubles_court=traj.in_doubles_court,
            fitted_v0_mps=v0_mag,
            incoming_shot_class=shot_class,
            incoming_shot_label_zh=INCOMING_SHOT_LABELS_ZH.get(shot_class, shot_class),
            confidence=conf,
            uncertainty_m=uncertainty,
            fit_residual_rms=rms,
            zone_probabilities=zone_probs,
            observed_points=obs_pts,
            predicted_points_3d=traj.points_3d,
        )
        self.last_prediction = pred
        return pred
