import csv
import json
import re
import struct
import sys
import unittest
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _check_balanced_sexp(text: str) -> bool:
    depth = 0
    in_str = False
    escape = False
    for ch in text:
        if escape:
            escape = False
            continue
        if ch == "\\" and in_str:
            escape = True
            continue
        if ch == '"':
            in_str = not in_str
            continue
        if in_str:
            continue
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth < 0:
                return False
    return depth == 0 and not in_str


class TestBadEjectHardwareArtifacts(unittest.TestCase):
    def test_hardware_version_semver(self) -> None:
        ver = (ROOT / "hardware/VERSION").read_text(encoding="utf-8").strip()
        self.assertRegex(ver, r"^\d+\.\d+\.\d+$")

    def test_kicad_project_drc_lvs_and_jlcpcb_bom_cpl(self) -> None:
        pcb_dir = ROOT / "hardware/carrier_pcb_phase1"
        pro = json.loads((pcb_dir / "badeject_carrier_v1.kicad_pro").read_text(encoding="utf-8"))
        self.assertIn("meta", pro)

        sch = (pcb_dir / "badeject_carrier_v1.kicad_sch").read_text(encoding="utf-8")
        pcb = (pcb_dir / "badeject_carrier_v1.kicad_pcb").read_text(encoding="utf-8")
        self.assertTrue(_check_balanced_sexp(sch), "Unbalanced S-expressions in .kicad_sch")
        self.assertTrue(_check_balanced_sexp(pcb), "Unbalanced S-expressions in .kicad_pcb")

        # Verify all critical Phase-1 & Phase-2 DNP components exist in PCB layout
        for token in (
            "U1A", "U1B", "U2", "D_ISO", "D_TVS", "J_12V_IN", "J_BEC_6V",
            "J_ESC_L", "J_ESC_R", "J_PITCH", "J_YAW", "J_FEED", "J_ESTOP",
            "SW_ARM", "D_RGB", "Q1", "J_BUZ",
            "J_PHOTO", "J_AUX_FEED", "J_USONIC", "J_TACHO",
        ):
            self.assertIn(token, pcb, f"Missing footprint {token} in .kicad_pcb")

        # Run live DRC (zero courtyard overlap) + full LVS + copper clearance assertions
        sys.path.insert(0, str(pcb_dir))
        try:
            import generate_carrier_kicad as g  # noqa: E402
            parts = g.build_parts()
            g.assert_design_rules(parts)
            segs, vias = g.build_traces_and_vias(parts)
            g.assert_lvs_and_clearances(parts, segs, vias)
        finally:
            sys.path.pop(0)

        # Verify JLCPCB BOM & CPL consistency and strict exclusion of Phase-2 DNP parts
        with (pcb_dir / "bom_jlcpcb.csv").open("r", encoding="utf-8") as f:
            bom_rows = list(csv.DictReader(f))
        self.assertGreaterEqual(len(bom_rows), 15)

        bom_designators = set()
        for row in bom_rows:
            self.assertTrue(row["LCSC Part #"].strip())
            self.assertNotIn("DNP", row["LCSC Part #"])
            for d in row["Designator"].split(","):
                bom_designators.add(d.strip())

        dnp_refs = {"J_USONIC", "R_ECHO1", "R_ECHO2", "J_AUX_FEED", "J_PHOTO", "R_PHOTO", "J_TACHO"}
        self.assertTrue(bom_designators.isdisjoint(dnp_refs), "Phase-2 DNP parts leaked into Phase-1 BOM!")

        with (pcb_dir / "cpl_jlcpcb.csv").open("r", encoding="utf-8") as f:
            cpl_rows = list(csv.DictReader(f))
        self.assertGreaterEqual(len(cpl_rows), 35)
        for row in cpl_rows:
            self.assertIn(row["Designator"], bom_designators)
            self.assertNotIn(row["Designator"], dnp_refs)
            self.assertEqual(row["Layer"], "Top", "Phase-1 carrier must remain Top-only Economic SMT")
            float(row["Mid X"].replace("mm", ""))
            float(row["Mid Y"].replace("mm", ""))
            int(row["Rotation"])

    def test_stl_watertight_manifold_and_dimensions(self) -> None:
        expectations = [
            ("hardware/mechanical/friction_wheel_hub_68mm.stl", (60.0, 60.0, 28.0)),
            ("hardware/mechanical/launch_chute_shroud.stl", (188.0, 116.0, 52.0)),
            ("hardware/mechanical/feeder_escapement_base.stl", (92.0, 92.0, 44.0)),
            ("hardware/mechanical/pitch_yaw_gimbal_yoke.stl", (140.0, 84.0, 76.0)),
        ]
        for rel_path, exp_dims in expectations:
            with self.subTest(stl=rel_path):
                data = (ROOT / rel_path).read_bytes()
                self.assertGreater(len(data), 84)
                n_tris = struct.unpack_from("<I", data, 80)[0]
                self.assertGreater(n_tris, 200)
                self.assertEqual(len(data), 84 + n_tris * 50)

                half_edges = defaultdict(int)
                vol6 = 0.0
                xs, ys, zs = [], [], []
                for i in range(n_tris):
                    vals = struct.unpack_from("<12fH", data, 84 + i * 50)
                    v0 = (round(vals[3], 4), round(vals[4], 4), round(vals[5], 4))
                    v1 = (round(vals[6], 4), round(vals[7], 4), round(vals[8], 4))
                    v2 = (round(vals[9], 4), round(vals[10], 4), round(vals[11], 4))
                    for vx, vy, vz in (v0, v1, v2):
                        xs.append(vx)
                        ys.append(vy)
                        zs.append(vz)
                    half_edges[(v0, v1)] += 1
                    half_edges[(v1, v2)] += 1
                    half_edges[(v2, v0)] += 1
                    vol6 += (
                        v0[0] * (v1[1] * v2[2] - v1[2] * v2[1])
                        - v0[1] * (v1[0] * v2[2] - v1[2] * v2[0])
                        + v0[2] * (v1[0] * v2[1] - v1[1] * v2[0])
                    )

                bad_edges = [
                    e for e, c in half_edges.items()
                    if c != 1 or half_edges[(e[1], e[0])] != 1
                ]
                self.assertEqual(len(bad_edges), 0, f"{rel_path} has open/non-manifold edges")
                self.assertGreater(vol6, 0.0, f"{rel_path} must have outward normals (positive volume)")

                dims = (max(xs) - min(xs), max(ys) - min(ys), max(zs) - min(zs))
                for got, exp in zip(dims, exp_dims):
                    self.assertAlmostEqual(got, exp, delta=0.5)

    def test_preview_png_assets_present_and_valid(self) -> None:
        pngs = [
            "docs/assets/badeject_pcb_layout_2d.png",
            "docs/assets/badeject_schematic_block.png",
            "docs/assets/badeject_mech_overview.png",
            "hardware/carrier_pcb_phase1/badeject_pcb_layout_2d.png",
            "hardware/carrier_pcb_phase1/badeject_schematic_block.png",
            "hardware/mechanical/badeject_mech_overview.png",
        ]
        for rel in pngs:
            p = ROOT / rel
            self.assertTrue(p.is_file(), f"Missing rendered PNG: {rel}")
            raw = p.read_bytes()
            self.assertTrue(raw.startswith(b"\x89PNG\r\n\x1a\n"), f"Invalid PNG header: {rel}")
            self.assertGreater(len(raw), 40_000, f"Unexpectedly tiny PNG: {rel}")

        jpgs = [
            "docs/assets/badeject_v1_product_render.jpg",
            "docs/assets/badeject_ecosystem_concept.jpg",
        ]
        for rel in jpgs:
            p = ROOT / rel
            self.assertTrue(p.is_file(), f"Missing product render JPEG: {rel}")
            raw = p.read_bytes()
            self.assertTrue(raw.startswith(b"\xff\xd8\xff"), f"Invalid JPEG header: {rel}")
            self.assertGreater(len(raw), 50_000, f"Unexpectedly tiny JPEG: {rel}")


if __name__ == "__main__":
    unittest.main()
