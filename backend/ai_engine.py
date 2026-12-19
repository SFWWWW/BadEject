"""Offline dual-mode AI coaching engine for BadEject.

Includes:
  - AIPlannerProvider ABC (clean hook for optional Phase-2 cloud LLM planner)
  - LocalRuleAIPlanner (100% offline Mode A presets + Mode B RallyPaw/BadStep/BadArm diagnosis)
  - PredictiveCoachEngine (Mode C real-time motion extrapolation + PREPARE/FIRE pre-slew decisions)
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from .config import (
    COURT_LENGTH_M,
    COURT_WIDTH_M,
    NET_Y_M,
    NINE_GRID_ZONES,
    SHOT_TYPE_LABELS_ZH,
)


def _clamp(val: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, val))


def _zone_info(zone_id: int) -> Dict[str, object]:
    for z in NINE_GRID_ZONES:
        if int(z["zone_id"]) == int(zone_id):
            return z
    return NINE_GRID_ZONES[4]


@dataclass(slots=True)
class DrillStep:
    zone_id: int
    shot_type: str
    interval_s: float
    reps: int = 1
    note_zh: str = ""

    def to_dict(self) -> Dict[str, object]:
        zi = _zone_info(self.zone_id)
        return {
            "zone_id": self.zone_id,
            "zone_code": zi["code"],
            "zone_name_zh": zi["name_zh"],
            "target_x": zi["target_x"],
            "target_y": zi["target_y"],
            "shot_type": self.shot_type,
            "shot_label_zh": SHOT_TYPE_LABELS_ZH.get(self.shot_type, self.shot_type),
            "interval_s": round(self.interval_s, 2),
            "reps": self.reps,
            "note_zh": self.note_zh,
        }


@dataclass(slots=True)
class DrillPlan:
    plan_id: str
    title_zh: str
    mode: str
    source: str
    safety_speed_limit_pct: int
    diagnoses: List[str]
    coaching_focus: List[str]
    steps: List[DrillStep]

    def to_dict(self) -> Dict[str, object]:
        total_balls = sum(s.reps for s in self.steps)
        return {
            "plan_id": self.plan_id,
            "title_zh": self.title_zh,
            "mode": self.mode,
            "source": self.source,
            "safety_speed_limit_pct": self.safety_speed_limit_pct,
            "total_balls": total_balls,
            "diagnoses": list(self.diagnoses),
            "coaching_focus": list(self.coaching_focus),
            "steps": [s.to_dict() for s in self.steps],
        }


# Mode A built-in preset scripts
PRESET_DRILLS: Dict[str, DrillPlan] = {
    "calibration_9grid": DrillPlan(
        plan_id="calibration_9grid",
        title_zh="九宫格逐点标定巡航",
        mode="mode_a",
        source="builtin_preset",
        safety_speed_limit_pct=85,
        diagnoses=["用于球场摆放后的 3×3 九宫格落点核验与 LUT 偏置标定"],
        coaching_focus=["确认过网净高 >= 0.06m", "记录落点偏差并微调 LUT"],
        steps=[
            DrillStep(1, "net_shot", 2.2, 1, "标定 Z1 左前网前"),
            DrillStep(2, "net_shot", 2.2, 1, "标定 Z2 中前网前"),
            DrillStep(3, "net_shot", 2.2, 1, "标定 Z3 右前网前"),
            DrillStep(4, "drive", 2.2, 1, "标定 Z4 左中平抽"),
            DrillStep(5, "drop", 2.2, 1, "标定 Z5 中场回位"),
            DrillStep(6, "drive", 2.2, 1, "标定 Z6 右中平抽"),
            DrillStep(7, "clear", 2.6, 1, "标定 Z7 反手后场"),
            DrillStep(8, "clear", 2.6, 1, "标定 Z8 中后底线"),
            DrillStep(9, "clear", 2.6, 1, "标定 Z9 正手后场"),
        ],
    ),
    "drop_clear_triangle": DrillPlan(
        plan_id="drop_clear_triangle",
        title_zh="拉吊突击三角球路",
        mode="mode_a",
        source="builtin_preset",
        safety_speed_limit_pct=85,
        diagnoses=["经典前后场连贯步法与击球节奏训练"],
        coaching_focus=["后退保持侧身引拍", "网前蹬跨制动后快速回中"],
        steps=[
            DrillStep(7, "clear", 2.2, 1, "反手区后退高远球"),
            DrillStep(3, "net_shot", 2.0, 1, "右前网前放网"),
            DrillStep(9, "clear", 2.2, 1, "正手区后退高远球"),
            DrillStep(1, "net_shot", 2.0, 1, "左前网前勾对角"),
        ],
    ),
    "flat_drive_reflex": DrillPlan(
        plan_id="flat_drive_reflex",
        title_zh="中前场平抽快挡反应",
        mode="mode_a",
        source="builtin_preset",
        safety_speed_limit_pct=75,
        diagnoses=["提升架拍位置稳定性与前臂放松发力转换"],
        coaching_focus=["拍头始终在肩前", "靠指腕微调而非大臂抡拍"],
        steps=[
            DrillStep(4, "drive", 1.5, 2, "反手平抽快挡"),
            DrillStep(6, "drive", 1.5, 2, "正手平抽快挡"),
            DrillStep(2, "net_shot", 1.7, 1, "收力放网过渡"),
        ],
    ),
}

# Built-in realistic RallyPaw v1.0.5 shot_analytics.json samples for zero-hardware Mode B demos
SAMPLE_RALLYPAW_PROFILES: Dict[str, Dict[str, Any]] = {
    "novice_backhand_weak": {
        "summary": {
            "total_hits": 42,
            "upper_hits": 21,
            "lower_hits": 21,
            "total_landings": 38,
            "terminal_landings": 12,
            "in_court_landings": 30,
            "out_court_landings": 8,
            "overall_spread_entropy": 0.61,
        },
        "landing_zones": {
            "overall": {
                "grid_counts": [4, 3, 2, 5, 6, 4, 2, 2, 2],
                "grid_ratios": [0.133, 0.1, 0.067, 0.167, 0.2, 0.133, 0.067, 0.067, 0.067],
                "in_court_count": 30,
                "out_back_count": 4,
                "out_left_count": 3,
                "out_right_count": 1,
                "spread_entropy": 0.64,
            },
            "upper_half": {
                "grid_counts": [2, 2, 1, 2, 3, 2, 1, 1, 1],
                "grid_ratios": [0.133, 0.133, 0.067, 0.133, 0.2, 0.133, 0.067, 0.067, 0.067],
                "in_court_count": 15,
                "out_back_count": 2,
                "out_left_count": 1,
                "out_right_count": 0,
                "spread_entropy": 0.67,
            },
            "lower_half": {
                "grid_counts": [1, 1, 3, 2, 2, 2, 0, 1, 3],
                "grid_ratios": [0.067, 0.067, 0.2, 0.133, 0.133, 0.133, 0.0, 0.067, 0.2],
                "in_court_count": 15,
                "out_back_count": 2,
                "out_left_count": 2,
                "out_right_count": 1,
                "spread_entropy": 0.56,
            },
        },
        "tactical_metrics": {
            "upper": {
                "side": "upper",
                "shot_count": 21,
                "avg_path_distance_per_shot_m": 2.4,
                "avg_react_displacement_per_shot_m": 1.9,
                "step_directness": 0.81,
                "arrival_quality": 0.72,
                "efficiency_score": 68.5,
                "shot_type_counts": {"clear": 8, "drop": 5, "drive": 4, "net_shot": 4},
                "attack_landing_zones": {"grid_counts": [1, 1, 3, 2, 2, 2, 0, 1, 3], "grid_ratios": [0.067, 0.067, 0.2, 0.133, 0.133, 0.133, 0.0, 0.067, 0.2], "in_court_count": 15, "out_back_count": 2, "out_left_count": 2, "out_right_count": 1, "spread_entropy": 0.56},
                "avg_launch_speed_kmh": 118.0,
                "avg_net_clearance_m": 0.42,
            },
            "lower": {
                "side": "lower",
                "shot_count": 21,
                "avg_path_distance_per_shot_m": 3.1,
                "avg_react_displacement_per_shot_m": 1.85,
                "step_directness": 0.59,
                "arrival_quality": 0.48,
                "efficiency_score": 47.2,
                "shot_type_counts": {"clear": 6, "drop": 2, "drive": 4, "lift": 7, "net_shot": 2},
                "attack_landing_zones": {"grid_counts": [2, 2, 1, 2, 3, 2, 1, 1, 1], "grid_ratios": [0.133, 0.133, 0.067, 0.133, 0.2, 0.133, 0.067, 0.067, 0.067], "in_court_count": 15, "out_back_count": 2, "out_left_count": 1, "out_right_count": 0, "spread_entropy": 0.67},
                "avg_launch_speed_kmh": 86.5,
                "avg_net_clearance_m": 0.78,
            },
        },
        "biomechanics": {
            "upper": {
                "side": "upper",
                "sample_count": 20,
                "avg_overall_score": 78.4,
                "avg_elbow_extension_deg": 162.0,
                "avg_contact_height_ratio": 1.18,
                "avg_snap_angular_vel_deg_s": 940.0,
                "avg_torso_rotation_deg": 42.0,
                "preparation_ready_ratio": 0.85,
                "top_tips": ["goodForm"],
            },
            "lower": {
                "side": "lower",
                "sample_count": 20,
                "avg_overall_score": 56.8,
                "avg_elbow_extension_deg": 136.5,
                "avg_contact_height_ratio": 0.94,
                "avg_snap_angular_vel_deg_s": 540.0,
                "avg_torso_rotation_deg": 24.0,
                "preparation_ready_ratio": 0.45,
                "top_tips": ["extendElbowMore", "prepareEarlier"],
            },
        },
    },
    "varsity_fatigue_timing": {
        "summary": {
            "total_hits": 68,
            "upper_hits": 34,
            "lower_hits": 34,
            "total_landings": 62,
            "terminal_landings": 18,
            "in_court_landings": 56,
            "out_court_landings": 6,
            "overall_spread_entropy": 0.84,
        },
        "landing_zones": {
            "overall": {
                "grid_counts": [6, 5, 7, 6, 7, 6, 6, 6, 7],
                "grid_ratios": [0.107, 0.089, 0.125, 0.107, 0.125, 0.107, 0.107, 0.107, 0.125],
                "in_court_count": 56,
                "out_back_count": 3,
                "out_left_count": 2,
                "out_right_count": 1,
                "spread_entropy": 0.85,
            },
            "upper_half": {
                "grid_counts": [3, 2, 4, 3, 3, 3, 3, 3, 4],
                "grid_ratios": [0.107, 0.071, 0.143, 0.107, 0.107, 0.107, 0.107, 0.107, 0.143],
                "in_court_count": 28,
                "out_back_count": 1,
                "out_left_count": 1,
                "out_right_count": 0,
                "spread_entropy": 0.84,
            },
            "lower_half": {
                "grid_counts": [3, 3, 4, 3, 4, 3, 2, 3, 3],
                "grid_ratios": [0.107, 0.107, 0.143, 0.107, 0.143, 0.107, 0.071, 0.107, 0.107],
                "in_court_count": 28,
                "out_back_count": 2,
                "out_left_count": 1,
                "out_right_count": 1,
                "spread_entropy": 0.82,
            },
        },
        "tactical_metrics": {
            "upper": {
                "side": "upper",
                "shot_count": 34,
                "step_directness": 0.84,
                "arrival_quality": 0.79,
                "efficiency_score": 76.2,
                "shot_type_counts": {"clear": 10, "drop": 8, "smash": 7, "drive": 5, "net_shot": 4},
                "avg_launch_speed_kmh": 146.0,
                "avg_net_clearance_m": 0.34,
            },
            "lower": {
                "side": "lower",
                "shot_count": 34,
                "step_directness": 0.79,
                "arrival_quality": 0.69,
                "efficiency_score": 71.4,
                "shot_type_counts": {"clear": 10, "drop": 6, "smash": 6, "drive": 6, "net_shot": 6},
                "avg_launch_speed_kmh": 134.0,
                "avg_net_clearance_m": 0.39,
            },
        },
        "biomechanics": {
            "upper": {
                "side": "upper",
                "sample_count": 30,
                "avg_overall_score": 82.0,
                "avg_elbow_extension_deg": 165.0,
                "avg_contact_height_ratio": 1.21,
                "avg_snap_angular_vel_deg_s": 1060.0,
                "avg_torso_rotation_deg": 45.0,
                "preparation_ready_ratio": 0.90,
                "top_tips": ["goodForm"],
            },
            "lower": {
                "side": "lower",
                "sample_count": 30,
                "avg_overall_score": 74.5,
                "avg_elbow_extension_deg": 157.0,
                "avg_contact_height_ratio": 1.12,
                "avg_snap_angular_vel_deg_s": 690.0,
                "avg_torso_rotation_deg": 38.0,
                "preparation_ready_ratio": 0.73,
                "top_tips": ["fasterWristSnap"],
            },
        },
    },
}

_TIP_LABEL_ZH = {
    "extendElbowMore": "击球瞬间肘部伸展不足（易压球下网）",
    "contactHigher": "击球点偏低（建议前移重心抢高点）",
    "fasterWristSnap": "前臂鞭打内旋角速度偏低（缺少闪腕加速）",
    "prepareEarlier": "架拍准备偏晚（对手出球后应先举拍侧身）",
    "turnTorsoMore": "转体引拍幅度不足（过度依赖小臂硬甩）",
}


class AIPlannerProvider(ABC):
    """Abstract planner hook allowing optional Phase-2 cloud LLM replacement."""

    @abstractmethod
    def diagnose_and_build_plan(
        self,
        rallypaw_json: Dict[str, Any],
        side: str = "lower",
        step_summary: Optional[Dict[str, Any]] = None,
        arm_summary: Optional[Dict[str, Any]] = None,
    ) -> DrillPlan:
        raise NotImplementedError


class LocalRuleAIPlanner(AIPlannerProvider):
    """100% offline rule-based multi-modal weakness diagnostician & drill composer."""

    def diagnose_and_build_plan(
        self,
        rallypaw_json: Dict[str, Any],
        side: str = "lower",
        step_summary: Optional[Dict[str, Any]] = None,
        arm_summary: Optional[Dict[str, Any]] = None,
    ) -> DrillPlan:
        side = "upper" if side == "upper" else "lower"
        bio = (rallypaw_json.get("biomechanics") or {}).get(side) or {}
        tac = (rallypaw_json.get("tactical_metrics") or {}).get(side) or {}
        lz_all = rallypaw_json.get("landing_zones") or {}
        lz = lz_all.get(f"{side}_half") or lz_all.get("overall") or {}

        diagnoses: List[str] = []
        focus: List[str] = []
        steps: List[DrillStep] = []
        speed_limit = 82

        # 1. RallyPaw SmashMaster biomechanics tips
        tips = bio.get("top_tips") or []
        elbow = float(bio.get("avg_elbow_extension_deg", 160.0) or 160.0)
        contact = float(bio.get("avg_contact_height_ratio", 1.15) or 1.15)
        prep_ratio = float(bio.get("preparation_ready_ratio", 0.80) or 0.80)
        snap = float(bio.get("avg_snap_angular_vel_deg_s", 900.0) or 900.0)

        if "extendElbowMore" in tips or elbow < 145.0:
            diagnoses.append(f"【视觉动作】{_TIP_LABEL_ZH['extendElbowMore']}（当前均肘角 {elbow:.1f}°）")
            focus.append("高远球击球瞬间完全舒展右肘并迎前")
            steps.append(DrillStep(8, "clear", 2.4, 2, "舒展肘角高远球定型"))
            steps.append(DrillStep(9, "clear", 2.3, 2, "正手后场伸肘发力"))

        if "prepareEarlier" in tips or prep_ratio < 0.65:
            diagnoses.append(f"【视觉节奏】{_TIP_LABEL_ZH['prepareEarlier']}（架拍达标率 {prep_ratio * 100:.0f}%）")
            focus.append("对方挥拍前提前架拍侧身，缩短引拍延迟")
            steps.append(DrillStep(7, "clear", 2.5, 2, "反手区提前架拍后退"))
            speed_limit = min(speed_limit, 75)

        if "contactHigher" in tips or contact < 1.00:
            diagnoses.append(f"【击球高度】{_TIP_LABEL_ZH['contactHigher']}（高度比 {contact:.2f}）")
            focus.append("提前到位抢高点下压/高远")
            steps.append(DrillStep(5, "drop", 2.1, 2, "抢高点过渡与跟进"))

        if "fasterWristSnap" in tips or snap < 700.0:
            diagnoses.append(f"【鞭打效率】{_TIP_LABEL_ZH['fasterWristSnap']}（均值 {snap:.0f}°/s）")
            focus.append("击球前放松握拍，最后 100ms 旋前闪腕加速")
            steps.append(DrillStep(6, "drive", 1.7, 2, "闪腕平抽加速"))

        # 2. RallyPaw tactical & landing zone gap detection
        step_dir = float(tac.get("step_directness", 0.80) or 0.80)
        eff = float(tac.get("efficiency_score", 70.0) or 70.0)
        if step_dir < 0.68 or eff < 55.0:
            diagnoses.append(f"【移动效率】步法直达率偏低（{step_dir:.2f}，综合效率 {eff:.1f} 分）")
            focus.append("减少绕行弧线，采用直线启动与蹬跨回中")
            steps.append(DrillStep(1, "net_shot", 2.1, 1, "左前直线启动"))
            steps.append(DrillStep(9, "clear", 2.3, 1, "斜线对角直线退防"))

        grid_counts = lz.get("grid_counts")
        if isinstance(grid_counts, list) and len(grid_counts) == 9:
            # Find the lowest-count corner zone among Z1, Z3, Z7, Z9
            corners = [1, 3, 7, 9]
            weak_zone = min(corners, key=lambda z: int(grid_counts[z - 1]))
            weak_info = _zone_info(weak_zone)
            if int(grid_counts[weak_zone - 1]) <= 1:
                diagnoses.append(f"【落点盲区】{weak_info['code']} {weak_info['name_zh']} 覆盖最少（仅 {grid_counts[weak_zone - 1]} 球）")
                focus.append(f"补强 {weak_info['name_zh']} 防守过渡稳定性")
                steps.append(DrillStep(weak_zone, str(weak_info["default_shot_type"]), 2.2, 2, f"补强盲区 {weak_info['code']}"))

        # 3. BadStep plantar pressure & split-step fusion
        if step_summary:
            heel_ratio = float(step_summary.get("heel_ratio", 0.30) or 0.30)
            split_ms = float(step_summary.get("split_step_delay_ms", 260.0) or 260.0)
            inv_alerts = int(step_summary.get("inversion_alerts", 0) or 0)
            if heel_ratio > 0.45:
                diagnoses.append(f"【BadStep 重心】后跟承重偏高（{heel_ratio * 100:.0f}%），存在站桩/启动拖沓")
                focus.append("启动前重心前移至前脚掌并保持微屈膝")
                steps.append(DrillStep(3, "net_shot", 2.0, 2, "前脚掌启动上网"))
                speed_limit = min(speed_limit, 72)
            if split_ms > 360.0:
                diagnoses.append(f"【BadStep 启动】分腿垫步反应偏慢（{split_ms:.0f} ms）")
                focus.append("在发球机出膛瞬间完成轻跳分腿垫步")
            if inv_alerts > 0:
                diagnoses.append(f"【BadStep 安全】检测到 {inv_alerts} 次外翻偏载预警，已自动下调强度")
                speed_limit = min(speed_limit, 65)

        # 4. BadArm forearm sEMG & fatigue fusion
        if arm_summary:
            cci = float(arm_summary.get("cci_mean", 0.25) or 0.25)
            mdf_drop = float(arm_summary.get("mdf_drop_pct", 0.0) or 0.0)
            if cci >= 0.50:
                diagnoses.append(f"【BadArm 握拍】前臂共激活僵硬指数 CCI={cci:.2f}（握拍过紧）")
                focus.append("架拍期放松至 3 分握力，击球瞬间再抓紧")
                steps.append(DrillStep(2, "net_shot", 2.1, 2, "放松手指触球手感"))
                speed_limit = min(speed_limit, 70)
            if mdf_drop >= 15.0:
                diagnoses.append(f"【BadArm 疲劳】伸肌中值频率左移 -{mdf_drop:.1f}%，自动降速保护防网球肘")
                focus.append("延长组间休息并降低球速，避免代偿发力")
                speed_limit = min(speed_limit, 62)

        if not diagnoses:
            diagnoses.append("各项指标均衡，已生成综合拉吊+平抽强化套餐")
            focus.append("保持高点出手与快速回中节奏")
            steps = list(PRESET_DRILLS["drop_clear_triangle"].steps)

        if len(steps) < 3:
            steps.extend(PRESET_DRILLS["drop_clear_triangle"].steps[: 3 - len(steps)])

        return DrillPlan(
            plan_id=f"ai_plan_{side}",
            title_zh="AI 诊断纠错定制套餐（离线规则引擎）",
            mode="mode_b",
            source="local_rule_ai_planner",
            safety_speed_limit_pct=speed_limit,
            diagnoses=diagnoses,
            coaching_focus=list(dict.fromkeys(focus)),
            steps=steps,
        )


@dataclass(slots=True)
class VisionPoseFrame:
    timestamp_us: int
    player_x: float
    player_y: float
    vx: float = 0.0
    vy: float = 0.0
    elbow_deg: Optional[float] = None
    preparation_ready: bool = True
    stroke_event: bool = False


@dataclass(slots=True)
class CoachDecision:
    zone_id: int
    shot_type: str
    policy: str
    predicted_x: float
    predicted_y: float
    lead_time_s: float
    speed_limit_pct: int
    interval_s: float
    cue_zh: str
    reason_zh: str

    def to_dict(self) -> Dict[str, object]:
        zi = _zone_info(self.zone_id)
        return {
            "zone_id": self.zone_id,
            "zone_code": zi["code"],
            "zone_name_zh": zi["name_zh"],
            "shot_type": self.shot_type,
            "shot_label_zh": SHOT_TYPE_LABELS_ZH.get(self.shot_type, self.shot_type),
            "policy": self.policy,
            "predicted_x": round(self.predicted_x, 2),
            "predicted_y": round(self.predicted_y, 2),
            "lead_time_s": round(self.lead_time_s, 2),
            "speed_limit_pct": self.speed_limit_pct,
            "interval_s": round(self.interval_s, 2),
            "cue_zh": self.cue_zh,
            "reason_zh": self.reason_zh,
        }


class PredictiveCoachEngine:
    """Mode C real-time motion extrapolation + two-stage PREPARE/FIRE decision engine."""

    def __init__(self) -> None:
        self.policy: str = "anti_recovery"  # anti_recovery | weakness_attack | corrective_feed
        self.lead_time_s: float = 0.45
        self.last_pose: Optional[VisionPoseFrame] = None
        self.weak_zone_id: int = 7  # default backhand corner
        self._toggle_idx: int = 0
        self.last_decision: Optional[CoachDecision] = None

    def update_pose(self, frame: VisionPoseFrame) -> None:
        self.last_pose = frame

    def decide_next(
        self,
        base_speed_limit_pct: int = 80,
        step_state: Optional[Dict[str, Any]] = None,
        arm_state: Optional[Dict[str, Any]] = None,
    ) -> CoachDecision:
        pose = self.last_pose or VisionPoseFrame(
            timestamp_us=0, player_x=COURT_WIDTH_M * 0.5, player_y=10.2, vx=0.0, vy=0.0
        )
        pred_x = _clamp(pose.player_x + pose.vx * self.lead_time_s, 0.55, COURT_WIDTH_M - 0.55)
        pred_y = _clamp(pose.player_y + pose.vy * self.lead_time_s, NET_Y_M + 0.85, COURT_LENGTH_M - 0.65)

        heel_ratio = float((step_state or {}).get("heel_ratio", 0.30) or 0.30)
        cci = float((arm_state or {}).get("cci", 0.25) or 0.25)
        mdf_drop = float((arm_state or {}).get("mdf_drop_pct", 0.0) or 0.0)

        speed_cap = int(_clamp(base_speed_limit_pct, 40, 100))
        interval_s = 2.0
        cue_zh = "保持分腿垫步，盯球回中"
        reason_zh = ""

        # Corrective overrides when ergonomics/fatigue alarms fire
        if mdf_drop >= 15.0:
            speed_cap = min(speed_cap, 65)
            interval_s = 2.8
            cue_zh = "前臂出现疲劳，已自动降速放慢节奏，注意放松握拍"
        elif cci >= 0.50:
            speed_cap = min(speed_cap, 72)
            cue_zh = "握拍偏紧！引拍时放松至三分力，击球瞬间再闪腕抓紧"
        elif heel_ratio > 0.48:
            cue_zh = "重心压在后跟，提前踮到前脚掌准备启动"
        elif pose.elbow_deg is not None and pose.elbow_deg < 145.0:
            cue_zh = "肘部再伸展一些，迎前抢更高击球点"
        elif not pose.preparation_ready:
            cue_zh = "提前架拍侧身，不要等球过网再举拍"

        if self.policy == "weakness_attack":
            cycle = [self.weak_zone_id, self.weak_zone_id, 3, self.weak_zone_id, 1]
            zone_id = cycle[self._toggle_idx % len(cycle)]
            self._toggle_idx += 1
            shot_type = str(_zone_info(zone_id)["default_shot_type"])
            reason_zh = f"弱点定向压制 {zone_id} 号区"
        elif self.policy == "corrective_feed":
            zone_id = 8 if (self._toggle_idx % 2 == 0) else 5
            self._toggle_idx += 1
            shot_type = "clear" if zone_id == 8 else "drop"
            speed_cap = min(speed_cap, 70)
            interval_s = max(interval_s, 2.4)
            reason_zh = "纠错舒适球路定型喂球"
        else:
            # anti_recovery: aim diagonally/laterally opposite to extrapolated player recovery vector
            target_col = 2 if pred_x < COURT_WIDTH_M * 0.48 else (0 if pred_x > COURT_WIDTH_M * 0.52 else (0 if self._toggle_idx % 2 == 0 else 2))
            target_row = 2 if pred_y < 9.6 else (0 if pred_y > 10.9 else (0 if self._toggle_idx % 2 == 1 else 2))
            self._toggle_idx += 1
            zone_id = target_row * 3 + target_col + 1
            shot_type = "net_shot" if target_row == 0 else ("clear" if target_row == 2 else "drive")
            reason_zh = f"预测回位 ({pred_x:.1f},{pred_y:.1f}m)，前馈预偏至对侧空当 Z{zone_id}"

        dec = CoachDecision(
            zone_id=zone_id,
            shot_type=shot_type,
            policy=self.policy,
            predicted_x=pred_x,
            predicted_y=pred_y,
            lead_time_s=self.lead_time_s,
            speed_limit_pct=speed_cap,
            interval_s=interval_s,
            cue_zh=cue_zh,
            reason_zh=reason_zh,
        )
        self.last_decision = dec
        return dec
