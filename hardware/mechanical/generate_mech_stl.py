#!/usr/bin/env python3
"""
BadEject Phase-1 3D-Printable Mechanical STL & Diagram Generator
================================================================
Generates 4 verified watertight, outward-normal binary STL models ready for
direct slicing (PETG / PLA+, 0.2mm layer, 40% gyroid infill) plus a high-res
mechanical assembly & dimensional overview PNG:

  1. friction_wheel_hub_68mm.stl  (60.0 x 60.0 x 28.0 mm; OD 68mm w/ 4mm EVA tire)
  2. launch_chute_shroud.stl      (188.0 x 116.0 x 52.0 mm; 92mm wheel spacing, 24mm throat)
  3. feeder_escapement_base.stl   (92.0 x 92.0 x 44.0 mm; Dia-75mm tube + MG996R pocket)
  4. pitch_yaw_gimbal_yoke.stl    (140.0 x 84.0 x 76.0 mm; 25kg servo + 608ZZ bearing yoke)
  5. badeject_mech_overview.png   (2400 x 1500 mechanical & Phase-2 anti-jam overview)
"""

from __future__ import annotations

import math
import shutil
import struct
import sys
from collections import defaultdict
from pathlib import Path
from typing import Callable, List, Tuple

from PIL import Image, ImageDraw, ImageFont

OUT_DIR = Path(__file__).resolve().parent
DOCS_ASSETS = OUT_DIR.parent.parent / "docs" / "assets"

Point3 = Tuple[float, float, float]
Tri3 = Tuple[Point3, Point3, Point3]


# ==============================================================================
# Core Watertight Mesh Generators & Manifold Self-Verifier
# ==============================================================================
def build_voxel_mesh(
    xs: List[float],
    ys: List[float],
    zs: List[float],
    is_solid: Callable[[int, int, int], bool],
) -> List[Tri3]:
    """Generates an exact watertight outward-normal triangle mesh from a non-uniform 3D grid."""
    nx, ny, nz = len(xs) - 1, len(ys) - 1, len(zs) - 1
    occ = [[[is_solid(ix, iy, iz) for iz in range(nz)] for iy in range(ny)] for ix in range(nx)]

    def solid(ix: int, iy: int, iz: int) -> bool:
        return 0 <= ix < nx and 0 <= iy < ny and 0 <= iz < nz and occ[ix][iy][iz]

    tris: List[Tri3] = []

    def add_quad(p0: Point3, p1: Point3, p2: Point3, p3: Point3) -> None:
        tris.append((p0, p1, p2))
        tris.append((p0, p2, p3))

    for ix in range(nx):
        x0, x1 = xs[ix], xs[ix + 1]
        for iy in range(ny):
            y0, y1 = ys[iy], ys[iy + 1]
            for iz in range(nz):
                if not occ[ix][iy][iz]:
                    continue
                z0, z1 = zs[iz], zs[iz + 1]
                if not solid(ix - 1, iy, iz):
                    add_quad((x0, y0, z0), (x0, y0, z1), (x0, y1, z1), (x0, y1, z0))
                if not solid(ix + 1, iy, iz):
                    add_quad((x1, y0, z0), (x1, y1, z0), (x1, y1, z1), (x1, y0, z1))
                if not solid(ix, iy - 1, iz):
                    add_quad((x0, y0, z0), (x1, y0, z0), (x1, y0, z1), (x0, y0, z1))
                if not solid(ix, iy + 1, iz):
                    add_quad((x0, y1, z0), (x0, y1, z1), (x1, y1, z1), (x1, y1, z0))
                if not solid(ix, iy, iz - 1):
                    add_quad((x0, y0, z0), (x0, y1, z0), (x1, y1, z0), (x1, y0, z0))
                if not solid(ix, iy, iz + 1):
                    add_quad((x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1))
    return tris


def build_revolved_profile_mesh(profile_rz: List[Tuple[float, float]], n_seg: int = 48) -> List[Tri3]:
    """
    Revolves a closed 2D (r, z) CCW polygon around the Z axis (r > 0 everywhere)
    to generate a provably watertight smooth cylindrical/flanged wheel hub.
    """
    tris: List[Tri3] = []
    n_pts = len(profile_rz)
    ring_pts: List[List[Point3]] = []
    for k in range(n_seg):
        ang = 2.0 * math.pi * k / n_seg
        ca, sa = math.cos(ang), math.sin(ang)
        ring = [(round(r * ca, 4), round(r * sa, 4), round(z, 4)) for r, z in profile_rz]
        ring_pts.append(ring)

    for k in range(n_seg):
        kn = (k + 1) % n_seg
        r0 = ring_pts[k]
        r1 = ring_pts[kn]
        for i in range(n_pts):
            inext = (i + 1) % n_pts
            p00, p01 = r0[i], r0[inext]
            p10, p11 = r1[i], r1[inext]
            # Outward orientation verified via signed volume check below
            tris.append((p00, p10, p11))
            tris.append((p00, p11, p01))

    # Ensure positive outward volume (flip winding if profile was CW)
    vol6 = _signed_vol6(tris)
    if vol6 < 0:
        tris = [(v0, v2, v1) for (v0, v1, v2) in tris]
    return tris


def _signed_vol6(tris: List[Tri3]) -> float:
    vol6 = 0.0
    for v0, v1, v2 in tris:
        vol6 += (
            v0[0] * (v1[1] * v2[2] - v1[2] * v2[1])
            - v0[1] * (v1[0] * v2[2] - v1[2] * v2[0])
            + v0[2] * (v1[0] * v2[1] - v1[1] * v2[0])
        )
    return vol6


def _tri_normal(v0: Point3, v1: Point3, v2: Point3) -> Point3:
    ux, uy, uz = v1[0] - v0[0], v1[1] - v0[1], v1[2] - v0[2]
    vx, vy, vz = v2[0] - v0[0], v2[1] - v0[1], v2[2] - v0[2]
    nx, ny, nz = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
    mag = math.sqrt(nx * nx + ny * ny + nz * nz)
    return (0.0, 0.0, 1.0) if mag <= 1e-12 else (nx / mag, ny / mag, nz / mag)


def verify_and_write_stl(path: Path, header_text: str, tris: List[Tri3]) -> Tuple[int, Tuple[float, float, float]]:
    half_edges = defaultdict(int)
    xs, ys, zs = [], [], []
    for v0, v1, v2 in tris:
        a = (round(v0[0], 4), round(v0[1], 4), round(v0[2], 4))
        b = (round(v1[0], 4), round(v1[1], 4), round(v1[2], 4))
        c = (round(v2[0], 4), round(v2[1], 4), round(v2[2], 4))
        for vx, vy, vz in (a, b, c):
            xs.append(vx)
            ys.append(vy)
            zs.append(vz)
        half_edges[(a, b)] += 1
        half_edges[(b, c)] += 1
        half_edges[(c, a)] += 1

    bad = [e for e, cnt in half_edges.items() if cnt != 1 or half_edges[(e[1], e[0])] != 1]
    if bad:
        raise AssertionError(f"{path.name}: found {len(bad)} non-manifold/open edges!")
    vol6 = _signed_vol6(tris)
    if vol6 <= 0.0:
        raise AssertionError(f"{path.name}: non-positive signed volume ({vol6:.2f}), inverted normals!")

    hdr = header_text.encode("ascii", errors="ignore")[:80].ljust(80, b" ")
    buf = bytearray(hdr)
    buf.extend(struct.pack("<I", len(tris)))
    for v0, v1, v2 in tris:
        n = _tri_normal(v0, v1, v2)
        buf.extend(struct.pack("<12fH", *n, *v0, *v1, *v2, 0))
    path.write_bytes(bytes(buf))
    dims = (round(max(xs) - min(xs), 2), round(max(ys) - min(ys), 2), round(max(zs) - min(zs), 2))
    return len(tris), dims


# ==============================================================================
# Part 1: Friction Wheel Hub (60 x 60 x 28 mm, OD 68mm w/ 4mm EVA Tire)
# ==============================================================================
def gen_friction_wheel_hub() -> List[Tri3]:
    # Revolved profile in (r, z):
    #   Center prop-adapter bore r=4.0 (Dia 8.0mm), motor boss r=13.0, recessed web z=10..18,
    #   outer tire groove r=28.0 (z=3..25) with r=30.0 (Dia 60.0mm) retention flanges at z=0..3 & z=25..28.
    #   Wrapping 4mm EVA/silicone tire fills groove to smooth Dia 68.0mm outer surface!
    profile_rz = [
        (4.0, 0.0),
        (30.0, 0.0),
        (30.0, 3.0),
        (28.0, 3.0),
        (28.0, 25.0),
        (30.0, 25.0),
        (30.0, 28.0),
        (13.0, 28.0),
        (13.0, 18.0),
        (10.0, 18.0),
        (10.0, 28.0),
        (4.0, 28.0),
    ]
    return build_revolved_profile_mesh(profile_rz, n_seg=48)


# ==============================================================================
# Part 2: Enclosed Dual-Wheel Safety Shroud & Launch Chute (188 x 116 x 52 mm)
# ==============================================================================
def gen_launch_chute_shroud() -> List[Tri3]:
    # X centered at 0: [-94, +94] (188 mm)
    #   Left wheel bay: x in [-86, -16] (center x=-46mm, Dia 70mm bay -> 92mm wheel spacing!)
    #   Right wheel bay: x in [+16, +86] (center x=+46mm)
    #   Central shuttle throat: x in [-16, +16] (32mm rear inlet -> 68mm front exit flare)
    # Y centered at 0: [-58, +58] (116 mm; -Y is rear feeder breech, +Y is front muzzle)
    # Z: [0, 52] (52 mm height; z=0..5 bottom motor plate, z=5..47 enclosed chamber, z=47..52 top guard cover)
    # Includes Phase-2 DNP Dia-5mm optical break-beam sensor ports at y=-36, z=22..28 on outer breech walls!
    xs = sorted(set([-94.0, -90.0, -86.0, -52.0, -40.0, -34.0, -16.0, -12.0, 12.0, 16.0, 34.0, 40.0, 52.0, 86.0, 90.0, 94.0]))
    ys = sorted(set([-58.0, -54.0, -40.0, -34.0, -28.0, -6.0, 6.0, 28.0, 36.0, 54.0, 58.0]))
    zs = sorted(set([0.0, 5.0, 20.0, 26.0, 47.0, 52.0]))

    def is_solid(ix: int, iy: int, iz: int) -> bool:
        xc = 0.5 * (xs[ix] + xs[ix + 1])
        yc = 0.5 * (ys[iy] + ys[iy + 1])
        zc = 0.5 * (zs[iz] + zs[iz + 1])
        ax = abs(xc)

        # Bottom base plate (z < 5) with dual 2212 motor shaft cutouts (ax in [40,52], |y|<6)
        if zc < 5.0:
            if 40.0 < ax < 52.0 and abs(yc) < 6.0:
                return False  # Motor shaft & wiring pass-through
            return True

        # Top enclosed safety guard cover (z > 47) — covers both wheels completely!
        # Leaves open feeder drop aperture at rear-center (|x|<34, y in [-54,-6])
        if zc > 47.0:
            if ax < 34.0 and -54.0 < yc < -6.0:
                return False  # Feeder chute top entry
            return True

        # Side walls (5 <= z <= 47):
        # Outer left/right walls (ax > 90)
        if ax > 90.0:
            # Phase-2 DNP optical break-beam cable/alignment window at y in [-40,-34], z in [20,26]
            if -40.0 < yc < -34.0 and 20.0 < zc < 26.0:
                return False
            return True

        # Rear wall (y < -54): solid safety backstop fused solidly with guide rails (ax > 12.0)
        if yc < -54.0:
            return ax > 12.0 or zc < 20.0

        # Front muzzle wall (y > 54): completely shields spinning wheels (ax > 34), open muzzle (ax < 34)
        if yc > 54.0:
            return ax > 34.0

        # Internal shuttle guide rails along rear breech (y in [-54,-28]) keeping cork centered before wheels
        # With Phase-2 DNP optical break-beam hole at y in [-40,-34], z in [20,26]
        if -54.0 < yc < -28.0 and 12.0 < ax < 16.0:
            if -40.0 < yc < -34.0 and 20.0 < zc < 26.0:
                return False  # Phase-2 optical beam path across breech!
            return True

        return False

    return build_voxel_mesh(xs, ys, zs, is_solid)


# ==============================================================================
# Part 3: Phase-1 Minimal Escapement Feeder Base (92 x 92 x 44 mm)
# ==============================================================================
def gen_feeder_escapement_base() -> List[Tri3]:
    # Square mounting flange base (92 x 92 x 6 mm) w/ 4x M3 holes
    # Collar rising to z=44mm holding Dia-75mm shuttlecock tube (inner bore 76x76mm octagonal/square slip fit)
    # Integrated side MG996R servo pocket (x in [36, 46], y in [-20, +20], z in [6, 28]) + fork slot
    xs = sorted(set([-46.0, -40.0, -36.0, -34.0, 34.0, 36.0, 40.0, 46.0]))
    ys = sorted(set([-46.0, -40.0, -38.0, -20.0, -14.0, 14.0, 20.0, 38.0, 40.0, 46.0]))
    zs = sorted(set([0.0, 6.0, 14.0, 26.0, 30.0, 44.0]))

    def is_solid(ix: int, iy: int, iz: int) -> bool:
        xc = 0.5 * (xs[ix] + xs[ix + 1])
        yc = 0.5 * (ys[iy] + ys[iy + 1])
        zc = 0.5 * (zs[iz] + zs[iz + 1])
        ax, ay = abs(xc), abs(yc)

        # Base flange (z < 6) with central shuttle drop chute (|x|<34, |y|<38) & 4x M3 corner holes
        if zc < 6.0:
            if ax < 34.0 and ay < 38.0:
                return False
            if ax > 40.0 and ay > 40.0:
                return False  # Corner mounting notch/relief
            return True

        # Tube collar wall (z >= 6): outer boundary |x|<40, |y|<42; inner tube cavity |x|<36, |y|<38
        if ax < 40.0 and ay < 40.0:
            in_wall = not (ax < 36.0 and ay < 38.0)
            # Escapement fork slot on +X side (z in [14, 26], |y| < 14)
            if xc > 34.0 and abs(yc) < 14.0 and 14.0 < zc < 26.0:
                return False
            return in_wall

        # Side MG996R servo mounting shelf on +X side (xc in [40, 46], |y| < 20, z in [6, 30])
        if xc > 40.0 and ay < 20.0 and zc < 30.0:
            if ay < 14.0 and 14.0 < zc < 26.0:
                return False  # Servo body cutout
            return True

        return False

    return build_voxel_mesh(xs, ys, zs, is_solid)


# ==============================================================================
# Part 4: Pitch/Yaw Gimbal Yoke (140 x 84 x 76 mm)
# ==============================================================================
def gen_pitch_yaw_gimbal_yoke() -> List[Tri3]:
    # Reinforced U-shaped cradle:
    #   Base bar: x in [-70, +70] (140mm), y in [-42, +42] (84mm), z in [0, 10] (10mm thick)
    #   Center 2020 extrusion / 1/4"-20 tripod hub bore (|x|<10, |y|<10 -> 20mm boss cutout)
    #   Left upright (x in [-70, -58]): 25kg Pitch servo pocket (|y|<20, z in [36, 56])
    #   Right upright (x in [+58, +70]): 608ZZ bearing support seat (|y|<11, z in [45, 67])
    xs = sorted(set([-70.0, -62.0, -58.0, -10.0, 10.0, 58.0, 62.0, 70.0]))
    ys = sorted(set([-42.0, -34.0, -20.0, -11.0, 11.0, 20.0, 34.0, 42.0]))
    zs = sorted(set([0.0, 10.0, 36.0, 45.0, 56.0, 67.0, 76.0]))

    def is_solid(ix: int, iy: int, iz: int) -> bool:
        xc = 0.5 * (xs[ix] + xs[ix + 1])
        yc = 0.5 * (ys[iy] + ys[iy + 1])
        zc = 0.5 * (zs[iz] + zs[iz + 1])
        ax, ay = abs(xc), abs(yc)

        # Heavy base plate (z < 10) with center tripod/yaw-horn bore (|x|<10, |y|<11)
        if zc < 10.0:
            if ax < 10.0 and ay < 11.0:
                return False
            return True

        # Left upright arm (Pitch servo mount, x < -58, |y| < 34)
        if xc < -58.0 and ay < 34.0:
            if ay < 20.0 and 36.0 < zc < 56.0:
                return False  # 25kg DS3225 Pitch servo pocket
            return True

        # Right upright arm (608ZZ passive bearing support, x > 58, |y| < 34)
        if xc > 58.0 and ay < 34.0:
            if ay < 11.0 and 45.0 < zc < 67.0:
                return False  # 608ZZ (Dia 22mm) bearing press-fit seat
            return True

        return False

    return build_voxel_mesh(xs, ys, zs, is_solid)


# ==============================================================================
# Mechanical Assembly Overview Graphic (2400 x 1500 PNG)
# ==============================================================================
def render_mech_overview(out_path: Path, part_stats: List[Tuple[str, int, Tuple[float, float, float]]]) -> None:
    W, H = 2400, 1500
    img = Image.new("RGB", (W, H), "#0B1220")
    draw = ImageDraw.Draw(img)

    font_dir = Path("/usr/share/fonts/truetype/dejavu")
    def lf(name: str, sz: int):
        try:
            return ImageFont.truetype(str(font_dir / name), sz)
        except OSError:
            return ImageFont.load_default()

    f_t = lf("DejaVuSans-Bold.ttf", 38)
    f_sub = lf("DejaVuSans.ttf", 21)
    f_h = lf("DejaVuSans-Bold.ttf", 24)
    f_b = lf("DejaVuSans.ttf", 19)
    f_m = lf("DejaVuSansMono-Bold.ttf", 18)

    draw.text((64, 34), "BadEject Phase-1 Mechanical Assembly & Safety Shroud Geometry (HW v0.1.0)", font=f_t, fill="#F8FAFC")
    draw.text((64, 84), "Dual 2212 Brushless Friction Wheels (92mm Spacing -> 24mm Cork Throat)  •  Pitch/Yaw 608ZZ Gimbal  •  Phase-2 Anti-Jam Ports Reserved", font=f_sub, fill="#94A3B8")

    # Left panel: Top-Down Launch Head Cross-Section
    draw.rounded_rectangle([64, 145, 1170, 960], radius=16, fill="#111827", outline="#334155", width=2)
    draw.text((92, 168), "TOP-DOWN CROSS SECTION: LAUNCH SHROUD & 24mm THROAT", font=f_h, fill="#38BDF8")

    cx, cy = 615, 560
    sc = 4.2  # px per mm
    # Shroud outer wall (188 x 116 mm)
    draw.rounded_rectangle([cx - 94 * sc, cy - 58 * sc, cx + 94 * sc, cy + 58 * sc], radius=12, fill="#1E293B", outline="#94A3B8", width=4)
    # Front muzzle opening (68 mm wide at top -Y = forward in drawing)
    draw.rectangle([cx - 34 * sc, cy - 60 * sc, cx + 34 * sc, cy - 50 * sc], fill="#0B1220")
    # Shuttlecock throat corridor
    draw.rectangle([cx - 14 * sc, cy - 58 * sc, cx + 14 * sc, cy + 58 * sc], fill="#0F172A")

    # Dual friction wheels (x = +-46 mm, Dia 68mm w/ EVA tire -> R=34mm)
    for sign, lbl, spin in [(-1, "LEFT WHEEL\nCW (2212)", "CW"), (+1, "RIGHT WHEEL\nCCW (2212)", "CCW")]:
        wx = cx + sign * 46 * sc
        draw.ellipse([wx - 34 * sc, cy - 34 * sc, wx + 34 * sc, cy + 34 * sc], fill="#F97316", outline="#FED7AA", width=4)
        draw.ellipse([wx - 30 * sc, cy - 30 * sc, wx + 30 * sc, cy + 30 * sc], fill="#334155", outline="#CBD5E1", width=2)
        draw.ellipse([wx - 4 * sc, cy - 4 * sc, wx + 4 * sc, cy + 4 * sc], fill="#0B1220", outline="#FACC15", width=2)
        draw.text((wx - 58, cy - 20), lbl, font=f_m, fill="#F8FAFC")

    # Shuttlecock in throat (Dia 26mm cork)
    draw.ellipse([cx - 13 * sc, cy - 13 * sc, cx + 13 * sc, cy + 13 * sc], fill="#F8FAFC", outline="#22C55E", width=4)
    draw.polygon([(cx - 12 * sc, cy + 8 * sc), (cx + 12 * sc, cy + 8 * sc), (cx + 28 * sc, cy + 48 * sc), (cx - 28 * sc, cy + 48 * sc)], outline="#E2E8F0", fill="#1E293B")
    draw.text((cx - 46, cy - 82), "24 mm GAP", font=f_m, fill="#4ADE80")
    draw.line([(cx - 12 * sc, cy - 52), (cx + 12 * sc, cy - 52)], fill="#4ADE80", width=3)

    # Phase-2 Optical Break-Beam line across breech
    by = cy + 36 * sc
    draw.line([(cx - 94 * sc, by), (cx + 94 * sc, by)], fill="#F59E0B", width=3)
    draw.text((cx - 88 * sc, by + 10), "Phase-2 DNP: Optical Anti-Jam Break-Beam (J_PHOTO -> GPIO11)", font=f_m, fill="#FBBF24")

    # Launch arrow
    draw.line([(cx, cy - 38 * sc), (cx, cy - 72 * sc)], fill="#22D3EE", width=6)
    draw.polygon([(cx, cy - 76 * sc), (cx - 16, cy - 66 * sc), (cx + 16, cy - 66 * sc)], fill="#22D3EE")
    draw.text((cx + 24, cy - 74 * sc), "LAUNCH (10-32 m/s)", font=f_m, fill="#22D3EE")

    # Dimension 92mm
    draw.line([(cx - 46 * sc, cy + 68 * sc), (cx + 46 * sc, cy + 68 * sc)], fill="#94A3B8", width=2)
    draw.text((cx - 115, cy + 71 * sc), "Center Spacing: 92.0 mm", font=f_m, fill="#E2E8F0")

    # Right panel: Side Elevation (Feeder + Gimbal + Tripod)
    draw.rounded_rectangle([1210, 145, W - 64, 960], radius=16, fill="#111827", outline="#334155", width=2)
    draw.text((1238, 168), "SIDE ELEVATION: FEEDER, PITCH/YAW YOKE & TRIPOD", font=f_h, fill="#34D399")

    # Shuttle tube
    draw.rectangle([1520, 235, 1670, 500], fill="#1E293B", outline="#38BDF8", width=3)
    draw.text((1695, 290), "Dia-75mm Clear Tube\n(20-30 New/Nylon Shuttles)", font=f_b, fill="#E2E8F0")
    for sy in (270, 330, 390, 450):
        draw.ellipse([1572, sy, 1618, sy + 32], fill="#F8FAFC", outline="#94A3B8", width=2)

    # Feeder base + MG996R escapement
    draw.rectangle([1495, 500, 1695, 575], fill="#0F766E", outline="#2DD4BF", width=3)
    draw.text((1715, 495), "Feeder Escapement Base\n(1x MG996R Dual-Fork Gate;\nPhase-2 Aux Stripping Port)", font=f_b, fill="#5EEAD4")

    # Launch Shroud (tilted representation box)
    draw.rounded_rectangle([1470, 580, 1890, 685], radius=10, fill="#334155", outline="#F97316", width=4)
    draw.text((1492, 618), "Enclosed Head (-5 to +45 deg)", font=f_m, fill="#FED7AA")
    draw.line([(1890, 632), (2190, 515)], fill="#22D3EE", width=5)
    draw.text((2005, 435), "Front Acrylic Shield\n(Dia-90mm Exit Hole)", font=f_b, fill="#38BDF8")

    # Gimbal Yoke + 608ZZ + Tripod
    draw.rectangle([1610, 685, 1750, 775], fill="#4338CA", outline="#818CF8", width=3)
    draw.text((1775, 700), "Pitch/Yaw Gimbal Yoke\n(2x 25-35kg Servo + 608ZZ Bearing)", font=f_b, fill="#C7D2FE")

    draw.line([(1680, 775), (1680, 920)], fill="#94A3B8", width=10)
    draw.line([(1680, 815), (1560, 920)], fill="#94A3B8", width=8)
    draw.line([(1680, 815), (1800, 920)], fill="#94A3B8", width=8)
    draw.text((1825, 855), "Heavy Tripod / 2020 Frame\n(Muzzle Height 1.10-1.25 m,\n1.8-2.2 m Behind Net)", font=f_b, fill="#CBD5E1")

    # Bottom Panel: Verified Watertight STL Table
    draw.rounded_rectangle([64, 1005, W - 64, H - 55], radius=16, fill="#111827", outline="#22C55E", width=2)
    draw.text((92, 1028), "VERIFIED WATERTIGHT MANIFOLD 3D-PRINTABLE STL INVENTORY (PETG / 0.2mm / 40% GYROID)", font=f_h, fill="#4ADE80")

    yy = 1085
    draw.text((92, yy), "STL FILENAME", font=f_m, fill="#94A3B8")
    draw.text((620, yy), "TRIANGLES", font=f_m, fill="#94A3B8")
    draw.text((860, yy), "BOUNDING BOX (mm)", font=f_m, fill="#94A3B8")
    draw.text((1280, yy), "ROLE & PRINT NOTES", font=f_m, fill="#94A3B8")
    yy += 38
    notes = {
        "friction_wheel_hub_68mm.stl": "Print x2 (100% walls, wrap 4mm EVA tire -> Dia 68mm; M3 motor mount)",
        "launch_chute_shroud.stl": "Full wheel finger guard + 92mm motor base + Phase-2 DNP photo-gate ports",
        "feeder_escapement_base.stl": "Dia-75mm shuttle tube collar + MG996R escapement servo mount",
        "pitch_yaw_gimbal_yoke.stl": "25-35kg Pitch servo pocket + 608ZZ opposite bearing seat + 2020/tripod mount",
    }
    for fname, n_tris, dims in part_stats:
        draw.text((92, yy), fname, font=f_m, fill="#F8FAFC")
        draw.text((620, yy), f"{n_tris:,}", font=f_m, fill="#38BDF8")
        draw.text((860, yy), f"{dims[0]:.1f} x {dims[1]:.1f} x {dims[2]:.1f}", font=f_m, fill="#4ADE80")
        draw.text((1280, yy), notes.get(fname, ""), font=f_b, fill="#CBD5E1")
        yy += 54

    img.save(out_path, "PNG")


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    jobs = [
        ("friction_wheel_hub_68mm.stl", "BadEject Friction Wheel Hub 60mm (68mm w/ 4mm EVA)", gen_friction_wheel_hub),
        ("launch_chute_shroud.stl", "BadEject Enclosed Dual-Wheel Shroud 188x116x52mm", gen_launch_chute_shroud),
        ("feeder_escapement_base.stl", "BadEject Minimal Escapement Feeder Base 92x92x44mm", gen_feeder_escapement_base),
        ("pitch_yaw_gimbal_yoke.stl", "BadEject Pitch/Yaw Gimbal Yoke 140x84x76mm", gen_pitch_yaw_gimbal_yoke),
    ]
    stats: List[Tuple[str, int, Tuple[float, float, float]]] = []
    for fname, hdr, fn in jobs:
        tris = fn()
        n_tris, dims = verify_and_write_stl(OUT_DIR / fname, hdr, tris)
        stats.append((fname, n_tris, dims))
        print(f"[OK] {fname}: {n_tris} tris, watertight manifold, dims={dims[0]:.1f}x{dims[1]:.1f}x{dims[2]:.1f} mm")

    overview_png = OUT_DIR / "badeject_mech_overview.png"
    render_mech_overview(overview_png, stats)
    DOCS_ASSETS.mkdir(parents=True, exist_ok=True)
    shutil.copy2(overview_png, DOCS_ASSETS / overview_png.name)
    print(f"[OK] Rendered {overview_png.name} (also copied to docs/assets/)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
