"""Tests for few-frame incoming shuttle predictor, simulated opponent engine, and rally API."""

from __future__ import annotations

import json
import math
import random
import socket
import tempfile
import threading
import time
import unittest
import urllib.request
from pathlib import Path

import uvicorn
from websocket import create_connection

from backend.ai_engine import VisionPoseFrame
from backend.app import create_app
from backend.ballistics import solve_launch_command
from backend.incoming_predictor import (
    BodyCameraModel,
    FewFrameShuttlePredictor,
    ShuttleFrameObservation,
    _propagate_to_times,
    simulate_incoming_trajectory,
    xy_to_upper_zone_id,
)
from backend.opponent_engine import SimulatedOpponentEngine, compute_timing_budget


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _make_v0(speed: float, pitch_deg: float, yaw_deg: float) -> tuple[float, float, float]:
    pr = math.radians(pitch_deg)
    yr = math.radians(yaw_deg)
    vh = speed * math.cos(pr)
    # Player shoots toward upper half (-Y)
    return (vh * math.sin(yr), -vh * math.cos(yr), speed * math.sin(pr))


class TestIncomingPredictorAndOpponent(unittest.TestCase):
    def test_few_frame_3d_prediction_accuracy_across_shots(self) -> None:
        rng = random.Random(42)
        cases = [
            # (name, p0, v0)
            ("clear", (3.0, 11.4, 2.0), _make_v0(28.0, 34.0, 12.0)),
            ("drive", (2.2, 9.6, 1.55), _make_v0(21.0, 13.0, -8.0)),
            ("drop", (4.3, 10.6, 2.1), _make_v0(15.5, 22.0, -14.0)),
            ("net", (3.2, 8.2, 1.2), _make_v0(10.5, 29.0, 5.0)),
        ]
        for name, p0, v0 in cases:
            truth = simulate_incoming_trajectory(p0, v0, include_points=False)
            true_zone = xy_to_upper_zone_id(truth.landing_x, truth.landing_y)
            rel_times = [0.0, 1.0 / 30.0, 2.0 / 30.0]
            pts = _propagate_to_times(p0, v0, rel_times)

            predictor = FewFrameShuttlePredictor(min_frames=3)
            t0 = time.perf_counter()
            pred = None
            for rt, pt in zip(rel_times, pts):
                obs = ShuttleFrameObservation(
                    t_s=rt,
                    x=pt[0] + rng.gauss(0.0, 0.015),
                    y=pt[1] + rng.gauss(0.0, 0.015),
                    z=pt[2] + rng.gauss(0.0, 0.015),
                )
                pred = predictor.add_observation(obs)
            elapsed_ms = (time.perf_counter() - t0) * 1000.0

            assert pred is not None
            err_m = math.hypot(pred.predicted_landing_x - truth.landing_x, pred.predicted_landing_y - truth.landing_y)
            self.assertEqual(pred.stage, "early_lock", f"{name} stage mismatch")
            self.assertEqual(pred.upper_zone_id, true_zone, f"{name} zone mismatch: {pred.upper_zone_id} != {true_zone}")
            self.assertLess(err_m, 0.65, f"{name} landing error too large: {err_m:.3f}m")
            self.assertLess(elapsed_ms, 50.0, f"{name} runtime too slow: {elapsed_ms:.1f}ms")

    def test_few_frame_monocular_body_camera_prediction(self) -> None:
        rng = random.Random(101)
        cam = BodyCameraModel()
        cases = [
            ("clear", (3.1, 11.2, 2.05), _make_v0(26.5, 34.0, 5.0)),
            ("drive", (2.6, 9.8, 1.6), _make_v0(20.0, 14.0, 10.0)),
            ("drop", (3.8, 10.5, 1.95), _make_v0(16.0, 22.0, -10.0)),
        ]
        for name, p0, v0 in cases:
            truth = simulate_incoming_trajectory(p0, v0, include_points=False)
            rel_times = [0.0, 1.0 / 30.0, 2.0 / 30.0, 3.0 / 30.0]
            pts = _propagate_to_times(p0, v0, rel_times)

            predictor = FewFrameShuttlePredictor(min_frames=3, camera=cam)
            pred = None
            t0 = time.perf_counter()
            for rt, pt in zip(rel_times, pts):
                proj = cam.project_3d_to_px(pt[0], pt[1], pt[2])
                self.assertIsNotNone(proj, f"{name} left camera FOV")
                assert proj is not None
                obs = ShuttleFrameObservation(
                    t_s=rt,
                    u_px=proj[0] + rng.gauss(0.0, 1.2),
                    v_px=proj[1] + rng.gauss(0.0, 1.2),
                    player_x_hint=p0[0],
                    player_y_hint=p0[1],
                )
                pred = predictor.add_observation(obs)
            elapsed_ms = (time.perf_counter() - t0) * 1000.0

            assert pred is not None
            err_m = math.hypot(pred.predicted_landing_x - truth.landing_x, pred.predicted_landing_y - truth.landing_y)
            self.assertFalse(math.isnan(err_m))
            self.assertLess(err_m, 1.0, f"{name} monocular error too large: {err_m:.3f}m (pred=({pred.predicted_landing_x:.2f},{pred.predicted_landing_y:.2f}), true=({truth.landing_x:.2f},{truth.landing_y:.2f}))")
            self.assertLess(elapsed_ms, 120.0, f"{name} monocular runtime too slow: {elapsed_ms:.1f}ms")

    def test_opponent_style_adherence_percentage_and_personas(self) -> None:
        # Build a clean mid-court deep_clear prediction
        p0, v0 = (3.05, 11.2, 2.0), _make_v0(26.0, 35.0, 0.0)
        pred_engine = FewFrameShuttlePredictor(min_frames=3)
        for rt, pt in zip([0.0, 1 / 30, 2 / 30], _propagate_to_times(p0, v0, [0.0, 1 / 30, 2 / 30])):
            pred = pred_engine.add_observation(ShuttleFrameObservation(t_s=rt, x=pt[0], y=pt[1], z=pt[2]))
        pose = VisionPoseFrame(timestamp_us=0, player_x=3.05, player_y=10.2, vx=0.0, vy=0.0)

        # Verify adherence percentage 100%, 70%, 0%
        for pct, lo, hi in ((100, 1.0, 1.0), (70, 0.62, 0.78), (0, 0.0, 0.0)):
            eng = SimulatedOpponentEngine(seed=7)
            eng.update_config(style_id="aggressive_attacker", style_adherence_pct=pct)
            followed = sum(1 for _ in range(300) if eng.decide_return(pred, pose).followed_style)
            ratio = followed / 300.0
            self.assertGreaterEqual(ratio, lo, f"pct={pct} ratio={ratio}")
            self.assertLessEqual(ratio, hi, f"pct={pct} ratio={ratio}")

        # Verify backhand_hunter strongly favors left column (Z1/Z4/Z7)
        bh = SimulatedOpponentEngine(seed=11)
        bh.update_config(style_id="backhand_hunter", style_adherence_pct=100)
        left_hits = sum(1 for _ in range(150) if bh.decide_return(pred, pose).zone_id in (1, 4, 7))
        self.assertGreater(left_hits / 150.0, 0.55)

        # Verify net_trickster favors front/drop/net shots far more than defensive_puller
        nt = SimulatedOpponentEngine(seed=13)
        nt.update_config(style_id="net_trickster", style_adherence_pct=100)
        dp = SimulatedOpponentEngine(seed=13)
        dp.update_config(style_id="defensive_puller", style_adherence_pct=100)
        # Use drop_push incoming shot where both net_shot and clear/lift are feasible
        p_mid, v_mid = (3.0, 9.8, 1.7), _make_v0(18.0, 26.0, 0.0)
        pe2 = FewFrameShuttlePredictor(min_frames=3)
        for rt, pt in zip([0.0, 1 / 30, 2 / 30], _propagate_to_times(p_mid, v_mid, [0.0, 1 / 30, 2 / 30])):
            pred_mid = pe2.add_observation(ShuttleFrameObservation(t_s=rt, x=pt[0], y=pt[1], z=pt[2]))
        nt_front = sum(1 for _ in range(150) if nt.decide_return(pred_mid, pose).shot_type in ("net_shot", "drop"))
        dp_front = sum(1 for _ in range(150) if dp.decide_return(pred_mid, pose).shot_type in ("net_shot", "drop"))
        self.assertGreater(nt_front, dp_front + 25)

    def test_incoming_feasibility_recovery_coupling_and_fatigue(self) -> None:
        # Tight net incoming shot -> drive must NEVER be selected
        p_net, v_net = (2.8, 7.6, 1.25), _make_v0(6.0, 42.0, 2.0)
        pe = FewFrameShuttlePredictor(min_frames=3)
        for rt, pt in zip([0.0, 1 / 30, 2 / 30], _propagate_to_times(p_net, v_net, [0.0, 1 / 30, 2 / 30])):
            pred_net = pe.add_observation(ShuttleFrameObservation(t_s=rt, x=pt[0], y=pt[1], z=pt[2]))
        self.assertEqual(pred_net.incoming_shot_class, "tight_net")

        eng = SimulatedOpponentEngine(seed=19)
        eng.update_config(style_id="aggressive_attacker", style_adherence_pct=100)
        front_left_pose = VisionPoseFrame(timestamp_us=0, player_x=1.2, player_y=8.2, vx=-0.8, vy=-0.6)
        right_or_back = 0
        for _ in range(80):
            dec = eng.decide_return(
                pred_net,
                front_left_pose,
                base_speed_limit_pct=95,
                arm_state={"cci": 0.30, "mdf_drop_pct": 18.0},
            )
            self.assertNotEqual(dec.shot_type, "drive")
            self.assertLessEqual(dec.speed_limit_pct, 68)
            if dec.zone_id in (3, 7, 8, 9):
                right_or_back += 1
        self.assertGreater(right_or_back / 80.0, 0.70)

    def test_hardware_timing_budget_pre_slew_lead_compensation(self) -> None:
        p0, v0 = (3.05, 11.4, 2.0), _make_v0(28.0, 35.0, 0.0)
        pe = FewFrameShuttlePredictor(min_frames=3)
        for rt, pt in zip([0.0, 1 / 30, 2 / 30], _propagate_to_times(p0, v0, [0.0, 1 / 30, 2 / 30])):
            pred = pe.add_observation(ShuttleFrameObservation(t_s=rt, x=pt[0], y=pt[1], z=pt[2]))
        sol = solve_launch_command(4.85, 12.35, "clear", speed_limit_pct=90)
        budget = compute_timing_budget(pred, sol, cur_pitch_deg=20.0, cur_yaw_deg=0.0, cur_rpm_l=9000.0, cur_rpm_r=9000.0)
        self.assertEqual(budget.cadence_lag_ms, 0.0)
        self.assertTrue(budget.can_match_real_opponent)
        self.assertAlmostEqual(budget.scheduled_fire_delay_ms, budget.remaining_flight_ms - 180.0, delta=1.5)

    def test_end_to_end_api_and_simulated_opponent_rally(self) -> None:
        tmpdir = tempfile.TemporaryDirectory()
        port = _find_free_port()
        app = create_app(
            udp_host="127.0.0.1",
            udp_port=0,
            recordings_dir=Path(tmpdir.name),
            enable_simulator_on_start=True,
            arming_countdown_s=0.15,
            watchdog_timeout_s=1.5,
        )
        config = uvicorn.Config(app, host="127.0.0.1", port=port, ws="wsproto", log_level="warning")
        server = uvicorn.Server(config)
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        deadline = time.time() + 5.0
        while not server.started and time.time() < deadline:
            time.sleep(0.05)

        def get_json(path: str):
            with urllib.request.urlopen(f"http://127.0.0.1:{port}{path}", timeout=4) as r:
                return json.loads(r.read().decode("utf-8"))

        def post_json(path: str, body: dict | None = None):
            req = urllib.request.Request(
                f"http://127.0.0.1:{port}{path}",
                data=json.dumps(body or {}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=4) as r:
                return json.loads(r.read().decode("utf-8"))

        try:
            time.sleep(0.3)
            styles = get_json("/api/v1/opponent/styles")
            self.assertEqual(len(styles["styles"]), 5)

            cfg = post_json(
                "/api/v1/opponent/config",
                {"style_id": "backhand_hunter", "style_adherence_pct": 85, "min_predict_frames": 3},
            )
            self.assertEqual(cfg["opponent_config"]["style_id"], "backhand_hunter")
            self.assertEqual(cfg["opponent_config"]["style_adherence_pct"], 85)

            # Sequential 3-frame 3D ingestion via REST
            p0, v0 = (3.05, 11.1, 2.0), _make_v0(27.0, 34.0, 5.0)
            pts = _propagate_to_times(p0, v0, [0.0, 1 / 30, 2 / 30])
            res = None
            for idx, (rt, pt) in enumerate(zip([0.0, 1 / 30, 2 / 30], pts)):
                res = post_json(
                    "/api/v1/vision/shuttle_frame",
                    {
                        "t_s": rt,
                        "x": pt[0],
                        "y": pt[1],
                        "z": pt[2],
                        "player_x": p0[0],
                        "player_y": p0[1],
                        "vx": 0.0,
                        "vy": -0.4,
                        "reset": idx == 0,
                    },
                )
            assert res is not None
            self.assertEqual(res["prediction"]["stage"], "early_lock")
            self.assertIsNotNone(res["decision"])
            self.assertIsNotNone(res["solution"])
            self.assertIn("timing", res["decision"])

            # Arm and launch live simulated_opponent rally
            post_json("/api/v1/ejector/arm")
            time.sleep(0.28)
            post_json(
                "/api/v1/training/mode",
                {
                    "mode": "mode_c",
                    "running": True,
                    "policy": "simulated_opponent",
                    "opponent_style": "net_trickster",
                    "style_adherence_pct": 80,
                    "min_predict_frames": 3,
                },
            )
            time.sleep(1.8)

            ws = create_connection(f"ws://127.0.0.1:{port}/ws/v1/stream", timeout=4)
            try:
                snap = json.loads(ws.recv())
                self.assertEqual(snap["coach_policy"], "simulated_opponent")
                self.assertIsNotNone(snap["latest_opponent_decision"])
                self.assertIsNotNone(snap["latest_incoming_prediction"])
                self.assertGreaterEqual(snap["telemetry"]["shot_count"], 1)
                self.assertEqual(len(snap["court"]["upper_zones"]), 9)
            finally:
                ws.close()

            post_json("/api/v1/training/mode", {"mode": "mode_c", "running": False})
            post_json("/api/v1/ejector/disarm")
        finally:
            server.should_exit = True
            thread.join(timeout=5.0)
            tmpdir.cleanup()


if __name__ == "__main__":
    unittest.main()
