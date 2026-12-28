import json
import math
import sys
import unittest
import zipfile
from collections import defaultdict
from pathlib import Path
from typing import Dict, List, Set, Tuple

ROOT = Path(__file__).resolve().parent.parent
EASYEDA_DIR = ROOT / "hardware/easyeda"
STD_DIR = EASYEDA_DIR / "std_edition"
KICAD_DIR = ROOT / "hardware/carrier_pcb_phase1"

MM_TO_MIL = 1000.0 / 25.4
DNP_REFS = {"J_USONIC", "R_ECHO1", "R_ECHO2", "J_AUX_FEED", "J_PHOTO", "R_PHOTO", "J_TACHO"}


def _rot_yup(x: float, y: float, rot_deg: float) -> Tuple[float, float]:
    r = math.radians(rot_deg)
    c, s = math.cos(r), math.sin(r)
    return (x * c - y * s, x * s + y * c)


def _point_to_seg_dist(px: float, py: float, x1: float, y1: float, x2: float, y2: float) -> float:
    dx, dy = x2 - x1, y2 - y1
    l2 = dx * dx + dy * dy
    if l2 <= 1e-12:
        return math.hypot(px - x1, py - y1)
    t = max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / l2))
    return math.hypot(px - (x1 + t * dx), py - (y1 + t * dy))


def _segs_intersect(
    ax1: float, ay1: float, ax2: float, ay2: float,
    bx1: float, by1: float, bx2: float, by2: float,
) -> bool:
    def cross(ox: float, oy: float, ax: float, ay: float, bx: float, by: float) -> float:
        return (ax - ox) * (by - oy) - (ay - oy) * (bx - ox)

    d1 = cross(ax1, ay1, ax2, ay2, bx1, by1)
    d2 = cross(ax1, ay1, ax2, ay2, bx2, by2)
    d3 = cross(bx1, by1, bx2, by2, ax1, ay1)
    d4 = cross(bx1, by1, bx2, by2, ax2, ay2)
    return ((d1 > 0) != (d2 > 0)) and ((d3 > 0) != (d4 > 0))


class _UnionFind:
    def __init__(self, n: int) -> None:
        self.p = list(range(n))

    def find(self, a: int) -> int:
        while self.p[a] != a:
            self.p[a] = self.p[self.p[a]]
            a = self.p[a]
        return a

    def union(self, a: int, b: int) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.p[ra] = rb


def _parse_jsonl(raw_bytes: bytes) -> List[List[object]]:
    rows: List[List[object]] = []
    for idx, line in enumerate(raw_bytes.decode("utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        arr = json.loads(line)
        if not isinstance(arr, list):
            raise AssertionError(f"Line {idx} is not a JSON array: {line[:80]}")
        rows.append(arr)
    return rows


class TestEasyEDAArtifacts(unittest.TestCase):
    def setUp(self) -> None:
        self.epro_path = EASYEDA_DIR / "BadEject_Carrier_v1.epro"
        self.assertTrue(self.epro_path.is_file(), "Missing BadEject_Carrier_v1.epro")

    def test_epro_archive_structure_and_schema(self) -> None:
        with zipfile.ZipFile(self.epro_path, "r") as zf:
            names = set(zf.namelist())
            self.assertIn("project.json", names)
            proj = json.loads(zf.read("project.json").decode("utf-8"))

            for key in ("schematics", "pcbs", "symbols", "footprints", "devices", "boards", "config"):
                self.assertIn(key, proj)

            self.assertEqual(len(proj["schematics"]), 1)
            self.assertEqual(len(proj["pcbs"]), 1)
            self.assertEqual(len(proj["symbols"]), 19)
            self.assertEqual(len(proj["footprints"]), 15)
            self.assertEqual(len(proj["devices"]), 48)  # 47 parts + A3 sheet frame

            for sch_uuid in proj["schematics"]:
                rel = f"SHEET/{sch_uuid}/1.esch"
                self.assertIn(rel, names)
                rows = _parse_jsonl(zf.read(rel))
                self.assertEqual(rows[0], ["DOCTYPE", "SCH", "1.1"])

            for pcb_uuid in proj["pcbs"]:
                rel = f"PCB/{pcb_uuid}.epcb"
                self.assertIn(rel, names)
                rows = _parse_jsonl(zf.read(rel))
                self.assertEqual(rows[0], ["DOCTYPE", "PCB", "1.8"])

            for sym_uuid in proj["symbols"]:
                rel = f"SYMBOL/{sym_uuid}.esym"
                self.assertIn(rel, names)
                rows = _parse_jsonl(zf.read(rel))
                self.assertEqual(rows[0], ["DOCTYPE", "SYMBOL", "1.1"])

            for fp_uuid in proj["footprints"]:
                rel = f"FOOTPRINT/{fp_uuid}.efoo"
                self.assertIn(rel, names)
                rows = _parse_jsonl(zf.read(rel))
                self.assertEqual(rows[0], ["DOCTYPE", "FOOTPRINT", "1.8"])

    def test_epro_schematic_pcb_kicad_netlist_and_geometry_parity(self) -> None:
        sys.path.insert(0, str(KICAD_DIR))
        try:
            import generate_carrier_kicad as kc  # noqa: E402
            master_parts = kc.build_parts()
            master_by_ref = {p.ref: p for p in master_parts}
            expected_nets = {n for n in kc.NETS if n}
            left_x, top_y = kc.LEFT_X, kc.TOP_Y
            board_w_mm, board_h_mm = kc.BOARD_W, kc.BOARD_H
            pad_world_pos = kc.pad_world_pos
        finally:
            sys.path.pop(0)

        with zipfile.ZipFile(self.epro_path, "r") as zf:
            proj = json.loads(zf.read("project.json").decode("utf-8"))
            sch_uuid = next(iter(proj["schematics"]))
            pcb_uuid = next(iter(proj["pcbs"]))
            devices = proj["devices"]

            # Parse symbol pins (num -> (x, y))
            sym_pins: Dict[str, Dict[str, Tuple[float, float]]] = {}
            for sym_uuid in proj["symbols"]:
                rows = _parse_jsonl(zf.read(f"SYMBOL/{sym_uuid}.esym"))
                pins: Dict[str, Tuple[float, float]] = {}
                cur_pin_xy: Dict[str, Tuple[float, float]] = {}
                for row in rows:
                    if not row:
                        continue
                    if row[0] == "PIN":
                        cur_pin_xy[str(row[1])] = (float(row[4]), float(row[5]))
                    elif row[0] == "ATTR" and str(row[3]) == "NUMBER" and str(row[2]) in cur_pin_xy:
                        pins[str(row[4])] = cur_pin_xy[str(row[2])]
                sym_pins[sym_uuid] = pins

            # Parse footprint pads (num -> (lx_mil, ly_mil, w_mil, h_mil))
            fp_pads: Dict[str, Dict[str, Tuple[float, float, float, float]]] = {}
            for fp_uuid in proj["footprints"]:
                rows = _parse_jsonl(zf.read(f"FOOTPRINT/{fp_uuid}.efoo"))
                pads: Dict[str, Tuple[float, float, float, float]] = {}
                for row in rows:
                    if not row:
                        continue
                    if row[0] == "PAD":
                        shape = row[10]
                        pads[str(row[5])] = (float(row[6]), float(row[7]), float(shape[1]), float(shape[2]))
                fp_pads[fp_uuid] = pads

            # Parse schematic components, attrs, wires, and wire NET labels
            sch_rows = _parse_jsonl(zf.read(f"SHEET/{sch_uuid}/1.esch"))
            sch_comp_pos: Dict[str, Tuple[float, float, float]] = {}
            sch_comp_attrs: Dict[str, Dict[str, str]] = defaultdict(dict)
            wire_pts_by_eid: Dict[str, List[Tuple[float, float]]] = {}
            wire_net_by_eid: Dict[str, str] = {}

            for row in sch_rows:
                if not row:
                    continue
                tag = row[0]
                if tag == "COMPONENT":
                    cid = str(row[1])
                    sch_comp_pos[cid] = (float(row[3]), float(row[4]), float(row[5]))
                elif tag == "ATTR":
                    parent_id = str(row[2])
                    if parent_id in sch_comp_pos:
                        sch_comp_attrs[parent_id][str(row[3])] = str(row[4])
                    elif parent_id in wire_pts_by_eid and str(row[3]) == "NET":
                        wire_net_by_eid[parent_id] = str(row[4])
                elif tag == "WIRE":
                    wid = str(row[1])
                    segs: List[Tuple[float, float]] = []
                    for poly in row[2]:
                        for i in range(0, len(poly), 2):
                            segs.append((float(poly[i]), float(poly[i + 1])))
                    wire_pts_by_eid[wid] = segs

            # Collect schematic real components (with Designator)
            sch_by_ref: Dict[str, Dict[str, str]] = {}
            sch_xy_by_ref: Dict[str, Tuple[float, float, float]] = {}
            for cid, attrs in sch_comp_attrs.items():
                if "Designator" in attrs:
                    ref = attrs["Designator"]
                    sch_by_ref[ref] = attrs
                    sch_xy_by_ref[ref] = sch_comp_pos[cid]

            self.assertEqual(set(sch_by_ref.keys()), set(master_by_ref.keys()))

            # Collect wire endpoints per net + global endpoint index
            wire_endpoints: List[Tuple[float, float, str]] = []
            for wid, pts in wire_pts_by_eid.items():
                self.assertIn(wid, wire_net_by_eid, f"Wire {wid} missing NET attribute")
                net = wire_net_by_eid[wid]
                for pt in pts:
                    wire_endpoints.append((pt[0], pt[1], net))

            # Verify every active pin in .esch snaps to a wire endpoint with matching net
            sch_netlist: Dict[str, Set[Tuple[str, str]]] = defaultdict(set)
            bom_yes = set()
            bom_no = set()
            for ref, attrs in sch_by_ref.items():
                dev = devices[attrs["Device"]]
                add_bom = dev["attributes"]["Add into BOM"]
                if add_bom == "yes":
                    bom_yes.add(ref)
                elif add_bom == "no":
                    bom_no.add(ref)
                else:
                    self.fail(f"Unexpected Add into BOM value for {ref}: {add_bom}")

                sym_uuid = attrs["Symbol"]
                cx, cy, crot = sch_xy_by_ref[ref]
                pins = sym_pins[sym_uuid]
                mpart = master_by_ref[ref]
                for mpad in mpart.pads:
                    self.assertIn(mpad.num, pins, f"Pin {mpad.num} missing on symbol of {ref}")
                    if not mpad.net:
                        continue
                    rx, ry = _rot_yup(pins[mpad.num][0], pins[mpad.num][1], crot)
                    wx, wy = cx + rx, cy + ry
                    matches = [
                        wn for ex, ey, wn in wire_endpoints
                        if math.hypot(wx - ex, wy - ey) <= 0.01
                    ]
                    self.assertTrue(matches, f"Active pin {ref}.{mpad.num} @ ({wx:.2f},{wy:.2f}) not snapped to any WIRE endpoint")
                    self.assertIn(mpad.net, matches, f"Pin {ref}.{mpad.num} expected net {mpad.net}, snapped nets {matches}")
                    sch_netlist[mpad.net].add((ref, mpad.num))

            self.assertEqual(len(bom_yes), 40)
            self.assertEqual(bom_no, DNP_REFS)

            # Parse PCB elements
            pcb_rows = _parse_jsonl(zf.read(f"PCB/{pcb_uuid}.epcb"))
            pcb_comp_pos: Dict[str, Tuple[float, float, float]] = {}
            pcb_comp_uid: Dict[str, str] = {}
            pcb_comp_attrs: Dict[str, Dict[str, str]] = defaultdict(dict)
            pcb_pad_nets: Dict[str, Dict[str, str]] = defaultdict(dict)
            pcb_lines: List[Tuple[str, int, float, float, float, float, float]] = []
            pcb_vias: List[Tuple[str, float, float, float]] = []
            mounting_holes: List[Tuple[str, float, float, float]] = []
            outline_found = False
            gnd_pour_found = False

            for row in pcb_rows:
                if not row:
                    continue
                tag = row[0]
                if tag == "COMPONENT":
                    cid = str(row[1])
                    pcb_comp_pos[cid] = (float(row[4]), float(row[5]), float(row[6]))
                    pcb_comp_uid[cid] = str(row[7]["Unique ID"])
                elif tag == "ATTR" and str(row[3]) in pcb_comp_pos:
                    pcb_comp_attrs[str(row[3])][str(row[7])] = str(row[8])
                elif tag == "PAD_NET":
                    pcb_pad_nets[str(row[1])][str(row[2])] = str(row[3])
                elif tag == "LINE":
                    pcb_lines.append((
                        str(row[3]), int(row[4]),
                        float(row[5]) / MM_TO_MIL + left_x,
                        top_y - float(row[6]) / MM_TO_MIL,
                        float(row[7]) / MM_TO_MIL + left_x,
                        top_y - float(row[8]) / MM_TO_MIL,
                        float(row[9]) / MM_TO_MIL,
                    ))
                elif tag == "VIA":
                    pcb_vias.append((
                        str(row[3]),
                        float(row[5]) / MM_TO_MIL + left_x,
                        top_y - float(row[6]) / MM_TO_MIL,
                        float(row[8]) / MM_TO_MIL,
                    ))
                elif tag == "PAD" and int(row[4]) == 12:
                    hole_mm = float(row[9][1]) / MM_TO_MIL
                    mounting_holes.append((str(row[5]), float(row[6]), float(row[7]), hole_mm))
                elif tag == "POLY" and int(row[4]) == 11:
                    poly = row[6]
                    if poly[0] == "R":
                        bw = float(poly[3]) / MM_TO_MIL
                        bh = float(poly[4]) / MM_TO_MIL
                        self.assertAlmostEqual(bw, board_w_mm, delta=0.05)
                        self.assertAlmostEqual(bh, board_h_mm, delta=0.05)
                        outline_found = True
                elif tag == "POUR" and str(row[3]) == "GND" and int(row[4]) == 2 and str(row[6]) == "BOT_GND":
                    gnd_pour_found = True

            self.assertTrue(outline_found, "Missing 86x62mm board outline on layer 11")
            self.assertTrue(gnd_pour_found, "Missing BOT_GND copper pour on layer 2")
            self.assertEqual(len(mounting_holes), 4)
            for _, _, _, h_mm in mounting_holes:
                self.assertAlmostEqual(h_mm, 3.2, delta=0.05)

            # Component identity & exact world pad geometry parity vs KiCad master
            pcb_by_ref: Dict[str, str] = {}
            pcb_netlist: Dict[str, Set[Tuple[str, str]]] = defaultdict(set)
            pads_by_net_geom: Dict[str, List[Tuple[float, float, float, float]]] = defaultdict(list)

            for cid, attrs in pcb_comp_attrs.items():
                ref = attrs["Designator"]
                pcb_by_ref[ref] = cid
                self.assertEqual(pcb_comp_uid[cid], sch_by_ref[ref]["Unique ID"], f"Unique ID mismatch for {ref}")
                self.assertEqual(attrs["Device"], sch_by_ref[ref]["Device"], f"Device mismatch for {ref}")

                cx_mil, cy_mil, crot = pcb_comp_pos[cid]
                fp_uuid = attrs["Footprint"]
                mpart = master_by_ref[ref]
                for mpad in mpart.pads:
                    lx_mil, ly_mil, pw_mil, ph_mil = fp_pads[fp_uuid][mpad.num]
                    rx_mil, ry_mil = _rot_yup(lx_mil, ly_mil, crot)
                    wx_mm = (cx_mil + rx_mil) / MM_TO_MIL + left_x
                    wy_mm = top_y - (cy_mil + ry_mil) / MM_TO_MIL
                    kx_mm, ky_mm = pad_world_pos(mpart, mpad)
                    self.assertAlmostEqual(wx_mm, kx_mm, delta=0.02, msg=f"X pad drift on {ref}.{mpad.num}")
                    self.assertAlmostEqual(wy_mm, ky_mm, delta=0.02, msg=f"Y pad drift on {ref}.{mpad.num}")

                    if mpad.num in pcb_pad_nets[cid]:
                        net = pcb_pad_nets[cid][mpad.num]
                        pcb_netlist[net].add((ref, mpad.num))
                        pw_mm, ph_mm = pw_mil / MM_TO_MIL, ph_mil / MM_TO_MIL
                        if abs(crot % 180.0 - 90.0) < 1.0:
                            pw_mm, ph_mm = ph_mm, pw_mm
                        pads_by_net_geom[net].append((wx_mm, wy_mm, pw_mm, ph_mm))

            self.assertEqual(set(pcb_by_ref.keys()), set(master_by_ref.keys()))

            # Master KiCad netlist parity across all 29 active nets
            master_netlist: Dict[str, Set[Tuple[str, str]]] = defaultdict(set)
            for p in master_parts:
                for pad in p.pads:
                    if pad.net:
                        master_netlist[pad.net].add((p.ref, pad.num))

            self.assertEqual(set(master_netlist.keys()), expected_nets)
            self.assertEqual(len(expected_nets), 29)
            self.assertEqual(dict(sch_netlist), dict(master_netlist))
            self.assertEqual(dict(pcb_netlist), dict(master_netlist))

            # Full LVS copper connectivity check directly on .epcb LINE + VIA + PAD graph
            lines_by_net: Dict[str, List[Tuple[int, float, float, float, float, float]]] = defaultdict(list)
            for net, layer, x1, y1, x2, y2, w in pcb_lines:
                lines_by_net[net].append((layer, x1, y1, x2, y2, w))
            vias_by_net: Dict[str, List[Tuple[float, float, float]]] = defaultdict(list)
            for net, vx, vy, vd in pcb_vias:
                vias_by_net[net].append((vx, vy, vd))

            open_nets: List[str] = []
            for net in sorted(expected_nets):
                npads = pads_by_net_geom[net]
                nlines = lines_by_net[net]
                nvias = vias_by_net[net]
                if len(npads) <= 1:
                    continue
                n_total = len(npads) + len(nlines) + len(nvias)
                uf = _UnionFind(n_total)
                pad_off = 0
                line_off = len(npads)
                via_off = line_off + len(nlines)

                # Pad-to-line (layer 1) and pad-to-via
                for i, (px, py, pw, ph) in enumerate(npads):
                    hx, hy = pw / 2.0, ph / 2.0
                    for j, (lyr, x1, y1, x2, y2, lw) in enumerate(nlines):
                        if lyr != 1:
                            continue
                        tol = lw / 2.0 + 0.05
                        # Check closest endpoint or segment hitting expanded pad box
                        if (
                            (abs(x1 - px) <= hx + tol and abs(y1 - py) <= hy + tol)
                            or (abs(x2 - px) <= hx + tol and abs(y2 - py) <= hy + tol)
                            or _point_to_seg_dist(px, py, x1, y1, x2, y2) <= max(hx, hy) + tol
                        ):
                            uf.union(pad_off + i, line_off + j)
                    for k, (vx, vy, vd) in enumerate(nvias):
                        if abs(vx - px) <= hx + vd / 2.0 + 0.05 and abs(vy - py) <= hy + vd / 2.0 + 0.05:
                            uf.union(pad_off + i, via_off + k)

                # Line-to-via (any copper layer)
                for j, (_, x1, y1, x2, y2, lw) in enumerate(nlines):
                    for k, (vx, vy, vd) in enumerate(nvias):
                        if _point_to_seg_dist(vx, vy, x1, y1, x2, y2) <= (lw + vd) / 2.0 + 0.05:
                            uf.union(line_off + j, via_off + k)

                # Line-to-line (same layer)
                for a in range(len(nlines)):
                    la, ax1, ay1, ax2, ay2, wa = nlines[a]
                    for b in range(a + 1, len(nlines)):
                        lb, bx1, by1, bx2, by2, wb = nlines[b]
                        if la != lb:
                            continue
                        tol = (wa + wb) / 2.0 + 0.05
                        if (
                            _point_to_seg_dist(ax1, ay1, bx1, by1, bx2, by2) <= tol
                            or _point_to_seg_dist(ax2, ay2, bx1, by1, bx2, by2) <= tol
                            or _point_to_seg_dist(bx1, by1, ax1, ay1, ax2, ay2) <= tol
                            or _point_to_seg_dist(bx2, by2, ax1, ay1, ax2, ay2) <= tol
                            or _segs_intersect(ax1, ay1, ax2, ay2, bx1, by1, bx2, by2)
                        ):
                            uf.union(line_off + a, line_off + b)

                # Bottom-layer solid BOT_GND pour joins all GND vias inside the pour area
                if net == "GND" and gnd_pour_found and nvias:
                    pour_vias = [
                        k for k, (vx, vy, _) in enumerate(nvias)
                        if (left_x + 0.3) <= vx <= (left_x + board_w_mm - 0.3)
                        and (top_y + 0.3) <= vy <= (top_y + board_h_mm - 0.3)
                    ]
                    self.assertEqual(len(pour_vias), len(nvias), "GND via fell outside BOT_GND pour inset")
                    for idx_v in range(1, len(pour_vias)):
                        uf.union(via_off + pour_vias[0], via_off + pour_vias[idx_v])

                roots = {uf.find(pad_off + i) for i in range(len(npads))}
                if len(roots) > 1:
                    open_nets.append(f"{net}({len(roots)} islands)")

            self.assertEqual(open_nets, [], f"Open nets found in .epcb copper graph: {open_nets}")

    def test_easyeda_standard_json_and_previews(self) -> None:
        sch_std_path = STD_DIR / "BadEject_Carrier_v1_SCH_Std.json"
        pcb_std_path = STD_DIR / "BadEject_Carrier_v1_PCB_Std.json"
        zip_std_path = STD_DIR / "BadEject_Carrier_v1_EasyEDA_Std.zip"

        sch_std = json.loads(sch_std_path.read_text(encoding="utf-8"))
        pcb_std = json.loads(pcb_std_path.read_text(encoding="utf-8"))
        self.assertEqual(sch_std["docType"], "1")
        self.assertEqual(pcb_std["docType"], "3")
        self.assertGreaterEqual(len(sch_std["shape"]), 47)
        self.assertGreaterEqual(len(pcb_std["shape"]), 47)

        with zipfile.ZipFile(zip_std_path, "r") as zf:
            self.assertEqual(set(zf.namelist()), {sch_std_path.name, pcb_std_path.name})
            self.assertEqual(zf.read(sch_std_path.name), sch_std_path.read_bytes())
            self.assertEqual(zf.read(pcb_std_path.name), pcb_std_path.read_bytes())

        # Byte-for-byte BOM & CPL parity with KiCad source directory
        for csv_name in ("bom_jlcpcb.csv", "cpl_jlcpcb.csv"):
            self.assertEqual(
                (EASYEDA_DIR / csv_name).read_bytes(),
                (KICAD_DIR / csv_name).read_bytes(),
                f"{csv_name} drifted from carrier_pcb_phase1/",
            )

        # Rendered PNG previews from .epro
        for png_name in ("badeject_easyeda_schematic.png", "badeject_easyeda_pcb.png"):
            raw = (EASYEDA_DIR / png_name).read_bytes()
            self.assertTrue(raw.startswith(b"\x89PNG\r\n\x1a\n"), f"Invalid PNG: {png_name}")
            self.assertGreater(len(raw), 40_000, f"Unexpectedly small PNG: {png_name}")

        # Windows batch downloader checks (CRLF + destination path + all 9 raw URLs)
        bat_raw = (ROOT / "scripts/download_easyeda_to_d.bat").read_bytes()
        self.assertIn(b"\r\n", bat_raw)
        self.assertEqual(bat_raw.replace(b"\r\n", b"").count(b"\n"), 0, "Batch script has bare LF line endings")
        bat_text = bat_raw.decode("utf-8")
        self.assertIn(r"D:\AI\PCB1\BadEject", bat_text)
        base = "https://raw.githubusercontent.com/SFWWWW/BadEject/main/hardware/easyeda"
        self.assertIn(f'set "BASE_URL={base}"', bat_text)
        expanded_bat = bat_text.replace("%BASE_URL%", base)
        for rel in (
            "BadEject_Carrier_v1.epro",
            "bom_jlcpcb.csv",
            "cpl_jlcpcb.csv",
            "badeject_easyeda_schematic.png",
            "badeject_easyeda_pcb.png",
            "README.md",
            "std_edition/BadEject_Carrier_v1_SCH_Std.json",
            "std_edition/BadEject_Carrier_v1_PCB_Std.json",
            "std_edition/BadEject_Carrier_v1_EasyEDA_Std.zip",
        ):
            self.assertIn(f"{base}/{rel}", expanded_bat, f"Missing download URL for {rel}")

    def test_mcp_rebuild_instruction_and_powershell_downloader(self) -> None:
        import re

        instr_path = EASYEDA_DIR / "EASYEDA_MCP_REBUILD_INSTRUCTION.md"
        self.assertTrue(instr_path.is_file(), "Missing EASYEDA_MCP_REBUILD_INSTRUCTION.md")
        instr_raw = instr_path.read_bytes()
        self.assertGreater(len(instr_raw), 10_000, "EASYEDA_MCP_REBUILD_INSTRUCTION.md unexpectedly short")
        instr_text = instr_raw.decode("utf-8")

        for token in (
            "SY8113BADC",
            "SPX3819M5-L-5-0",
            "SN74AHCT1G125DBVR",
            "AO4407A",
            "BAV70",
            "SMBJ18A",
            "1N4148W",
            "C318884",
            "R_PHOTO",
            "15k",
            "95.0",
            "68.0",
            "Shift+B",
            "ERC",
            "DRC",
            "NC_LOOP",
        ):
            self.assertIn(token, instr_text, f"Missing required v2 design token '{token}' in rebuild instruction")

        ps1_path = ROOT / "scripts/download_easyeda_to_d.ps1"
        self.assertTrue(ps1_path.is_file(), "Missing scripts/download_easyeda_to_d.ps1")
        ps1_raw = ps1_path.read_bytes()
        self.assertTrue(ps1_raw.startswith(b"\xef\xbb\xbf"), "PS1 script must start with UTF-8 BOM for PowerShell 5.1")
        self.assertIn(b"\r\n", ps1_raw, "PS1 script must use CRLF line endings")
        self.assertEqual(ps1_raw.replace(b"\r\n", b"").count(b"\n"), 0, "PS1 script has bare LF line endings")

        ps1_text = ps1_raw.decode("utf-8-sig")
        self.assertIn(r"D:\AI\PCB1\BadEject", ps1_text)
        remote_paths = re.findall(r"Remote\s*=\s*'([^']+)'", ps1_text)
        self.assertEqual(len(remote_paths), 15, f"Expected 15 downloaded files in PS1, found {len(remote_paths)}")
        for rel in remote_paths:
            self.assertTrue((ROOT / rel).is_file(), f"PS1 references missing repo file: {rel}")


if __name__ == "__main__":
    unittest.main()
