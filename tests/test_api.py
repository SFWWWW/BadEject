import json
import socket
import tempfile
import threading
import time
import unittest
import urllib.request
from pathlib import Path

import uvicorn
from websocket import create_connection

from backend.app import create_app


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


class TestBadEjectAPI(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmpdir = tempfile.TemporaryDirectory()
        cls.port = _find_free_port()
        cls.app = create_app(
            udp_host="127.0.0.1",
            udp_port=0,
            recordings_dir=Path(cls._tmpdir.name),
            enable_simulator_on_start=True,
            arming_countdown_s=0.18,
            watchdog_timeout_s=1.5,
        )
        config = uvicorn.Config(
            cls.app,
            host="127.0.0.1",
            port=cls.port,
            ws="wsproto",
            log_level="warning",
        )
        cls.server = uvicorn.Server(config)
        cls.thread = threading.Thread(target=cls.server.run, daemon=True)
        cls.thread.start()

        deadline = time.time() + 5.0
        while not cls.server.started and time.time() < deadline:
            time.sleep(0.05)
        if not cls.server.started:
            raise RuntimeError("Uvicorn test server failed to start")
        time.sleep(0.35)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.should_exit = True
        cls.thread.join(timeout=5.0)
        cls._tmpdir.cleanup()

    def _get_json(self, path: str):
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}{path}", timeout=4) as resp:
            self.assertEqual(resp.status, 200)
            return json.loads(resp.read().decode("utf-8"))

    def _post_json(self, path: str, body: dict | None = None):
        data = json.dumps(body if body is not None else {}).encode("utf-8")
        req = urllib.request.Request(
            f"http://127.0.0.1:{self.port}{path}",
            data=data,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=4) as resp:
            self.assertEqual(resp.status, 200)
            return json.loads(resp.read().decode("utf-8"))

    def test_01_health_devices_and_web_index(self) -> None:
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/", timeout=4) as resp:
            html = resp.read().decode("utf-8")
            self.assertIn("BadEject", html)

        health = self._get_json("/api/v1/health")
        self.assertEqual(health["status"], "ok")
        self.assertEqual(health["protocol_version"], "BadBus v1")
        self.assertGreaterEqual(health["online_devices"], 3)

        devs = self._get_json("/api/v1/devices")
        self.assertIsNotNone(devs["telemetry"])
        self.assertEqual(devs["telemetry"]["state_name"], "DISARMED")

    def test_02_solve_lut_mode_b_and_recording(self) -> None:
        rec_start = self._post_json("/api/v1/recording/start", {"athlete_name": "测试队员", "mode": "mode_a"})
        self.assertTrue(rec_start["active"])

        sol = self._post_json("/api/v1/ejector/solve", {"zone_id": 7, "shot_type": "clear", "speed_limit_pct": 100})
        self.assertTrue(sol["trajectory"]["clears_net"])
        self.assertLess(sol["landing_error_m"], 0.35)

        lut_up = self._post_json("/api/v1/calibration/lut", {"zone_id": 7, "delta_rpm": 120, "delta_pitch_deg": 0.5, "delta_yaw_deg": -0.3})
        self.assertEqual(lut_up["entry"]["delta_rpm"], 120.0)
        lut_get = self._get_json("/api/v1/calibration/lut")
        self.assertEqual(lut_get["lut"]["7"]["delta_pitch_deg"], 0.5)
        self._post_json("/api/v1/calibration/lut/reset")

        rp = self._post_json("/api/v1/import/rallypaw", {"sample_id": "novice_backhand_weak", "side": "lower"})
        self.assertEqual(rp["plan"]["mode"], "mode_b")
        self.assertGreaterEqual(len(rp["plan"]["diagnoses"]), 2)

        # Arm, prepare, fire, check WS stream + vision WS
        self._post_json("/api/v1/ejector/arm")
        time.sleep(0.32)
        prep = self._post_json("/api/v1/ejector/prepare", {"zone_id": 3, "shot_type": "net_shot"})
        self.assertTrue(prep["ok"])
        fire = self._post_json("/api/v1/ejector/fire", {"zone_id": 3, "shot_type": "net_shot", "mode": 0})
        self.assertTrue(fire["ok"])
        time.sleep(0.35)

        # WebSocket /ws/v1/stream
        ws = create_connection(f"ws://127.0.0.1:{self.port}/ws/v1/stream", timeout=4)
        try:
            snap = json.loads(ws.recv())
            self.assertIn("telemetry", snap)
            self.assertGreaterEqual(snap["telemetry"]["shot_count"], 1)
        finally:
            ws.close()

        # WebSocket /ws/v1/vision/rallypaw
        ws_v = create_connection(f"ws://127.0.0.1:{self.port}/ws/v1/vision/rallypaw", timeout=4)
        try:
            ws_v.send(json.dumps({"player_x": 1.8, "player_y": 9.8, "vx": -0.8, "vy": 0.2, "elbow_deg": 140.0, "preparation_ready": False}))
            res_v = json.loads(ws_v.recv())
            self.assertTrue(res_v["ok"])
            self.assertIn("zone_id", res_v["decision"])
        finally:
            ws_v.close()

        # Stop recording and verify files exist
        stopped = self._post_json("/api/v1/recording/stop")
        self.assertTrue(stopped["stopped"])
        sess_id = stopped["session"]["session_id"]
        sess_dir = Path(self._tmpdir.name) / sess_id
        self.assertTrue((sess_dir / "session.json").is_file())
        self.assertTrue((sess_dir / "stream.jsonl").is_file())
        lst = self._get_json("/api/v1/recording/list")
        self.assertGreaterEqual(len(lst["sessions"]), 1)

    def test_03_estop_and_real_1500ms_watchdog(self) -> None:
        # Ensure clean armed state
        self._post_json("/api/v1/ejector/reset_fault")
        time.sleep(0.1)
        self._post_json("/api/v1/ejector/arm")
        time.sleep(0.30)
        devs = self._get_json("/api/v1/devices")
        self.assertEqual(devs["telemetry"]["state_name"], "IDLE_ARMED")

        # Trip ESTOP
        self._post_json("/api/v1/ejector/estop", {"reason_code": 1})
        time.sleep(0.12)
        devs = self._get_json("/api/v1/devices")
        self.assertEqual(devs["telemetry"]["state_name"], "FAULT_ESTOP")
        self.assertIn("HOST_ESTOP_ACTIVE", devs["telemetry"]["faults"])

        # Reset -> Arm -> Suppress host heartbeat -> real 1.5s watchdog trips
        self._post_json("/api/v1/ejector/reset_fault")
        time.sleep(0.1)
        self._post_json("/api/v1/ejector/arm")
        time.sleep(0.30)
        self._post_json("/api/v1/simulator/config", {"inject_heartbeat_loss": True})
        time.sleep(1.75)
        devs = self._get_json("/api/v1/devices")
        self.assertEqual(devs["telemetry"]["state_name"], "FAULT_ESTOP")
        self.assertIn("WATCHDOG_TIMEOUT", devs["telemetry"]["faults"])
        self._post_json("/api/v1/simulator/config", {"inject_heartbeat_loss": False})
        self._post_json("/api/v1/ejector/reset_fault")


if __name__ == "__main__":
    unittest.main()
