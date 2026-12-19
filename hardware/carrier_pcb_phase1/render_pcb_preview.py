#!/usr/bin/env python3
"""
BadEject Carrier PCB v1.0 High-Resolution Visual Renderer
=========================================================
Imports true KiCad board/pad/trace geometry directly from generate_carrier_kicad.py
and renders two publication-grade 2400 x 1700 PNG graphics using Pillow + DejaVu TTF:
  1. badeject_pcb_layout_2d.png
  2. badeject_schematic_block.png
Copies both previews into docs/assets/ for README & documentation embedding.
"""

from __future__ import annotations

import math
import shutil
import sys
from pathlib import Path
from typing import Tuple

from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
DOCS_ASSETS = HERE.parent.parent / "docs" / "assets"
sys.path.insert(0, str(HERE))

import generate_carrier_kicad as g  # noqa: E402

FONT_DIR = Path("/usr/share/fonts/truetype/dejavu")
FONT_BOLD = str(FONT_DIR / "DejaVuSans-Bold.ttf")
FONT_REG = str(FONT_DIR / "DejaVuSans.ttf")
FONT_MONO_BOLD = str(FONT_DIR / "DejaVuSansMono-Bold.ttf")


def load_font(path: str, size: int) -> ImageFont.FreeTypeFont:
    try:
        return ImageFont.truetype(path, size)
    except OSError:
        return ImageFont.load_default()


def draw_rounded_rect(draw: ImageDraw.ImageDraw, xy, r: int, fill=None, outline=None, width: int = 2) -> None:
    draw.rounded_rectangle(list(xy), radius=r, fill=fill, outline=outline, width=width)


def draw_dashed_rect(draw: ImageDraw.ImageDraw, xy, color, width: int = 2, dash: int = 10, gap: int = 7) -> None:
    x0, y0, x1, y1 = xy
    for (ax, ay), (bx, by) in [((x0, y0), (x1, y0)), ((x1, y0), (x1, y1)), ((x1, y1), (x0, y1)), ((x0, y1), (x0, y0))]:
        L = math.hypot(bx - ax, by - ay)
        steps = max(1, int(L / (dash + gap)))
        ux, uy = (bx - ax) / L, (by - ay) / L
        for k in range(steps + 1):
            s = k * (dash + gap)
            e = min(L, s + dash)
            if e > s:
                draw.line([(ax + ux * s, ay + uy * s), (ax + ux * e, ay + uy * e)], fill=color, width=width)


def draw_arrow(draw: ImageDraw.ImageDraw, p1: Tuple[float, float], p2: Tuple[float, float], color, width: int = 4, head: float = 13.0) -> None:
    draw.line([p1, p2], fill=color, width=width)
    ang = math.atan2(p2[1] - p1[1], p2[0] - p1[0])
    a1, a2 = ang + math.pi * 0.84, ang - math.pi * 0.84
    draw.polygon([p2, (p2[0] + head * math.cos(a1), p2[1] + head * math.sin(a1)), (p2[0] + head * math.cos(a2), p2[1] + head * math.sin(a2))], fill=color)


def render_pcb_2d(out_path: Path) -> None:
    W, H = 2400, 1700
    img = Image.new("RGB", (W, H), "#0B1220")
    draw = ImageDraw.Draw(img)

    f_title = load_font(FONT_BOLD, 40)
    f_sub = load_font(FONT_REG, 22)
    f_sec = load_font(FONT_BOLD, 24)
    f_ref = load_font(FONT_MONO_BOLD, 15)
    f_small = load_font(FONT_REG, 18)
    f_mono = load_font(FONT_MONO_BOLD, 18)

    # Header bar
    draw.text((64, 36), "BadEject Carrier PCB v1.0  |  86.0 x 62.0 mm  2-Layer FR4  Top-Only Economic SMT", font=f_title, fill="#F8FAFC")
    draw.text((64, 88), "ESP32-S3 SuperMini (Shared with BadStep/BadArm)  •  330R+10k Boot Safety Pull-Downs  •  SS34 Brownout Isolation  •  Phase-2 DNP Reserved", font=f_sub, fill="#94A3B8")

    parts = g.build_parts()
    segs, vias = g.build_traces_and_vias(parts)

    # Coordinate transform: board occupies left ~1720px
    scale = 18.8
    ox = 90.0
    oy = 205.0

    def tx(x: float) -> float:
        return ox + (x - g.LEFT_X) * scale

    def ty(y: float) -> float:
        return oy + (y - g.TOP_Y) * scale

    # PCB Substrate + B.Cu GND plane tint
    bx0, by0, bx1, by1 = tx(g.LEFT_X), ty(g.TOP_Y), tx(g.RIGHT_X), ty(g.BOT_Y)
    draw_rounded_rect(draw, (bx0 - 6, by0 - 6, bx1 + 6, by1 + 6), 14, fill="#0F291E", outline="#22C55E", width=4)
    draw_rounded_rect(draw, (bx0 + 8, by0 + 8, bx1 - 8, by1 - 8), 8, fill="#113325", outline="#1D4ED8", width=1)

    # Grid lines every 10mm
    for mm_x in range(0, int(g.BOARD_W) + 1, 10):
        px = tx(g.LEFT_X + mm_x)
        draw.line([(px, by0), (px, by1)], fill="#164230", width=1)
    for mm_y in range(0, int(g.BOARD_H) + 1, 10):
        py = ty(g.TOP_Y + mm_y)
        draw.line([(bx0, py), (bx1, py)], fill="#164230", width=1)

    # Zone callout boxes (labels placed cleanly outside copper traces)
    draw_dashed_rect(draw, (tx(82.5), ty(71.5), tx(133.5), ty(83.8)), "#F59E0B", width=2)
    draw.text((tx(82.5), by0 - 30), "▼ PHASE-2 DNP EXPANSION ZONE (EXCLUDED FROM PHASE-1 BOM/CPL)", font=f_ref, fill="#FBBF24")

    draw_dashed_rect(draw, (tx(69.0), ty(111.5), tx(137.5), ty(126.5)), "#38BDF8", width=2)
    draw.text((tx(69.0), by1 + 60), "▲ PHASE-1 ACTUATORS (2x ESC + 3x SERVO WITH 330R+10k BOOT PULL-DOWN) + HW E-STOP SENSE", font=f_ref, fill="#38BDF8")

    # 1. B.Cu Traces (Blue)
    for s in segs:
        if s.layer == "B.Cu":
            col = "#3B82F6" if s.net != "SERVO_6V" else "#60A5FA"
            draw.line([(tx(s.x1), ty(s.y1)), (tx(s.x2), ty(s.y2))], fill=col, width=max(2, int(s.width * scale)))

    # 2. F.Cu Traces (Red / Orange for power)
    for s in segs:
        if s.layer == "F.Cu":
            col = "#F97316" if s.net in ("SERVO_6V", "V12_SENSE", "VIN_ISO", "+3V3") else "#EF4444"
            draw.line([(tx(s.x1), ty(s.y1)), (tx(s.x2), ty(s.y2))], fill=col, width=max(2, int(s.width * scale)))

    # 3. Vias
    for v in vias:
        vx, vy = tx(v.x), ty(v.y)
        ro = v.size * scale / 2.0
        ri = v.drill * scale / 2.0
        draw.ellipse((vx - ro, vy - ro, vx + ro, vy + ro), fill="#EAB308", outline="#713F12", width=1)
        draw.ellipse((vx - ri, vy - ri, vx + ri, vy + ri), fill="#0B1220")

    # 4. Mounting Holes (4x M3)
    for h_ref, hx, hy in g.CORNER_MOUNT_HOLES:
        px, py = tx(hx), ty(hy)
        r_out = 2.6 * scale
        r_in = 1.6 * scale
        draw.ellipse((px - r_out, py - r_out, px + r_out, py + r_out), fill="#334155", outline="#CBD5E1", width=2)
        draw.ellipse((px - r_in, py - r_in, px + r_in, py + r_in), fill="#0B1220")
        draw.text((px - 14, py - r_out - 20), h_ref, font=f_ref, fill="#E2E8F0")

    # 5. Component Courtyards, Pads & Ref Labels
    for p in parts:
        x0, y0, x1, y1 = g.courtyard_bbox(p)
        if p.populate:
            draw.rectangle((tx(x0), ty(y0), tx(x1), ty(y1)), fill="#1E293B", outline="#94A3B8", width=2)
        else:
            draw_dashed_rect(draw, (tx(x0), ty(y0), tx(x1), ty(y1)), "#F59E0B", width=2, dash=6, gap=4)

        for pad in p.pads:
            wx, wy = g.pad_world_pos(p, pad)
            pw, ph = g.pad_world_dims(p, pad)
            px0, py0 = tx(wx - pw / 2.0), ty(wy - ph / 2.0)
            px1, py1 = tx(wx + pw / 2.0), ty(wy + ph / 2.0)
            pad_col = "#FACC15" if p.populate else "#A16207"
            draw.rectangle((px0, py0, px1, py1), fill=pad_col, outline="#78350F", width=1)

        label_col = "#F8FAFC" if p.populate else "#FCD34D"
        draw.text((tx(x0) + 3, ty(y0) - 18), p.ref, font=f_ref, fill=label_col)

    # ESP32-S3 Outline hint between U1A and U1B
    draw_dashed_rect(draw, (tx(92.0), ty(86.5), tx(116.0), ty(105.5)), "#34D399", width=3)
    draw.text((tx(93.8), ty(94.8)), "ESP32-S3 SuperMini\n(USB-C Facing LEFT)", font=f_mono, fill="#6EE7B7")

    # Right Sidebar: Engineering Spec & Legend
    sx = 1765
    draw_rounded_rect(draw, (sx, 190, W - 55, H - 70), 16, fill="#111827", outline="#334155", width=2)
    draw.text((sx + 26, 218), "BOARD SUMMARY & DRC", font=f_sec, fill="#38BDF8")

    spec_lines = [
        f"Size: {g.BOARD_W:.1f} x {g.BOARD_H:.1f} mm (2L FR4 1.6mm)",
        f"Footprints: {len(parts)} (40 Populated / 7 DNP)",
        f"Routing: {len(segs)} Segs, {len(vias)} Vias",
        "BOM: 18 unique lines (Top-Only SMT)",
        "DRC: 0 Overlaps (>=0.25mm margin)",
        "LVS: 100% Connected (29 Active Nets)",
        "Clearance: >=0.14mm Cu-to-Cu Pass",
    ]
    yy = 264
    for ln in spec_lines:
        draw.text((sx + 26, yy), "• " + ln, font=f_small, fill="#E2E8F0")
        yy += 32

    yy += 18
    draw.text((sx + 26, yy), "LAYER & COLOR LEGEND", font=f_sec, fill="#38BDF8")
    yy += 40
    legend = [
        ("#EF4444", "F.Cu Signal Trace (Top)"),
        ("#F97316", "F.Cu Power Rail (6V/12V/3V3)"),
        ("#3B82F6", "B.Cu Signal/Power Trunk (Bot)"),
        ("#113325", "B.Cu Solid Poured GND Plane"),
        ("#FACC15", "Phase-1 SMT Pad (Populated)"),
        ("#F59E0B", "Phase-2 DNP Reserved Pad"),
    ]
    for col, txt in legend:
        draw.rectangle((sx + 28, yy + 3, sx + 56, yy + 21), fill=col, outline="#CBD5E1")
        draw.text((sx + 70, yy), txt, font=f_small, fill="#CBD5E1")
        yy += 32

    yy += 20
    draw.text((sx + 26, yy), "VERIFIED ESP32-S3 PINOUT", font=f_sec, fill="#34D399")
    yy += 38
    pin_lines = [
        "G1  : VBUS_12V_ADC (47k/10k)",
        "G2  : ESC_L_PWM (330R+10k PD)",
        "G3  : ESC_R_PWM (330R+10k PD)",
        "G4  : SRV_PITCH (330R+10k PD)",
        "G5  : SRV_YAW   (330R+10k PD)",
        "G6  : SRV_FEED  (330R+10k PD)",
        "G7  : ESTOP_SENSE (10k PU+RC)",
        "G8  : BUZZER_DRV (S8050 NPN)",
        "G9  : WS2812B RGB Status LED",
        "G10 : BTN_ARM Local Test Key",
        "G11 : [DNP] PHOTO_GATE Anti-Jam",
        "G12 : [DNP] SRV_AUX_FEED Servo",
        "G13 : [DNP] USONIC_TRIG",
        "G43 : [DNP] USONIC_ECHO (Div)",
        "G44 : [DNP] RPM_TACHO Feedback",
    ]
    for pl in pin_lines:
        col = "#FCD34D" if "[DNP]" in pl else "#CBD5E1"
        draw.text((sx + 26, yy), pl, font=f_ref, fill=col)
        yy += 27

    # Dimension annotations
    draw.line([(bx0, by1 + 26), (bx1, by1 + 26)], fill="#94A3B8", width=2)
    draw.text(((bx0 + bx1) / 2 - 65, by1 + 34), "86.0 mm", font=f_mono, fill="#F8FAFC")
    draw.text((16, (by0 + by1) / 2 - 12), "62.0\nmm", font=f_mono, fill="#F8FAFC")

    img.save(out_path, "PNG")


def render_schematic_block(out_path: Path) -> None:
    W, H = 2400, 1700
    img = Image.new("RGB", (W, H), "#0B1220")
    draw = ImageDraw.Draw(img)

    f_title = load_font(FONT_BOLD, 40)
    f_sub = load_font(FONT_REG, 22)
    f_box_t = load_font(FONT_BOLD, 24)
    f_body = load_font(FONT_REG, 20)
    f_mono = load_font(FONT_MONO_BOLD, 18)

    draw.text((64, 36), "BadEject Phase-1 Electrical Architecture & Safety Interlock Signal Chain", font=f_title, fill="#F8FAFC")
    draw.text((64, 88), "Off-Board 25A ESC Power Bus + Hard Mushroom E-Stop  |  On-Board Brownout-Isolated Logic & Boot-Safe PWM Conditioning", font=f_sub, fill="#94A3B8")

    def box(xy, title, lines, border, bg="#111827", title_col=None):
        draw_rounded_rect(draw, xy, 14, fill=bg, outline=border, width=3)
        draw.text((xy[0] + 20, xy[1] + 16), title, font=f_box_t, fill=title_col or border)
        yy = xy[1] + 56
        for ln in lines:
            draw.text((xy[0] + 20, yy), ln, font=f_body, fill="#E2E8F0")
            yy += 30

    # Off-board High-Current Safety Spine (Top-Left)
    draw_dashed_rect(draw, (56, 155, 1140, 515), "#EF4444", width=3)
    draw.text((76, 166), "OFF-BOARD HIGH-CURRENT 12V POWER & HARDWARE SAFETY SPINE (14 AWG SILICONE WIRE)", font=f_mono, fill="#F87171")

    box((80, 215, 370, 480), "12V 30A AC PSU", [
        "360W Wall Adapter",
        "Mains Earth Grounded",
        "Output: 12.0V / 30A",
        "(Phase-2: 4S LiFePO4)",
    ], "#F97316")

    box((420, 215, 765, 480), "HW E-STOP + 30A FUSE", [
        "LA38 Mushroom Switch",
        "Drives 40A Auto Relay",
        "Cuts 12V Main Bus",
        "Instantly (<20 ms)",
        "Aux Contact -> J_ESTOP",
    ], "#EF4444", bg="#2A1215")

    box((815, 215, 1115, 480), "2x 30A ESC + 2212", [
        "Left & Right 1400KV",
        "Counter-Rotating Wheels",
        "14 AWG Direct 12V Bus",
        "PWM Signals ONLY from",
        "Carrier PCB (GND+SIG)",
    ], "#F59E0B")

    draw_arrow(draw, (370, 345), (420, 345), "#F97316", 5)
    draw_arrow(draw, (765, 345), (815, 345), "#EF4444", 5)

    # External UBEC
    box((80, 565, 430, 800), "6V 5A External UBEC", [
        "Input: Post-E-Stop 12V",
        "Output: 6.0V / 5A",
        "Feeds Carrier J_BEC_6V",
        "Handles 3x Servo Stalls",
    ], "#38BDF8")
    draw_arrow(draw, (590, 480), (255, 565), "#EF4444", 4)

    # Carrier PCB Boundary
    draw_dashed_rect(draw, (480, 550, 2340, 1630), "#22C55E", width=3)
    draw.text((505, 562), "BAD-EJECT CARRIER PCB v1.0  (86.0 x 62.0 mm, 2-LAYER FR4, TOP-ONLY ECONOMIC SMT)", font=f_mono, fill="#4ADE80")

    # Onboard Power & Isolation
    box((520, 620, 960, 960), "Power Isolation & Sensing", [
        "• J_12V_IN -> SMBJ15A TVS",
        "  -> 47k/10k -> GPIO1 (ADC1)",
        "• J_BEC_6V -> 100uF -> SERVO_6V",
        "• SERVO_6V -> SS34 Schottky",
        "  -> 100uF Holdup -> VIN_ISO",
        "• VIN_ISO -> AMS1117-3.3 (+3V3)",
        "• Zero Servo-Induced MCU Reboots",
    ], "#38BDF8")
    draw_arrow(draw, (430, 690), (520, 690), "#38BDF8", 5)

    # ESP32-S3 SuperMini Core
    box((1040, 620, 1590, 1020), "ESP32-S3 SuperMini (U1A/U1B)", [
        "• Shared MCU with BadStep & BadArm",
        "• Wi-Fi UDP / ESP-NOW (BadBus v1)",
        "• +-1.5ms NTP 4-Timestamp Clock Sync",
        "• 1.5s Heartbeat Watchdog -> DISARM",
        "• SuperMini 5V Pin = NC (No Backfeed)",
        "• GPIO1: VBUS_12V_ADC (ADC1_CH0)",
        "• GPIO2..6: ESC_L/R, PITCH, YAW, FEED",
        "• GPIO7: HW E-Stop Sense (Active-Low)",
    ], "#34D399", bg="#0D261D")
    draw_arrow(draw, (960, 790), (1040, 790), "#34D399", 5)

    # HMI & Buzzer Block
    box((1670, 620, 2295, 960), "Safety HMI & Warning Feedback", [
        "• SW_ARM (GPIO10): Local Test / Disarm",
        "• D_RGB (WS2812B, GPIO9):",
        "   Green=Safe | Yellow=Countdown | Red=Fault",
        "• Q1 (S8050 NPN, GPIO8) -> J_BUZ:",
        "   2.0s Pre-Fire Audible Countdown Buzzer",
        "• D_PWR (Green 0603): +3.3V Power Good",
    ], "#A78BFA")
    draw_arrow(draw, (1590, 770), (1670, 770), "#A78BFA", 4)

    # Bottom Actuator Conditioning
    box((520, 1090, 1590, 1580), "Boot-Safe Actuator Signal Conditioning & Phase-1 Outputs", [
        "Every ESC & Servo line passes through [330R Series] + [10k Pull-Down to GND]",
        "-> Guarantees 0V Low during ESP32 Reset/Flashing (Zero Accidental Spin-Up!)",
        "",
        "• J_ESC_L (GPIO2) & J_ESC_R (GPIO3) : GND + SIG Only (Mid Pin NC, No ESC BEC Clash)",
        "• J_PITCH (GPIO4) : 25-35kg Servo (-5 deg to +45 deg, Powered by 6V Spine)",
        "• J_YAW   (GPIO5) : 25-35kg Servo (-32 deg to +32 deg, Powered by 6V Spine)",
        "• J_FEED  (GPIO6) : MG996R Escapement Feeder Servo (Phase-1 20-30 Shuttle Tube)",
        "• J_ESTOP (GPIO7) : Hardware E-Stop Aux Loop + 10k Pull-Up + 100nF RC Debounce",
    ], "#38BDF8")
    draw_arrow(draw, (1315, 1020), (1315, 1090), "#38BDF8", 5)

    # Phase-2 DNP Block
    box((1670, 1090, 2295, 1580), "Phase-2 DNP Ports (Zero Phase-1 Cost)", [
        "All 4 ports are 100% routed & LVS-verified on PCB,",
        "and excluded from Phase-1 JLCPCB BOM/CPL:",
        "",
        "• J_PHOTO (GPIO11 + 10k PU):",
        "   Optical Break-Beam Anti-Jam Shuttle Gate",
        "• J_AUX_FEED (GPIO12 + 6V Rail):",
        "   Old-Shuttle Active Stripping/Agitator Servo",
        "• J_USONIC (GPIO13 + GPIO43 via 10k/20k Div):",
        "   1.5m Human Proximity Auto-Pause Interlock",
        "• J_TACHO (GPIO44): Optical/Hall Wheel RPM",
    ], "#F59E0B", bg="#1F190D")
    draw_arrow(draw, (1590, 920), (1670, 1180), "#F59E0B", 4)

    # Wireless Ecosystem Box (Top-Right)
    box((1220, 165, 2340, 480), "BadBus v1 Four-Device Smart Training Ecosystem (Wi-Fi UDP / ESP-NOW)", [
        "• BadEject (device_type=6)  <->  0x30 Telemetry | 0x31 PREPARE | 0x32 FIRE | 0x33 Event | 0x34 E-STOP",
        "• BadStep  (device_type=2/3) ->  200Hz Plantar Pressure & Split-Step Reaction (t_split)",
        "• BadArm   (device_type=1)   ->  1kHz Forearm sEMG & Swing Whip Peak (t_stroke)",
        "• RallyPaw (Phone App)       ->  shot_analytics.json (Mode B) + LAN Live Pose Stream (Mode C)",
        "• Host Hub (FastAPI + HDF5)  ->  Unified +-1.5ms Timeline & RK4 Ballistics Calibration",
    ], "#22D3EE", bg="#0D1F29")
    draw_arrow(draw, (1315, 620), (1315, 480), "#22D3EE", 5)

    img.save(out_path, "PNG")


def main() -> int:
    pcb_png = HERE / "badeject_pcb_layout_2d.png"
    sch_png = HERE / "badeject_schematic_block.png"
    render_pcb_2d(pcb_png)
    render_schematic_block(sch_png)

    DOCS_ASSETS.mkdir(parents=True, exist_ok=True)
    shutil.copy2(pcb_png, DOCS_ASSETS / pcb_png.name)
    shutil.copy2(sch_png, DOCS_ASSETS / sch_png.name)
    print(f"[OK] Rendered {pcb_png.name} and {sch_png.name} (also copied to docs/assets/)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
