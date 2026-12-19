"""BadEject global configuration, RallyPaw-aligned court geometry, and hardware/safety constants."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Dict, List, Tuple

BASE_DIR = Path(__file__).resolve().parent.parent
RECORDINGS_DIR = Path(os.getenv("BADEJECT_RECORDINGS_DIR", str(BASE_DIR / "recordings")))
STATIC_DIR = Path(__file__).resolve().parent / "static"


def _read_version(path: Path, default: str = "0.1.0") -> str:
    try:
        val = path.read_text(encoding="utf-8").strip()
        return val or default
    except OSError:
        return default


# Independent SW/HW semantic versioning (matching BadArm convention)
SW_VERSION = _read_version(Path(__file__).resolve().parent / "VERSION")
HW_SPEC_VERSION = _read_version(BASE_DIR / "hardware" / "VERSION")
PROTOCOL_VERSION = "BadBus v1"
SUPPORTED_HW_VERSIONS = ["0.1.x", "1.0.x"]

# Network ports (env-overridable for tests & LAN deployments)
UDP_HOST = os.getenv("BADEJECT_UDP_HOST", "0.0.0.0")
UDP_PORT = int(os.getenv("BADEJECT_UDP_PORT", "9000"))
HTTP_HOST = os.getenv("BADEJECT_HTTP_HOST", "0.0.0.0")
HTTP_PORT = int(os.getenv("BADEJECT_HTTP_PORT", "8000"))
ENABLE_SIMULATOR_ON_START = os.getenv("BADEJECT_SIMULATOR", "1") != "0"

# Standard BWF court geometry (1:1 identical to SFWWWW/RallyPaw court_constants.dart)
COURT_WIDTH_M = 6.10
COURT_LENGTH_M = 13.40
SINGLES_MARGIN_M = 0.46
BACK_SERVICE_OFFSET_M = 0.76
SERVICE_LINE_FROM_NET_M = 1.98
NET_Y_M = COURT_LENGTH_M / 2.0  # 6.70 m
NET_HEIGHT_M = 1.524

# Default Phase-1 launcher placement: upper half, 2.00 m behind net, 1.18 m muzzle height
DEFAULT_LAUNCHER_XYZ: Tuple[float, float, float] = (3.05, 4.70, 1.18)

# Phase-1 physical & mechanical bounds (matching HW v0.1.0 BOM & STL)
GRAVITY_MPS2 = 9.81
DRAG_LENGTH_M = 4.60
WHEEL_DIAMETER_M = 0.068
SLIP_EFFICIENCY = 0.62
PITCH_MIN_DEG = -5.0
PITCH_MAX_DEG = 45.0
YAW_MIN_DEG = -32.0
YAW_MAX_DEG = 32.0
MIN_RPM = 3000
MAX_RPM = 14500
MIN_NET_CLEARANCE_M = 0.06
GIMBAL_SLEW_DEG_PER_SEC = 180.0
RPM_RAMP_PER_SEC = 18000.0
FEED_DROP_DELAY_MS = 180

# Safety constants
WATCHDOG_TIMEOUT_MS = 1500
ARMING_COUNTDOWN_MS = 2000
HOST_HEARTBEAT_HZ = 5.0
DEFAULT_SPEED_LIMIT_PCT = 75
MIN_SPEED_LIMIT_PCT = 40
MAX_SPEED_LIMIT_PCT = 100
PROXIMITY_PAUSE_MM = 1500

# 9-Grid zone definitions (1:1 matching RallyPaw LandingZoneStats indexing)
# row 0=front (<2.20m from net), 1=mid (2.20..4.60m), 2=back (>=4.60m)
# col 0=left (<2.033m), 1=center, 2=right (>4.067m)
GRID_DEPTH_FRONT_MAX_M = 2.20
GRID_DEPTH_MID_MAX_M = 4.60

NINE_GRID_ZONES: List[Dict[str, object]] = [
    {"zone_id": 1, "row": 0, "col": 0, "code": "Z1", "name_zh": "左前网前", "target_x": 1.25, "target_y": 7.85, "default_shot_type": "net_shot"},
    {"zone_id": 2, "row": 0, "col": 1, "code": "Z2", "name_zh": "中前网前", "target_x": 3.05, "target_y": 7.85, "default_shot_type": "net_shot"},
    {"zone_id": 3, "row": 0, "col": 2, "code": "Z3", "name_zh": "右前网前", "target_x": 4.85, "target_y": 7.85, "default_shot_type": "net_shot"},
    {"zone_id": 4, "row": 1, "col": 0, "code": "Z4", "name_zh": "左中平抽", "target_x": 1.25, "target_y": 10.10, "default_shot_type": "drive"},
    {"zone_id": 5, "row": 1, "col": 1, "code": "Z5", "name_zh": "中场回位", "target_x": 3.05, "target_y": 10.10, "default_shot_type": "drop"},
    {"zone_id": 6, "row": 1, "col": 2, "code": "Z6", "name_zh": "右中平抽", "target_x": 4.85, "target_y": 10.10, "default_shot_type": "drive"},
    {"zone_id": 7, "row": 2, "col": 0, "code": "Z7", "name_zh": "反手后场", "target_x": 1.25, "target_y": 12.35, "default_shot_type": "clear"},
    {"zone_id": 8, "row": 2, "col": 1, "code": "Z8", "name_zh": "中后底线", "target_x": 3.05, "target_y": 12.35, "default_shot_type": "clear"},
    {"zone_id": 9, "row": 2, "col": 2, "code": "Z9", "name_zh": "正手后场", "target_x": 4.85, "target_y": 12.35, "default_shot_type": "clear"},
]

SHOT_TYPE_LABELS_ZH: Dict[str, str] = {
    "net_shot": "网前小球",
    "drop": "吊球",
    "drive": "平抽挡",
    "clear": "高远球",
    "lift": "挑球",
    "flat_clear": "平高球",
}
