import unittest

from backend.ballistics import (
    CalibrationLUT,
    simulate_trajectory,
    solve_launch_command,
    xy_to_zone_id,
    zone_id_to_xy,
)
from backend.config import (
    MAX_RPM,
    NINE_GRID_ZONES,
    PITCH_MAX_DEG,
    PITCH_MIN_DEG,
    YAW_MAX_DEG,
    YAW_MIN_DEG,
)


class TestBallistics(unittest.TestCase):
    def test_rk4_drag_physics_sanity(self) -> None:
        tr = simulate_trajectory(22.0, 36.0, 0.0)
        self.assertTrue(tr.clears_net)
        self.assertGreater(tr.apex_height_m, 2.5)
        self.assertGreater(tr.landing_y, 10.0)
        self.assertAlmostEqual(tr.landing_x, 3.05, delta=0.05)
        self.assertTrue(tr.in_doubles_court)
        self.assertGreater(len(tr.points_3d), 15)

        # Stronger shot flies long past the 13.40m baseline
        tr_long = simulate_trajectory(26.0, 36.0, 0.0)
        self.assertFalse(tr_long.in_doubles_court)

        # Low flat negative angle hits net
        tr_bad = simulate_trajectory(18.0, -4.0, 0.0)
        self.assertFalse(tr_bad.clears_net)

    def test_all_nine_zones_converge_and_clear_net(self) -> None:
        for z in NINE_GRID_ZONES:
            zid = int(z["zone_id"])
            tx, ty = zone_id_to_xy(zid)
            shot = str(z["default_shot_type"])
            with self.subTest(zone=zid, shot=shot):
                sol = solve_launch_command(tx, ty, shot_type=shot, speed_limit_pct=100)
                self.assertTrue(sol.trajectory.clears_net, f"Zone {zid} ({shot}) clipped net: {sol.trajectory.net_clearance_m}")
                self.assertLess(sol.landing_error_m, 0.35, f"Zone {zid} ({shot}) err={sol.landing_error_m:.3f}m")
                self.assertEqual(xy_to_zone_id(sol.trajectory.landing_x, sol.trajectory.landing_y), zid)
                self.assertGreaterEqual(sol.pitch_deg, PITCH_MIN_DEG)
                self.assertLessEqual(sol.pitch_deg, PITCH_MAX_DEG)
                self.assertGreaterEqual(sol.yaw_deg, YAW_MIN_DEG)
                self.assertLessEqual(sol.yaw_deg, YAW_MAX_DEG)
                self.assertLessEqual(sol.rpm_l, MAX_RPM)

    def test_novice_speed_fence_and_lut_offsets(self) -> None:
        lut = CalibrationLUT()
        lut.update_zone(9, delta_rpm=-250.0, delta_pitch_deg=1.5, delta_yaw_deg=-0.8)

        sol_full = solve_launch_command(4.85, 12.35, shot_type="clear", speed_limit_pct=100, lut=lut)
        self.assertAlmostEqual(sol_full.cmd_pitch_deg - sol_full.pitch_deg, 1.5, places=1)
        self.assertAlmostEqual(sol_full.cmd_yaw_deg - sol_full.yaw_deg, -0.8, places=1)
        self.assertTrue(sol_full.lut_applied)

        sol_cap = solve_launch_command(4.85, 12.35, shot_type="clear", speed_limit_pct=55, lut=lut)
        cap_rpm = int(round(MAX_RPM * 0.55))
        self.assertLessEqual(sol_cap.rpm_l, cap_rpm)
        self.assertLessEqual(sol_cap.cmd_rpm_l, cap_rpm)
        self.assertTrue(sol_cap.speed_clamped)


if __name__ == "__main__":
    unittest.main()
