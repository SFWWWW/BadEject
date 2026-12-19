import asyncio
import unittest

from backend.ai_engine import (
    LocalRuleAIPlanner,
    PredictiveCoachEngine,
    SAMPLE_RALLYPAW_PROFILES,
    VisionPoseFrame,
)
from backend.badbus import (
    BadBusUDPServer,
    EjectorEventCode,
    EjectorState,
    EstopAction,
    FaultBit,
    now_us,
)
from backend.simulator import BadEjectHardwareSimulator


class TestAIAndSafety(unittest.TestCase):
    def test_mode_b_rallypaw_diagnosis_and_wearable_fusion(self) -> None:
        planner = LocalRuleAIPlanner()
        plan = planner.diagnose_and_build_plan(
            SAMPLE_RALLYPAW_PROFILES["novice_backhand_weak"],
            side="lower",
            step_summary={"heel_ratio": 0.56, "split_step_delay_ms": 410.0, "inversion_alerts": 1},
            arm_summary={"cci_mean": 0.58, "mdf_drop_pct": 19.0},
        )
        joined = " ".join(plan.diagnoses)
        self.assertIn("肘部伸展", joined)
        self.assertIn("架拍准备", joined)
        self.assertIn("Z7", joined)
        self.assertIn("BadStep", joined)
        self.assertIn("BadArm", joined)
        self.assertLessEqual(plan.safety_speed_limit_pct, 62)
        self.assertGreaterEqual(len(plan.steps), 4)

    def test_mode_c_extrapolation_and_fatigue_moderation(self) -> None:
        coach = PredictiveCoachEngine()
        coach.policy = "anti_recovery"
        coach.update_pose(
            VisionPoseFrame(
                timestamp_us=now_us(),
                player_x=1.5,
                player_y=9.2,
                vx=-1.0,
                vy=-0.5,
                elbow_deg=138.0,
                preparation_ready=False,
            )
        )
        dec = coach.decide_next(
            base_speed_limit_pct=90,
            step_state={"heel_ratio": 0.52},
            arm_state={"cci": 0.56, "mdf_drop_pct": 18.0},
        )
        # Extrapolated left-front -> anti_recovery should steer right-back (Z9)
        self.assertEqual(dec.zone_id, 9)
        self.assertLessEqual(dec.speed_limit_pct, 65)
        self.assertIn("疲劳", dec.cue_zh)

    def test_safety_state_machine_countdown_watchdog_and_jam(self) -> None:
        async def run() -> None:
            events = []
            tel_list = []
            server = BadBusUDPServer(
                host="127.0.0.1",
                port=0,
                on_ejector_event=lambda e: events.append(e),
                on_ejector_telemetry=lambda t: tel_list.append(t),
            )
            port = await server.start()
            sim = BadEjectHardwareSimulator(
                target_host="127.0.0.1",
                target_port=port,
                arming_countdown_s=0.18,
                watchdog_timeout_s=0.35,
            )
            sim.enable_wearables = False
            sim.enable_vision_sim = False
            await sim.start()

            try:
                await asyncio.sleep(0.12)
                self.assertEqual(sim.state, EjectorState.DISARMED)

                # Arm with countdown
                server.send_estop(EstopAction.ARM)
                await asyncio.sleep(0.06)
                self.assertEqual(sim.state, EjectorState.ARMING_COUNTDOWN)
                server.send_host_heartbeat()
                await asyncio.sleep(0.22)
                self.assertEqual(sim.state, EjectorState.IDLE_ARMED)

                # Stop feeding heartbeat -> watchdog trips automatically
                await asyncio.sleep(0.45)
                self.assertEqual(sim.state, EjectorState.FAULT_ESTOP)
                self.assertTrue(sim.fault_mask & FaultBit.WATCHDOG_TIMEOUT)
                self.assertEqual(sim.rpm_l, 0.0)
                self.assertTrue(any(e.event_code == EjectorEventCode.WATCHDOG_TIMEOUT for e in events))

                # Reset -> Re-arm -> Jam recovery test
                server.send_estop(EstopAction.RESET_FAULT)
                await asyncio.sleep(0.08)
                self.assertEqual(sim.state, EjectorState.DISARMED)
                sim.update_config(inject_jam=True)
                server.send_host_heartbeat()
                server.send_estop(EstopAction.ARM)
                await asyncio.sleep(0.26)
                self.assertEqual(sim.state, EjectorState.IDLE_ARMED)
                server.send_host_heartbeat()
                server.send_fire(shot_id=99, rpm_l=8000, rpm_r=8000, pitch_deg=25.0, yaw_deg=0.0)
                await asyncio.sleep(0.75)
                self.assertEqual(sim.state, EjectorState.FAULT_ESTOP)
                self.assertTrue(sim.fault_mask & FaultBit.JAM_DETECTED)
                retries = [e for e in events if e.event_code == EjectorEventCode.JAM_RETRY]
                self.assertGreaterEqual(len(retries), 2)
            finally:
                await sim.stop()
                await server.stop()

        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
