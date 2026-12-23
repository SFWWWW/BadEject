"""Simulated opponent tactical engine for BadEject free-training mode.

Combines:
  - 5 distinct opponent tactical personas (OPPONENT_STYLES)
  - Adjustable style adherence percentage (0..100%) via softmax mixture sampling
  - Incoming-shot physical feasibility constraints (e.g., tight net cannot be driven down)
  - Damped player recovery extrapolation + open-court & anti-recovery scoring
  - Hardware latency budget (gimbal slew, RPM ramp, escapement drop) for PREPARE/FIRE scheduling
  - Live BadStep / BadArm ergonomic & fatigue safety guardrails
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from .ai_engine import VisionPoseFrame
from .ballistics import LaunchSolution, zone_id_to_xy
from .config import (
    COURT_LENGTH_M,
    COURT_WIDTH_M,
    FEED_DROP_DELAY_MS,
    GIMBAL_SLEW_DEG_PER_SEC,
    NET_Y_M,
    NINE_GRID_ZONES,
    RPM_RAMP_PER_SEC,
    SHOT_TYPE_LABELS_ZH,
)
from .incoming_predictor import IncomingShotPrediction


def _clamp(val: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, val))


def _zone_info(zone_id: int) -> Dict[str, object]:
    for z in NINE_GRID_ZONES:
        if int(z["zone_id"]) == int(zone_id):
            return z
    return NINE_GRID_ZONES[4]


OPPONENT_STYLES: Dict[str, Dict[str, Any]] = {
    "balanced": {
        "style_id": "balanced",
        "name_zh": "全能均衡型",
        "description_zh": "攻守平衡、四方落点均匀衔接，适合综合对抗演练。",
        "shot_weights": {"clear": 1.0, "drop": 1.0, "drive": 1.0, "net_shot": 1.0, "lift": 0.9, "flat_clear": 1.0},
        "row_weights": [1.0, 0.9, 1.0],
        "col_weights": [1.0, 0.85, 1.0],
        "anti_recovery_weight": 1.1,
        "open_court_weight": 1.2,
        "cross_court_bias": 0.15,
        "tempo_factor": 1.0,
        "speed_scale": 1.0,
        "signature_zones": [1, 3, 7, 9],
    },
    "aggressive_attacker": {
        "style_id": "aggressive_attacker",
        "name_zh": "进攻压迫型",
        "description_zh": "偏好平抽快压、高速平高与边线突击，节奏紧凑逼抢回位。",
        "shot_weights": {"drive": 2.4, "flat_clear": 2.0, "drop": 1.3, "net_shot": 0.7, "clear": 0.5, "lift": 0.3},
        "row_weights": [0.9, 1.9, 1.2],
        "col_weights": [1.3, 0.6, 1.3],
        "anti_recovery_weight": 1.7,
        "open_court_weight": 1.3,
        "cross_court_bias": 0.35,
        "tempo_factor": 0.86,
        "speed_scale": 1.05,
        "signature_zones": [4, 6, 7, 9],
    },
    "defensive_puller": {
        "style_id": "defensive_puller",
        "name_zh": "四方球拉吊消耗型",
        "description_zh": "主打高远球与吊球拉开前后场大角距离，耐心消耗对手体能。",
        "shot_weights": {"clear": 2.5, "drop": 2.1, "lift": 2.0, "flat_clear": 1.0, "net_shot": 0.9, "drive": 0.4},
        "row_weights": [1.3, 0.3, 2.2],
        "col_weights": [1.4, 0.4, 1.4],
        "anti_recovery_weight": 1.1,
        "open_court_weight": 2.0,
        "cross_court_bias": 0.30,
        "tempo_factor": 1.12,
        "speed_scale": 0.96,
        "signature_zones": [1, 3, 7, 9],
    },
    "net_trickster": {
        "style_id": "net_trickster",
        "name_zh": "网前控球/变速型",
        "description_zh": "高频放网、勾对角结合突然平高推后场，打乱启动节奏。",
        "shot_weights": {"net_shot": 2.8, "drop": 2.0, "flat_clear": 1.3, "lift": 0.8, "drive": 0.9, "clear": 0.5},
        "row_weights": [2.6, 0.7, 0.8],
        "col_weights": [1.25, 1.0, 1.25],
        "anti_recovery_weight": 1.3,
        "open_court_weight": 1.1,
        "cross_court_bias": 0.75,
        "tempo_factor": 0.92,
        "speed_scale": 0.92,
        "signature_zones": [1, 2, 3],
    },
    "backhand_hunter": {
        "style_id": "backhand_hunter",
        "name_zh": "反手弱点压制型",
        "description_zh": "持续盯打左侧反手区（Z1/Z4/Z7）后偶尔突然变线右前空当。",
        "shot_weights": {"clear": 1.9, "flat_clear": 1.9, "drive": 1.7, "drop": 1.2, "net_shot": 1.1, "lift": 1.1},
        "row_weights": [0.9, 1.2, 1.9],
        "col_weights": [2.8, 0.5, 0.5],
        "anti_recovery_weight": 1.2,
        "open_court_weight": 1.0,
        "cross_court_bias": 0.20,
        "tempo_factor": 0.96,
        "speed_scale": 1.0,
        "signature_zones": [1, 4, 7],
    },
}


# Incoming-shot physical feasibility matrix: class -> allowed (zone_id, shot_type, base_bonus)
_FEASIBLE_RETURNS: Dict[str, List[Tuple[int, str, float]]] = {
    "tight_net": [
        (1, "net_shot", 0.5),
        (2, "net_shot", 0.3),
        (3, "net_shot", 0.5),
        (7, "lift", 0.4),
        (8, "lift", 0.25),
        (9, "lift", 0.4),
        (7, "clear", 0.2),
        (9, "clear", 0.2),
    ],
    "short_loose": [
        (4, "drive", 0.6),
        (5, "drive", 0.3),
        (6, "drive", 0.6),
        (1, "drop", 0.45),
        (2, "drop", 0.25),
        (3, "drop", 0.45),
        (5, "drop", 0.35),
        (7, "flat_clear", 0.45),
        (8, "flat_clear", 0.25),
        (9, "flat_clear", 0.45),
        (1, "net_shot", 0.25),
        (3, "net_shot", 0.25),
    ],
    "flat_drive": [
        (4, "drive", 0.6),
        (5, "drive", 0.25),
        (6, "drive", 0.6),
        (1, "net_shot", 0.35),
        (2, "net_shot", 0.2),
        (3, "net_shot", 0.35),
        (7, "flat_clear", 0.45),
        (8, "flat_clear", 0.25),
        (9, "flat_clear", 0.45),
    ],
    "deep_clear": [
        (7, "clear", 0.55),
        (8, "clear", 0.35),
        (9, "clear", 0.55),
        (1, "drop", 0.45),
        (2, "drop", 0.25),
        (3, "drop", 0.45),
        (5, "drop", 0.35),
        (7, "flat_clear", 0.4),
        (8, "flat_clear", 0.25),
        (9, "flat_clear", 0.4),
        (4, "drive", 0.25),
        (6, "drive", 0.25),
    ],
    "drop_push": [
        (7, "lift", 0.45),
        (8, "lift", 0.25),
        (9, "lift", 0.45),
        (1, "net_shot", 0.45),
        (2, "net_shot", 0.3),
        (3, "net_shot", 0.45),
        (4, "drive", 0.4),
        (6, "drive", 0.4),
        (7, "clear", 0.35),
        (8, "clear", 0.2),
        (9, "clear", 0.35),
    ],
}


@dataclass(slots=True)
class TimingBudget:
    slew_time_ms: float
    rpm_ramp_ms: float
    hw_prep_ms: float
    feeder_drop_ms: float
    remaining_flight_ms: float
    ideal_fire_delay_ms: float
    scheduled_fire_delay_ms: float
    cadence_lag_ms: float
    can_match_real_opponent: bool

    def to_dict(self) -> Dict[str, object]:
        return {
            "slew_time_ms": round(self.slew_time_ms, 1),
            "rpm_ramp_ms": round(self.rpm_ramp_ms, 1),
            "hw_prep_ms": round(self.hw_prep_ms, 1),
            "feeder_drop_ms": round(self.feeder_drop_ms, 1),
            "remaining_flight_ms": round(self.remaining_flight_ms, 1),
            "ideal_fire_delay_ms": round(self.ideal_fire_delay_ms, 1),
            "scheduled_fire_delay_ms": round(self.scheduled_fire_delay_ms, 1),
            "cadence_lag_ms": round(self.cadence_lag_ms, 1),
            "can_match_real_opponent": self.can_match_real_opponent,
        }


@dataclass(slots=True)
class OpponentDecision:
    zone_id: int
    shot_type: str
    style_id: str
    style_name_zh: str
    style_adherence_pct: int
    followed_style: bool
    should_hold_fire: bool
    incoming_shot_class: str
    predicted_upper_zone_id: int
    predicted_player_x: float
    predicted_player_y: float
    speed_limit_pct: int
    cue_zh: str
    reason_zh: str
    candidate_top3: List[Dict[str, Any]] = field(default_factory=list)
    timing: Optional[TimingBudget] = None

    def to_dict(self) -> Dict[str, Any]:
        zi = _zone_info(self.zone_id)
        return {
            "zone_id": self.zone_id,
            "zone_code": zi["code"],
            "zone_name_zh": zi["name_zh"],
            "shot_type": self.shot_type,
            "shot_label_zh": SHOT_TYPE_LABELS_ZH.get(self.shot_type, self.shot_type),
            "style_id": self.style_id,
            "style_name_zh": self.style_name_zh,
            "style_adherence_pct": self.style_adherence_pct,
            "followed_style": self.followed_style,
            "should_hold_fire": self.should_hold_fire,
            "incoming_shot_class": self.incoming_shot_class,
            "predicted_upper_zone_id": self.predicted_upper_zone_id,
            "predicted_player_x": round(self.predicted_player_x, 2),
            "predicted_player_y": round(self.predicted_player_y, 2),
            "speed_limit_pct": self.speed_limit_pct,
            "cue_zh": self.cue_zh,
            "reason_zh": self.reason_zh,
            "candidate_top3": list(self.candidate_top3),
            "timing": self.timing.to_dict() if self.timing else None,
        }


def compute_timing_budget(
    prediction: IncomingShotPrediction,
    solution: LaunchSolution,
    cur_pitch_deg: float,
    cur_yaw_deg: float,
    cur_rpm_l: float,
    cur_rpm_r: float,
    opp_travel_pad_ms: float = 0.0,
) -> TimingBudget:
    slew_time_ms = max(abs(solution.cmd_pitch_deg - cur_pitch_deg), abs(solution.cmd_yaw_deg - cur_yaw_deg)) / GIMBAL_SLEW_DEG_PER_SEC * 1000.0
    rpm_ramp_ms = max(abs(solution.cmd_rpm_l - cur_rpm_l), abs(solution.cmd_rpm_r - cur_rpm_r)) / RPM_RAMP_PER_SEC * 1000.0
    hw_prep_ms = max(slew_time_ms, rpm_ramp_ms) + 40.0
    feeder_drop_ms = float(FEED_DROP_DELAY_MS)
    remaining_flight_ms = max(0.0, prediction.estimated_arrival_s * 1000.0 - prediction.observation_window_ms) + max(0.0, opp_travel_pad_ms)
    ideal_fire_delay_ms = max(0.0, remaining_flight_ms - feeder_drop_ms)
    scheduled_fire_delay_ms = max(hw_prep_ms, ideal_fire_delay_ms)
    cadence_lag_ms = max(0.0, (scheduled_fire_delay_ms + feeder_drop_ms) - remaining_flight_ms)
    return TimingBudget(
        slew_time_ms=slew_time_ms,
        rpm_ramp_ms=rpm_ramp_ms,
        hw_prep_ms=hw_prep_ms,
        feeder_drop_ms=feeder_drop_ms,
        remaining_flight_ms=remaining_flight_ms,
        ideal_fire_delay_ms=ideal_fire_delay_ms,
        scheduled_fire_delay_ms=scheduled_fire_delay_ms,
        cadence_lag_ms=cadence_lag_ms,
        can_match_real_opponent=(cadence_lag_ms <= 60.0),
    )


def _softmax(utilities: List[float], temperature: float = 1.0) -> List[float]:
    if not utilities:
        return []
    t = max(0.15, temperature)
    m = max(utilities)
    exps = [math.exp(_clamp((u - m) / t, -20.0, 20.0)) for u in utilities]
    s = sum(exps)
    if s <= 1e-12:
        return [1.0 / len(utilities)] * len(utilities)
    return [e / s for e in exps]


def _sample_idx(probs: List[float], rng: random.Random) -> int:
    r = rng.random()
    acc = 0.0
    for i, p in enumerate(probs):
        acc += p
        if r <= acc:
            return i
    return len(probs) - 1


class SimulatedOpponentEngine:
    """Style-conditioned opponent return planner with probabilistic adherence & latency budgeting."""

    def __init__(self, seed: Optional[int] = None) -> None:
        self.style_id: str = "balanced"
        self.style_adherence_pct: int = 75
        self.min_predict_frames: int = 3
        self.camera_fps: int = 30
        self.pause_on_fault: bool = True
        self._rng = random.Random(seed)
        self._last_zone_id: Optional[int] = None
        self._rally_turn: int = 0

    def update_config(
        self,
        style_id: Optional[str] = None,
        style_adherence_pct: Optional[int] = None,
        min_predict_frames: Optional[int] = None,
        camera_fps: Optional[int] = None,
        pause_on_fault: Optional[bool] = None,
    ) -> Dict[str, object]:
        if style_id is not None and style_id in OPPONENT_STYLES:
            self.style_id = style_id
        if style_adherence_pct is not None:
            self.style_adherence_pct = int(_clamp(int(style_adherence_pct), 0, 100))
        if min_predict_frames is not None:
            self.min_predict_frames = int(_clamp(int(min_predict_frames), 3, 8))
        if camera_fps is not None:
            self.camera_fps = int(_clamp(int(camera_fps), 15, 120))
        if pause_on_fault is not None:
            self.pause_on_fault = bool(pause_on_fault)
        return self.config_dict()

    def config_dict(self) -> Dict[str, object]:
        st = OPPONENT_STYLES[self.style_id]
        return {
            "style_id": self.style_id,
            "style_name_zh": st["name_zh"],
            "style_adherence_pct": self.style_adherence_pct,
            "min_predict_frames": self.min_predict_frames,
            "camera_fps": self.camera_fps,
            "pause_on_fault": self.pause_on_fault,
        }

    def _wearable_guardrail(
        self,
        base_speed_limit_pct: int,
        step_state: Optional[Dict[str, Any]],
        arm_state: Optional[Dict[str, Any]],
        pose: Optional[VisionPoseFrame],
    ) -> Tuple[int, str]:
        speed_cap = int(_clamp(base_speed_limit_pct, 40, 100))
        heel_ratio = float((step_state or {}).get("heel_ratio", 0.30) or 0.30)
        inv_alerts = int((step_state or {}).get("inversion_alerts", 0) or 0)
        cci = float((arm_state or {}).get("cci", 0.25) or 0.25)
        mdf_drop = float((arm_state or {}).get("mdf_drop_pct", 0.0) or 0.0)

        cue = "观察对手预偏节奏，击球后快速回中并分腿启动"
        if inv_alerts > 0:
            speed_cap = min(speed_cap, 65)
            cue = "检测到踝部外翻偏载预警，已自动降速保护，落地先稳重心"
        elif mdf_drop >= 15.0:
            speed_cap = min(speed_cap, 68)
            cue = "BadArm 监测到前臂伸肌疲劳，已下调对手回球速度保护"
        elif cci >= 0.50:
            speed_cap = min(speed_cap, 75)
            cue = "握拍偏紧，对拉间隙放松手指，击球瞬间再闪腕发力"
        elif heel_ratio > 0.48:
            cue = "重心压在后跟，回中后踮到前脚掌迎接下一拍"
        elif pose is not None and pose.elbow_deg is not None and pose.elbow_deg < 145.0:
            cue = "回球肘角偏紧，下拍迎前抢更高击球点"
        return speed_cap, cue

    def decide_return(
        self,
        prediction: IncomingShotPrediction,
        player_pose: Optional[VisionPoseFrame],
        base_speed_limit_pct: int = 80,
        step_state: Optional[Dict[str, Any]] = None,
        arm_state: Optional[Dict[str, Any]] = None,
        rng: Optional[random.Random] = None,
    ) -> OpponentDecision:
        use_rng = rng or self._rng
        style = OPPONENT_STYLES[self.style_id]
        pose = player_pose or VisionPoseFrame(
            timestamp_us=0, player_x=COURT_WIDTH_M * 0.5, player_y=10.2, vx=0.0, vy=0.0
        )

        styled_base = int(_clamp(round(base_speed_limit_pct * float(style["speed_scale"])), 40, 100))
        speed_cap, cue_zh = self._wearable_guardrail(styled_base, step_state, arm_state, pose)

        # Hold fire if incoming shuttle is predicted out or into the net
        if self.pause_on_fault and (
            prediction.incoming_shot_class == "out_or_net"
            or prediction.stage in ("out_of_bounds", "into_net")
        ):
            reason = "预测来球下网" if not prediction.clears_net else "预测来球出界"
            return OpponentDecision(
                zone_id=5,
                shot_type="clear",
                style_id=self.style_id,
                style_name_zh=str(style["name_zh"]),
                style_adherence_pct=self.style_adherence_pct,
                followed_style=False,
                should_hold_fire=True,
                incoming_shot_class=prediction.incoming_shot_class,
                predicted_upper_zone_id=prediction.upper_zone_id,
                predicted_player_x=pose.player_x,
                predicted_player_y=pose.player_y,
                speed_limit_pct=speed_cap,
                cue_zh=f"{reason}，模拟对手不回球，准备重发新回合",
                reason_zh=f"{reason}（落点 {prediction.predicted_landing_x:.2f},{prediction.predicted_landing_y:.2f}m）",
            )

        # Damped player recovery extrapolation to estimated opponent strike time
        tau = _clamp(prediction.estimated_arrival_s - prediction.observation_window_ms / 1000.0, 0.20, 1.10)
        tau_eff = tau * math.exp(-0.45 * tau)
        pred_px = _clamp(pose.player_x + pose.vx * tau_eff, 0.55, COURT_WIDTH_M - 0.55)
        pred_py = _clamp(pose.player_y + pose.vy * tau_eff, NET_Y_M + 0.85, COURT_LENGTH_M - 0.65)
        v_mag = math.hypot(pose.vx, pose.vy)
        v_hat = (pose.vx / v_mag, pose.vy / v_mag) if v_mag > 0.25 else (0.0, 0.0)

        in_class = prediction.incoming_shot_class
        candidates = _FEASIBLE_RETURNS.get(in_class, _FEASIBLE_RETURNS["drop_push"])
        in_col = (prediction.upper_zone_id - 1) % 3
        shot_w = style["shot_weights"]
        row_w = style["row_weights"]
        col_w = style["col_weights"]
        sig_zones = set(style.get("signature_zones", []))

        u_neutrals: List[float] = []
        u_styles: List[float] = []
        u_vars: List[float] = []
        for zid, stype, base_bonus in candidates:
            zi = _zone_info(zid)
            tx, ty = zone_id_to_xy(zid)
            row = int(zi["row"])
            col = int(zi["col"])

            # Open court distance from extrapolated trainee position
            dist = math.hypot(tx - pred_px, ty - pred_py)
            open_score = _clamp(dist / 6.2, 0.0, 1.2)

            # Anti-recovery alignment: reward aiming opposite to player's velocity vector
            if dist > 1e-3 and v_mag > 0.25:
                d_hat = ((tx - pred_px) / dist, (ty - pred_py) / dist)
                anti_score = -(v_hat[0] * d_hat[0] + v_hat[1] * d_hat[1])  # [-1, +1]
            else:
                anti_score = 0.0

            rep_pen = -0.55 if (self._last_zone_id is not None and zid == self._last_zone_id) else 0.0
            cross_flag = 1.0 if col != in_col else -0.15

            u_neutral = base_bonus + 0.9 * open_score + 0.55 * anti_score + rep_pen
            u_style = (
                u_neutral
                + 0.85 * float(shot_w.get(stype, 1.0))
                + 0.65 * float(row_w[row])
                + 0.70 * float(col_w[col])
                + float(style["open_court_weight"]) * 0.45 * open_score
                + float(style["anti_recovery_weight"]) * 0.40 * anti_score
                + float(style["cross_court_bias"]) * 0.45 * cross_flag
            )
            # Off-style variation deliberately de-emphasizes signature zones & top shot bias
            sig_pen = -1.25 if zid in sig_zones else 0.65
            u_var = (
                u_neutral
                + 0.35 * (2.8 - float(shot_w.get(stype, 1.0)))
                + sig_pen
                + 0.35 * (1.0 - float(col_w[col]))
            )
            u_neutrals.append(u_neutral)
            u_styles.append(u_style)
            u_vars.append(u_var)

        p_style = _softmax(u_styles, temperature=0.85)
        p_var = _softmax(u_vars, temperature=1.05)

        adherence = self.style_adherence_pct / 100.0
        followed_style = use_rng.random() < adherence
        chosen_probs = p_style if followed_style else p_var
        idx = _sample_idx(chosen_probs, use_rng)
        chosen_zid, chosen_shot, _ = candidates[idx]
        self._last_zone_id = chosen_zid
        self._rally_turn += 1

        # Build effective mixture distribution for transparent top-3 UI display
        p_mix = [adherence * ps + (1.0 - adherence) * pv for ps, pv in zip(p_style, p_var)]
        ranked = sorted(range(len(candidates)), key=lambda i: p_mix[i], reverse=True)[:3]
        top3 = [
            {
                "zone_id": candidates[i][0],
                "zone_code": _zone_info(candidates[i][0])["code"],
                "shot_type": candidates[i][1],
                "shot_label_zh": SHOT_TYPE_LABELS_ZH.get(candidates[i][1], candidates[i][1]),
                "prob": round(p_mix[i], 3),
            }
            for i in ranked
        ]

        mode_tag = "按设定风格" if followed_style else "变线/非风格变化"
        zi_chosen = _zone_info(chosen_zid)
        reason_zh = (
            f"预判来球落点 {prediction.upper_zone_code}（{prediction.incoming_shot_label_zh}），"
            f"预测球员回位 ({pred_px:.1f},{pred_py:.1f}m) → {mode_tag}回击 "
            f"{zi_chosen['code']} {SHOT_TYPE_LABELS_ZH.get(chosen_shot, chosen_shot)}"
        )

        return OpponentDecision(
            zone_id=chosen_zid,
            shot_type=chosen_shot,
            style_id=self.style_id,
            style_name_zh=str(style["name_zh"]),
            style_adherence_pct=self.style_adherence_pct,
            followed_style=followed_style,
            should_hold_fire=False,
            incoming_shot_class=in_class,
            predicted_upper_zone_id=prediction.upper_zone_id,
            predicted_player_x=pred_px,
            predicted_player_y=pred_py,
            speed_limit_pct=speed_cap,
            cue_zh=cue_zh,
            reason_zh=reason_zh,
            candidate_top3=top3,
        )

    def decide_rally_starter(
        self,
        player_pose: Optional[VisionPoseFrame],
        base_speed_limit_pct: int = 80,
        step_state: Optional[Dict[str, Any]] = None,
        arm_state: Optional[Dict[str, Any]] = None,
        rng: Optional[random.Random] = None,
    ) -> OpponentDecision:
        """Choose an opening feed to start a simulated free-rally point."""
        use_rng = rng or self._rng
        style = OPPONENT_STYLES[self.style_id]
        pose = player_pose or VisionPoseFrame(
            timestamp_us=0, player_x=COURT_WIDTH_M * 0.5, player_y=10.2, vx=0.0, vy=0.0
        )
        styled_base = int(_clamp(round(base_speed_limit_pct * float(style["speed_scale"])), 40, 100))
        speed_cap, cue_zh = self._wearable_guardrail(styled_base, step_state, arm_state, pose)

        starters = [(7, "clear"), (9, "clear"), (8, "clear"), (5, "drop"), (1, "net_shot"), (3, "net_shot")]
        shot_w = style["shot_weights"]
        col_w = style["col_weights"]
        row_w = style["row_weights"]
        u_style = [
            float(shot_w.get(st, 1.0)) + 0.5 * float(col_w[int(_zone_info(z)["col"])]) + 0.5 * float(row_w[int(_zone_info(z)["row"])])
            for z, st in starters
        ]
        p_style = _softmax(u_style, 0.9)
        p_uni = [1.0 / len(starters)] * len(starters)
        followed = use_rng.random() < (self.style_adherence_pct / 100.0)
        idx = _sample_idx(p_style if followed else p_uni, use_rng)
        zid, stype = starters[idx]
        self._last_zone_id = zid
        zi = _zone_info(zid)
        return OpponentDecision(
            zone_id=zid,
            shot_type=stype,
            style_id=self.style_id,
            style_name_zh=str(style["name_zh"]),
            style_adherence_pct=self.style_adherence_pct,
            followed_style=followed,
            should_hold_fire=False,
            incoming_shot_class="rally_start",
            predicted_upper_zone_id=5,
            predicted_player_x=pose.player_x,
            predicted_player_y=pose.player_y,
            speed_limit_pct=speed_cap,
            cue_zh=f"新回合开球：{zi['code']} {SHOT_TYPE_LABELS_ZH.get(stype, stype)}，{cue_zh}",
            reason_zh=f"模拟对手【{style['name_zh']}】开球至 {zi['code']}（风格占比 {self.style_adherence_pct}%）",
        )
