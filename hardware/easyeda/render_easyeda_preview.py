#!/usr/bin/env python3
"""
Renders crisp 2D previews directly from the generated EasyEDA Pro `.epro` archive:
  - hardware/easyeda/badeject_easyeda_schematic.png  (2200 x 1560, white EDA canvas)
  - hardware/easyeda/badeject_easyeda_pcb.png        (1800 x 1340, dark 2-layer PCB canvas)
"""

from __future__ import annotations

import json
import math
import zipfile
from pathlib import Path
from typing import Dict, List, Tuple

from PIL import Image, ImageDraw, ImageFont

SCRIPT_DIR = Path(__file__).resolve().parent
EPRO_PATH = SCRIPT_DIR / "BadEject_Carrier_v1.epro"


def _load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    ]
    for path in candidates:
        if Path(path).is_file():
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()


def _rot_pt(x: float, y: float, rot_deg: float) -> Tuple[float, float]:
    r = math.radians(rot_deg)
    c, s = math.cos(r), math.sin(r)
    return (x * c - y * s, x * s + y * c)


def _parse_jsonl(raw: bytes) -> List[list]:
    out = []
    for line in raw.decode("utf-8").splitlines():
        line = line.strip()
        if line:
            out.append(json.loads(line))
    return out


def render_schematic(zf: zipfile.ZipFile, proj: dict, out_path: Path) -> None:
    W, H = 2200, 1560
    sheet_w, sheet_h = 1650.0, 1170.0
    scale = min((W - 40) / sheet_w, (H - 40) / sheet_h)
    ox = (W - sheet_w * scale) / 2.0
    oy = (H - sheet_h * scale) / 2.0

    def tx(x: float) -> float:
        return ox + x * scale

    def ty(y: float) -> float:
        return oy + (sheet_h - y) * scale

    img = Image.new("RGB", (W, H), "#FFFFFF")
    draw = ImageDraw.Draw(img)

    # Subtle 50-unit schematic grid
    for gx in range(0, int(sheet_w) + 1, 50):
        draw.line([(tx(gx), ty(0)), (tx(gx), ty(sheet_h))], fill="#F1F5F9", width=1)
    for gy in range(0, int(sheet_h) + 1, 50):
        draw.line([(tx(0), ty(gy)), (tx(sheet_w), ty(gy))], fill="#F1F5F9", width=1)

    sch_uuid = next(iter(proj["schematics"].keys()))
    sch_rows = _parse_jsonl(zf.read(f"SHEET/{sch_uuid}/1.esch"))

    sym_cache: Dict[str, List[list]] = {}
    for suuid in proj["symbols"]:
        sym_cache[suuid] = _parse_jsonl(zf.read(f"SYMBOL/{suuid}.esym"))

    # Group attributes by parent ID
    comps: Dict[str, dict] = {}
    wires: List[dict] = []
    wire_nets: Dict[str, Tuple[str, int, float, float]] = {}
    rects: List[list] = []
    texts: List[list] = []
    linestyles: Dict[str, list] = {}

    for row in sch_rows:
        tag = row[0]
        if tag == "LINESTYLE":
            linestyles[row[1]] = row
        elif tag == "RECT":
            rects.append(row)
        elif tag == "TEXT":
            texts.append(row)
        elif tag == "WIRE":
            wires.append({"id": row[1], "segs": row[2]})
        elif tag == "COMPONENT":
            comps[row[1]] = {"id": row[1], "x": row[3], "y": row[4], "rot": row[5], "attrs": {}}
        elif tag == "ATTR":
            parent = row[2]
            key, val, show_val, ax, ay = row[3], row[4], row[6], row[7], row[8]
            if parent in comps:
                comps[parent]["attrs"][key] = (val, show_val, ax, ay)
            elif key == "NET":
                wire_nets[parent] = (str(val), int(show_val or 0), float(ax or 0), float(ay or 0))

    f_zone = _load_font(16, bold=True)
    f_des = _load_font(12, bold=True)
    f_val = _load_font(11, bold=False)
    f_net = _load_font(11, bold=True)
    f_pin = _load_font(10, bold=False)
    f_title = _load_font(18, bold=True)
    f_note = _load_font(10, bold=False)

    # Zone frames
    for r in rects:
        _, _, x1, y1, x2, y2, _, _, _, ls, _ = r
        col = "#DC2626" if ls == "st_dnp" else "#94A3B8"
        xa, ya = min(tx(x1), tx(x2)), min(ty(y1), ty(y2))
        xb, yb = max(tx(x1), tx(x2)), max(ty(y1), ty(y2))
        draw.rectangle([xa, ya, xb, yb], outline=col, width=2)

    # Helper to draw symbol primitives
    def draw_symbol(suuid: str, cx: float, cy: float, rot: float, is_sheet: bool = False) -> None:
        srows = sym_cache.get(suuid, [])
        s_ls: Dict[str, list] = {}
        for sr in srows:
            if sr[0] == "LINESTYLE":
                s_ls[sr[1]] = sr
        for sr in srows:
            t = sr[0]
            if t == "RECT":
                _, _, x1, y1, x2, y2, _, _, _, ls_id, _ = sr
                ls = s_ls.get(ls_id, [])
                sc = (ls[2] if len(ls) > 2 and ls[2] else "#880000")
                fc = (ls[4] if len(ls) > 4 and ls[4] else None)
                sw = max(1, int((ls[5] if len(ls) > 5 and ls[5] else 1) * 1.4))
                rx1, ry1 = _rot_pt(x1, y1, rot)
                rx2, ry2 = _rot_pt(x2, y2, rot)
                pts = [min(tx(cx + rx1), tx(cx + rx2)), min(ty(cy + ry1), ty(cy + ry2)),
                       max(tx(cx + rx1), tx(cx + rx2)), max(ty(cy + ry1), ty(cy + ry2))]
                draw.rectangle(pts, fill=fc if fc else None, outline=sc, width=sw)
            elif t == "POLY":
                _, _, raw_pts, closed, ls_id, _ = sr
                ls = s_ls.get(ls_id, [])
                sc = (ls[2] if len(ls) > 2 and ls[2] else "#880000")
                fc = (ls[4] if len(ls) > 4 and ls[4] else None)
                sw = max(1, int((ls[5] if len(ls) > 5 and ls[5] else 1) * 1.4))
                tpts = []
                for i in range(0, len(raw_pts), 2):
                    rx, ry = _rot_pt(raw_pts[i], raw_pts[i + 1], rot)
                    tpts.append((tx(cx + rx), ty(cy + ry)))
                if closed and len(tpts) >= 3:
                    draw.polygon(tpts, fill=fc if fc else None, outline=sc)
                    draw.line(tpts + [tpts[0]], fill=sc, width=sw)
                elif len(tpts) >= 2:
                    draw.line(tpts, fill=sc, width=sw)
            elif t == "CIRCLE":
                _, _, ccx, ccy, rad, ls_id, _ = sr
                ls = s_ls.get(ls_id, [])
                sc = (ls[2] if len(ls) > 2 and ls[2] else "#880000")
                rx, ry = _rot_pt(ccx, ccy, rot)
                rr = rad * scale
                draw.ellipse([tx(cx + rx) - rr, ty(cy + ry) - rr, tx(cx + rx) + rr, ty(cy + ry) + rr], outline=sc, width=2)
            elif t == "PIN":
                _, pid, _, _, px, py, plen, prot, _, _, _ = sr
                rad_p = math.radians(prot)
                ex = px + plen * math.cos(rad_p)
                ey = py + plen * math.sin(rad_p)
                rp1 = _rot_pt(px, py, rot)
                rp2 = _rot_pt(ex, ey, rot)
                draw.line([(tx(cx + rp1[0]), ty(cy + rp1[1])), (tx(cx + rp2[0]), ty(cy + rp2[1]))], fill="#880000", width=2)
                # Pin name if visible
                for ar in srows:
                    if ar[0] == "ATTR" and ar[2] == pid and ar[3] == "NAME" and ar[6] == 1:
                        lx, ly = _rot_pt(float(ar[7]), float(ar[8]), rot)
                        anc = "lm" if prot == 0 else ("rm" if prot == 180 else "mm")
                        draw.text((tx(cx + lx), ty(cy + ly)), str(ar[4]), fill="#0F172A", font=f_pin, anchor=anc)
            elif t == "TEXT":
                _, _, xx, yy, _, content, fs_id, _ = sr
                rx, ry = _rot_pt(xx, yy, rot)
                font = f_title if (is_sheet and "BadEject" in str(content)) else (f_note if is_sheet else f_pin)
                draw.text((tx(cx + rx), ty(cy + ry)), str(content), fill="#0F172A", font=font, anchor="mm")

    # Draw sheet frame first
    for c in comps.values():
        sym_attr = c["attrs"].get("Symbol")
        if not sym_attr:
            continue
        suuid = sym_attr[0]
        if proj["symbols"].get(suuid, {}).get("type") == 20:
            draw_symbol(suuid, c["x"], c["y"], c["rot"], is_sheet=True)

    # Wires & junction dots
    endpoint_count: Dict[Tuple[int, int], int] = {}
    for w in wires:
        for seg in w["segs"]:
            pts = [(tx(seg[i]), ty(seg[i + 1])) for i in range(0, len(seg), 2)]
            if len(pts) >= 2:
                draw.line(pts, fill="#059669", width=2)
                for p in (pts[0], pts[-1]):
                    key = (round(p[0]), round(p[1]))
                    endpoint_count[key] = endpoint_count.get(key, 0) + 1
        if w["id"] in wire_nets:
            net_name, show_val, ax, ay = wire_nets[w["id"]]
            if show_val:
                draw.text((tx(ax), ty(ay)), net_name, fill="#DC2626", font=f_net, anchor="mb")

    for (jx, jy), cnt in endpoint_count.items():
        if cnt >= 3:
            draw.ellipse([jx - 3, jy - 3, jx + 3, jy + 3], fill="#059669")

    # Components & flags
    for c in comps.values():
        sym_attr = c["attrs"].get("Symbol")
        if not sym_attr:
            continue
        suuid = sym_attr[0]
        stype = proj["symbols"].get(suuid, {}).get("type")
        if stype == 20:
            continue
        draw_symbol(suuid, c["x"], c["y"], c["rot"], is_sheet=False)
        if stype == 18:
            name_attr = c["attrs"].get("Name")
            if name_attr and name_attr[1] == 1 and name_attr[2] is not None:
                draw.text((tx(name_attr[2]), ty(name_attr[3])), str(name_attr[0]), fill="#DC2626", font=f_net, anchor="mm")
        else:
            des_attr = c["attrs"].get("Designator")
            if des_attr and des_attr[1] == 1 and des_attr[2] is not None:
                draw.text((tx(des_attr[2]), ty(des_attr[3])), str(des_attr[0]), fill="#991B1B", font=f_des, anchor="mm")
            val_attr = c["attrs"].get("Name")
            if val_attr and val_attr[1] == 1 and val_attr[2] is not None:
                vstr = str(val_attr[0])
                if len(vstr) > 16:
                    vstr = vstr[:15] + "…"
                draw.text((tx(val_attr[2]), ty(val_attr[3])), vstr, fill="#166534", font=f_val, anchor="mm")

    # Zone headers & NC notes
    for r in texts:
        _, _, xx, yy, _, content, fs_id, _ = r
        font = f_zone if fs_id == "st_zone" else f_note
        col = "#1E3A8A" if fs_id == "st_zone" else "#64748B"
        draw.text((tx(xx), ty(yy)), str(content), fill=col, font=font, anchor="lt")

    img.save(out_path, "PNG")
    print(f"[OK] Rendered {out_path} ({out_path.stat().st_size} bytes)")


def render_pcb(zf: zipfile.ZipFile, proj: dict, out_path: Path) -> None:
    W, H = 1800, 1340
    bw_mil = 86.0 * (1000.0 / 25.4)
    bh_mil = 62.0 * (1000.0 / 25.4)
    scale = min((W - 140) / bw_mil, (H - 180) / bh_mil)
    ox = (W - bw_mil * scale) / 2.0
    oy = (H - bh_mil * scale) / 2.0 + 18

    def tx(x_mil: float) -> float:
        return ox + x_mil * scale

    def ty(y_mil: float) -> float:
        return oy - y_mil * scale  # Y-UP -> image Y-DOWN

    img = Image.new("RGB", (W, H), "#0B1120")
    draw = ImageDraw.Draw(img)

    pcb_uuid = next(iter(proj["pcbs"].keys()))
    pcb_rows = _parse_jsonl(zf.read(f"PCB/{pcb_uuid}.epcb"))
    fp_cache: Dict[str, List[list]] = {}
    for fuuid in proj["footprints"]:
        fp_cache[fuuid] = _parse_jsonl(zf.read(f"FOOTPRINT/{fuuid}.efoo"))

    f_title = _load_font(22, bold=True)
    f_sub = _load_font(14, bold=False)
    f_ref = _load_font(11, bold=True)
    f_silk = _load_font(13, bold=True)

    draw.text((W // 2, 26), "EasyEDA Pro (.epro) Native 2-Layer PCB Preview — BadEject Carrier v1.0", fill="#F8FAFC", font=f_title, anchor="mm")
    draw.text((W // 2, 54), "86.0 × 62.0 mm | F.Cu (Red) + B.Cu (Blue) + B.Cu GND Pour | Top-Only Economic SMT | 47 Parts (40 Pop + 7 DNP)", fill="#94A3B8", font=f_sub, anchor="mm")

    # Board substrate with faint B.Cu GND pour tint
    draw.rectangle([tx(0), ty(0), tx(bw_mil), ty(-bh_mil)], fill="#0F1F2E", outline="#E879F9", width=3)
    ins = 0.3 * (1000.0 / 25.4)
    draw.rectangle([tx(ins), ty(-ins), tx(bw_mil - ins), ty(-(bh_mil - ins))], fill="#102542", outline="#1D4ED8", width=1)

    # Bottom copper traces first, then top copper
    for target_layer, col in ((2, "#3B82F6"), (1, "#EF4444")):
        for row in pcb_rows:
            if row[0] == "LINE" and row[4] == target_layer:
                _, _, _, _, _, x1, y1, x2, y2, w, _ = row
                draw.line([(tx(x1), ty(y1)), (tx(x2), ty(y2))], fill=col, width=max(2, int(round(w * scale))))

    # Vias
    for row in pcb_rows:
        if row[0] == "VIA":
            _, _, _, _, _, vx, vy, drill, dia, _, _, _, _, _ = row
            r_out = max(3.0, dia * scale / 2.0)
            r_in = max(1.5, drill * scale / 2.0)
            draw.ellipse([tx(vx) - r_out, ty(vy) - r_out, tx(vx) + r_out, ty(vy) + r_out], fill="#D4D4D8", outline="#1E293B")
            draw.ellipse([tx(vx) - r_in, ty(vy) - r_in, tx(vx) + r_in, ty(vy) + r_in], fill="#0B1120")

    # Standalone NPTH mounting holes
    for row in pcb_rows:
        if row[0] == "PAD" and row[4] == 12:
            _, _, _, _, _, hnum, mx, my, _, hole, _, _, _, _, _, _, _, *_ = row
            r = hole[1] * scale / 2.0
            draw.ellipse([tx(mx) - r, ty(my) - r, tx(mx) + r, ty(my) + r], fill="#0B1120", outline="#FACC15", width=2)
            draw.text((tx(mx), ty(my)), str(hnum), fill="#FDE047", font=f_ref, anchor="mm")

    # Components (pads, courtyards, silkscreens)
    comps: Dict[str, dict] = {}
    for row in pcb_rows:
        if row[0] == "COMPONENT":
            comps[row[1]] = {"id": row[1], "x": row[4], "y": row[5], "rot": row[6], "props": row[7], "fp": None, "des": "", "des_xy": None}
        elif row[0] == "ATTR" and row[3] in comps:
            if row[7] == "Footprint":
                comps[row[3]]["fp"] = row[8]
            elif row[7] == "Designator":
                comps[row[3]]["des"] = row[8]
                comps[row[3]]["des_xy"] = (row[5], row[6])

    for c in comps.values():
        frows = fp_cache.get(c["fp"], [])
        is_dnp = str(c["props"].get("DNP", "0")) == "1"
        cx, cy, rot = c["x"], c["y"], c["rot"]
        for fr in frows:
            if not fr:
                continue
            if fr[0] == "POLY":
                layer = fr[4]
                raw = fr[6]
                coords = [v for v in raw if isinstance(v, (int, float))]
                pts = []
                for i in range(0, len(coords), 2):
                    rx, ry = _rot_pt(coords[i], coords[i + 1], rot)
                    pts.append((tx(cx + rx), ty(cy + ry)))
                if len(pts) >= 2:
                    if layer == 48:
                        draw.line(pts, fill="#F43F5E" if is_dnp else "#0EA5E9", width=1)
                    elif layer == 3:
                        draw.line(pts, fill="#FBBF24", width=2)
            elif fr[0] == "PAD":
                _, _, _, _, _, _, px, py, _, _, shape, *_ = fr
                rx, ry = _rot_pt(px, py, rot)
                pw, ph = shape[1], shape[2]
                if int(round(rot)) % 180 == 90:
                    pw, ph = ph, pw
                x0, y0 = tx(cx + rx) - pw * scale / 2.0, ty(cy + ry) - ph * scale / 2.0
                x1, y1 = tx(cx + rx) + pw * scale / 2.0, ty(cy + ry) + ph * scale / 2.0
                fill_c = "#FDBA74" if is_dnp else "#F59E0B"
                draw.rectangle([x0, y0, x1, y1], fill=fill_c, outline="#78350F", width=1)

        if c["des"] and c["des_xy"]:
            dx, dy = c["des_xy"]
            draw.text((tx(dx), ty(dy)), c["des"], fill="#FCA5A5" if is_dnp else "#FEF08A", font=f_ref, anchor="mm")

    # Board silkscreen strings
    for row in pcb_rows:
        if row[0] == "STRING" and row[3] == 3:
            draw.text((tx(row[4]), ty(row[5])), str(row[6]), fill="#FACC15", font=f_silk, anchor="mm")

    # Legend bar
    ly = H - 34
    legend = [
        ("#EF4444", "Top Layer (F.Cu)"),
        ("#3B82F6", "Bottom Layer (B.Cu)"),
        ("#F59E0B", "Top SMD Pad (Pop)"),
        ("#FDBA74", "Phase-2 DNP Pad"),
        ("#FBBF24", "Top Silkscreen"),
        ("#E879F9", "Board Outline"),
    ]
    lx = 260
    for col, txt in legend:
        draw.rectangle([lx, ly - 7, lx + 18, ly + 7], fill=col)
        draw.text((lx + 24, ly), txt, fill="#CBD5E1", font=f_sub, anchor="lm")
        lx += 225

    img.save(out_path, "PNG")
    print(f"[OK] Rendered {out_path} ({out_path.stat().st_size} bytes)")


def main() -> None:
    with zipfile.ZipFile(EPRO_PATH, "r") as zf:
        proj = json.loads(zf.read("project.json").decode("utf-8"))
        render_schematic(zf, proj, SCRIPT_DIR / "badeject_easyeda_schematic.png")
        render_pcb(zf, proj, SCRIPT_DIR / "badeject_easyeda_pcb.png")


if __name__ == "__main__":
    main()
