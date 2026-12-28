#!/usr/bin/env python3
"""
BadEject Phase-1 Native EasyEDA Pro (.epro) & Standard (.json) Generator
=======================================================================
Consumes the single-source-of-truth hardware specification from
`hardware/carrier_pcb_phase1/generate_carrier_kicad.py`, runs full DRC/LVS
assertions, and emits:

  1. EasyEDA Pro V2.2 project archive (立创EDA专业版):
       hardware/easyeda/BadEject_Carrier_v1.epro
       - project.json (devices, symbols, footprints, schematics, pcbs, boards)
       - SYMBOL/*.esym (17 real schematic symbols + power/GND + A3 sheet frame)
       - FOOTPRINT/*.efoo (deduplicated SMD footprints matching exact KiCad pads)
       - SHEET/<sch_uuid>/1.esch (47 parts in 5 cleanly framed zones, snapped wires)
       - PCB/<pcb_uuid>.epcb (86x62mm outline, 4x M3 NPTH, 47 parts, all F.Cu/B.Cu
         tracks, vias, BOT_GND copper pour, JLCPCB 2-layer rules, silkscreen)
  2. EasyEDA Standard Edition JSON exports (立创EDA标准版):
       hardware/easyeda/std_edition/BadEject_Carrier_v1_SCH_Std.json
       hardware/easyeda/std_edition/BadEject_Carrier_v1_PCB_Std.json
       hardware/easyeda/std_edition/BadEject_Carrier_v1_EasyEDA_Std.zip
  3. Synced JLCPCB BOM & CPL CSVs copied verbatim from carrier_pcb_phase1/.

Units:
  - EasyEDA Pro Schematic (.esch / .esym): 0.01 inch, Y-UP
  - EasyEDA Pro PCB / Footprint (.epcb / .efoo): 1 mil (39.37007874 mil/mm), Y-UP
  - EasyEDA Standard Schematic (.json): pixel (0.01 inch), Y-DOWN
  - EasyEDA Standard PCB (.json): 10 mil (3.937007874 / mm), Y-DOWN
"""

from __future__ import annotations

import json
import math
import shutil
import sys
import uuid
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

SCRIPT_DIR = Path(__file__).resolve().parent
STD_DIR = SCRIPT_DIR / "std_edition"
KICAD_DIR = SCRIPT_DIR.parent / "carrier_pcb_phase1"

sys.path.insert(0, str(KICAD_DIR))
import generate_carrier_kicad as kc  # noqa: E402

MM_TO_MIL = 1000.0 / 25.4  # 39.37007874015748
MM_TO_STD = MM_TO_MIL / 10.0  # 3.937007874015748 (10 mil unit)
BOARD_W_MIL = round(kc.BOARD_W * MM_TO_MIL, 3)
BOARD_H_MIL = round(kc.BOARD_H * MM_TO_MIL, 3)
SHEET_W = 1650
SHEET_H = 1170


def det_uuid(tag: str) -> str:
    return uuid.uuid5(uuid.NAMESPACE_URL, f"badeject-easyeda-v1:{tag}").hex


def _jline(arr: object) -> str:
    return json.dumps(arr, ensure_ascii=False, separators=(",", ":"))


def _rot_pt(x: float, y: float, rot_deg: float) -> Tuple[float, float]:
    """CCW rotation around origin in Y-UP coordinates."""
    r = math.radians(rot_deg)
    c, s = math.cos(r), math.sin(r)
    return (round(x * c - y * s, 3), round(x * s + y * c, 3))


def _fp_key(p: kc.PartSpec) -> str:
    """Unique geometric signature so identical footprints share one .efoo file."""
    pad_sig = tuple((pad.num, round(pad.lx, 4), round(pad.ly, 4), round(pad.w, 4), round(pad.h, 4), pad.shape) for pad in p.pads)
    return f"{p.footprint}|{round(p.courtyard[0], 3)}x{round(p.courtyard[1], 3)}|{pad_sig}"


def _fp_title(p: kc.PartSpec) -> str:
    if ":" in p.footprint:
        return p.footprint.split(":", 1)[1]
    return p.footprint


# ==============================================================================
# Schematic Symbol Definitions (EasyEDA Pro 0.01-inch Y-UP)
# ==============================================================================
@dataclass
class SymPinDef:
    num: str
    name: str
    x: float
    y: float
    length: float
    rot: int
    elec: str = "PASSIVE"  # IN, OUT, BI, POWER, PASSIVE, UNDEF


@dataclass
class SymDef:
    key: str
    title: str
    symbol_type: int  # 2=normal, 18=power/gnd, 19=netport, 20=sheet
    pins: List[SymPinDef]
    bbox: Tuple[float, float, float, float]
    lines: List[str]  # JSONL body lines after DOCTYPE/HEAD/PART


class _IdGen:
    def __init__(self, prefix: str = "e") -> None:
        self.prefix = prefix
        self.n = 0

    def next(self) -> str:
        self.n += 1
        return f"{self.prefix}{self.n}"


def _add_pin_lines(
    out: List[str],
    ids: _IdGen,
    pin: SymPinDef,
    show_name: int = 0,
    show_num: int = 0,
    name_fs: str = "st_pname",
    num_fs: str = "st_pnum",
) -> None:
    pid = ids.next()
    elec_map = {"UNDEF": 0, "IN": 1, "OUT": 2, "BI": 3, "POWER": 0, "PASSIVE": 0}
    out.append(_jline(["PIN", pid, 1, elec_map.get(pin.elec, 0), pin.x, pin.y, pin.length, pin.rot, None, 0, 0]))
    # Compute readable label offsets
    nx, ny = pin.x, pin.y
    bx, by = pin.x, pin.y
    if pin.rot == 0:
        nx, ny = pin.x + pin.length + 3, pin.y
        bx, by = pin.x + 2, pin.y + 2
    elif pin.rot == 180:
        nx, ny = pin.x - pin.length - 3, pin.y
        bx, by = pin.x - 2, pin.y + 2
    elif pin.rot == 90:
        nx, ny = pin.x, pin.y + pin.length + 3
        bx, by = pin.x + 2, pin.y + 2
    elif pin.rot == 270:
        nx, ny = pin.x, pin.y - pin.length - 3
        bx, by = pin.x + 2, pin.y - 2
    out.append(_jline(["ATTR", ids.next(), pid, "NAME", pin.name, 0, show_name, nx, ny, 0, name_fs, 0]))
    out.append(_jline(["ATTR", ids.next(), pid, "NUMBER", pin.num, 0, show_num, bx, by, 0, num_fs, 0]))
    out.append(_jline(["ATTR", ids.next(), pid, "Pin Type", pin.elec, 0, 0, None, None, 0, "st_hide", 0]))


def _std_styles() -> List[str]:
    return [
        _jline(["LINESTYLE", "st_line", "#880000", 0, "", 1]),
        _jline(["LINESTYLE", "st_box", "#880000", 0, "#FFFDF5", 1]),
        _jline(["LINESTYLE", "st_fill", "#880000", 0, "#880000", 1]),
        _jline(["LINESTYLE", "st_thin", "#000080", 0, "", 1]),
        _jline(["FONTSTYLE", "st_pname", "#000080", None, "Arial", 6, 0, 0, 0, 0, 1, 0]),
        _jline(["FONTSTYLE", "st_pnum", "#555555", None, "Arial", 5, 0, 0, 0, 0, 2, 1]),
        _jline(["FONTSTYLE", "st_hide", None, None, None, 6, 0, 0, 0, 0, 1, 1]),
        _jline(["FONTSTYLE", "st_lbl", "#000080", None, "Arial", 8, 0, 1, 0, 0, 1, 1]),
        _jline(["FONTSTYLE", "st_lbl_sm", "#000080", None, "Arial", 6, 0, 0, 0, 0, 1, 1]),
        _jline(["FONTSTYLE", "st_title", "#000000", None, "Arial", 12, 0, 1, 0, 0, 1, 1]),
    ]


def _make_symbol_doc(sym: SymDef) -> str:
    head_lines = [
        _jline(["DOCTYPE", "SYMBOL", "1.1"]),
        _jline(["HEAD", {"originX": 0, "originY": 0, "version": "2", "maxId": 500, "symbolType": sym.symbol_type}]),
        _jline(["PART", f"{sym.title}.1" if sym.symbol_type == 2 else "", {"BBOX": list(sym.bbox)}]),
    ]
    return "\n".join(head_lines + sym.lines) + "\n"


def build_symbols() -> Dict[str, SymDef]:
    syms: Dict[str, SymDef] = {}

    # 1. Resistor (IEC box, 1 left, 2 right)
    ids = _IdGen()
    ln = list(_std_styles())
    ln.append(_jline(["RECT", ids.next(), -10, 4, 10, -4, 0, 0, 0, "st_box", 0]))
    pins = [
        SymPinDef("1", "1", -20, 0, 10, 0),
        SymPinDef("2", "2", 20, 0, 10, 180),
    ]
    for p in pins:
        _add_pin_lines(ln, ids, p, show_name=0, show_num=0)
    syms["SYM_RES"] = SymDef("SYM_RES", "Resistor", 2, pins, (-10, 4, 10, -4), ln)

    # 2. Non-polarized capacitor (1 left, 2 right)
    ids = _IdGen()
    ln = list(_std_styles())
    ln.append(_jline(["POLY", ids.next(), [-10, 0, -2, 0], 0, "st_line", 0]))
    ln.append(_jline(["POLY", ids.next(), [-2, -8, -2, 8], 0, "st_line", 0]))
    ln.append(_jline(["POLY", ids.next(), [2, -8, 2, 8], 0, "st_line", 0]))
    ln.append(_jline(["POLY", ids.next(), [2, 0, 10, 0], 0, "st_line", 0]))
    pins = [SymPinDef("1", "1", -20, 0, 10, 0), SymPinDef("2", "2", 20, 0, 10, 180)]
    for p in pins:
        _add_pin_lines(ln, ids, p)
    syms["SYM_CAP"] = SymDef("SYM_CAP", "Capacitor", 2, pins, (-10, 8, 10, -8), ln)

    # 3. Polarized electrolytic capacitor (1=+ left, 2=- right)
    ids = _IdGen()
    ln = list(_std_styles())
    ln.append(_jline(["POLY", ids.next(), [-10, 0, -3, 0], 0, "st_line", 0]))
    ln.append(_jline(["RECT", ids.next(), -3, 8, -1, -8, 0, 0, 0, "st_box", 0]))
    ln.append(_jline(["RECT", ids.next(), 1, 8, 3, -8, 0, 0, 0, "st_fill", 0]))
    ln.append(_jline(["POLY", ids.next(), [3, 0, 10, 0], 0, "st_line", 0]))
    ln.append(_jline(["POLY", ids.next(), [-8, 5, -4, 5], 0, "st_line", 0]))
    ln.append(_jline(["POLY", ids.next(), [-6, 7, -6, 3], 0, "st_line", 0]))
    pins = [SymPinDef("1", "+", -20, 0, 10, 0), SymPinDef("2", "-", 20, 0, 10, 180)]
    for p in pins:
        _add_pin_lines(ln, ids, p)
    syms["SYM_CAP_POL"] = SymDef("SYM_CAP_POL", "Cap_Pol", 2, pins, (-10, 8, 10, -8), ln)

    # 4. Schottky diode (Pin 1=K left, Pin 2=A right — matches pads_sma_smb(net_k, net_a))
    ids = _IdGen()
    ln = list(_std_styles())
    ln.append(_jline(["POLY", ids.next(), [6, 6, -6, 0, 6, -6], 1, "st_line", 0]))
    ln.append(_jline(["POLY", ids.next(), [-6, 6, -6, -6], 0, "st_line", 0]))
    ln.append(_jline(["POLY", ids.next(), [-6, 6, -9, 6, -9, 4], 0, "st_line", 0]))
    ln.append(_jline(["POLY", ids.next(), [-6, -6, -3, -6, -3, -4], 0, "st_line", 0]))
    ln.append(_jline(["POLY", ids.next(), [-10, 0, -6, 0], 0, "st_line", 0]))
    ln.append(_jline(["POLY", ids.next(), [6, 0, 10, 0], 0, "st_line", 0]))
    pins = [SymPinDef("1", "K", -20, 0, 10, 0), SymPinDef("2", "A", 20, 0, 10, 180)]
    for p in pins:
        _add_pin_lines(ln, ids, p, show_num=1)
    syms["SYM_SCHOTTKY"] = SymDef("SYM_SCHOTTKY", "Schottky_Diode", 2, pins, (-10, 7, 10, -7), ln)

    # 5. TVS diode (Pin 1=K left, Pin 2=A right — matches pads_sma_smb(net_k, net_a))
    ids = _IdGen()
    ln = list(_std_styles())
    ln.append(_jline(["POLY", ids.next(), [6, 6, -6, 0, 6, -6], 1, "st_line", 0]))
    ln.append(_jline(["POLY", ids.next(), [-9, 7, -6, 5, -6, -5, -3, -7], 0, "st_line", 0]))
    ln.append(_jline(["POLY", ids.next(), [-10, 0, -6, 0], 0, "st_line", 0]))
    ln.append(_jline(["POLY", ids.next(), [6, 0, 10, 0], 0, "st_line", 0]))
    pins = [SymPinDef("1", "K", -20, 0, 10, 0), SymPinDef("2", "A", 20, 0, 10, 180)]
    for p in pins:
        _add_pin_lines(ln, ids, p, show_num=1)
    syms["SYM_TVS"] = SymDef("SYM_TVS", "TVS_Diode", 2, pins, (-10, 7, 10, -7), ln)

    # 6. LED (Pin 1=A left, Pin 2=K right — matches pads_0603_led(net_a, net_k))
    ids = _IdGen()
    ln = list(_std_styles())
    ln.append(_jline(["POLY", ids.next(), [-6, 6, 6, 0, -6, -6], 1, "st_line", 0]))
    ln.append(_jline(["POLY", ids.next(), [6, 6, 6, -6], 0, "st_line", 0]))
    ln.append(_jline(["POLY", ids.next(), [-10, 0, -6, 0], 0, "st_line", 0]))
    ln.append(_jline(["POLY", ids.next(), [6, 0, 10, 0], 0, "st_line", 0]))
    ln.append(_jline(["POLY", ids.next(), [-2, 8, 3, 13, 1, 13], 0, "st_line", 0]))
    ln.append(_jline(["POLY", ids.next(), [3, 13, 3, 11], 0, "st_line", 0]))
    ln.append(_jline(["POLY", ids.next(), [2, 6, 7, 11, 5, 11], 0, "st_line", 0]))
    ln.append(_jline(["POLY", ids.next(), [7, 11, 7, 9], 0, "st_line", 0]))
    pins = [SymPinDef("1", "A", -20, 0, 10, 0), SymPinDef("2", "K", 20, 0, 10, 180)]
    for p in pins:
        _add_pin_lines(ln, ids, p, show_num=1)
    syms["SYM_LED"] = SymDef("SYM_LED", "LED", 2, pins, (-10, 13, 10, -7), ln)

    # 7. WS2812B-5050 (1:VDD left-top, 4:DIN left-bot, 2:DOUT right-top, 3:GND right-bot)
    ids = _IdGen()
    ln = list(_std_styles())
    ln.append(_jline(["RECT", ids.next(), -35, 20, 35, -20, 0, 0, 0, "st_box", 0]))
    ln.append(_jline(["TEXT", ids.next(), 0, 0, 0, "RGB", "st_lbl_sm", 0]))
    pins = [
        SymPinDef("1", "VDD", -50, 10, 15, 0, "POWER"),
        SymPinDef("4", "DIN", -50, -10, 15, 0, "IN"),
        SymPinDef("2", "DOUT", 50, 10, 15, 180, "OUT"),
        SymPinDef("3", "GND", 50, -10, 15, 180, "POWER"),
    ]
    for p in pins:
        _add_pin_lines(ln, ids, p, show_name=1, show_num=1)
    syms["SYM_WS2812B"] = SymDef("SYM_WS2812B", "WS2812B_5050", 2, pins, (-35, 20, 35, -20), ln)

    # 8. NPN S8050 (1:B left, 3:C top, 2:E bottom)
    ids = _IdGen()
    ln = list(_std_styles())
    ln.append(_jline(["CIRCLE", ids.next(), 0, 0, 13, "st_line", 0]))
    ln.append(_jline(["POLY", ids.next(), [-4, 8, -4, -8], 0, "st_line", 0]))
    ln.append(_jline(["POLY", ids.next(), [-10, 0, -4, 0], 0, "st_line", 0]))
    ln.append(_jline(["POLY", ids.next(), [-4, 4, 10, 10], 0, "st_line", 0]))
    ln.append(_jline(["POLY", ids.next(), [-4, -4, 10, -10], 0, "st_line", 0]))
    ln.append(_jline(["POLY", ids.next(), [4, -9, 10, -10, 6, -5], 1, "st_fill", 0]))
    pins = [
        SymPinDef("1", "B", -20, 0, 10, 0, "IN"),
        SymPinDef("3", "C", 10, 20, 10, 270),
        SymPinDef("2", "E", 10, -20, 10, 90),
    ]
    for p in pins:
        _add_pin_lines(ln, ids, p, show_name=0, show_num=1)
    syms["SYM_NPN"] = SymDef("SYM_NPN", "NPN_S8050", 2, pins, (-13, 13, 13, -13), ln)

    # 9. AMS1117-3.3 (3:VIN left, 2:VOUT right-top, 4:TAB right-bot, 1:GND bottom)
    ids = _IdGen()
    ln = list(_std_styles())
    ln.append(_jline(["RECT", ids.next(), -35, 28, 35, -25, 0, 0, 0, "st_box", 0]))
    ln.append(_jline(["TEXT", ids.next(), 0, 20, 0, "AMS1117", "st_lbl_sm", 0]))
    ln.append(_jline(["TEXT", ids.next(), 0, -4, 0, "3.3V", "st_lbl_sm", 0]))
    pins = [
        SymPinDef("3", "VIN", -50, 10, 15, 0, "POWER"),
        SymPinDef("2", "VOUT", 50, 10, 15, 180, "OUT"),
        SymPinDef("4", "TAB", 50, -10, 15, 180, "OUT"),
        SymPinDef("1", "GND", 0, -40, 15, 90, "POWER"),
    ]
    for p in pins:
        _add_pin_lines(ln, ids, p, show_name=1, show_num=1)
    syms["SYM_AMS1117"] = SymDef("SYM_AMS1117", "AMS1117_3V3", 2, pins, (-35, 28, 35, -25), ln)

    # 10. Tactile switch TS-1187A (1,2 left; 3,4 right)
    ids = _IdGen()
    ln = list(_std_styles())
    ln.append(_jline(["RECT", ids.next(), -18, 18, 18, -18, 0, 0, 0, "st_box", 0]))
    ln.append(_jline(["POLY", ids.next(), [-18, 10, -8, 10, -8, -10, -18, -10], 0, "st_line", 0]))
    ln.append(_jline(["POLY", ids.next(), [18, 10, 8, 10, 8, -10, 18, -10], 0, "st_line", 0]))
    ln.append(_jline(["POLY", ids.next(), [-8, 0, -4, 0], 0, "st_line", 0]))
    ln.append(_jline(["POLY", ids.next(), [8, 0, 4, 0], 0, "st_line", 0]))
    ln.append(_jline(["POLY", ids.next(), [-5, 4, 5, 4], 0, "st_line", 0]))
    ln.append(_jline(["POLY", ids.next(), [0, 4, 0, 10], 0, "st_line", 0]))
    pins = [
        SymPinDef("1", "1", -30, 10, 12, 0),
        SymPinDef("2", "2", -30, -10, 12, 0),
        SymPinDef("3", "3", 30, 10, 12, 180),
        SymPinDef("4", "4", 30, -10, 12, 180),
    ]
    for p in pins:
        _add_pin_lines(ln, ids, p, show_name=0, show_num=1)
    syms["SYM_SW_4P"] = SymDef("SYM_SW_4P", "SW_TS1187A", 2, pins, (-18, 18, 18, -18), ln)

    # 11. Generic 2/3/4-pin connectors (pins on right side for left-edge blocks, and left variant)
    def make_conn(key: str, title: str, n_pins: int, side: str = "right") -> None:
        ids = _IdGen()
        ln = list(_std_styles())
        step = 20
        top = (n_pins - 1) * step / 2.0 + 10
        bot = -top
        ln.append(_jline(["RECT", ids.next(), -14, top, 14, bot, 0, 0, 0, "st_box", 0]))
        pins: List[SymPinDef] = []
        for i in range(n_pins):
            py = (n_pins - 1) * step / 2.0 - i * step
            if side == "right":
                pins.append(SymPinDef(str(i + 1), str(i + 1), 30, py, 16, 180))
            else:
                pins.append(SymPinDef(str(i + 1), str(i + 1), -30, py, 16, 0))
            ln.append(_jline(["CIRCLE", ids.next(), 4 if side == "right" else -4, py, 2.5, "st_line", 0]))
        for p in pins:
            _add_pin_lines(ln, ids, p, show_name=0, show_num=1)
        syms[key] = SymDef(key, title, 2, pins, (-14, top, 14, bot), ln)

    make_conn("SYM_CONN_2P_R", "Conn_1x02_R", 2, "right")
    make_conn("SYM_CONN_2P_L", "Conn_1x02_L", 2, "left")
    make_conn("SYM_CONN_3P_L", "Conn_1x03_L", 3, "left")
    make_conn("SYM_CONN_4P_L", "Conn_1x04_L", 4, "left")

    # 12. ESP32-S3 SuperMini 9-pin headers (U1A top row & U1B bottom row)
    def make_mcu_row(key: str, title: str, names: List[str]) -> None:
        ids = _IdGen()
        ln = list(_std_styles())
        step = 20
        top = (len(names) - 1) * step / 2.0 + 16
        bot = -top
        ln.append(_jline(["RECT", ids.next(), -55, top, 35, bot, 0, 0, 0, "st_box", 0]))
        ln.append(_jline(["TEXT", ids.next(), -10, top - 8, 0, title, "st_lbl_sm", 0]))
        pins: List[SymPinDef] = []
        for i, pname in enumerate(names):
            py = (len(names) - 1) * step / 2.0 - i * step
            pins.append(SymPinDef(str(i + 1), pname, 55, py, 20, 180, "BI"))
        for p in pins:
            _add_pin_lines(ln, ids, p, show_name=1, show_num=1)
        syms[key] = SymDef(key, title, 2, pins, (-55, top, 35, bot), ln)

    make_mcu_row("SYM_U1A", "ESP32S3_TopRow", [
        "5V_NC", "GND", "3V3", "G13_TRIG", "G12_AUX",
        "G11_PHOTO", "G10_BTN", "G9_RGB", "G8_BUZ",
    ])
    make_mcu_row("SYM_U1B", "ESP32S3_BotRow", [
        "G43_ECHO", "G44_TACHO", "G1_12V_ADC", "G2_ESC_L", "G3_ESC_R",
        "G4_PITCH", "G5_YAW", "G6_FEED", "G7_ESTOP",
    ])

    # 13. Power & Ground Symbols (symbolType: 18)
    ids = _IdGen()
    ln = list(_std_styles())
    ln.append(_jline(["ATTR", ids.next(), "", "Symbol", "Ground-GND", 0, 0, 0, -30, 0, "st_hide", 0]))
    ln.append(_jline(["ATTR", ids.next(), "", "Global Net Name", "GND", 0, 0, 0, -25, 0, "st_hide", 0]))
    ln.append(_jline(["ATTR", ids.next(), "", "Name", "GND", 0, 0, 0, -24, 0, "st_lbl_sm", 0]))
    _add_pin_lines(ln, ids, SymPinDef("1", "Pin1", 0, 0, 10, 270, "IN"))
    ln.append(_jline(["POLY", ids.next(), [-10, -10, 10, -10], 0, "st_thin", 0]))
    ln.append(_jline(["POLY", ids.next(), [-7, -13, 7, -13], 0, "st_thin", 0]))
    ln.append(_jline(["POLY", ids.next(), [-4, -16, 4, -16], 0, "st_thin", 0]))
    ln.append(_jline(["POLY", ids.next(), [-1, -19, 1, -19], 0, "st_thin", 0]))
    syms["SYM_GND"] = SymDef("SYM_GND", "Ground-GND", 18, [SymPinDef("1", "Pin1", 0, 0, 10, 270, "IN")], (-10, 0, 10, -19), ln)

    ids = _IdGen()
    ln = list(_std_styles())
    ln.append(_jline(["ATTR", ids.next(), "", "Symbol", "Power-VCC", 0, 0, 0, 18, 0, "st_hide", 0]))
    ln.append(_jline(["ATTR", ids.next(), "", "Global Net Name", "", 0, 0, 0, 14, 0, "st_hide", 0]))
    ln.append(_jline(["ATTR", ids.next(), "", "Name", "", 0, 1, 0, 16, 0, "st_lbl_sm", 0]))
    _add_pin_lines(ln, ids, SymPinDef("1", "Pin1", 0, 0, 10, 90, "IN"))
    ln.append(_jline(["POLY", ids.next(), [-7, 10, 7, 10], 0, "st_line", 0]))
    syms["SYM_PWR"] = SymDef("SYM_PWR", "Power-Bar", 18, [SymPinDef("1", "Pin1", 0, 0, 10, 90, "IN")], (-7, 10, 7, 0), ln)

    # 14. A3 Title Block / Sheet Border (symbolType: 20)
    ids = _IdGen()
    ln = list(_std_styles())
    ln.append(_jline(["LINESTYLE", "st_border", "#2B4C7E", 0, "", 2]))
    ln.append(_jline(["LINESTYLE", "st_tbox", "#2B4C7E", 0, "#F8FAFC", 1]))
    ln.append(_jline(["RECT", ids.next(), 20, SHEET_H - 20, SHEET_W - 20, 20, 0, 0, 0, "st_border", 0]))
    ln.append(_jline(["RECT", ids.next(), 30, SHEET_H - 30, SHEET_W - 30, 30, 0, 0, 0, "st_thin", 0]))
    # Bottom-right title block
    ln.append(_jline(["RECT", ids.next(), 1120, 130, SHEET_W - 30, 30, 0, 0, 0, "st_tbox", 0]))
    ln.append(_jline(["POLY", ids.next(), [1120, 90, SHEET_W - 30, 90], 0, "st_thin", 0]))
    ln.append(_jline(["POLY", ids.next(), [1120, 60, SHEET_W - 30, 60], 0, "st_thin", 0]))
    ln.append(_jline(["POLY", ids.next(), [1420, 90, 1420, 30], 0, "st_thin", 0]))
    ln.append(_jline(["TEXT", ids.next(), 1370, 110, 0, "BadEject Carrier v1.0  (ESP32-S3 SuperMini)", "st_title", 0]))
    ln.append(_jline(["TEXT", ids.next(), 1270, 75, 0, "86x62mm | 2-Layer FR4 | Top-Only SMT", "st_lbl_sm", 0]))
    ln.append(_jline(["TEXT", ids.next(), 1520, 75, 0, "Rev: v1.0", "st_lbl_sm", 0]))
    ln.append(_jline(["TEXT", ids.next(), 1270, 45, 0, "Safety: 330R+10k PD | SS34 | HW E-Stop", "st_lbl_sm", 0]))
    ln.append(_jline(["TEXT", ids.next(), 1520, 45, 0, "Sheet 1 / 1 (A3)", "st_lbl_sm", 0]))
    syms["SYM_SHEET_A3"] = SymDef("SYM_SHEET_A3", "Drawing-Symbol_A3", 20, [], (0, SHEET_H, SHEET_W, 0), ln)

    return syms


def _part_symbol_key(part: kc.PartSpec) -> str:
    r = part.ref
    if r == "U1A":
        return "SYM_U1A"
    if r == "U1B":
        return "SYM_U1B"
    if r == "U2":
        return "SYM_AMS1117"
    if r == "D_TVS":
        return "SYM_TVS"
    if r == "D_ISO":
        return "SYM_SCHOTTKY"
    if r == "D_PWR":
        return "SYM_LED"
    if r == "D_RGB":
        return "SYM_WS2812B"
    if r == "Q1":
        return "SYM_NPN"
    if r == "SW_ARM":
        return "SYM_SW_4P"
    if r in ("C_ISO", "C_SRV1"):
        return "SYM_CAP_POL"
    if r.startswith("C_"):
        return "SYM_CAP"
    if r.startswith("R_"):
        return "SYM_RES"
    if r in ("J_12V_IN", "J_BEC_6V"):
        return "SYM_CONN_2P_R"
    if r in ("J_ESTOP", "J_BUZ"):
        return "SYM_CONN_2P_L"
    if r in ("J_ESC_L", "J_ESC_R", "J_PITCH", "J_YAW", "J_FEED", "J_AUX_FEED", "J_PHOTO", "J_TACHO"):
        return "SYM_CONN_3P_L"
    if r == "J_USONIC":
        return "SYM_CONN_4P_L"
    raise KeyError(f"No symbol mapping for part {r}")


# ==============================================================================
# Deterministic 5-Zone Schematic Placement (A3: 1650 x 1170, Y-UP, grid=10)
# ==============================================================================
@dataclass
class SchPlace:
    ref: str
    x: float
    y: float
    rot: float = 0.0
    des_dx: float = 0.0
    des_dy: float = 12.0
    val_dx: float = 0.0
    val_dy: float = -12.0


def build_sch_placements() -> Dict[str, SchPlace]:
    p: Dict[str, SchPlace] = {}

    # Zone 1: 12V Bus Sense & Protection (Top-Left, X: 60..540, Y: 780..1080)
    p["J_12V_IN"] = SchPlace("J_12V_IN", 130, 960, 0, 0, 38, 0, -38)
    p["D_TVS"] = SchPlace("D_TVS", 250, 910, 270, -24, 6, -24, -8)   # K(1) top @ (250,930), A(2) bot @ (250,890)
    p["R_DIV1"] = SchPlace("R_DIV1", 370, 970, 0, 0, 14, 0, -14)     # 1 left @ (350,970), 2 right @ (390,970)
    p["R_DIV2"] = SchPlace("R_DIV2", 420, 900, 270, -22, 6, -22, -8) # 1 top @ (420,920), 2 bot @ (420,880)
    p["C_DIV"] = SchPlace("C_DIV", 490, 900, 270, 22, 6, 22, -8)     # 1 top @ (490,920), 2 bot @ (490,880)

    # Zone 2: 6V UBEC Input, SS34 Brownout Isolation & AMS1117-3.3 LDO (Bot-Left, X: 60..540, Y: 220..730)
    p["J_BEC_6V"] = SchPlace("J_BEC_6V", 120, 560, 0, 0, 34, 0, -34)
    p["C_SRV1"] = SchPlace("C_SRV1", 210, 500, 270, 26, 8, 26, -8)   # 1(+) top @ (210,520), 2(-) bot @ (210,480)
    p["D_ISO"] = SchPlace("D_ISO", 280, 570, 180, 0, 16, 0, -16)     # rot=180: A(2) left @ (260,570), K(1) right @ (300,570)
    p["C_ISO"] = SchPlace("C_ISO", 330, 480, 270, -26, 8, -26, -8)   # 1(+) top @ (330,500), 2(-) bot @ (330,460)
    p["U2"] = SchPlace("U2", 410, 560, 0, 0, 48, 0, 36)              # VIN(3) @(360,570), VOUT(2) @(460,570), TAB(4) @(460,550), GND(1) @(410,520)
    p["C_3V3A"] = SchPlace("C_3V3A", 480, 450, 270, -22, 8, -22, -8) # 1 top @ (480,470), 2 bot @ (480,430)
    p["C_3V3B"] = SchPlace("C_3V3B", 525, 450, 270, 22, 8, 22, -8)   # 1 top @ (525,470), 2 bot @ (525,430)

    # Zone 3: ESP32-S3 SuperMini Core (Center, X: 590..960, Y: 220..1080)
    p["U1A"] = SchPlace("U1A", 700, 880, 0, -10, 114, -10, -114)
    p["U1B"] = SchPlace("U1B", 700, 480, 0, -10, 114, -10, -114)

    # Zone 4: Boot-Safe Actuators & HW E-Stop (Right-Lower, X: 990..1615, Y: 160..685)
    act_rows = [
        ("R_EL_S", "R_EL_PD", "J_ESC_L", 585),
        ("R_ER_S", "R_ER_PD", "J_ESC_R", 500),
        ("R_SP_S", "R_SP_PD", "J_PITCH", 415),
        ("R_SY_S", "R_SY_PD", "J_YAW", 330),
        ("R_SF_S", "R_SF_PD", "J_FEED", 245),
    ]
    for r_ser, r_pd, j_ref, ry in act_rows:
        p[r_ser] = SchPlace(r_ser, 1105, ry, 0, 0, 13, 0, -13)
        p[r_pd] = SchPlace(r_pd, 1185, ry - 30, 270, -24, 6, -24, -8)  # 1 top @(1185, ry-10), 2 bot @(1185, ry-50)
        p[j_ref] = SchPlace(j_ref, 1295, ry + 20, 0, 44, 10, 56, -8)   # labels cleanly to the right of connector

    # E-Stop Sense (right side of Zone 4, X: 1425..1610, Y: 360..580)
    p["R_ESTOP"] = SchPlace("R_ESTOP", 1445, 500, 270, -24, 6, -24, -8) # 1 top (+3V3) @(1445,520), 2 bot @(1445,480)
    p["C_ESTOP"] = SchPlace("C_ESTOP", 1500, 420, 270, -24, 6, -24, -8) # 1 top @(1500,440), 2 bot(GND) @(1500,400)
    p["J_ESTOP"] = SchPlace("J_ESTOP", 1558, 470, 0, 0, 34, -8, -36)    # 1 GND @(1528,480), 2 ESTOP_SENSE @(1528,460)

    # Zone 5A: Status HMI & Buzzer Driver (Upper-Right-Left, X: 990..1285, Y: 710..1110)
    p["R_BTN"] = SchPlace("R_BTN", 1030, 1020, 270, -22, 6, -22, -8)     # 1 +3V3 @(1030,1040), 2 BTN_ARM @(1030,1000)
    p["SW_ARM"] = SchPlace("SW_ARM", 1105, 980, 0, 0, 26, 0, -28)        # 1,2 left(1075,990/970), 3,4 right(1135,990/970)
    p["R_PWR_LED"] = SchPlace("R_PWR_LED", 1192, 1020, 0, 0, 14, 0, -14) # 1 +3V3 @(1172,1020), 2 LED_PWR_A @(1212,1020)
    p["D_PWR"] = SchPlace("D_PWR", 1245, 1020, 0, 0, 20, -6, -15)        # 1 A @(1225,1020), 2 K @(1265,1020)

    p["D_RGB"] = SchPlace("D_RGB", 1105, 875, 0, 0, 28, 0, -28)          # 1 VDD(1055,885), 4 DIN(1055,865), 2 NC(1155,885), 3 GND(1155,865)
    p["R_BUZ"] = SchPlace("R_BUZ", 1045, 765, 180, 0, 13, 0, -14)        # rot=180: 2 BUZZER_MCU left(1025,765), 1 BASE right(1065,765)
    p["Q1"] = SchPlace("Q1", 1110, 765, 0, -16, 18, 28, -12)             # 1 B(1090,765), 3 C(1120,785), 2 E(1120,745)
    p["J_BUZ"] = SchPlace("J_BUZ", 1230, 795, 0, 0, 34, 0, -34)          # 1 VIN_ISO(1200,805), 2 BUZZER_K(1200,785)

    # Zone 5B: Phase-2 DNP Expansion Interfaces (Upper-Right-Right, X: 1300..1615, Y: 710..1110)
    p["J_USONIC"] = SchPlace("J_USONIC", 1375, 1015, 0, 0, 50, 22, -50)  # 1 VIN(1345,1045), 2 TRIG(1345,1025), 3 ECHO5V(1345,1005), 4 GND(1345,985)
    p["R_ECHO1"] = SchPlace("R_ECHO1", 1455, 920, 0, 0, 13, 0, -14)      # 1 3V3(1435,920), 2 5V(1475,920)
    p["R_ECHO2"] = SchPlace("R_ECHO2", 1405, 890, 270, -28, 6, -28, -8)  # 1 3V3(1405,910), 2 GND(1405,870)

    p["J_AUX_FEED"] = SchPlace("J_AUX_FEED", 1565, 1020, 0, 0, 42, -10, -46) # 1 GND(1535,1040), 2 6V(1535,1020), 3 AUX(1535,1000)
    p["J_PHOTO"] = SchPlace("J_PHOTO", 1375, 780, 0, 0, 40, 0, -42)          # 1 +3V3(1345,800), 2 PHOTO(1345,780), 3 GND(1345,760)
    p["R_PHOTO"] = SchPlace("R_PHOTO", 1465, 800, 270, 26, 6, 26, -8)        # 1 +3V3(1465,820), 2 PHOTO(1465,780)
    p["J_TACHO"] = SchPlace("J_TACHO", 1565, 780, 0, 0, 40, -10, -42)        # 1 +3V3(1535,800), 2 TACHO(1535,780), 3 GND(1535,760)

    return p


def _pin_world_sch(sym: SymDef, place: SchPlace, pin_num: str) -> Tuple[float, float]:
    for sp in sym.pins:
        if sp.num == pin_num:
            rx, ry = _rot_pt(sp.x, sp.y, place.rot)
            return (round(place.x + rx, 3), round(place.y + ry, 3))
    raise KeyError(f"Pin {pin_num} missing on {sym.key} for {place.ref}")


# ==============================================================================
# EasyEDA Pro Footprint Generator (.efoo, unit = 1 mil, Y-UP)
# ==============================================================================
def build_footprint_doc(part: kc.PartSpec, fp_title: str) -> Tuple[str, Dict[str, str]]:
    """Return (.efoo JSONL text, pad_num -> pad_eid mapping)."""
    lines = [
        _jline(["DOCTYPE", "FOOTPRINT", "1.8"]),
        _jline(["LAYER", 1, "TOP", "Top Layer", 3, "#FF0000", 1, "#7F0000", 1]),
        _jline(["LAYER", 2, "BOTTOM", "Bottom Layer", 3, "#0000FF", 1, "#00007F", 1]),
        _jline(["LAYER", 3, "TOP_SILK", "Top Silkscreen Layer", 3, "#FFCC00", 1, "#7F6600", 1]),
        _jline(["LAYER", 4, "BOT_SILK", "Bottom Silkscreen Layer", 3, "#66CC33", 1, "#336619", 1]),
        _jline(["LAYER", 7, "TOP_PASTE_MASK", "Top Paste Mask Layer", 3, "#808080", 1, "#404040", 1]),
        _jline(["LAYER", 8, "BOT_PASTE_MASK", "Bottom Paste Mask Layer", 3, "#800000", 1, "#400000", 1]),
        _jline(["LAYER", 5, "TOP_SOLDER_MASK", "Top Solder Mask Layer", 3, "#800080", 1, "#400040", 1]),
        _jline(["LAYER", 6, "BOT_SOLDER_MASK", "Bottom Solder Mask Layer", 3, "#AA00FF", 1, "#55007F", 1]),
        _jline(["LAYER", 13, "DOCUMENT", "Document Layer", 3, "#FFFFFF", 1, "#7F7F7F", 1]),
        _jline(["LAYER", 11, "OUTLINE", "Board Outline Layer", 3, "#FF00FF", 1, "#7F007F", 1]),
        _jline(["LAYER", 12, "MULTI", "Multi-Layer", 3, "#C0C0C0", 1, "#606060", 1]),
        _jline(["LAYER", 9, "TOP_ASSEMBLY", "Top Assembly Layer", 3, "#33CC99", 1, "#19664C", 1]),
        _jline(["LAYER", 10, "BOT_ASSEMBLY", "Bottom Assembly Layer", 3, "#5555FF", 1, "#2A2A7F", 1]),
        _jline(["LAYER", 14, "MECHANICAL", "Mechanical Layer", 3, "#F022F0", 1, "#781178", 1]),
        _jline(["LAYER", 52, "COMPONENT_MODEL", "Component Model Layer", 3, "#FFFFFF", 1, "#7F7F7F", 1]),
        _jline(["LAYER", 48, "COMPONENT_SHAPE", "Component Shape Layer", 3, "#00CCCC", 1, "#006666", 1]),
        _jline(["LAYER", 51, "PIN_FLOATING", "Pin Floating Layer", 3, "#FF99FF", 1, "#7F4C7F", 1]),
        _jline(["LAYER", 49, "COMPONENT_MARKING", "Component Marking Layer", 3, "#66FFCC", 1, "#337F66", 1]),
        _jline(["LAYER", 50, "PIN_SOLDERING", "Pin Soldering Layer", 3, "#CC9999", 1, "#664C4C", 1]),
        _jline(["ACTIVE_LAYER", 1]),
        _jline(["ACTIVE_LAYER", 1]),
        _jline([]),
    ]

    ids = _IdGen()
    cw = part.courtyard[0] * MM_TO_MIL / 2.0
    ch = part.courtyard[1] * MM_TO_MIL / 2.0

    # Courtyard outline on layer 48 (COMPONENT_SHAPE)
    lines.append(_jline(["POLY", ids.next(), 0, "", 48, 2, [-cw, -ch, "L", cw, -ch, cw, ch, -cw, ch, -cw, -ch], 0]))

    # Silkscreen outline on layer 3 (TOP_SILK) slightly inside courtyard
    sw = max(10.0, cw - 4.0)
    sh = max(10.0, ch - 4.0)
    lines.append(_jline(["POLY", ids.next(), 0, "", 3, 6, [-sw, -sh, "L", sw, -sh, sw, sh, -sw, sh, -sw, -sh], 0]))

    # Pin 1 marker dot on layer 3
    if part.pads:
        p1 = part.pads[0]
        m1x = round(p1.lx * MM_TO_MIL, 3)
        m1y = round(-p1.ly * MM_TO_MIL + (p1.h * MM_TO_MIL / 2.0 + 12.0), 3)
        lines.append(_jline(["FILL", ids.next(), 0, "", 3, 0.2, 0, [["CIRCLE", m1x, m1y, 5.0]], 0]))

    pad_eid_map: Dict[str, str] = {}
    for pad in part.pads:
        peid = ids.next()
        pad_eid_map[pad.num] = peid
        px = round(pad.lx * MM_TO_MIL, 3)
        py = round(-pad.ly * MM_TO_MIL, 3)
        pw = round(pad.w * MM_TO_MIL, 3)
        ph = round(pad.h * MM_TO_MIL, 3)
        shape = ["RECT", pw, ph, 0]
        lines.append(_jline([
            "PAD", peid, 0, "", 1, pad.num, px, py, 0,
            None, shape, [], 0, 0, 0, 1, 0,
            None, None, None, None, 0,
        ]))

    lines.append(_jline(["ATTR", ids.next(), 0, "", 3, None, None, "Footprint", fp_title, 0, 0, "default", 45, 6, 0, 0, 3, 0, 0, 0, 0, 0]))
    lines.append(_jline(["ATTR", ids.next(), 0, "", 3, None, None, "Designator", "U?", 0, 0, "default", 45, 6, 0, 0, 3, 0, 0, 0, 0, 0]))
    lines.append(_jline(["CANVAS", 0, 0, "mm", 10, 10, 0.03937, 0.03937]))
    return "\n".join(lines) + "\n", pad_eid_map


# ==============================================================================
# Build EasyEDA Pro Schematic (.esch) & Wire Graph
# ==============================================================================
def build_pro_schematic(
    parts: List[kc.PartSpec],
    syms: Dict[str, SymDef],
    places: Dict[str, SchPlace],
    sym_uuids: Dict[str, str],
    dev_uuids: Dict[str, str],
    sheet_dev_uuid: str,
    unique_ids: Dict[str, str],
) -> Tuple[str, List[Dict[str, object]], List[Dict[str, object]]]:
    """Emit 1.esch JSONL plus reusable structured lists for Standard Edition SCH export."""
    ids = _IdGen()
    lines: List[str] = [
        _jline(["DOCTYPE", "SCH", "1.1"]),
        _jline(["HEAD", {"originX": 0, "originY": 0, "version": "2", "maxId": 5000}]),
        # Styles
        _jline(["FONTSTYLE", "st_def", "#000080", None, "Arial", 7, 0, 0, 0, 0, 1, 0]),
        _jline(["FONTSTYLE", "st_des", "#800000", None, "Arial", 8, 0, 1, 0, 0, 1, 1]),
        _jline(["FONTSTYLE", "st_val", "#005500", None, "Arial", 7, 0, 0, 0, 0, 1, 1]),
        _jline(["FONTSTYLE", "st_net", "#CC0000", None, "Arial", 7, 0, 1, 0, 0, 2, 0]),
        _jline(["FONTSTYLE", "st_zone", "#1E3A8A", None, "Arial", 11, 0, 1, 0, 0, 0, 0]),
        _jline(["FONTSTYLE", "st_note", "#475569", None, "Arial", 7, 0, 0, 0, 0, 0, 0]),
        _jline(["FONTSTYLE", "st_hide", None, None, None, 6, 0, 0, 0, 0, 1, 1]),
        _jline(["LINESTYLE", "st_wire", "#008800", 0, "", 1]),
        _jline(["LINESTYLE", "st_zone", "#94A3B8", 1, "", 1]),
        _jline(["LINESTYLE", "st_dnp", "#DC2626", 1, "", 1]),
    ]

    # Sheet frame component
    f_cid = ids.next()
    lines.append(_jline(["COMPONENT", f_cid, "", 0, 0, 0, 0, {}, 0]))
    lines.append(_jline(["ATTR", ids.next(), f_cid, "Symbol", sym_uuids["SYM_SHEET_A3"], 0, 0, None, None, 0, "st_hide", 0]))
    lines.append(_jline(["ATTR", ids.next(), f_cid, "Device", sheet_dev_uuid, 0, 0, None, None, 0, "st_hide", 0]))
    lines.append(_jline(["ATTR", ids.next(), f_cid, "@Project Name", "BadEject_Carrier_v1", 0, 0, None, None, 0, "st_hide", 0]))
    lines.append(_jline(["ATTR", ids.next(), f_cid, "@Schematic Name", "Schematic1", 0, 0, None, None, 0, "st_hide", 0]))
    lines.append(_jline(["ATTR", ids.next(), f_cid, "@Page Name", "P1", 0, 0, None, None, 0, "st_hide", 0]))

    # 5 Functional Zone Frames
    zones = [
        (55, 1110, 555, 780, "1. 12V Bus Sense & TVS Protection", "st_zone", False),
        (55, 740, 555, 220, "2. 6V UBEC, SS34 Isolation & AMS1117-3.3", "st_zone", False),
        (580, 1110, 965, 220, "3. ESP32-S3 SuperMini Core", "st_zone", False),
        (990, 685, 1615, 160, "4. Boot-Safe Actuators (330R + 10k PD) & HW E-Stop", "st_zone", False),
        (990, 1110, 1285, 710, "5A. Status HMI & Active Buzzer", "st_zone", False),
        (1300, 1110, 1615, 710, "5B. Phase-2 DNP Expansion", "st_dnp", True),
    ]
    for x1, y1, x2, y2, label, ls, is_dnp in zones:
        lines.append(_jline(["RECT", ids.next(), x1, y1, x2, y2, 4, 4, 0, ls, 0]))
        lines.append(_jline(["TEXT", ids.next(), x1 + 10, y1 - 8, 0, label, "st_zone", 0]))

    # Records for Standard Edition export
    std_comps: List[Dict[str, object]] = []
    std_wires: List[Dict[str, object]] = []

    def add_pwr_flag(net: str, x: float, y: float, rot: float = 0.0) -> None:
        cid = ids.next()
        is_gnd = (net == "GND")
        skey = "SYM_GND" if is_gnd else "SYM_PWR"
        lines.append(_jline(["COMPONENT", cid, "", x, y, rot, 0, {}, 0]))
        lines.append(_jline(["ATTR", ids.next(), cid, "Symbol", sym_uuids[skey], 0, 0, None, None, 0, "st_hide", 0]))
        lines.append(_jline(["ATTR", ids.next(), cid, "Global Net Name", net, 0, 0, x, y, 0, "st_hide", 0]))
        tx, ty = x, (y - 24 if is_gnd else y + 14)
        if rot == 180 and not is_gnd:
            ty = y - 14
        lines.append(_jline(["ATTR", ids.next(), cid, "Name", net, 0, 1 if not is_gnd else 0, tx, ty, 0, "st_net", 0]))
        std_wires.append({"type": "flag", "net": net, "x": x, "y": y, "rot": rot})

    def add_wire(pts: Sequence[Tuple[float, float]], net: str, show_label: bool = True, lx: Optional[float] = None, ly: Optional[float] = None) -> None:
        flat: List[float] = []
        for wx, wy in pts:
            flat.extend([round(wx, 3), round(wy, 3)])
        wid = ids.next()
        lines.append(_jline(["WIRE", wid, [flat], "st_wire", 0]))
        if lx is None or ly is None:
            lx = (pts[0][0] + pts[-1][0]) / 2.0
            ly = (pts[0][1] + pts[-1][1]) / 2.0 + 3
        lines.append(_jline(["ATTR", ids.next(), wid, "NET", net, 0, 1 if show_label else 0, round(lx, 2), round(ly, 2), 0, "st_net", 0]))
        std_wires.append({"type": "wire", "net": net, "pts": list(pts), "show_label": show_label, "lx": lx, "ly": ly})

    # Place all 47 real components
    part_map = {pt.ref: pt for pt in parts}
    def pp(ref: str, pin_num: str) -> Tuple[float, float]:
        return _pin_world_sch(syms[_part_symbol_key(part_map[ref])], places[ref], pin_num)

    for pt in parts:
        pl = places[pt.ref]
        skey = _part_symbol_key(pt)
        sym = syms[skey]
        cid = ids.next()
        uid = unique_ids[pt.ref]
        lines.append(_jline(["COMPONENT", cid, f"{sym.title}.1", pl.x, pl.y, pl.rot, 0, {}, 0]))
        lines.append(_jline(["ATTR", ids.next(), cid, "Symbol", sym_uuids[skey], 0, 0, None, None, 0, "st_hide", 0]))
        lines.append(_jline(["ATTR", ids.next(), cid, "Designator", pt.ref, 0, 1, pl.x + pl.des_dx, pl.y + pl.des_dy, 0, "st_des", 0]))
        lines.append(_jline(["ATTR", ids.next(), cid, "Name", pt.value, 0, 1, pl.x + pl.val_dx, pl.y + pl.val_dy, 0, "st_val", 0]))
        lines.append(_jline(["ATTR", ids.next(), cid, "Device", dev_uuids[pt.ref], 0, 0, None, None, 0, "st_hide", 0]))
        lines.append(_jline(["ATTR", ids.next(), cid, "Unique ID", uid, 0, 0, None, None, 0, "st_hide", 0]))
        lines.append(_jline(["ATTR", ids.next(), cid, "Channel ID", f"$1{cid}", 0, 0, None, None, 0, "st_hide", 0]))
        std_comps.append({
            "ref": pt.ref, "value": pt.value, "package": _fp_title(pt), "lcsc": pt.lcsc,
            "x": pl.x, "y": pl.y, "rot": pl.rot, "sym": sym, "uid": uid,
            "populate": pt.populate,
        })

    # ---- Zone 1 Wiring: 12V Sense ----
    p_j12_1, p_j12_2 = pp("J_12V_IN", "1"), pp("J_12V_IN", "2")
    p_tvs_1, p_tvs_2 = pp("D_TVS", "1"), pp("D_TVS", "2")
    p_rd1_1, p_rd1_2 = pp("R_DIV1", "1"), pp("R_DIV1", "2")
    p_rd2_1, p_rd2_2 = pp("R_DIV2", "1"), pp("R_DIV2", "2")
    p_cdv_1, p_cdv_2 = pp("C_DIV", "1"), pp("C_DIV", "2")

    add_wire([p_j12_1, (p_tvs_1[0], p_j12_1[1]), p_tvs_1], "V12_SENSE", False)
    add_wire([(p_tvs_1[0], p_j12_1[1]), (p_rd1_1[0], p_j12_1[1]), p_rd1_1], "V12_SENSE", False)
    add_pwr_flag("V12_SENSE", 250, 995, 0)
    add_wire([(250, p_j12_1[1]), (250, 995)], "V12_SENSE", False)

    add_wire([p_j12_2, (190, p_j12_2[1]), (190, 860), (p_tvs_2[0], 860), p_tvs_2], "GND", False)
    add_pwr_flag("GND", p_tvs_2[0], 860, 0)

    add_wire([p_rd1_2, (p_rd2_1[0], p_rd1_2[1]), p_rd2_1], "VBUS_12V_ADC", True, 445, 978)
    add_wire([(p_rd2_1[0], p_rd1_2[1]), (p_cdv_1[0], p_rd1_2[1]), p_cdv_1], "VBUS_12V_ADC", False)
    add_wire([p_rd2_2, (p_rd2_2[0], 850)], "GND", False)
    add_pwr_flag("GND", p_rd2_2[0], 850, 0)
    add_wire([p_cdv_2, (p_cdv_2[0], 850)], "GND", False)
    add_pwr_flag("GND", p_cdv_2[0], 850, 0)

    # ---- Zone 2 Wiring: 6V UBEC -> SS34 -> VIN_ISO -> AMS1117-3.3 -> +3V3 ----
    p_jb1, p_jb2 = pp("J_BEC_6V", "1"), pp("J_BEC_6V", "2")
    p_cs1, p_cs2 = pp("C_SRV1", "1"), pp("C_SRV1", "2")
    p_di_k, p_di_a = pp("D_ISO", "1"), pp("D_ISO", "2")
    p_ci1, p_ci2 = pp("C_ISO", "1"), pp("C_ISO", "2")
    p_u2_in, p_u2_o2, p_u2_o4, p_u2_g = pp("U2", "3"), pp("U2", "2"), pp("U2", "4"), pp("U2", "1")
    p_c3a1, p_c3a2 = pp("C_3V3A", "1"), pp("C_3V3A", "2")
    p_c3b1, p_c3b2 = pp("C_3V3B", "1"), pp("C_3V3B", "2")

    add_wire([p_jb1, (p_cs1[0], p_jb1[1]), p_cs1], "SERVO_6V", False)
    add_wire([(p_cs1[0], p_jb1[1]), p_di_a], "SERVO_6V", False)
    add_pwr_flag("SERVO_6V", 210, 610, 0)
    add_wire([(210, p_jb1[1]), (210, 610)], "SERVO_6V", False)
    add_wire([p_jb2, (175, p_jb2[1]), (175, 440), (p_cs2[0], 440), p_cs2], "GND", False)
    add_pwr_flag("GND", p_cs2[0], 440, 0)

    add_wire([p_di_k, (p_ci1[0], p_di_k[1]), p_u2_in], "VIN_ISO", False)
    add_wire([(p_ci1[0], p_di_k[1]), p_ci1], "VIN_ISO", False)
    add_pwr_flag("VIN_ISO", 330, 610, 0)
    add_wire([(330, p_di_k[1]), (330, 610)], "VIN_ISO", False)
    add_wire([p_ci2, (p_ci2[0], 420)], "GND", False)
    add_pwr_flag("GND", p_ci2[0], 420, 0)

    add_wire([p_u2_g, (p_u2_g[0], 420)], "GND", False)
    add_pwr_flag("GND", p_u2_g[0], 420, 0)

    add_wire([p_u2_o2, (480, p_u2_o2[1]), p_c3a1], "+3V3", False)
    add_wire([(480, p_u2_o2[1]), (525, p_u2_o2[1]), p_c3b1], "+3V3", False)
    add_wire([p_u2_o4, (480, p_u2_o4[1]), (480, p_u2_o2[1])], "+3V3", False)
    add_pwr_flag("+3V3", 500, 610, 0)
    add_wire([(500, p_u2_o2[1]), (500, 610)], "+3V3", False)
    add_wire([p_c3a2, (p_c3a2[0], 390)], "GND", False)
    add_pwr_flag("GND", p_c3a2[0], 390, 0)
    add_wire([p_c3b2, (p_c3b2[0], 390)], "GND", False)
    add_pwr_flag("GND", p_c3b2[0], 390, 0)

    # ---- Zone 3 Wiring: ESP32-S3 SuperMini Core (U1A & U1B) ----
    for ref in ("U1A", "U1B"):
        pt = part_map[ref]
        for pad in pt.pads:
            px, py = pp(ref, pad.num)
            if not pad.net:
                lines.append(_jline(["TEXT", ids.next(), px + 16, py, 0, "NC", "st_note", 0]))
                continue
            end_x = px + 125
            add_wire([(px, py), (end_x, py)], pad.net, pad.net != "+3V3", px + 60, py + 4)
            if pad.net == "GND":
                add_pwr_flag("GND", end_x, py, 0)
            elif pad.net == "+3V3":
                add_pwr_flag("+3V3", end_x, py + 10, 0)
                add_wire([(end_x, py), (end_x, py + 10)], "+3V3", False)

    # ---- Zone 4 Wiring: 5x Boot-Safe Actuators + E-Stop ----
    act_meta = [
        ("R_EL_S", "R_EL_PD", "J_ESC_L", "ESC_L_MCU", "ESC_L_OUT", False),
        ("R_ER_S", "R_ER_PD", "J_ESC_R", "ESC_R_MCU", "ESC_R_OUT", False),
        ("R_SP_S", "R_SP_PD", "J_PITCH", "SRV_PITCH_MCU", "SRV_PITCH_OUT", True),
        ("R_SY_S", "R_SY_PD", "J_YAW", "SRV_YAW_MCU", "SRV_YAW_OUT", True),
        ("R_SF_S", "R_SF_PD", "J_FEED", "SRV_FEED_MCU", "SRV_FEED_OUT", True),
    ]
    for r_ser, r_pd, j_ref, mcu_net, out_net, has_6v in act_meta:
        rs1, rs2 = pp(r_ser, "1"), pp(r_ser, "2")
        rp1, rp2 = pp(r_pd, "1"), pp(r_pd, "2")
        j1, j2, j3 = pp(j_ref, "1"), pp(j_ref, "2"), pp(j_ref, "3")
        add_wire([(rs1[0] - 80, rs1[1]), rs1], mcu_net, True, rs1[0] - 42, rs1[1] + 5)
        add_wire([rs2, (rp1[0], rs2[1]), rp1], out_net, True, rp1[0] + 35, rs2[1] - 11)
        add_wire([(rp1[0], rs2[1]), j3], out_net, False)
        add_wire([rp2, (rp2[0], rp2[1] - 8)], "GND", False)
        add_pwr_flag("GND", rp2[0], rp2[1] - 8, 0)
        add_wire([j1, (j1[0] - 25, j1[1])], "GND", False)
        add_pwr_flag("GND", j1[0] - 25, j1[1], 0)
        if has_6v:
            add_wire([j2, (j2[0] - 32, j2[1])], "SERVO_6V", False)
            add_pwr_flag("SERVO_6V", j2[0] - 32, j2[1] + 8, 0)
            add_wire([(j2[0] - 32, j2[1]), (j2[0] - 32, j2[1] + 8)], "SERVO_6V", False)
        else:
            lines.append(_jline(["TEXT", ids.next(), j2[0] - 16, j2[1], 0, "NC", "st_note", 0]))

    # E-Stop Sense
    re1, re2 = pp("R_ESTOP", "1"), pp("R_ESTOP", "2")
    ce1, ce2 = pp("C_ESTOP", "1"), pp("C_ESTOP", "2")
    je1, je2 = pp("J_ESTOP", "1"), pp("J_ESTOP", "2")
    add_pwr_flag("+3V3", re1[0], re1[1] + 15, 0)
    add_wire([re1, (re1[0], re1[1] + 15)], "+3V3", False)
    add_wire([re2, (re2[0], je2[1]), (ce1[0], je2[1]), ce1], "ESTOP_SENSE", True, 1480, je2[1] + 6)
    add_wire([(ce1[0], je2[1]), je2], "ESTOP_SENSE", False)
    add_wire([ce2, (ce2[0], ce2[1] - 15)], "GND", False)
    add_pwr_flag("GND", ce2[0], ce2[1] - 15, 0)
    add_wire([je1, (je1[0] - 25, je1[1])], "GND", False)
    add_pwr_flag("GND", je1[0] - 25, je1[1], 0)

    # ---- Zone 5A Wiring: Status HMI & Buzzer ----
    rb1, rb2 = pp("R_BTN", "1"), pp("R_BTN", "2")
    sw1, sw2, sw3, sw4 = pp("SW_ARM", "1"), pp("SW_ARM", "2"), pp("SW_ARM", "3"), pp("SW_ARM", "4")
    add_pwr_flag("+3V3", rb1[0], rb1[1] + 15, 0)
    add_wire([rb1, (rb1[0], rb1[1] + 15)], "+3V3", False)
    add_wire([rb2, (rb2[0], sw1[1]), sw1], "BTN_ARM", True, 1052, sw1[1] + 6)
    add_wire([sw1, sw2], "BTN_ARM", False)
    add_wire([sw3, sw4, (sw4[0] + 15, sw4[1])], "GND", False)
    add_pwr_flag("GND", sw4[0] + 15, sw4[1], 0)

    rp1, rp2 = pp("R_PWR_LED", "1"), pp("R_PWR_LED", "2")
    dp1, dp2 = pp("D_PWR", "1"), pp("D_PWR", "2")
    add_pwr_flag("+3V3", rp1[0] - 10, rp1[1] + 15, 0)
    add_wire([(rp1[0] - 10, rp1[1] + 15), (rp1[0] - 10, rp1[1]), rp1], "+3V3", False)
    add_wire([rp2, dp1], "LED_PWR_A", False)
    add_wire([dp2, (dp2[0], 985)], "GND", False)
    add_pwr_flag("GND", dp2[0], 985, 0)

    rg1, rg2, rg3, rg4 = pp("D_RGB", "1"), pp("D_RGB", "2"), pp("D_RGB", "3"), pp("D_RGB", "4")
    add_wire([rg1, (rg1[0] - 25, rg1[1])], "VIN_ISO", False)
    add_pwr_flag("VIN_ISO", rg1[0] - 25, rg1[1] + 10, 0)
    add_wire([(rg1[0] - 25, rg1[1]), (rg1[0] - 25, rg1[1] + 10)], "VIN_ISO", False)
    add_wire([rg4, (rg4[0] - 35, rg4[1])], "LED_RGB_DIN", True, rg4[0] - 22, rg4[1] - 12)
    lines.append(_jline(["TEXT", ids.next(), rg2[0] + 12, rg2[1], 0, "NC", "st_note", 0]))
    add_wire([rg3, (rg3[0] + 20, rg3[1])], "GND", False)
    add_pwr_flag("GND", rg3[0] + 20, rg3[1], 0)

    rbz2, rbz1 = pp("R_BUZ", "2"), pp("R_BUZ", "1")
    q1b, q1e, q1c = pp("Q1", "1"), pp("Q1", "2"), pp("Q1", "3")
    jbz1, jbz2 = pp("J_BUZ", "1"), pp("J_BUZ", "2")
    add_wire([(rbz2[0] - 20, rbz2[1]), rbz2], "BUZZER_MCU", True, rbz2[0] - 2, rbz2[1] + 24)
    add_wire([rbz1, q1b], "BUZZER_BASE", False)
    add_wire([q1e, (q1e[0], q1e[1] - 12)], "GND", False)
    add_pwr_flag("GND", q1e[0], q1e[1] - 12, 0)
    add_wire([q1c, jbz2], "BUZZER_K", True, 1160, jbz2[1] - 11)
    add_wire([jbz1, (jbz1[0] - 30, jbz1[1])], "VIN_ISO", False)
    add_pwr_flag("VIN_ISO", jbz1[0] - 30, jbz1[1] + 10, 0)
    add_wire([(jbz1[0] - 30, jbz1[1]), (jbz1[0] - 30, jbz1[1] + 10)], "VIN_ISO", False)

    # ---- Zone 5B Wiring: Phase-2 DNP Expansion ----
    ju1, ju2, ju3, ju4 = pp("J_USONIC", "1"), pp("J_USONIC", "2"), pp("J_USONIC", "3"), pp("J_USONIC", "4")
    rec1_1, rec1_2 = pp("R_ECHO1", "1"), pp("R_ECHO1", "2")
    rec2_1, rec2_2 = pp("R_ECHO2", "1"), pp("R_ECHO2", "2")
    add_wire([ju1, (ju1[0] - 25, ju1[1])], "VIN_ISO", False)
    add_pwr_flag("VIN_ISO", ju1[0] - 25, ju1[1] + 10, 0)
    add_wire([(ju1[0] - 25, ju1[1]), (ju1[0] - 25, ju1[1] + 10)], "VIN_ISO", False)
    add_wire([ju2, (ju2[0] - 30, ju2[1])], "USONIC_TRIG", True, ju2[0] - 10, ju2[1] - 11)
    add_wire([ju3, (1314, ju3[1]), (1314, 945), (1488, 945), (1488, rec1_2[1]), rec1_2], "USONIC_ECHO_5V", False)
    add_wire([ju4, (ju4[0] - 15, ju4[1])], "GND", False)
    add_pwr_flag("GND", ju4[0] - 15, ju4[1], 0)
    add_wire([rec1_1, (rec2_1[0], rec1_1[1]), rec2_1], "USONIC_ECHO_3V3", True, 1368, 926)
    add_wire([rec2_2, (rec2_2[0], 862)], "GND", False)
    add_pwr_flag("GND", rec2_2[0], 862, 0)

    ja1, ja2, ja3 = pp("J_AUX_FEED", "1"), pp("J_AUX_FEED", "2"), pp("J_AUX_FEED", "3")
    add_wire([ja1, (ja1[0] - 18, ja1[1])], "GND", False)
    add_pwr_flag("GND", ja1[0] - 18, ja1[1], 0)
    add_wire([ja2, (ja2[0] - 25, ja2[1])], "SERVO_6V", False)
    add_pwr_flag("SERVO_6V", ja2[0] - 25, ja2[1] + 8, 0)
    add_wire([(ja2[0] - 25, ja2[1]), (ja2[0] - 25, ja2[1] + 8)], "SERVO_6V", False)
    add_wire([ja3, (ja3[0] - 28, ja3[1])], "SRV_AUX_FEED", True, ja3[0] - 18, ja3[1] - 11)

    jph1, jph2, jph3 = pp("J_PHOTO", "1"), pp("J_PHOTO", "2"), pp("J_PHOTO", "3")
    rph1, rph2 = pp("R_PHOTO", "1"), pp("R_PHOTO", "2")
    add_wire([jph1, (jph1[0] - 25, jph1[1])], "+3V3", False)
    add_pwr_flag("+3V3", jph1[0] - 25, jph1[1] + 10, 0)
    add_wire([(jph1[0] - 25, jph1[1]), (jph1[0] - 25, jph1[1] + 10)], "+3V3", False)
    add_wire([jph2, (jph2[0] - 30, jph2[1])], "PHOTO_GATE", True, jph2[0] - 12, jph2[1] - 11)
    add_wire([rph2, (rph2[0], jph2[1]), (1425, jph2[1])], "PHOTO_GATE", False)
    add_pwr_flag("+3V3", rph1[0], rph1[1] + 12, 0)
    add_wire([rph1, (rph1[0], rph1[1] + 12)], "+3V3", False)
    add_wire([jph3, (jph3[0] - 18, jph3[1])], "GND", False)
    add_pwr_flag("GND", jph3[0] - 18, jph3[1], 0)

    jta1, jta2, jta3 = pp("J_TACHO", "1"), pp("J_TACHO", "2"), pp("J_TACHO", "3")
    add_wire([jta1, (jta1[0] - 20, jta1[1])], "+3V3", False)
    add_pwr_flag("+3V3", jta1[0] - 20, jta1[1] + 10, 0)
    add_wire([(jta1[0] - 20, jta1[1]), (jta1[0] - 20, jta1[1] + 10)], "+3V3", False)
    add_wire([jta2, (jta2[0] - 30, jta2[1])], "RPM_TACHO", True, jta2[0] - 16, jta2[1] - 11)
    add_wire([jta3, (jta3[0] - 18, jta3[1])], "GND", False)
    add_pwr_flag("GND", jta3[0] - 18, jta3[1], 0)

    return "\n".join(lines) + "\n", std_comps, std_wires


# ==============================================================================
# Build EasyEDA Pro PCB (.epcb, unit = 1 mil, Y-UP)
# ==============================================================================
def _pcb_header_lines() -> List[str]:
    lines = [
        _jline(["DOCTYPE", "PCB", "1.8"]),
        _jline(["HEAD", {"editorVersion": "2.2.48.10", "importFlag": 0}]),
        _jline(["CANVAS", 0, 0, "mm", 10, 10, 5, 5, 1, 1, 2, 0, 5]),
        _jline(["LAYER", 1, "TOP", "Top Layer", 3, "#ff0000", 1, "#7f0000", 0.5]),
        _jline(["LAYER", 2, "BOTTOM", "Bottom Layer", 3, "#0000ff", 1, "#00007f", 0.5]),
        _jline(["LAYER", 3, "TOP_SILK", "Top Silkscreen Layer", 3, "#ffcc00", 1, "#7f6600", 0.5]),
        _jline(["LAYER", 4, "BOT_SILK", "Bottom Silkscreen Layer", 3, "#66cc33", 1, "#336619", 0.5]),
        _jline(["LAYER", 5, "TOP_SOLDER_MASK", "Top Solder Mask Layer", 3, "#800080", 0.7, "#400040", 0.5]),
        _jline(["LAYER", 6, "BOT_SOLDER_MASK", "Bottom Solder Mask Layer", 3, "#aa00ff", 0.7, "#55007f", 0.5]),
        _jline(["LAYER", 7, "TOP_PASTE_MASK", "Top Paste Mask Layer", 3, "#808080", 1, "#404040", 0.5]),
        _jline(["LAYER", 8, "BOT_PASTE_MASK", "Bottom Paste Mask Layer", 3, "#800000", 1, "#400000", 0.5]),
        _jline(["LAYER", 9, "TOP_ASSEMBLY", "Top Assembly Layer", 3, "#33cc99", 1, "#19664c", 0.5]),
        _jline(["LAYER", 10, "BOT_ASSEMBLY", "Bottom Assembly Layer", 3, "#5555ff", 1, "#2a2a7f", 0.5]),
        _jline(["LAYER", 11, "OUTLINE", "Board Outline Layer", 3, "#ff00ff", 1, "#7f007f", 0.5]),
        _jline(["LAYER", 12, "MULTI", "Multi-Layer", 3, "#c0c0c0", 1, "#606060", 0.5]),
        _jline(["LAYER", 13, "DOCUMENT", "Document Layer", 3, "#ffffff", 1, "#7f7f7f", 0.5]),
        _jline(["LAYER", 14, "MECHANICAL", "Mechanical Layer", 3, "#f022f0", 1, "#781178", 0.5]),
        _jline(["LAYER", 47, "HOLE", "Hole Layer", 3, "#222222", 1, "#111111", 0.5]),
        _jline(["LAYER", 48, "COMPONENT_SHAPE", "Component Shape Layer", 1, "#00cccc", 1, "#006666", 0.5]),
        _jline(["LAYER", 49, "COMPONENT_MARKING", "Component Marking Layer", 1, "#66ffcc", 1, "#337f66", 0.5]),
        _jline(["LAYER", 50, "PIN_SOLDERING", "Pin Soldering Layer", 1, "#cc9999", 1, "#664c4c", 0.5]),
        _jline(["LAYER", 51, "PIN_FLOATING", "Pin Floating Layer", 1, "#ff99ff", 1, "#7f4c7f", 0.5]),
        _jline(["LAYER", 52, "COMPONENT_MODEL", "Component Model Layer", 0, "#ffffff", 1, "#7f7f7f", 0.5]),
        _jline(["LAYER", 56, "DRILL_DRAWING", "Drill Drawing Layer", 3, "#008080", 1, "#004040", 0.5]),
        _jline(["LAYER", 57, "OTHER", "Ratline Layer", 7, "#6464ff", 1, "#32327f", 0.5]),
        _jline(["LAYER", 361, "SUBSTRATE", "Dielectric1", 0, "#000000", 1, "#000000", 0.5]),
        _jline(["LAYER_PHYS", 3, None, 0, None, None, 1]),
        _jline(["LAYER_PHYS", 7, None, 0, None, None, 1]),
        _jline(["LAYER_PHYS", 5, "", 0.394, 3.3, 0.02, 1]),
        _jline(["LAYER_PHYS", 1, None, 1.379, None, None, 1]),
        _jline(["LAYER_PHYS", 361, "FR4", 59.449, 4.5, 0, 1]),
        _jline(["LAYER_PHYS", 2, None, 1.378, None, None, 1]),
        _jline(["LAYER_PHYS", 6, "", 0.394, 3.3, 0.02, 1]),
        _jline(["LAYER_PHYS", 8, None, 0, None, None, 1]),
        _jline(["LAYER_PHYS", 4, None, 0, None, None, 1]),
        _jline(["ACTIVE_LAYER", 1]),
    ]
    for net in kc.NETS:
        if net:
            lines.append(_jline(["NET", net, None, None, 1, None, 0, None]))

    lines.extend([
        _jline(["RULE_TEMPLATE", "JLCPCB Capability(Two Layers Board)"]),
        _jline(["RULE", "1", "copperThickness1oz", 1, ["mm", [[4.0157], [5.5, 5.5], [5.5, 5.5, 5.5], [5.5, 5.5, 5.5, 5.5], [11.811, 5.5, 5.5, 5.5, 5.5], [5.5, 5.5, 5.5, 5.5, 11.811, 5.5], [5.5, 5.5, 5.5, 5.5, 5.5, 5.5, 5.5], [5.5, 5.5, 5.5, 5.5, 5.5, 5.5, 5.5, 5.5], [11.811, 11.811, 11.811, 11.811, 11.811, 11.811, 11.811, 11.811], [6.9, 6.9, 6.9, 6.9, 6.9, 6.9, 6.9, 6.9, 6.9]]]]),
        _jline(["RULE", "2", "otherClearance", 1, ["mm", 0, 0, 11.811]]),
        _jline(["RULE", "3", "copperThickness1oz", 1, ["mm", 5, 10, 100]]),
        _jline(["RULE", "4", "blindVia", 1, []]),
        _jline(["RULE", "5", "viaSize", 1, ["mm", 9.8425, 12.0079, 196.8504, 5.9055, 6.0039, 124.0157]]),
        _jline(["RULE", "6", "innerPlane", 1, ["mm", 10, 10, 0, 10, 10, 90, 0, 10, 10, 90]]),
        _jline(["RULE", "7", "copperRegion", 1, ["mm", 10, 10, 0, 10, 10, 90, 0, 0, 10, 10, 90]]),
        _jline(["RULE", "8", "pasteMaskExpansion", 1, ["mm", 0, 0, -1000, -1000]]),
        _jline(["RULE", "9", "solderMaskExpansion", 1, ["mm", 2, 2, -1000, -1000, 2, 2]]),
        _jline(["RULE", "12", "Common", 1, [0, 1, 0, 1, 0, [1, 2], []]]),
        _jline(["PRIMITIVE", "ALL", 1, 0]),
        _jline(["PRIMITIVE", "COMPONENT", 1, 1]),
        _jline(["PRIMITIVE", "TRACK", 1, 1]),
        _jline(["PRIMITIVE", "VIA", 1, 1]),
        _jline(["PRIMITIVE", "PAD", 1, 1]),
        _jline(["PRIMITIVE", "BOARDOUTLINE", 1, 1]),
        _jline(["PRIMITIVE", "COPPEROUTLINE", 1, 1]),
        _jline(["PRIMITIVE", "COPPERFILLED", 1, 1]),
        _jline(["SILK_OPTS", 3, "#000000", "#FFFFFF"]),
        _jline(["SILK_OPTS", 4, "#000000", "#FFFFFF"]),
        _jline(["PREFERENCE", 0, 10, 0, 12.0078, 24.0158, 1, 2, "L45", 1, 0, 0, 1, "", 0, 3, "OPTIMIZA_OPEN", 0, "OPTIMIZA_WEAK", True, True]),
    ])
    return lines


def build_pro_pcb(
    parts: List[kc.PartSpec],
    segs: List[kc.TraceSeg],
    vias: List[kc.ViaSpec],
    fp_uuids: Dict[str, str],
    fp_pad_maps: Dict[str, Dict[str, str]],
    dev_uuids: Dict[str, str],
    unique_ids: Dict[str, str],
    sch_comp_eids: Dict[str, str],
) -> str:
    ids = _IdGen()
    lines = _pcb_header_lines()

    def to_mil_xy(xmm: float, ymm: float) -> Tuple[float, float]:
        return (round((xmm - kc.LEFT_X) * MM_TO_MIL, 3), round(-(ymm - kc.TOP_Y) * MM_TO_MIL, 3))

    # Board outline (86.0 x 62.0 mm) on layer 11 (OUTLINE)
    lines.append(_jline(["POLY", ids.next(), 0, "", 11, 6, ["R", 0, 0, BOARD_W_MIL, BOARD_H_MIL, 0, 0], 0]))

    # Silkscreen title & version markings (placed cleanly along empty bottom edge)
    lines.append(_jline([
        "STRING", ids.next(), 0, 3, round(BOARD_W_MIL / 2.0, 2), round(-60.4 * MM_TO_MIL, 2),
        "BadEject Carrier v1.0 (86x62mm) | ESP32-S3 SuperMini | USB-C <-",
        "default", 38, 5, 0, 0, 4, 0, 0, 0, 0, 0,
    ]))

    # 4x M3 NPTH Mounting Holes
    hole_dia_mil = round(3.2 * MM_TO_MIL, 3)
    for h_ref, hx, hy in kc.CORNER_MOUNT_HOLES:
        mx, my = to_mil_xy(hx, hy)
        lines.append(_jline([
            "PAD", ids.next(), 0, "", 12, h_ref, mx, my, 0,
            ["ROUND", hole_dia_mil, hole_dia_mil],
            ["ELLIPSE", hole_dia_mil, hole_dia_mil],
            [], 0, 0, 0, 0, 0,
            None, None, None, None, 0,
        ]))

    # Copper traces (F.Cu -> 1, B.Cu -> 2)
    for s in segs:
        layer_id = 1 if s.layer == "F.Cu" else 2
        x1, y1 = to_mil_xy(s.x1, s.y1)
        x2, y2 = to_mil_xy(s.x2, s.y2)
        w = round(s.width * MM_TO_MIL, 3)
        lines.append(_jline(["LINE", ids.next(), 0, s.net, layer_id, x1, y1, x2, y2, w, 0]))

    # Vias
    for v in vias:
        vx, vy = to_mil_xy(v.x, v.y)
        drill = round(v.drill * MM_TO_MIL, 3)
        dia = round(v.size * MM_TO_MIL, 3)
        lines.append(_jline(["VIA", ids.next(), 0, v.net, "", vx, vy, drill, dia, 0, None, None, 0, []]))

    # Bottom-layer GND copper pour (inset 0.3 mm from board outline)
    inset = round(0.3 * MM_TO_MIL, 3)
    lines.append(_jline([
        "POUR", ids.next(), 0, "GND", 2, 10, "BOT_GND", 0,
        [["R", inset, -inset, round(BOARD_W_MIL - 2 * inset, 3), round(BOARD_H_MIL - 2 * inset, 3), 0, 0]],
        ["SOLID", 8], 0, 0,
    ]))

    # 47 Component instances on Top layer (1)
    for idx, p in enumerate(parts):
        cid = f"c{idx + 1}"
        cx, cy = to_mil_xy(p.x, p.y)
        fk = _fp_key(p)
        fp_uuid = fp_uuids[fk]
        uid = unique_ids[p.ref]
        chan_id = f"$1{sch_comp_eids.get(p.ref, uid)}"
        lines.append(_jline([
            "COMPONENT", cid, 0, 1, cx, cy, round(p.rot, 2),
            {"Reuse Block": "", "Group ID": "", "Channel ID": chan_id, "Unique ID": uid, "DNP": "0" if p.populate else "1"},
            0, None,
        ]))
        lines.append(_jline(["ATTR", f"{cid}fp", 0, cid, 3, None, None, "Footprint", fp_uuid, 0, 0, "default", 35, 5, 0, 0, 4, 0, 0, 0, 0, 0]))
        des_y = round(cy + (p.courtyard[1] / 2.0 + 0.9) * MM_TO_MIL, 3)
        lines.append(_jline(["ATTR", f"{cid}ds", 0, cid, 3, cx, des_y, "Designator", p.ref, 0, 1, "default", 32, 5, 0, 0, 4, 0, 0, 0, 0, 0]))
        lines.append(_jline(["ATTR", f"{cid}dv", 0, cid, 3, None, None, "Device", dev_uuids[p.ref], 0, 0, "default", 35, 5, 0, 0, 4, 0, 0, 0, 0, 0]))
        pmap = fp_pad_maps[fk]
        for pad in p.pads:
            if pad.net:
                lines.append(_jline(["PAD_NET", cid, pad.num, pad.net, pmap[pad.num]]))

    return "\n".join(lines) + "\n"


# ==============================================================================
# Build EasyEDA Standard Edition JSON Exports (.json)
# ==============================================================================
def build_std_schematic_json(
    std_comps: List[Dict[str, object]],
    std_wires: List[Dict[str, object]],
) -> Dict[str, object]:
    """Emit EasyEDA Standard docType=1 schematic JSON (Y-DOWN)."""
    gid = 0
    def ng() -> str:
        nonlocal gid
        gid += 1
        return f"gge{gid}"

    shapes: List[str] = []
    # Title rectangle & label
    shapes.append(f"R~20~20~0~0~{SHEET_W - 40}~{SHEET_H - 40}~#2B4C7E~2~0~none~{ng()}")
    shapes.append(f"T~L~40~48~0~#1E3A8A~Arial~12pt~bold~normal~~comment~BadEject Carrier v1.0 (86x62mm) | ESP32-S3 SuperMini~1~start~{ng()}")

    def sy(y_up: float) -> float:
        return round(SHEET_H - y_up, 2)

    for c in std_comps:
        sym: SymDef = c["sym"]  # type: ignore[assignment]
        cx, cy = float(c["x"]), sy(float(c["y"]))  # type: ignore[arg-type]
        rot = float(c["rot"])  # type: ignore[arg-type]
        ref = str(c["ref"])
        val = str(c["value"])
        pkg = str(c["package"])
        lcsc = str(c["lcsc"])
        lib_id = ng()
        parts_s = [
            f"LIB~{cx}~{cy}~package`{pkg}`nameAlias`Value`Value`{val}`LCSC`{lcsc}`spicePre`{ref[0]}`~~0~{lib_id}"
        ]
        parts_s.append(f"T~P~{cx - 12}~{cy - 18}~0~#800000~Arial~8pt~bold~normal~~comment~{ref}~1~start~{ng()}")
        parts_s.append(f"T~N~{cx - 12}~{cy + 20}~0~#005500~Arial~7pt~normal~normal~~comment~{val}~1~start~{ng()}")

        # Draw symbol body rectangle based on bbox
        bx0, by0, bx1, by1 = sym.bbox
        rx0, ry0 = _rot_pt(bx0, by0, rot)
        rx1, ry1 = _rot_pt(bx1, by1, rot)
        left = round(cx + min(rx0, rx1), 2)
        right = round(cx + max(rx0, rx1), 2)
        top = round(cy + min(-ry0, -ry1), 2)
        bot = round(cy + max(-ry0, -ry1), 2)
        if right - left >= 4 and bot - top >= 4:
            parts_s.append(f"R~{left}~{top}~0~0~{round(right - left, 2)}~{round(bot - top, 2)}~#880000~1~0~#FFFDF5~{ng()}")

        for sp in sym.pins:
            px_r, py_r = _rot_pt(sp.x, sp.y, rot)
            wx = round(cx + px_r, 2)
            wy = round(cy - py_r, 2)
            # Pin stub pointing inward toward body
            ex_l, ey_l = _rot_pt(sp.x + sp.length * math.cos(math.radians(sp.rot)), sp.y + sp.length * math.sin(math.radians(sp.rot)), rot)
            dx = round((ex_l - px_r), 2)
            dy = round(-(ey_l - py_r), 2)
            parts_s.append(
                f"P~show~0~{sp.num}~{wx}~{wy}~{int((sp.rot - rot) % 360)}~{ng()}"
                f"^^{wx}~{wy}"
                f"^^M {wx} {wy} l {dx} {dy}~#880000"
                f"^^0~{wx}~{wy}~0~{sp.name}~start~~6pt"
                f"^^1~{wx}~{wy - 2}~0~{sp.num}~start~~5pt"
                f"^^0~{wx}~{wy}^^0~"
            )
        shapes.append("#@$".join(parts_s))

    for w in std_wires:
        if w["type"] == "wire":
            pts = w["pts"]  # type: ignore[assignment]
            pstr = " ".join(f"{round(float(x), 2)} {sy(float(y))}" for x, y in pts)
            shapes.append(f"W~{pstr}~#008800~1~0~none~{ng()}")
            if w["show_label"]:
                lx, ly = round(float(w["lx"]), 2), sy(float(w["ly"]))  # type: ignore[arg-type]
                shapes.append(f"N~{lx}~{ly}~0~#CC0000~{w['net']}~{ng()}~start~{lx}~{ly}~Arial~7pt")
        elif w["type"] == "flag":
            fx, fy = round(float(w["x"]), 2), sy(float(w["y"]))  # type: ignore[arg-type]
            net = str(w["net"])
            if net == "GND":
                shapes.append(
                    f"F~part_netLabel_gnD~{fx}~{fy}~~{ng()}^^{fx}~{fy}"
                    f"^^GND~#000080~{fx - 10}~{fy + 22}~0~start~0~Arial~7pt"
                    f"^^PL~{fx} {fy} {fx} {fy + 10}~#000000~1~0~none~{ng()}"
                    f"^^PL~{fx - 8} {fy + 10} {fx + 8} {fy + 10}~#000000~1~0~none~{ng()}"
                    f"^^PL~{fx - 5} {fy + 13} {fx + 5} {fy + 13}~#000000~1~0~none~{ng()}"
                    f"^^PL~{fx - 2} {fy + 16} {fx + 2} {fy + 16}~#000000~1~0~none~{ng()}"
                )
            else:
                shapes.append(
                    f"F~part_netLabel_VCC~{fx}~{fy}~~{ng()}^^{fx}~{fy}"
                    f"^^{net}~#CC0000~{fx - 10}~{fy - 14}~0~start~1~Arial~7pt"
                    f"^^PL~{fx} {fy} {fx} {fy - 10}~#CC0000~1~0~none~{ng()}"
                    f"^^PL~{fx - 7} {fy - 10} {fx + 7} {fy - 10}~#CC0000~1~0~none~{ng()}"
                )

    return {
        "editorVersion": "6.5.42",
        "docType": "1",
        "title": "BadEject_Carrier_v1_SCH",
        "description": "BadEject Phase-1 Universal Carrier Schematic (EasyEDA Standard JSON)",
        "colors": {},
        "head": {
            "docType": "1",
            "editorVersion": "6.5.42",
            "newgId": True,
            "c_para": {},
            "x": 0,
            "y": 0,
        },
        "canvas": f"CA~{SHEET_W}~{SHEET_H}~#FFFFFF~yes~#E5E7EB~10~{SHEET_W}~{SHEET_H}~line~10~pixel~5~0~0",
        "shape": shapes,
        "BBox": {"x": 0, "y": 0, "width": SHEET_W, "height": SHEET_H},
    }


def build_std_pcb_json(
    parts: List[kc.PartSpec],
    segs: List[kc.TraceSeg],
    vias: List[kc.ViaSpec],
) -> Dict[str, object]:
    """Emit EasyEDA Standard docType=3 PCB JSON (10 mil unit, Y-DOWN)."""
    gid = 0
    def ng() -> str:
        nonlocal gid
        gid += 1
        return f"gge{gid}"

    def sxy(xmm: float, ymm: float) -> Tuple[float, float]:
        return (round((xmm - kc.LEFT_X) * MM_TO_STD, 3), round((ymm - kc.TOP_Y) * MM_TO_STD, 3))

    bw = round(kc.BOARD_W * MM_TO_STD, 3)
    bh = round(kc.BOARD_H * MM_TO_STD, 3)
    shapes: List[str] = []

    # Board outline (layer 10 = BoardOutline)
    shapes.append(f"TRACK~0.6~10~~0 0 {bw} 0 {bw} {bh} 0 {bh} 0 0~{ng()}~0")

    # Silkscreen title (layer 3)
    shapes.append(f"TEXT~L~{round(bw / 2.0 - 90, 2)}~{round(60.4 * MM_TO_STD, 2)}~0.6~0~none~3~~4.5~BadEject Carrier v1.0 (86x62mm) | ESP32-S3 SuperMini~~{ng()}")

    # 4x M3 NPTH Mounting Holes
    hole_dia = round(3.2 * MM_TO_STD, 3)
    for _, hx, hy in kc.CORNER_MOUNT_HOLES:
        sx, sy = sxy(hx, hy)
        shapes.append(f"HOLE~{sx}~{sy}~{hole_dia}~{ng()}~0")

    # Tracks
    for s in segs:
        layer_id = 1 if s.layer == "F.Cu" else 2
        x1, y1 = sxy(s.x1, s.y1)
        x2, y2 = sxy(s.x2, s.y2)
        w = round(s.width * MM_TO_STD, 3)
        shapes.append(f"TRACK~{w}~{layer_id}~{s.net}~{x1} {y1} {x2} {y2}~{ng()}~0")

    # Vias (hole radius in 10 mil unit)
    for v in vias:
        vx, vy = sxy(v.x, v.y)
        dia = round(v.size * MM_TO_STD, 3)
        hr = round((v.drill / 2.0) * MM_TO_STD, 3)
        shapes.append(f"VIA~{vx}~{vy}~{dia}~{v.net}~{hr}~{ng()}~0")

    # Bottom GND copper area (layer 2)
    ins = round(0.3 * MM_TO_STD, 3)
    shapes.append(f"COPPERAREA~1~2~GND~{ins} {ins} {round(bw - ins, 3)} {ins} {round(bw - ins, 3)} {round(bh - ins, 3)} {ins} {round(bh - ins, 3)}~0.8~solid~{ng()}~spoke~none~[]")

    # 47 Footprints with exact world pads
    for p in parts:
        cx, cy = sxy(p.x, p.y)
        fp_id = ng()
        pkg = _fp_title(p)
        sub: List[str] = [
            f"LIB~{cx}~{cy}~package`{pkg}`~{round(p.rot, 1)}~~{fp_id}~1",
            f"TEXT~P~{cx}~{round(cy - (p.courtyard[1] / 2.0 + 0.9) * MM_TO_STD, 2)}~0.5~0~~3~~3.2~{p.ref}~~~{ng()}",
        ]
        for pad in p.pads:
            wx, wy = kc.pad_world_pos(p, pad)
            pw_mm, ph_mm = kc.pad_world_dims(p, pad)
            px, py = sxy(wx, wy)
            pw = round(pw_mm * MM_TO_STD, 3)
            ph = round(ph_mm * MM_TO_STD, 3)
            x0, y0 = round(px - pw / 2.0, 3), round(py - ph / 2.0, 3)
            x1, y1 = round(px + pw / 2.0, 3), round(py + ph / 2.0, 3)
            pts = f"{x0} {y0} {x1} {y0} {x1} {y1} {x0} {y1}"
            sub.append(f"PAD~RECT~{px}~{py}~{pw}~{ph}~1~{pad.net}~{pad.num}~0~{pts}~0~{ng()}~0~~Y~0")
        shapes.append("#@$".join(sub))

    return {
        "editorVersion": "6.5.42",
        "docType": "3",
        "title": "BadEject_Carrier_v1_PCB",
        "description": "BadEject Phase-1 Universal Carrier PCB 86x62mm (EasyEDA Standard JSON)",
        "colors": {},
        "head": {
            "docType": "3",
            "editorVersion": "6.5.42",
            "newgId": True,
            "c_para": {},
            "x": 0,
            "y": 0,
        },
        "canvas": f"CA~{bw + 40}~{bh + 40}~#000000~yes~#333333~10~{bw + 40}~{bh + 40}~line~1~mm~1~45~visible~0.5~0~0",
        "layers": [
            "1~TopLayer~#FF0000~true~true~true",
            "2~BottomLayer~#0000FF~true~false~true",
            "3~TopSilkLayer~#FFFF00~true~false~true",
            "4~BottomSilkLayer~#808000~true~false~true",
            "5~TopPasteMaskLayer~#808080~false~false~false",
            "6~BottomPasteMaskLayer~#800000~false~false~false",
            "7~TopSolderMaskLayer~#800080~true~false~true",
            "8~BottomSolderMaskLayer~#AA00FF~true~false~true",
            "9~Ratlines~#6464FF~true~false~true",
            "10~BoardOutline~#FF00FF~true~false~true",
            "11~Multi-Layer~#C0C0C0~true~false~true",
            "12~Document~#FFFFFF~true~false~true",
        ],
        "DRCRULE": {
            "trackWidth": 0.6,
            "track2Track": 0.55,
            "pad2Pad": 0.55,
            "track2Pad": 0.55,
            "hole2Hole": 1.0,
            "holeSize": 1.2,
        },
        "shape": shapes,
        "BBox": {"x": 0, "y": 0, "width": bw, "height": bh},
    }


# ==============================================================================
# Main Generator
# ==============================================================================
def generate_all() -> None:
    SCRIPT_DIR.mkdir(parents=True, exist_ok=True)
    STD_DIR.mkdir(parents=True, exist_ok=True)

    # 1. Load & verify master hardware source of truth
    parts = kc.build_parts()
    kc.assert_design_rules(parts)
    segs, vias = kc.build_traces_and_vias(parts)
    kc.assert_lvs_and_clearances(parts, segs, vias)

    # 2. Build schematic symbols & register UUIDs
    syms = build_symbols()
    sym_uuids = {k: det_uuid(f"sym:{k}") for k in syms}

    # 3. Build deduplicated footprints & register UUIDs + pad eid maps
    fp_uuids: Dict[str, str] = {}
    fp_docs: Dict[str, str] = {}
    fp_titles: Dict[str, str] = {}
    fp_pad_maps: Dict[str, Dict[str, str]] = {}
    for p in parts:
        fk = _fp_key(p)
        if fk not in fp_uuids:
            fp_uuids[fk] = det_uuid(f"fp:{fk}")
            title = _fp_title(p)
            fp_titles[fk] = title
            doc_txt, pmap = build_footprint_doc(p, title)
            fp_docs[fk] = doc_txt
            fp_pad_maps[fk] = pmap

    # 4. Build devices & unique IDs (1:1 per component ref so BOM/DNP/value are exact)
    unique_ids = {p.ref: f"gge{i + 1}" for i, p in enumerate(parts)}
    dev_uuids = {p.ref: det_uuid(f"dev:{p.ref}") for p in parts}
    sheet_dev_uuid = det_uuid("dev:SHEET_A3")
    sch_uuid = det_uuid("schematic:root")
    sheet_uuid = det_uuid("sheet:p1")
    pcb_uuid = det_uuid("pcb:main")

    # 5. Build EasyEDA Pro schematic & PCB documents
    places = build_sch_placements()
    sch_txt, std_comps, std_wires = build_pro_schematic(
        parts, syms, places, sym_uuids, dev_uuids, sheet_dev_uuid, unique_ids
    )

    # Parse actual COMPONENT eids generated in 1.esch to keep Channel IDs aligned
    sch_comp_eids: Dict[str, str] = {}
    cur_cid = ""
    for line in sch_txt.splitlines():
        arr = json.loads(line)
        if arr[0] == "COMPONENT":
            cur_cid = str(arr[1])
        elif arr[0] == "ATTR" and arr[2] == cur_cid and arr[3] == "Designator":
            sch_comp_eids[str(arr[4])] = cur_cid

    pcb_txt = build_pro_pcb(
        parts, segs, vias, fp_uuids, fp_pad_maps, dev_uuids, unique_ids, sch_comp_eids
    )

    # 6. Build project.json manifest (official EasyEDA Pro V2.2 schema)
    symbols_manifest = {
        sym_uuids[k]: {
            "source": "",
            "desc": f"BadEject symbol {sym.title}",
            "tags": {"parent_tag": [], "child_tag": []},
            "custom_tags": "[]",
            "title": sym.title,
            "version": "1",
            "type": sym.symbol_type,
        }
        for k, sym in syms.items()
    }
    footprints_manifest = {
        fp_uuids[fk]: {
            "source": "",
            "desc": f"BadEject footprint {fp_titles[fk]}",
            "tags": {"parent_tag": [], "child_tag": []},
            "custom_tags": "[]",
            "title": fp_titles[fk],
            "version": "1",
            "type": 4,
        }
        for fk in fp_uuids
    }
    devices_manifest: Dict[str, object] = {
        sheet_dev_uuid: {
            "title": "Drawing-Symbol_A3",
            "description": "A3 Schematic Frame",
            "tags": {"parent_tag": [], "child_tag": []},
            "images": [],
            "source": "",
            "version": "1",
            "custom_tags": "[]",
            "attributes": {
                "Symbol": sym_uuids["SYM_SHEET_A3"],
                "Page Size": "A3",
                "Width": str(SHEET_W),
                "Height": str(SHEET_H),
                "Border": "1",
                "Title Block": "1",
            },
        }
    }
    for p in parts:
        fk = _fp_key(p)
        skey = _part_symbol_key(p)
        lcsc_val = p.lcsc if (p.populate and p.lcsc.startswith("C")) else ""
        devices_manifest[dev_uuids[p.ref]] = {
            "title": f"{p.ref}_{p.value}",
            "description": p.description,
            "tags": {"parent_tag": [], "child_tag": []},
            "images": [],
            "source": "",
            "version": "1",
            "custom_tags": "[]",
            "attributes": {
                "Symbol": sym_uuids[skey],
                "Footprint": fp_uuids[fk],
                "Designator": f"{p.ref[0]}?",
                "Value": p.value,
                "Name": p.value,
                "Supplier Part": lcsc_val,
                "LCSC": p.lcsc,
                "Convert to PCB": "yes",
                "Add into BOM": "yes" if p.include_bom else "no",
                "Description": p.description,
            },
        }

    project_json = {
        "schematics": {
            sch_uuid: {
                "name": "Schematic1",
                "sheets": [{"name": "P1", "id": 1, "uuid": sheet_uuid}],
            }
        },
        "pcbs": {pcb_uuid: "BadEject_Carrier_v1"},
        "panels": {},
        "symbols": symbols_manifest,
        "footprints": footprints_manifest,
        "devices": devices_manifest,
        "boards": {
            "Board1": {
                "schematic": sch_uuid,
                "pcb": pcb_uuid,
            }
        },
        "config": {
            "title": "BadEject_Carrier_v1",
            "cbbProject": False,
            "defaultSheet": sheet_dev_uuid,
            "editorVersion": "2.2.48.10",
        },
    }

    # 7. Pack EasyEDA Pro .epro ZIP archive
    epro_path = SCRIPT_DIR / "BadEject_Carrier_v1.epro"
    with zipfile.ZipFile(epro_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for dname in ("SHEET/", "INSTANCE/", "SYMBOL/", "PCB/", "FOOTPRINT/", "POUR/", "PANEL/", "BLOB/", "FONT/"):
            zf.writestr(dname, b"")
        zf.writestr(f"SHEET/{sch_uuid}/", b"")
        zf.writestr(f"SHEET/{sch_uuid}/1.esch", sch_txt.encode("utf-8"))
        zf.writestr(f"PCB/{pcb_uuid}.epcb", pcb_txt.encode("utf-8"))
        for k, sym in syms.items():
            zf.writestr(f"SYMBOL/{sym_uuids[k]}.esym", _make_symbol_doc(sym).encode("utf-8"))
        for fk, doc_txt in fp_docs.items():
            zf.writestr(f"FOOTPRINT/{fp_uuids[fk]}.efoo", doc_txt.encode("utf-8"))
        zf.writestr("project.json", (json.dumps(project_json, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))

    # 8. Emit EasyEDA Standard Edition JSONs & bundled ZIP
    std_sch = build_std_schematic_json(std_comps, std_wires)
    std_pcb = build_std_pcb_json(parts, segs, vias)
    std_sch_path = STD_DIR / "BadEject_Carrier_v1_SCH_Std.json"
    std_pcb_path = STD_DIR / "BadEject_Carrier_v1_PCB_Std.json"
    std_sch_path.write_text(json.dumps(std_sch, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    std_pcb_path.write_text(json.dumps(std_pcb, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    std_zip_path = STD_DIR / "BadEject_Carrier_v1_EasyEDA_Std.zip"
    with zipfile.ZipFile(std_zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.write(std_sch_path, std_sch_path.name)
        zf.write(std_pcb_path, std_pcb_path.name)

    # 9. Sync JLCPCB BOM & CPL CSVs verbatim from carrier_pcb_phase1/
    for csv_name in ("bom_jlcpcb.csv", "cpl_jlcpcb.csv"):
        shutil.copy2(KICAD_DIR / csv_name, SCRIPT_DIR / csv_name)

    print(f"[OK] Generated {epro_path} ({epro_path.stat().st_size} bytes)")
    print(f"     - {len(parts)} parts (40 Phase-1 + 7 Phase-2 DNP), {len(syms)} symbols, {len(fp_docs)} footprints")
    print(f"     - {len(segs)} copper traces, {len(vias)} vias, {len(kc.NETS) - 1} active nets")
    print(f"[OK] Generated {std_sch_path.name}, {std_pcb_path.name}, {std_zip_path.name}")
    print(f"[OK] Synced bom_jlcpcb.csv & cpl_jlcpcb.csv")


if __name__ == "__main__":
    generate_all()
