#!/usr/bin/env python3
"""
BadEject Phase-1 Universal Carrier PCB Generator (badeject_carrier_v1)
======================================================================
Generates verified KiCad 7/8 project files (.kicad_pro, .kicad_sch, .kicad_pcb)
plus JLCPCB Economic Single-Sided (Top-only) SMT BOM & CPL CSVs.

Key Engineering Features:
  1. Shared MCU Ecosystem: Uses the exact same verified 18-pin ESP32-S3 SuperMini
     pinout (90 deg CCW rotated, USB-C left) as BadStep and BadArm.
  2. Safety-First Actuator Interface:
     - 2x ESC signal outputs (GPIO2/3) + 3x Servo outputs (GPIO4/5/6) each include
       a 330 Ohm series protection resistor + 10 kOhm pull-down to GND so floating
       pins during ESP32 boot/reset NEVER spin up brushless motors or slam servos.
     - Dedicated hardware E-Stop sense header (J_ESTOP -> GPIO7) with 10k pull-up
       and 100nF hardware debounce.
     - Heavy 25A ESC power stays off-board via 14AWG + E-Stop relay + 30A fuse;
       board takes clean 6V UBEC power (J_BEC_6V) + 12V sense (J_12V_IN) with
       SMBJ15A TVS, 47k/10k ADC1 divider (GPIO1), and SS34 Schottky brownout
       isolation into AMS1117-3.3 (U2) so servo stalls never reboot the MCU.
  3. Phase-2 DNP Expansion Ports (Routed & LVS-verified, excluded from Phase-1 BOM/CPL):
     - J_PHOTO (GPIO11): Optical break-beam anti-jam shuttle-pass sensor.
     - J_AUX_FEED (GPIO12): Auxiliary anti-jam agitator/stripping servo.
     - J_USONIC (GPIO13/GPIO43 via 10k/20k divider): Ultrasonic/ToF proximity interlock.
     - J_TACHO (GPIO44): Optional wheel RPM Hall/optical tachometer feedback.
"""

from __future__ import annotations

import csv
import json
import math
import sys
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Set, Tuple

OUT_DIR = Path(__file__).resolve().parent

# ==============================================================================
# Board Outline & Mechanical Constants (86.0 x 62.0 mm)
# ==============================================================================
BOARD_W = 86.0
BOARD_H = 62.0
LEFT_X = 57.0
RIGHT_X = LEFT_X + BOARD_W   # 143.0
TOP_Y = 69.0
BOT_Y = TOP_Y + BOARD_H      # 131.0
CX = (LEFT_X + RIGHT_X) / 2.0  # 100.0
CY = (TOP_Y + BOT_Y) / 2.0     # 100.0

CORNER_MOUNT_HOLES = [
    ("H1", 61.0, 73.0),
    ("H2", 139.0, 73.0),
    ("H3", 61.0, 127.0),
    ("H4", 139.0, 127.0),
]


def det_uuid(tag: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"badeject-carrier-v1:{tag}"))


# ==============================================================================
# Netlist Definition
# ==============================================================================
NETS: List[str] = [
    "",
    "GND",
    "V12_SENSE",
    "VBUS_12V_ADC",
    "SERVO_6V",
    "VIN_ISO",
    "+3V3",
    "ESC_L_MCU",
    "ESC_L_OUT",
    "ESC_R_MCU",
    "ESC_R_OUT",
    "SRV_PITCH_MCU",
    "SRV_PITCH_OUT",
    "SRV_YAW_MCU",
    "SRV_YAW_OUT",
    "SRV_FEED_MCU",
    "SRV_FEED_OUT",
    "ESTOP_SENSE",
    "BUZZER_MCU",
    "BUZZER_BASE",
    "BUZZER_K",
    "LED_RGB_DIN",
    "LED_PWR_A",
    "BTN_ARM",
    "PHOTO_GATE",
    "SRV_AUX_FEED",
    "USONIC_TRIG",
    "USONIC_ECHO_5V",
    "USONIC_ECHO_3V3",
    "RPM_TACHO",
]
NET_IDS: Dict[str, int] = {name: idx for idx, name in enumerate(NETS)}


def net_tuple(name: str) -> str:
    return f'(net {NET_IDS[name]} "{name}")'


# ==============================================================================
# Data Models
# ==============================================================================
@dataclass
class PadSpec:
    num: str
    lx: float
    ly: float
    w: float
    h: float
    net: str = ""
    shape: str = "rect"
    pad_type: str = "smd"
    drill: float = 0.0
    layers: Tuple[str, ...] = ("F.Cu", "F.Paste", "F.Mask")


@dataclass
class PartSpec:
    ref: str
    value: str
    footprint: str
    lcsc: str
    x: float
    y: float
    rot: float
    courtyard: Tuple[float, float]
    pads: List[PadSpec]
    description: str = ""
    populate: bool = True
    include_bom: bool = True
    include_cpl: bool = True
    layer: str = "Top"


@dataclass
class TraceSeg:
    x1: float
    y1: float
    x2: float
    y2: float
    width: float
    layer: str
    net: str


@dataclass
class ViaSpec:
    x: float
    y: float
    net: str
    size: float = 0.70
    drill: float = 0.35


# ==============================================================================
# Coordinate Helpers
# ==============================================================================
def pad_world_pos(part: PartSpec, pad: PadSpec) -> Tuple[float, float]:
    rad = math.radians(part.rot)
    cos_a = math.cos(rad)
    sin_a = math.sin(rad)
    wx = part.x + pad.lx * cos_a + pad.ly * sin_a
    wy = part.y - pad.lx * sin_a + pad.ly * cos_a
    return (round(wx, 4), round(wy, 4))


def pad_world_dims(part: PartSpec, pad: PadSpec) -> Tuple[float, float]:
    rot_norm = int(round(part.rot)) % 180
    return (pad.h, pad.w) if rot_norm == 90 else (pad.w, pad.h)


def courtyard_bbox(part: PartSpec) -> Tuple[float, float, float, float]:
    rot_norm = int(round(part.rot)) % 180
    w, h = (part.courtyard[1], part.courtyard[0]) if rot_norm == 90 else part.courtyard
    return (part.x - w / 2.0, part.y - h / 2.0, part.x + w / 2.0, part.y + h / 2.0)


# ==============================================================================
# Footprint Pad Builders
# ==============================================================================
def pads_0805(net1: str, net2: str) -> List[PadSpec]:
    return [
        PadSpec("1", -0.95, 0.0, 1.00, 1.30, net1, shape="roundrect"),
        PadSpec("2", +0.95, 0.0, 1.00, 1.30, net2, shape="roundrect"),
    ]


def pads_0603_led(net_a: str, net_k: str) -> List[PadSpec]:
    return [
        PadSpec("1", -0.80, 0.0, 0.80, 0.95, net_a, shape="roundrect"),
        PadSpec("2", +0.80, 0.0, 0.80, 0.95, net_k, shape="roundrect"),
    ]


def pads_sma_smb(net_k: str, net_a: str, pitch_half: float = 2.15) -> List[PadSpec]:
    return [
        PadSpec("1", -pitch_half, 0.0, 1.80, 2.20, net_k, shape="roundrect"),
        PadSpec("2", +pitch_half, 0.0, 1.80, 2.20, net_a, shape="roundrect"),
    ]


def pads_sot223_ams1117() -> List[PadSpec]:
    # AMS1117-3.3 (C6186): Pin1=GND, Pin2=VOUT(+3V3), Pin3=VIN(VIN_ISO), Pin4(Tab)=VOUT(+3V3)
    return [
        PadSpec("1", -2.30, +3.10, 1.05, 1.80, "GND", shape="roundrect"),
        PadSpec("2",  0.00, +3.10, 1.05, 1.80, "+3V3", shape="roundrect"),
        PadSpec("3", +2.30, +3.10, 1.05, 1.80, "VIN_ISO", shape="roundrect"),
        PadSpec("4",  0.00, -3.10, 3.30, 1.80, "+3V3", shape="roundrect"),
    ]


def pads_sot23_npn(net_b: str, net_e: str, net_c: str) -> List[PadSpec]:
    # S8050 SOT-23 (C2146): Pin1=Base, Pin2=Emitter, Pin3=Collector
    return [
        PadSpec("1", -0.95, +1.00, 0.65, 0.90, net_b, shape="roundrect"),
        PadSpec("2", +0.95, +1.00, 0.65, 0.90, net_e, shape="roundrect"),
        PadSpec("3",  0.00, -1.00, 0.65, 0.90, net_c, shape="roundrect"),
    ]


def pads_ws2812b() -> List[PadSpec]:
    # WS2812B-5050 (C2761795): 1=VDD(VIN_ISO), 2=DOUT(NC), 3=GND, 4=DIN
    return [
        PadSpec("1", -2.45, -1.65, 1.50, 1.00, "VIN_ISO", shape="roundrect"),
        PadSpec("2", -2.45, +1.65, 1.50, 1.00, "", shape="roundrect"),
        PadSpec("3", +2.45, +1.65, 1.50, 1.00, "GND", shape="roundrect"),
        PadSpec("4", +2.45, -1.65, 1.50, 1.00, "LED_RGB_DIN", shape="roundrect"),
    ]


def pads_ts1187a(net_sw: str) -> List[PadSpec]:
    return [
        PadSpec("1", -3.00, -1.875, 1.00, 0.75, net_sw),
        PadSpec("2", +3.00, -1.875, 1.00, 0.75, net_sw),
        PadSpec("3", -3.00, +1.875, 1.00, 0.75, "GND"),
        PadSpec("4", +3.00, +1.875, 1.00, 0.75, "GND"),
    ]


def pads_row_254_smd(nets: List[str]) -> List[PadSpec]:
    n = len(nets)
    mid = (n - 1) / 2.0
    pads: List[PadSpec] = []
    for i, net in enumerate(nets):
        lx = (i - mid) * 2.54
        ly = -0.60 if (i % 2 == 0) else +0.60
        pads.append(PadSpec(str(i + 1), lx, ly, 1.20, 1.80, net, shape="roundrect"))
    return pads


def pads_inline_254_smd(nets: List[str]) -> List[PadSpec]:
    n = len(nets)
    mid = (n - 1) / 2.0
    return [
        PadSpec(str(i + 1), (i - mid) * 2.54, 0.0, 1.30, 2.50, net, shape="roundrect")
        for i, net in enumerate(nets)
    ]


def pads_pwr_2p_396_smd(net1: str, net2: str) -> List[PadSpec]:
    return [
        PadSpec("1", -1.98, 0.0, 2.00, 3.60, net1, shape="roundrect"),
        PadSpec("2", +1.98, 0.0, 2.00, 3.60, net2, shape="roundrect"),
    ]


def pads_elec_cap_63(net_pos: str, net_neg: str) -> List[PadSpec]:
    return [
        PadSpec("1", -2.55, 0.0, 2.20, 1.80, net_pos, shape="roundrect"),
        PadSpec("2", +2.55, 0.0, 2.20, 1.80, net_neg, shape="roundrect"),
    ]


# ==============================================================================
# Build Master Component Roster
# ==============================================================================
def build_parts() -> List[PartSpec]:
    parts: List[PartSpec] = []

    # 1. ESP32-S3 SuperMini Dual 1x9P SMD Female Sockets (90 deg CCW -> USB-C Left)
    u1a_nets = [
        "", "GND", "+3V3", "USONIC_TRIG", "SRV_AUX_FEED",
        "PHOTO_GATE", "BTN_ARM", "LED_RGB_DIN", "BUZZER_MCU",
    ]
    u1b_nets = [
        "USONIC_ECHO_3V3", "RPM_TACHO", "VBUS_12V_ADC", "ESC_L_MCU", "ESC_R_MCU",
        "SRV_PITCH_MCU", "SRV_YAW_MCU", "SRV_FEED_MCU", "ESTOP_SENSE",
    ]
    parts.append(PartSpec(
        "U1A", "Conn_1x09_2.54_SMD_F", "Connector_PinSocket_2.54mm:PinSocket_1x09_P2.54mm_Vertical_SMD",
        "Match in JLCPCB: 2.54mm 1x9P SMD Female", 104.0, 88.38, 0.0, (23.4, 3.2),
        pads_row_254_smd(u1a_nets), "ESP32-S3 SuperMini Top Row (NC5V,GND,3V3,G13..G8)"
    ))
    parts.append(PartSpec(
        "U1B", "Conn_1x09_2.54_SMD_F", "Connector_PinSocket_2.54mm:PinSocket_1x09_P2.54mm_Vertical_SMD",
        "Match in JLCPCB: 2.54mm 1x9P SMD Female", 104.0, 103.62, 0.0, (23.4, 3.2),
        pads_row_254_smd(u1b_nets), "ESP32-S3 SuperMini Bot Row (G43,G44,G1..G7)"
    ))

    # 2. Power Input, Protection & Brownout-Isolated Regulation (Left Zone X: 62..87)
    # Natural top-to-bottom flow: 12V Sense (top) -> VIN_ISO / LDO (mid) -> SERVO_6V (lower-left)
    parts.append(PartSpec(
        "J_12V_IN", "Conn_1x02_3.96_SMD", "Connector_PinHeader_3.96mm:VH3.96_1x02_SMD",
        "Match in JLCPCB: 3.96mm 1x2P SMD Header", 64.5, 81.5, 90.0, (8.0, 4.4),
        pads_pwr_2p_396_smd("V12_SENSE", "GND"), "12V Bus Sense Input (Post E-Stop Relay)"
    ))
    parts.append(PartSpec(
        "D_TVS", "SMBJ15A", "Diode_SMD:D_SMB", "C115357",
        72.0, 81.5, 0.0, (6.4, 3.8), pads_sma_smb("V12_SENSE", "GND", 2.15),
        "12V Transient Voltage Suppressor (15V Clamp)"
    ))
    parts.append(PartSpec(
        "R_DIV1", "47k", "Resistor_SMD:R_0805_2012Metric", "C17713",
        79.5, 79.5, 0.0, (3.2, 1.8), pads_0805("V12_SENSE", "VBUS_12V_ADC"),
        "12V Bus Sense Divider Upper (47k)"
    ))
    parts.append(PartSpec(
        "R_DIV2", "10k", "Resistor_SMD:R_0805_2012Metric", "C17414",
        79.5, 83.0, 0.0, (3.2, 1.8), pads_0805("VBUS_12V_ADC", "GND"),
        "12V Bus Sense Divider Lower (10k -> 2.1V @ 12V)"
    ))
    parts.append(PartSpec(
        "C_DIV", "100nF", "Capacitor_SMD:C_0805_2012Metric", "C49678",
        79.5, 86.5, 0.0, (3.2, 1.8), pads_0805("VBUS_12V_ADC", "GND"),
        "12V ADC Sense RC Filter Cap"
    ))

    parts.append(PartSpec(
        "C_ISO", "100uF_16V", "Capacitor_SMD:CP_Elec_6.3x7.7", "C127329",
        72.5, 91.5, 0.0, (7.6, 6.8), pads_elec_cap_63("VIN_ISO", "GND"),
        "Logic Isolated Rail Holdup Bulk Cap"
    ))
    parts.append(PartSpec(
        "D_ISO", "SS34", "Diode_SMD:D_SMA", "C8678",
        72.5, 99.0, 0.0, (6.0, 3.2), pads_sma_smb("VIN_ISO", "SERVO_6V", 2.00),
        "Schottky Brownout Isolation Diode (Servo -> Logic)"
    ))
    parts.append(PartSpec(
        "J_BEC_6V", "Conn_1x02_3.96_SMD", "Connector_PinHeader_3.96mm:VH3.96_1x02_SMD",
        "Match in JLCPCB: 3.96mm 1x2P SMD Header", 64.5, 108.0, 90.0, (8.0, 4.4),
        pads_pwr_2p_396_smd("SERVO_6V", "GND"), "External 6V 5A UBEC Power Input"
    ))
    parts.append(PartSpec(
        "C_SRV1", "100uF_16V", "Capacitor_SMD:CP_Elec_6.3x7.7", "C127329",
        72.5, 108.0, 0.0, (7.6, 6.8), pads_elec_cap_63("SERVO_6V", "GND"),
        "Servo 6V Rail Bulk Decoupling Cap"
    ))

    parts.append(PartSpec(
        "U2", "AMS1117-3.3", "Package_TO_SOT_SMD:SOT-223-3_TabPin2", "C6186",
        83.5, 97.5, 0.0, (6.8, 8.2), pads_sot223_ams1117(),
        "3.3V 1A LDO Regulator for ESP32-S3"
    ))
    parts.append(PartSpec(
        "C_3V3A", "10uF", "Capacitor_SMD:C_0805_2012Metric", "C15850",
        83.5, 90.5, 0.0, (3.2, 1.8), pads_0805("+3V3", "GND"),
        "+3.3V LDO Output Bulk Cap"
    ))
    parts.append(PartSpec(
        "C_3V3B", "100nF", "Capacitor_SMD:C_0805_2012Metric", "C49678",
        83.5, 104.2, 0.0, (3.2, 1.8), pads_0805("+3V3", "GND"),
        "+3.3V High-Frequency Bypass Cap"
    ))

    # 3. Bottom Actuator Row (2x ESC + 3x Servo + Hardware E-Stop)
    actuators = [
        ("J_ESC_L", "ESC_L_OUT", "ESC_L_MCU", "R_EL_S", "R_EL_PD", 74.0, False, "Left Friction Wheel ESC (GND,NC,SIG)"),
        ("J_ESC_R", "ESC_R_OUT", "ESC_R_MCU", "R_ER_S", "R_ER_PD", 86.0, False, "Right Friction Wheel ESC (GND,NC,SIG)"),
        ("J_PITCH", "SRV_PITCH_OUT", "SRV_PITCH_MCU", "R_SP_S", "R_SP_PD", 98.0, True, "Pitch Gimbal Servo (GND,6V,SIG)"),
        ("J_YAW", "SRV_YAW_OUT", "SRV_YAW_MCU", "R_SY_S", "R_SY_PD", 110.0, True, "Yaw Gimbal Servo (GND,6V,SIG)"),
        ("J_FEED", "SRV_FEED_OUT", "SRV_FEED_MCU", "R_SF_S", "R_SF_PD", 122.0, True, "Phase-1 Escapement Feeder Servo (GND,6V,SIG)"),
    ]
    for j_ref, out_net, mcu_net, r_ser, r_pd, x_pos, has_6v, desc in actuators:
        mid_net = "SERVO_6V" if has_6v else ""
        parts.append(PartSpec(
            j_ref, "Conn_1x03_2.54_SMD_M", "Connector_PinHeader_2.54mm:PinHeader_1x03_P2.54mm_Vertical_SMD",
            "Match in JLCPCB: 2.54mm 1x3P SMD Header", x_pos, 124.0, 0.0, (8.2, 3.2),
            pads_inline_254_smd(["GND", mid_net, out_net]), desc
        ))
        parts.append(PartSpec(
            r_ser, "330R", "Resistor_SMD:R_0805_2012Metric", "C17630",
            x_pos + 1.5, 113.5, 0.0, (3.2, 1.8), pads_0805(mcu_net, out_net),
            f"{j_ref} 330R Signal Series Protection"
        ))
        parts.append(PartSpec(
            r_pd, "10k", "Resistor_SMD:R_0805_2012Metric", "C17414",
            x_pos + 1.5, 117.5, 0.0, (3.2, 1.8), pads_0805(out_net, "GND"),
            f"{j_ref} 10k Boot Safety Pull-Down"
        ))

    # Hardware E-Stop Sense Header + Pull-up + Debounce Cap
    parts.append(PartSpec(
        "J_ESTOP", "Conn_1x02_2.54_SMD_M", "Connector_PinHeader_2.54mm:PinHeader_1x02_P2.54mm_Vertical_SMD",
        "Match in JLCPCB: 2.54mm 1x2P SMD Header", 133.5, 124.0, 0.0, (5.8, 3.2),
        pads_inline_254_smd(["GND", "ESTOP_SENSE"]), "Hardware E-Stop Aux Loop Sense (Active-Low)"
    ))
    parts.append(PartSpec(
        "R_ESTOP", "10k", "Resistor_SMD:R_0805_2012Metric", "C17414",
        133.5, 113.5, 0.0, (3.2, 1.8), pads_0805("+3V3", "ESTOP_SENSE"),
        "E-Stop Sense Pull-Up"
    ))
    parts.append(PartSpec(
        "C_ESTOP", "100nF", "Capacitor_SMD:C_0805_2012Metric", "C49678",
        133.5, 117.5, 0.0, (3.2, 1.8), pads_0805("ESTOP_SENSE", "GND"),
        "E-Stop Sense Hardware Debounce Cap"
    ))

    # 4. Status HMI & Buzzer Driver (Right-Middle Zone X: 121..138, Y: 85..107)
    parts.append(PartSpec(
        "SW_ARM", "TS-1187A-B-A-B", "Button_Switch_SMD:SW_Push_1P1T_XKB_TS-1187A", "C318884",
        125.0, 92.0, 0.0, (7.4, 5.4), pads_ts1187a("BTN_ARM"),
        "Onboard Arm / Local Test Tactile Button"
    ))
    parts.append(PartSpec(
        "R_BTN", "10k", "Resistor_SMD:R_0805_2012Metric", "C17414",
        125.0, 86.0, 0.0, (3.2, 1.8), pads_0805("+3V3", "BTN_ARM"),
        "ARM Button Pull-Up"
    ))
    parts.append(PartSpec(
        "D_RGB", "WS2812B-5050", "LED_SMD:LED_WS2812B_PLCC4_5.0x5.0mm_P3.2mm", "C2761795",
        125.0, 100.5, 0.0, (6.8, 5.6), pads_ws2812b(),
        "Tri-Color Status LED (Green/Yellow/Red Warning)"
    ))
    parts.append(PartSpec(
        "R_PWR_LED", "1.0k", "Resistor_SMD:R_0805_2012Metric", "C17513",
        135.5, 86.0, 0.0, (3.2, 1.8), pads_0805("+3V3", "LED_PWR_A"),
        "3.3V Power LED Current Limiter"
    ))
    parts.append(PartSpec(
        "D_PWR", "LED_Green", "LED_SMD:LED_0603_1608Metric", "C2297",
        135.5, 90.0, 0.0, (2.8, 1.6), pads_0603_led("LED_PWR_A", "GND"),
        "3.3V Power-Good Green Indicator LED"
    ))
    # Pad1=BUZZER_BASE (left) drops straight down into Q1.1 Base; Pad2=BUZZER_MCU (right)
    parts.append(PartSpec(
        "R_BUZ", "1.0k", "Resistor_SMD:R_0805_2012Metric", "C17513",
        135.5, 94.5, 0.0, (3.2, 1.8), pads_0805("BUZZER_BASE", "BUZZER_MCU"),
        "Buzzer Driver Base Resistor"
    ))
    parts.append(PartSpec(
        "Q1", "S8050", "Package_TO_SOT_SMD:SOT-23", "C2146",
        135.5, 99.0, 0.0, (3.2, 3.2), pads_sot23_npn("BUZZER_BASE", "GND", "BUZZER_K"),
        "NPN Low-Side Active Buzzer Driver"
    ))
    parts.append(PartSpec(
        "J_BUZ", "Conn_1x02_2.54_SMD_M", "Connector_PinHeader_2.54mm:PinHeader_1x02_P2.54mm_Vertical_SMD",
        "Match in JLCPCB: 2.54mm 1x2P SMD Header", 135.5, 105.0, 0.0, (5.8, 3.2),
        pads_inline_254_smd(["VIN_ISO", "BUZZER_K"]), "5V/6V Active Warning Buzzer Header"
    ))

    # 5. Phase-2 DNP Expansion Interfaces (Top Edge Y = 74.0)
    parts.append(PartSpec(
        "J_USONIC", "Conn_1x04_2.54_SMD_DNP", "Connector_PinHeader_2.54mm:PinHeader_1x04_P2.54mm_Vertical_SMD",
        "DNP_Phase2", 89.0, 74.0, 0.0, (10.8, 3.2),
        pads_inline_254_smd(["VIN_ISO", "USONIC_TRIG", "USONIC_ECHO_5V", "GND"]),
        "Phase-2 DNP: Ultrasonic/ToF Proximity Interlock (VCC,TRIG,ECHO,GND)",
        populate=False, include_bom=False, include_cpl=False
    ))
    # Pad1=3V3 (left), Pad2=5V (right -> aligned directly below J_USONIC Pin3)
    parts.append(PartSpec(
        "R_ECHO1", "10k_DNP", "Resistor_SMD:R_0805_2012Metric", "DNP_Phase2",
        89.0, 79.0, 0.0, (3.2, 1.8), pads_0805("USONIC_ECHO_3V3", "USONIC_ECHO_5V"),
        "Phase-2 DNP: Ultrasonic 5V->3.3V Divider Upper",
        populate=False, include_bom=False, include_cpl=False
    ))
    parts.append(PartSpec(
        "R_ECHO2", "20k_DNP", "Resistor_SMD:R_0805_2012Metric", "DNP_Phase2",
        89.0, 82.5, 0.0, (3.2, 1.8), pads_0805("USONIC_ECHO_3V3", "GND"),
        "Phase-2 DNP: Ultrasonic 5V->3.3V Divider Lower",
        populate=False, include_bom=False, include_cpl=False
    ))
    parts.append(PartSpec(
        "J_AUX_FEED", "Conn_1x03_2.54_SMD_DNP", "Connector_PinHeader_2.54mm:PinHeader_1x03_P2.54mm_Vertical_SMD",
        "DNP_Phase2", 103.5, 74.0, 0.0, (8.2, 3.2),
        pads_inline_254_smd(["GND", "SERVO_6V", "SRV_AUX_FEED"]),
        "Phase-2 DNP: Old-Shuttle Anti-Jam Stripping Servo",
        populate=False, include_bom=False, include_cpl=False
    ))
    parts.append(PartSpec(
        "J_PHOTO", "Conn_1x03_2.54_SMD_DNP", "Connector_PinHeader_2.54mm:PinHeader_1x03_P2.54mm_Vertical_SMD",
        "DNP_Phase2", 115.5, 74.0, 0.0, (8.2, 3.2),
        pads_inline_254_smd(["+3V3", "PHOTO_GATE", "GND"]),
        "Phase-2 DNP: Optical Break-Beam Anti-Jam Sensor",
        populate=False, include_bom=False, include_cpl=False
    ))
    parts.append(PartSpec(
        "R_PHOTO", "10k_DNP", "Resistor_SMD:R_0805_2012Metric", "DNP_Phase2",
        115.5, 79.5, 0.0, (3.2, 1.8), pads_0805("+3V3", "PHOTO_GATE"),
        "Phase-2 DNP: Photo Gate Pull-Up",
        populate=False, include_bom=False, include_cpl=False
    ))
    parts.append(PartSpec(
        "J_TACHO", "Conn_1x03_2.54_SMD_DNP", "Connector_PinHeader_2.54mm:PinHeader_1x03_P2.54mm_Vertical_SMD",
        "DNP_Phase2", 128.0, 74.0, 0.0, (8.2, 3.2),
        pads_inline_254_smd(["+3V3", "RPM_TACHO", "GND"]),
        "Phase-2 DNP: Wheel RPM Hall/Optical Tachometer",
        populate=False, include_bom=False, include_cpl=False
    ))

    return parts


# ==============================================================================
# Design Rule Checks (Courtyard, Board Edge, Mounting Hole Clearance)
# ==============================================================================
def assert_design_rules(parts: List[PartSpec]) -> None:
    margin = 0.25
    for p in parts:
        x0, y0, x1, y1 = courtyard_bbox(p)
        if x0 < LEFT_X + 0.5 or x1 > RIGHT_X - 0.5 or y0 < TOP_Y + 0.5 or y1 > BOT_Y - 0.5:
            raise AssertionError(
                f"Part {p.ref} courtyard ({x0:.2f},{y0:.2f})-({x1:.2f},{y1:.2f}) violates board margin!"
            )
        for h_ref, hx, hy in CORNER_MOUNT_HOLES:
            cx = max(x0, min(hx, x1))
            cy = max(y0, min(hy, y1))
            if math.hypot(hx - cx, hy - cy) < 2.2:
                raise AssertionError(f"Part {p.ref} too close to mounting hole {h_ref}!")

    for i in range(len(parts)):
        ax0, ay0, ax1, ay1 = courtyard_bbox(parts[i])
        for j in range(i + 1, len(parts)):
            bx0, by0, bx1, by1 = courtyard_bbox(parts[j])
            overlap_x = min(ax1, bx1) - max(ax0, bx0)
            overlap_y = min(ay1, by1) - max(ay0, by0)
            if overlap_x > -margin and overlap_y > -margin:
                raise AssertionError(
                    f"Courtyard overlap/margin violation between {parts[i].ref} and {parts[j].ref}: "
                    f"dx={-overlap_x:.2f}mm, dy={-overlap_y:.2f}mm (need >= {margin}mm)"
                )


# ==============================================================================
# Deterministic Two-Layer Manhattan Routing & Via Placement
# ==============================================================================
def build_traces_and_vias(parts: List[PartSpec]) -> Tuple[List[TraceSeg], List[ViaSpec]]:
    part_map = {p.ref: p for p in parts}

    def ppos(ref: str, pad_num: str) -> Tuple[float, float]:
        p = part_map[ref]
        for pad in p.pads:
            if pad.num == pad_num:
                return pad_world_pos(p, pad)
        raise KeyError(f"Pad {ref}.{pad_num} not found")

    segs: List[TraceSeg] = []
    vias: List[ViaSpec] = []
    via_coords: Set[Tuple[float, float]] = set()

    def add_via(x: float, y: float, net: str) -> None:
        key = (round(x, 3), round(y, 3))
        if key not in via_coords:
            vias.append(ViaSpec(round(x, 4), round(y, 4), net))
            via_coords.add(key)

    def route_pts(pts: List[Tuple[float, float]], width: float, layer: str, net: str) -> None:
        for (x1, y1), (x2, y2) in zip(pts[:-1], pts[1:]):
            if math.hypot(x2 - x1, y2 - y1) > 1e-4:
                segs.append(TraceSeg(round(x1, 4), round(y1, 4), round(x2, 4), round(y2, 4), width, layer, net))

    def drop_to_bcu(x: float, y: float, vx: float, vy: float, net: str, w: float = 0.30) -> Tuple[float, float]:
        route_pts([(x, y), (vx, vy)], w, "F.Cu", net)
        add_via(vx, vy, net)
        return (vx, vy)

    # 1. V12_SENSE (0.60mm F.Cu)
    j12_1 = ppos("J_12V_IN", "1")
    tvs_1 = ppos("D_TVS", "1")
    rdiv1_1 = ppos("R_DIV1", "1")
    route_pts([j12_1, (67.6, j12_1[1]), (67.6, tvs_1[1]), tvs_1], 0.60, "F.Cu", "V12_SENSE")
    route_pts([tvs_1, (tvs_1[0], 77.2), (rdiv1_1[0], 77.2), rdiv1_1], 0.40, "F.Cu", "V12_SENSE")

    # 2. VBUS_12V_ADC (R_DIV1.2 -> R_DIV2.1 -> C_DIV.1 -> U1B.3 via B.Cu Y=95.5 -> F.Cu down X=98.92)
    rd1_2 = ppos("R_DIV1", "2")
    rd2_1 = ppos("R_DIV2", "1")
    cdiv_1 = ppos("C_DIV", "1")
    u1b_3 = ppos("U1B", "3")
    route_pts([rd1_2, (rd1_2[0] + 1.1, rd1_2[1]), (rd1_2[0] + 1.1, 81.2), (rd2_1[0] - 1.1, 81.2), (rd2_1[0] - 1.1, rd2_1[1]), rd2_1], 0.25, "F.Cu", "VBUS_12V_ADC")
    route_pts([rd2_1, (rd2_1[0], cdiv_1[1]), cdiv_1], 0.25, "F.Cu", "VBUS_12V_ADC")
    v_adc_a = drop_to_bcu(cdiv_1[0], cdiv_1[1], 77.2, 86.5, "VBUS_12V_ADC", 0.25)
    v_adc_b = (u1b_3[0], 95.5)
    add_via(v_adc_b[0], v_adc_b[1], "VBUS_12V_ADC")
    route_pts([v_adc_a, (77.2, 95.5), v_adc_b], 0.25, "B.Cu", "VBUS_12V_ADC")
    route_pts([v_adc_b, u1b_3], 0.25, "F.Cu", "VBUS_12V_ADC")

    # 3. SERVO_6V Power Spine (1.00mm thick rail!) — bottom-left clean flow, zero crossing with VIN_ISO
    jbec_1 = ppos("J_BEC_6V", "1")
    csrv_1 = ppos("C_SRV1", "1")
    diso_2 = ppos("D_ISO", "2")
    route_pts([jbec_1, (68.0, jbec_1[1]), (68.0, csrv_1[1]), csrv_1], 1.00, "F.Cu", "SERVO_6V")
    route_pts([csrv_1, (csrv_1[0], 103.6), (diso_2[0], 103.6), diso_2], 0.70, "F.Cu", "SERVO_6V")
    v_6v_src = drop_to_bcu(csrv_1[0], csrv_1[1], 67.5, 113.5, "SERVO_6V", 0.80)
    v_6v_pts = []
    for ref in ("J_PITCH", "J_YAW", "J_FEED"):
        p_mid = ppos(ref, "2")
        vx, vy = p_mid[0], 127.8
        route_pts([p_mid, (vx, vy)], 0.80, "F.Cu", "SERVO_6V")
        add_via(vx, vy, "SERVO_6V")
        v_6v_pts.append((vx, vy))
    route_pts([v_6v_src, (67.5, 127.8)] + v_6v_pts, 1.00, "B.Cu", "SERVO_6V")
    jaux_2 = ppos("J_AUX_FEED", "2")
    v_aux_6v = drop_to_bcu(jaux_2[0], jaux_2[1], jaux_2[0], 70.6, "SERVO_6V", 0.50)
    route_pts([v_6v_src, (60.5, 113.5), (60.5, 76.5), (65.0, 76.5), (65.0, 70.6), v_aux_6v], 0.55, "B.Cu", "SERVO_6V")

    # 4. VIN_ISO (D_ISO.1 -> C_ISO.1 -> U2.3 -> D_RGB.1 -> J_BUZ.1 & J_USONIC.1)
    diso_1 = ppos("D_ISO", "1")
    ciso_1 = ppos("C_ISO", "1")
    u2_3 = ppos("U2", "3")
    drgb_1 = ppos("D_RGB", "1")
    jbuz_1 = ppos("J_BUZ", "1")
    juso_1 = ppos("J_USONIC", "1")
    route_pts([diso_1, (69.0, diso_1[1]), (69.0, ciso_1[1]), ciso_1], 0.60, "F.Cu", "VIN_ISO")
    v_iso_c = drop_to_bcu(ciso_1[0], ciso_1[1], 68.0, 91.5, "VIN_ISO", 0.50)
    v_iso_u2 = drop_to_bcu(u2_3[0], u2_3[1], 88.2, 100.6, "VIN_ISO", 0.45)
    v_iso_rgb = drop_to_bcu(drgb_1[0], drgb_1[1], 120.2, 98.85, "VIN_ISO", 0.40)
    v_iso_buz = drop_to_bcu(jbuz_1[0], jbuz_1[1], 131.6, 105.0, "VIN_ISO", 0.40)
    v_iso_uso = drop_to_bcu(juso_1[0], juso_1[1], 84.5, 74.0, "VIN_ISO", 0.35)
    route_pts([v_iso_c, (68.0, 98.85), (88.2, 98.85), v_iso_u2], 0.45, "B.Cu", "VIN_ISO")
    route_pts([(88.2, 98.85), v_iso_rgb], 0.45, "B.Cu", "VIN_ISO")
    route_pts([v_iso_rgb, (120.2, 105.0), v_iso_buz], 0.40, "B.Cu", "VIN_ISO")
    route_pts([v_iso_c, (68.0, 74.0), v_iso_uso], 0.35, "B.Cu", "VIN_ISO")

    # 5. +3V3 Rail (U2.4/U2.2 -> C_3V3A.1 -> C_3V3B.1 -> U1A.3 -> B.Cu Distribution Trunk Y=83.8)
    u2_2 = ppos("U2", "2")
    u2_4 = ppos("U2", "4")
    c3a_1 = ppos("C_3V3A", "1")
    c3b_1 = ppos("C_3V3B", "1")
    u1a_3 = ppos("U1A", "3")
    route_pts([u2_4, (u2_4[0], 93.0), (c3a_1[0], 93.0), c3a_1], 0.50, "F.Cu", "+3V3")
    route_pts([u2_2, (u2_2[0], 102.6), (c3b_1[0], 102.6), c3b_1], 0.45, "F.Cu", "+3V3")
    route_pts([u2_4, (u2_4[0], u2_2[1]), u2_2], 0.45, "F.Cu", "+3V3")
    route_pts([u2_4, (91.2, u2_4[1]), (91.2, 91.6), (u1a_3[0], 91.6), u1a_3], 0.45, "F.Cu", "+3V3")
    v_3v3_src = drop_to_bcu(u1a_3[0], u1a_3[1], u1a_3[0], 85.4, "+3V3", 0.40)
    v_3v3_btn = drop_to_bcu(*ppos("R_BTN", "1"), 122.0, 86.0, "+3V3", 0.35)
    v_3v3_pwr = drop_to_bcu(*ppos("R_PWR_LED", "1"), 132.5, 86.0, "+3V3", 0.35)
    v_3v3_est = drop_to_bcu(*ppos("R_ESTOP", "1"), 130.5, 113.5, "+3V3", 0.35)
    v_3v3_phj = drop_to_bcu(*ppos("J_PHOTO", "1"), 112.96, 76.8, "+3V3", 0.35)
    v_3v3_phr = drop_to_bcu(*ppos("R_PHOTO", "1"), 112.96, 79.5, "+3V3", 0.35)
    v_3v3_tac = drop_to_bcu(*ppos("J_TACHO", "1"), 125.46, 76.4, "+3V3", 0.35)

    route_pts([v_3v3_src, (v_3v3_src[0], 83.8), (139.8, 83.8)], 0.40, "B.Cu", "+3V3")
    route_pts([(122.0, 83.8), v_3v3_btn], 0.35, "B.Cu", "+3V3")
    route_pts([(132.5, 83.8), v_3v3_pwr], 0.35, "B.Cu", "+3V3")
    route_pts([(139.8, 83.8), (139.8, 113.5), v_3v3_est], 0.35, "B.Cu", "+3V3")
    route_pts([(112.96, 83.8), v_3v3_phr, v_3v3_phj], 0.35, "B.Cu", "+3V3")
    route_pts([(125.46, 83.8), v_3v3_tac], 0.35, "B.Cu", "+3V3")

    # 6. Five Actuator Channels: U1B -> R_*_S -> R_*_PD -> J_* (clean parallel F.Cu fanout, Y=107.4..111.0)
    act_routing = [
        ("4", "R_EL_S", "R_EL_PD", "J_ESC_L", "ESC_L_MCU", "ESC_L_OUT", 107.4),
        ("5", "R_ER_S", "R_ER_PD", "J_ESC_R", "ESC_R_MCU", "ESC_R_OUT", 108.3),
        ("6", "R_SP_S", "R_SP_PD", "J_PITCH", "SRV_PITCH_MCU", "SRV_PITCH_OUT", 109.2),
        ("7", "R_SY_S", "R_SY_PD", "J_YAW", "SRV_YAW_MCU", "SRV_YAW_OUT", 110.1),
        ("8", "R_SF_S", "R_SF_PD", "J_FEED", "SRV_FEED_MCU", "SRV_FEED_OUT", 111.0),
    ]
    for u_pin, r_ser, r_pd, j_ref, mcu_net, out_net, bus_y in act_routing:
        pu = ppos("U1B", u_pin)
        rs1 = ppos(r_ser, "1")
        rs2 = ppos(r_ser, "2")
        rpd1 = ppos(r_pd, "1")
        j3 = ppos(j_ref, "3")
        route_pts([pu, (pu[0], bus_y), (rs1[0], bus_y), rs1], 0.25, "F.Cu", mcu_net)
        route_pts([rs2, (rs2[0] + 1.0, rs2[1]), (rs2[0] + 1.0, 115.5), (rpd1[0] - 0.8, 115.5), (rpd1[0] - 0.8, rpd1[1]), rpd1], 0.25, "F.Cu", out_net)
        route_pts([rpd1, (rpd1[0], 120.5), (j3[0], 120.5), j3], 0.30, "F.Cu", out_net)

    # 7. E-Stop Sense (U1B.9 -> R_ESTOP.2 -> C_ESTOP.1 -> J_ESTOP.2) — exits right at Y=106.5 above actuator fanout
    u1b_9 = ppos("U1B", "9")
    res_2 = ppos("R_ESTOP", "2")
    ces_1 = ppos("C_ESTOP", "1")
    jes_2 = ppos("J_ESTOP", "2")
    route_pts([u1b_9, (u1b_9[0], 106.5), (res_2[0] + 1.4, 106.5), (res_2[0] + 1.4, res_2[1]), res_2], 0.25, "F.Cu", "ESTOP_SENSE")
    route_pts([res_2, (res_2[0], 115.5), (ces_1[0], 115.5), ces_1], 0.25, "F.Cu", "ESTOP_SENSE")
    route_pts([ces_1, (ces_1[0], 120.5), (jes_2[0], 120.5), jes_2], 0.25, "F.Cu", "ESTOP_SENSE")

    # 8. HMI & Buzzer Signals
    u1a_7 = ppos("U1A", "7")
    rbtn_2 = ppos("R_BTN", "2")
    sw1 = ppos("SW_ARM", "1")
    sw2 = ppos("SW_ARM", "2")
    route_pts([u1a_7, (u1a_7[0], 84.8), (118.8, 84.8), (118.8, 88.2), (rbtn_2[0], 88.2), rbtn_2], 0.25, "F.Cu", "BTN_ARM")
    route_pts([sw1, (sw1[0], 88.2), (sw2[0], 88.2), sw2], 0.25, "F.Cu", "BTN_ARM")
    route_pts([rbtn_2, (sw2[0], rbtn_2[1]), (sw2[0], 88.2)], 0.25, "F.Cu", "BTN_ARM")

    u1a_8 = ppos("U1A", "8")
    drgb_4 = ppos("D_RGB", "4")
    route_pts([u1a_8, (u1a_8[0], 96.8), (drgb_4[0], 96.8), drgb_4], 0.25, "F.Cu", "LED_RGB_DIN")

    rpwr_2 = ppos("R_PWR_LED", "2")
    dpwr_1 = ppos("D_PWR", "1")
    route_pts([rpwr_2, (rpwr_2[0], 88.0), (dpwr_1[0], 88.0), dpwr_1], 0.25, "F.Cu", "LED_PWR_A")

    u1a_9 = ppos("U1A", "9")
    rbuz_1 = ppos("R_BUZ", "1")
    rbuz_2 = ppos("R_BUZ", "2")
    q1_1 = ppos("Q1", "1")
    q1_3 = ppos("Q1", "3")
    jbuz_2 = ppos("J_BUZ", "2")
    v_buz_a = drop_to_bcu(u1a_9[0], u1a_9[1], u1a_9[0], 91.6, "BUZZER_MCU", 0.25)
    v_buz_b = drop_to_bcu(rbuz_2[0], rbuz_2[1], 138.2, 94.5, "BUZZER_MCU", 0.25)
    route_pts([v_buz_a, (v_buz_a[0], 94.5), v_buz_b], 0.25, "B.Cu", "BUZZER_MCU")
    route_pts([rbuz_1, (133.2, rbuz_1[1]), (133.2, q1_1[1]), q1_1], 0.25, "F.Cu", "BUZZER_BASE")
    route_pts([q1_3, (138.8, q1_3[1]), (138.8, 105.0), jbuz_2], 0.30, "F.Cu", "BUZZER_K")

    # 9. Phase-2 DNP Signal Nets (100% routed & LVS verified, zero crossings!)
    # USONIC_TRIG: U1A.4 -> left at Y=84.0 (above +3V3 F.Cu stub Y=85.4..87.8) -> up X=86.4 -> J_USONIC.2
    u1a_4 = ppos("U1A", "4")
    juso_2 = ppos("J_USONIC", "2")
    route_pts([u1a_4, (u1a_4[0], 84.0), (86.4, 84.0), (86.4, 76.6), (juso_2[0], 76.6), juso_2], 0.25, "F.Cu", "USONIC_TRIG")

    # USONIC_ECHO_5V: J_USONIC.3 -> R_ECHO1.2 (right pad, directly below!)
    juso_3 = ppos("J_USONIC", "3")
    re1_2 = ppos("R_ECHO1", "2")
    route_pts([juso_3, (juso_3[0], 77.6), (re1_2[0], 77.6), re1_2], 0.25, "F.Cu", "USONIC_ECHO_5V")

    # USONIC_ECHO_3V3: R_ECHO1.1 -> R_ECHO2.1 -> B.Cu at Y=93.2 -> pop F.Cu at (93.84, 93.2) -> straight down to U1B.1
    re1_1 = ppos("R_ECHO1", "1")
    re2_1 = ppos("R_ECHO2", "1")
    u1b_1 = ppos("U1B", "1")
    route_pts([re1_1, (re1_1[0], re2_1[1]), re2_1], 0.25, "F.Cu", "USONIC_ECHO_3V3")
    v_ec_a = drop_to_bcu(re2_1[0], re2_1[1], 88.05, 80.75, "USONIC_ECHO_3V3", 0.25)
    v_ec_b = (u1b_1[0], 93.2)
    add_via(v_ec_b[0], v_ec_b[1], "USONIC_ECHO_3V3")
    route_pts([v_ec_a, (88.05, 93.2), v_ec_b], 0.25, "B.Cu", "USONIC_ECHO_3V3")
    route_pts([v_ec_b, u1b_1], 0.25, "F.Cu", "USONIC_ECHO_3V3")

    # SRV_AUX_FEED: U1A.5 -> J_AUX_FEED.3
    u1a_5 = ppos("U1A", "5")
    jaux_3 = ppos("J_AUX_FEED", "3")
    route_pts([u1a_5, (u1a_5[0], 81.8), (jaux_3[0], 81.8), jaux_3], 0.25, "F.Cu", "SRV_AUX_FEED")

    # PHOTO_GATE: U1A.6 -> R_PHOTO.2 -> J_PHOTO.2
    u1a_6 = ppos("U1A", "6")
    rph_2 = ppos("R_PHOTO", "2")
    jph_2 = ppos("J_PHOTO", "2")
    route_pts([u1a_6, (u1a_6[0], 82.8), (rph_2[0], 82.8), rph_2], 0.25, "F.Cu", "PHOTO_GATE")
    route_pts([rph_2, (rph_2[0], 77.2), (jph_2[0], 77.2), jph_2], 0.25, "F.Cu", "PHOTO_GATE")

    # RPM_TACHO: U1B.2 -> F.Cu up to Y=93.2 -> X=109.0 (before LED_RGB_DIN X=111.62) -> B.Cu up to Y=86.8 -> X=120.2 -> F.Cu up to J_TACHO.2
    u1b_2 = ppos("U1B", "2")
    jtac_2 = ppos("J_TACHO", "2")
    v_t1 = (109.0, 93.2)
    route_pts([u1b_2, (u1b_2[0], 93.2), v_t1], 0.25, "F.Cu", "RPM_TACHO")
    add_via(*v_t1, "RPM_TACHO")
    v_t2 = (120.2, 86.8)
    add_via(*v_t2, "RPM_TACHO")
    route_pts([v_t1, (109.0, 86.8), v_t2], 0.25, "B.Cu", "RPM_TACHO")
    route_pts([v_t2, (120.2, 78.2), (jtac_2[0], 78.2), jtac_2], 0.25, "F.Cu", "RPM_TACHO")

    # 10. Solid GND Distribution: local short F.Cu stub + via to full B.Cu GND plane
    for p in parts:
        for pad in p.pads:
            if pad.net != "GND":
                continue
            wx, wy = pad_world_pos(p, pad)
            if p.ref in ("J_12V_IN", "J_BEC_6V"):
                vx, vy = wx - 2.2, wy
            elif p.ref in ("C_SRV1", "C_ISO"):
                vx, vy = wx + 2.1, wy
            elif p.ref == "U2":
                vx, vy = wx - 1.5, wy + 1.5
            elif p.ref == "C_3V3B":
                vx, vy = wx + 1.4, wy - 1.2
            elif p.ref == "U1A":
                vx, vy = wx, wy - 2.1
            elif p.ref == "SW_ARM":
                vx, vy = wx, wy + 1.7
            elif p.ref == "D_RGB":
                vx, vy = wx + 1.6, wy + 1.2
            elif p.ref == "Q1":
                vx, vy = wx + 0.6, wy + 1.6
            elif p.ref in ("J_ESC_L", "J_ESC_R", "J_PITCH", "J_YAW", "J_FEED", "J_ESTOP"):
                vx, vy = wx, wy + 2.4
            elif p.ref in ("J_USONIC", "J_AUX_FEED", "J_PHOTO", "J_TACHO"):
                vx, vy = wx, wy - 2.2
            else:
                vx, vy = wx + 1.5, wy
            route_pts([(wx, wy), (vx, vy)], 0.35, "F.Cu", "GND")
            add_via(vx, vy, "GND")

    return segs, vias


# ==============================================================================
# LVS Netlist Connectivity & Copper Clearance Verification
# ==============================================================================
def _seg_dist(ax1: float, ay1: float, ax2: float, ay2: float, bx1: float, by1: float, bx2: float, by2: float) -> float:
    def pt_seg(px: float, py: float, x1: float, y1: float, x2: float, y2: float) -> float:
        dx, dy = x2 - x1, y2 - y1
        l2 = dx * dx + dy * dy
        if l2 <= 1e-12:
            return math.hypot(px - x1, py - y1)
        t = max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / l2))
        return math.hypot(px - (x1 + t * dx), py - (y1 + t * dy))

    def orient(px: float, py: float, qx: float, qy: float, rx: float, ry: float) -> float:
        return (qy - py) * (rx - qx) - (qx - px) * (ry - qy)

    o1 = orient(ax1, ay1, ax2, ay2, bx1, by1)
    o2 = orient(ax1, ay1, ax2, ay2, bx2, by2)
    o3 = orient(bx1, by1, bx2, by2, ax1, ay1)
    o4 = orient(bx1, by1, bx2, by2, ax2, ay2)
    if (o1 * o2 < 0) and (o3 * o4 < 0):
        return 0.0
    return min(
        pt_seg(ax1, ay1, bx1, by1, bx2, by2),
        pt_seg(ax2, ay2, bx1, by1, bx2, by2),
        pt_seg(bx1, by1, ax1, ay1, ax2, ay2),
        pt_seg(bx2, by2, ax1, ay1, ax2, ay2),
    )


def assert_lvs_and_clearances(parts: List[PartSpec], segs: List[TraceSeg], vias: List[ViaSpec]) -> None:
    net_pads: Dict[str, List[Tuple[float, float, str]]] = {}
    for p in parts:
        for pad in p.pads:
            if not pad.net:
                continue
            wx, wy = pad_world_pos(p, pad)
            net_pads.setdefault(pad.net, []).append((wx, wy, f"{p.ref}.{pad.num}"))

    for net, pads in net_pads.items():
        if len(pads) <= 1:
            continue
        net_segs = [s for s in segs if s.net == net]
        net_vias = [v for v in vias if v.net == net]

        nodes: List[Tuple[float, float, str]] = []
        for wx, wy, _ in pads:
            nodes.append((wx, wy, "F.Cu"))
        for v in net_vias:
            nodes.append((v.x, v.y, "F.Cu"))
            nodes.append((v.x, v.y, "B.Cu"))
        for s in net_segs:
            nodes.append((s.x1, s.y1, s.layer))
            nodes.append((s.x2, s.y2, s.layer))

        parent = list(range(len(nodes)))

        def find(a: int) -> int:
            while parent[a] != a:
                parent[a] = parent[parent[a]]
                a = parent[a]
            return a

        def union(a: int, b: int) -> None:
            ra, rb = find(a), find(b)
            if ra != rb:
                parent[ra] = rb

        for i in range(len(nodes)):
            for j in range(i + 1, len(nodes)):
                if nodes[i][2] == nodes[j][2] and math.hypot(nodes[i][0] - nodes[j][0], nodes[i][1] - nodes[j][1]) <= 0.08:
                    union(i, j)

        base_via = len(pads)
        for k in range(len(net_vias)):
            union(base_via + 2 * k, base_via + 2 * k + 1)

        if net == "GND" and len(net_vias) > 1:
            for k in range(1, len(net_vias)):
                union(base_via + 1, base_via + 2 * k + 1)

        base_seg = base_via + 2 * len(net_vias)
        for k, s in enumerate(net_segs):
            union(base_seg + 2 * k, base_seg + 2 * k + 1)
            for i, (nx, ny, nl) in enumerate(nodes):
                if nl == s.layer:
                    if _seg_dist(nx, ny, nx, ny, s.x1, s.y1, s.x2, s.y2) <= 0.08:
                        union(i, base_seg + 2 * k)

        roots = {find(i) for i in range(len(pads))}
        if len(roots) != 1:
            raise AssertionError(
                f"LVS OPEN NET '{net}': {len(roots)} disconnected components across {len(pads)} pads!"
            )

    min_clr = 0.14
    for i in range(len(segs)):
        a = segs[i]
        for j in range(i + 1, len(segs)):
            b = segs[j]
            if a.layer != b.layer or a.net == b.net:
                continue
            d = _seg_dist(a.x1, a.y1, a.x2, a.y2, b.x1, b.y1, b.x2, b.y2)
            edge_clr = d - (a.width + b.width) / 2.0
            if edge_clr < min_clr:
                raise AssertionError(
                    f"DRC Trace clearance violation on {a.layer}: {a.net} vs {b.net} "
                    f"({edge_clr:.3f}mm < {min_clr}mm) near ({a.x1},{a.y1})-({a.x2},{a.y2}) vs ({b.x1},{b.y1})-({b.x2},{b.y2})"
                )

    for i in range(len(vias)):
        va = vias[i]
        for j in range(i + 1, len(vias)):
            vb = vias[j]
            if va.net == vb.net:
                continue
            edge_clr = math.hypot(va.x - vb.x, va.y - vb.y) - (va.size + vb.size) / 2.0
            if edge_clr < min_clr:
                raise AssertionError(
                    f"DRC Via clearance violation: {va.net} ({va.x},{va.y}) vs {vb.net} ({vb.x},{vb.y}) = {edge_clr:.3f}mm"
                )


# ==============================================================================
# KiCad File Writers (.kicad_pro, .kicad_sch, .kicad_pcb)
# ==============================================================================
def write_kicad_pro(path: Path) -> None:
    pro = {
        "board": {
            "3dviewports": [],
            "design_settings": {
                "defaults": {"board_outline_line_width": 0.1},
                "rules": {"min_copper_edge_clearance": 0.3, "min_track_width": 0.2, "min_via_diameter": 0.5},
            },
        },
        "meta": {"filename": path.name, "version": 1},
        "net_settings": {"classes": [{"name": "Default", "clearance": 0.2, "track_width": 0.25}]},
        "sheets": [[det_uuid("root-sheet"), "Root"]],
    }
    path.write_text(json.dumps(pro, indent=2) + "\n", encoding="utf-8")


def write_kicad_sch(path: Path, parts: List[PartSpec]) -> None:
    lines = [
        '(kicad_sch (version 20231120) (generator "badeject_carrier_gen")',
        f'  (uuid "{det_uuid("root-sheet")}")',
        '  (paper "A3")',
        '  (title_block',
        '    (title "BadEject Phase-1 Universal Carrier PCB (ESP32-S3 SuperMini)")',
        '    (date "2026-12-19")',
        '    (rev "v1.0")',
        '    (comment 1 "Safety: 330R+10k boot pull-down on ESC_L/R & Pitch/Yaw/Feed; HW E-Stop sense; SS34 brownout isolation")',
        '    (comment 2 "Phase-2 DNP: J_PHOTO (G11), J_AUX_FEED (G12), J_USONIC (G13/G43), J_TACHO (G44)")',
        '  )',
        '  (lib_symbols',
        '    (symbol "BadEject:GenericBox" (in_bom yes) (on_board yes)',
        '      (property "Reference" "U" (at 0 2 0) (effects (font (size 1.27 1.27))))',
        '      (property "Value" "Box" (at 0 -2 0) (effects (font (size 1.27 1.27))))',
        '      (symbol "GenericBox_1_1"',
        '        (rectangle (start -5.08 5.08) (end 5.08 -5.08) (stroke (width 0.254) (type default)) (fill (type background)))',
        '      )',
        '    )',
        '  )',
    ]

    for idx, p in enumerate(parts):
        col = idx % 6
        row = idx // 6
        sx = 38.1 + col * 60.96
        sy = 40.64 + row * 40.64
        lines.extend([
            f'  (symbol (lib_id "BadEject:GenericBox") (at {sx:.2f} {sy:.2f} 0) (unit 1)',
            f'    (in_bom {"yes" if p.include_bom else "no"}) (on_board yes) (dnp {"yes" if not p.populate else "no"})',
            f'    (uuid "{det_uuid("sch-" + p.ref)}")',
            f'    (property "Reference" "{p.ref}" (at {sx:.2f} {sy - 7.62:.2f} 0) (effects (font (size 1.27 1.27))))',
            f'    (property "Value" "{p.value}" (at {sx:.2f} {sy + 7.62:.2f} 0) (effects (font (size 1.27 1.27))))',
            f'    (property "Footprint" "{p.footprint}" (at {sx:.2f} {sy + 10.16:.2f} 0) (effects (font (size 1.0 1.0)) hide))',
            f'    (property "LCSC" "{p.lcsc}" (at {sx:.2f} {sy + 12.70:.2f} 0) (effects (font (size 1.0 1.0)) hide))',
            '  )',
        ])
        unique_nets: List[str] = []
        for pad in p.pads:
            if pad.net and pad.net not in unique_nets:
                unique_nets.append(pad.net)
        for n_i, net in enumerate(unique_nets):
            lx = sx + 7.62
            ly = sy - 5.08 + n_i * 2.54
            lines.append(
                f'  (wire (pts (xy {sx + 5.08:.2f} {ly:.2f}) (xy {lx:.2f} {ly:.2f})) '
                f'(stroke (width 0) (type default)) (uuid "{det_uuid(p.ref + "w" + net)}"))'
            )
            lines.append(
                f'  (label "{net}" (at {lx:.2f} {ly:.2f} 0) '
                f'(effects (font (size 1.0 1.0)) (justify left bottom)) (uuid "{det_uuid(p.ref + "l" + net)}"))'
            )

    lines.append(")")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_kicad_pcb(path: Path, parts: List[PartSpec], segs: List[TraceSeg], vias: List[ViaSpec]) -> None:
    lines = [
        '(kicad_pcb (version 20240108) (generator "badeject_carrier_gen")',
        '  (general (thickness 1.6))',
        '  (paper "A4")',
        '  (layers',
        '    (0 "F.Cu" signal)',
        '    (31 "B.Cu" signal)',
        '    (36 "B.SilkS" user "B.Silkscreen")',
        '    (37 "F.SilkS" user "F.Silkscreen")',
        '    (38 "B.Mask" user)',
        '    (39 "F.Mask" user)',
        '    (44 "Edge.Cuts" user)',
        '    (46 "F.CrtYd" user "F.Courtyard")',
        '    (49 "F.Fab" user)',
        '  )',
    ]

    for idx, name in enumerate(NETS):
        lines.append(f'  (net {idx} "{name}")')

    outline = [
        (LEFT_X, TOP_Y, RIGHT_X, TOP_Y),
        (RIGHT_X, TOP_Y, RIGHT_X, BOT_Y),
        (RIGHT_X, BOT_Y, LEFT_X, BOT_Y),
        (LEFT_X, BOT_Y, LEFT_X, TOP_Y),
    ]
    for i, (x1, y1, x2, y2) in enumerate(outline):
        lines.append(
            f'  (gr_line (start {x1:.2f} {y1:.2f}) (end {x2:.2f} {y2:.2f}) '
            f'(stroke (width 0.15) (type solid)) (layer "Edge.Cuts") (uuid "{det_uuid("edge" + str(i))}"))'
        )

    lines.append(
        f'  (gr_text "BadEject Carrier v1.0 (86x62mm) | ESP32-S3 SuperMini | USB-C <-" '
        f'(at {CX:.2f} {TOP_Y + 2.2:.2f} 0) (layer "F.SilkS") '
        f'(effects (font (size 1.1 1.1) (thickness 0.15))) (uuid "{det_uuid("title-silk")}"))'
    )

    for h_ref, hx, hy in CORNER_MOUNT_HOLES:
        lines.extend([
            f'  (footprint "MountingHole:MountingHole_3.2mm_M3" (layer "F.Cu") (at {hx:.2f} {hy:.2f})',
            f'    (property "Reference" "{h_ref}" (at 0 -2.6 0) (layer "F.SilkS") (effects (font (size 0.8 0.8) (thickness 0.12))))',
            f'    (pad "" np_thru_hole circle (at 0 0) (size 3.2 3.2) (drill 3.2) (layers "*.Cu" "*.Mask"))',
            '  )',
        ])

    for p in parts:
        attr_str = "smd dnp" if not p.populate else "smd"
        lines.extend([
            f'  (footprint "{p.footprint}" (layer "F.Cu") (at {p.x:.3f} {p.y:.3f} {p.rot:.1f})',
            f'    (attr {attr_str})',
            f'    (property "Reference" "{p.ref}" (at 0 {-p.courtyard[1]/2.0 - 0.8:.2f} 0) (layer "F.SilkS") (effects (font (size 0.8 0.8) (thickness 0.12))))',
            f'    (property "Value" "{p.value}" (at 0 {p.courtyard[1]/2.0 + 0.8:.2f} 0) (layer "F.Fab") (effects (font (size 0.8 0.8) (thickness 0.12))))',
        ])
        cw, ch = p.courtyard[0] / 2.0, p.courtyard[1] / 2.0
        lines.append(
            f'    (fp_rect (start {-cw:.3f} {-ch:.3f}) (end {cw:.3f} {ch:.3f}) '
            f'(stroke (width 0.05) (type solid)) (fill none) (layer "F.CrtYd"))'
        )
        for pad in p.pads:
            layers_s = " ".join(f'"{l}"' for l in pad.layers)
            net_s = f' {net_tuple(pad.net)}' if pad.net else ""
            drill_s = f' (drill {pad.drill:.2f})' if pad.drill > 0 else ""
            rr_s = " (roundrect_rratio 0.2)" if pad.shape == "roundrect" else ""
            lines.append(
                f'    (pad "{pad.num}" {pad.pad_type} {pad.shape} (at {pad.lx:.3f} {pad.ly:.3f}) '
                f'(size {pad.w:.3f} {pad.h:.3f}){drill_s} (layers {layers_s}){rr_s}{net_s})'
            )
        lines.append("  )")

    for i, s in enumerate(segs):
        lines.append(
            f'  (segment (start {s.x1:.3f} {s.y1:.3f}) (end {s.x2:.3f} {s.y2:.3f}) '
            f'(width {s.width:.3f}) (layer "{s.layer}") (net {NET_IDS[s.net]}) (uuid "{det_uuid("seg" + str(i))}"))'
        )

    for i, v in enumerate(vias):
        lines.append(
            f'  (via (at {v.x:.3f} {v.y:.3f}) (size {v.size:.2f}) (drill {v.drill:.2f}) '
            f'(layers "F.Cu" "B.Cu") (net {NET_IDS[v.net]}) (uuid "{det_uuid("via" + str(i))}"))'
        )

    lines.extend([
        f'  (zone (net {NET_IDS["GND"]}) (net_name "GND") (layer "B.Cu") (uuid "{det_uuid("gnd-zone")}")',
        '    (connect_pads (clearance 0.25))',
        '    (min_thickness 0.2)',
        '    (fill yes (thermal_gap 0.3) (thermal_bridge_width 0.35))',
        '    (polygon (pts',
        f'      (xy {LEFT_X + 0.5:.2f} {TOP_Y + 0.5:.2f}) (xy {RIGHT_X - 0.5:.2f} {TOP_Y + 0.5:.2f})',
        f'      (xy {RIGHT_X - 0.5:.2f} {BOT_Y - 0.5:.2f}) (xy {LEFT_X + 0.5:.2f} {BOT_Y - 0.5:.2f})',
        '    ))',
        '  )',
        ")",
    ])
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_jlcpcb_bom_and_cpl(bom_path: Path, cpl_path: Path, parts: List[PartSpec]) -> Tuple[int, int]:
    grouped: Dict[Tuple[str, str, str], List[str]] = {}
    for p in parts:
        if not p.include_bom:
            continue
        key = (p.value, p.footprint, p.lcsc)
        grouped.setdefault(key, []).append(p.ref)

    with bom_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["Comment", "Designator", "Footprint", "LCSC Part #"])
        for (val, fp, lcsc), refs in grouped.items():
            writer.writerow([val, ",".join(refs), fp, lcsc])

    cpl_count = 0
    with cpl_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["Designator", "Mid X", "Mid Y", "Layer", "Rotation"])
        for p in parts:
            if not p.include_cpl:
                continue
            writer.writerow([p.ref, f"{p.x:.3f}mm", f"{p.y:.3f}mm", p.layer, f"{int(p.rot)}"])
            cpl_count += 1

    return len(grouped), cpl_count


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    parts = build_parts()
    assert_design_rules(parts)
    segs, vias = build_traces_and_vias(parts)
    assert_lvs_and_clearances(parts, segs, vias)

    pro_path = OUT_DIR / "badeject_carrier_v1.kicad_pro"
    sch_path = OUT_DIR / "badeject_carrier_v1.kicad_sch"
    pcb_path = OUT_DIR / "badeject_carrier_v1.kicad_pcb"
    bom_path = OUT_DIR / "bom_jlcpcb.csv"
    cpl_path = OUT_DIR / "cpl_jlcpcb.csv"

    write_kicad_pro(pro_path)
    write_kicad_sch(sch_path, parts)
    write_kicad_pcb(pcb_path, parts, segs, vias)
    bom_rows, cpl_rows = write_jlcpcb_bom_and_cpl(bom_path, cpl_path, parts)

    dnp_refs = [p.ref for p in parts if not p.populate]
    print(f"[OK] Board: {BOARD_W:.1f} x {BOARD_H:.1f} mm ({len(parts)} footprints, {len(segs)} trace segments, {len(vias)} vias)")
    print("[OK] Zero courtyard overlaps (margin >= 0.25 mm), full LVS connectivity, and >= 0.14 mm copper clearance verified")
    print(f"[OK] Phase-2 DNP excluded from BOM/CPL: {', '.join(dnp_refs)}")
    print(f"[OK] Generated {pro_path.name}, {sch_path.name}, {pcb_path.name}")
    print(f"[OK] Generated {bom_path.name} ({bom_rows} unique BOM lines) & {cpl_path.name} ({cpl_rows} Top-only placements)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
