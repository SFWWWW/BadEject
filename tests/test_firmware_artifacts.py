import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from backend.badbus import (
    EjectorEventCode,
    EjectorState,
    EstopAction,
    FaultBit,
    HEADER_SIZE,
    PacketType,
    unpack_ejector_estop,
    unpack_ejector_event,
    unpack_ejector_fire,
    unpack_ejector_prepare,
    unpack_ejector_telemetry,
    unpack_header,
)

ROOT = Path(__file__).resolve().parent.parent
PIO_INC = ROOT / "firmware/ejector_esp32s3/include"
ARD_DIR = ROOT / "firmware/arduino_ide_quickstart/BadEject_ESP32S3"


class TestFirmwareArtifacts(unittest.TestCase):
    def test_pcb_and_firmware_pinout_parity(self) -> None:
        pcb_src = (ROOT / "hardware/carrier_pcb_phase1/generate_carrier_kicad.py").read_text(encoding="utf-8")
        # Extract exact net arrays from generate_carrier_kicad.py:
        #   U1A: (NC5V, GND, +3V3, G13, G12, G11, G10, G9, G8)
        #   U1B: (G43, G44, G1, G2, G3, G4, G5, G6, G7)
        m_a = re.search(r"u1a_nets\s*=\s*\[(.*?)\]", pcb_src, re.DOTALL)
        m_b = re.search(r"u1b_nets\s*=\s*\[(.*?)\]", pcb_src, re.DOTALL)
        self.assertIsNotNone(m_a)
        self.assertIsNotNone(m_b)
        u1a = re.findall(r'"([^"]*)"', m_a.group(1))
        u1b = re.findall(r'"([^"]*)"', m_b.group(1))
        self.assertEqual(len(u1a), 9)
        self.assertEqual(len(u1b), 9)

        pcb_net_to_gpio = {
            u1a[3]: 13, u1a[4]: 12, u1a[5]: 11, u1a[6]: 10, u1a[7]: 9, u1a[8]: 8,
            u1b[0]: 43, u1b[1]: 44, u1b[2]: 1,  u1b[3]: 2,  u1b[4]: 3, u1b[5]: 4,
            u1b[6]: 5,  u1b[7]: 6,  u1b[8]: 7,
        }

        pin_h = (PIO_INC / "pin_config.h").read_text(encoding="utf-8")
        fw_defs = {
            name: int(val)
            for name, val in re.findall(r"static\s+constexpr\s+int\s+(PIN_\w+)\s*=\s*(\d+)\s*;", pin_h)
        }
        expected_map = {
            "VBUS_12V_ADC": "PIN_VBUS_12V_ADC",
            "ESC_L_MCU": "PIN_ESC_L",
            "ESC_R_MCU": "PIN_ESC_R",
            "SRV_PITCH_MCU": "PIN_SRV_PITCH",
            "SRV_YAW_MCU": "PIN_SRV_YAW",
            "SRV_FEED_MCU": "PIN_SRV_FEED",
            "ESTOP_SENSE": "PIN_ESTOP_SENSE",
            "BUZZER_MCU": "PIN_BUZZER",
            "LED_RGB_DIN": "PIN_LED_RGB",
            "BTN_ARM": "PIN_BTN_ARM",
            "PHOTO_GATE": "PIN_PHOTO_GATE",
            "SRV_AUX_FEED": "PIN_SRV_AUX_FEED",
            "USONIC_TRIG": "PIN_USONIC_TRIG",
            "USONIC_ECHO_3V3": "PIN_USONIC_ECHO",
            "RPM_TACHO": "PIN_RPM_TACHO",
        }
        self.assertEqual(len(fw_defs), 15)
        for pcb_net, fw_name in expected_map.items():
            self.assertIn(pcb_net, pcb_net_to_gpio, f"Net {pcb_net} missing from PCB script")
            self.assertIn(fw_name, fw_defs, f"Constant {fw_name} missing from pin_config.h")
            self.assertEqual(
                fw_defs[fw_name],
                pcb_net_to_gpio[pcb_net],
                f"GPIO mismatch for {pcb_net} vs {fw_name}: fw={fw_defs[fw_name]}, pcb={pcb_net_to_gpio[pcb_net]}",
            )

    def test_platformio_and_arduino_headers_identical(self) -> None:
        for fname in ("pin_config.h", "badbus_protocol.h", "ejector_core.h", "actuator_hal.h"):
            p1 = (PIO_INC / fname).read_bytes()
            p2 = (ARD_DIR / fname).read_bytes()
            self.assertEqual(p1, p2, f"Header drift detected between PlatformIO and Arduino for {fname}")
        self.assertTrue((ARD_DIR / "BadEject_ESP32S3.ino").is_file())

    def test_version_parity_with_backend_and_hardware(self) -> None:
        sw_ver = (ROOT / "backend/VERSION").read_text(encoding="utf-8").strip()
        hw_ver = (ROOT / "hardware/VERSION").read_text(encoding="utf-8").strip()
        proto_h = (PIO_INC / "badbus_protocol.h").read_text(encoding="utf-8")
        self.assertIn(f'#define BADEJECT_SW_VERSION        "{sw_ver}"', proto_h)
        self.assertIn(f'#define BADEJECT_TARGET_HW_VERSION "{hw_ver}"', proto_h)

    def test_cpp17_wire_interop_and_safety_core(self) -> None:
        if shutil.which("g++") is None:
            self.skipTest("g++ not available in environment")

        harness_cpp = r"""
#include <cassert>
#include <cstdio>
#include <fstream>
#include <string>
#include "badbus_protocol.h"
#include "ejector_core.h"

static void write_bin(const std::string& path, const void* ptr, size_t n) {
    std::ofstream ofs(path, std::ios::binary);
    assert(ofs.is_open());
    ofs.write(reinterpret_cast<const char*>(ptr), static_cast<std::streamsize>(n));
}

int main(int argc, char** argv) {
    assert(argc == 2);
    const std::string dir = argv[1];

    // 1. Emit 0x30..0x34 binary frames for Python decoding
    EjectorTelemetryPacket tel{};
    badbus_fill_header(tel.header, PKT_EJECTOR_TELEMETRY, DEV_SHUTTLE_EJECTOR, 1,
                       sizeof(tel) - sizeof(BadBusHeader), 10, 12345678ULL);
    tel.state = STATE_IDLE_ARMED;
    tel.flags = FLAG_ARMED | FLAG_HW_ESTOP_CLOSED_OK | FLAG_HOST_HEARTBEAT_OK;
    tel.rpm_l = 8800; tel.rpm_r = 8750;
    tel.pitch_ddeg = 325; tel.yaw_ddeg = -142;
    tel.bus_mv = 11960; tel.shot_count = 5;
    tel.fault_mask = FAULT_NONE; tel.proximity_mm = 65535;
    tel.uptime_ms = 98765;
    write_bin(dir + "/tel.bin", &tel, sizeof(tel));

    EjectorPreparePacket prep{};
    badbus_fill_header(prep.header, PKT_EJECTOR_CMD_PREPARE, DEV_SHUTTLE_EJECTOR, 0,
                       sizeof(prep) - sizeof(BadBusHeader), 11, 12345679ULL);
    prep.cmd_id = 77; prep.target_rpm_l = 9000; prep.target_rpm_r = 9000;
    prep.pitch_ddeg = 285; prep.yaw_ddeg = 120; prep.slew_ms = 320;
    write_bin(dir + "/prep.bin", &prep, sizeof(prep));

    EjectorFirePacket fire{};
    badbus_fill_header(fire.header, PKT_EJECTOR_CMD_FIRE, DEV_SHUTTLE_EJECTOR, 0,
                       sizeof(fire) - sizeof(BadBusHeader), 12, 12345680ULL);
    fire.shot_id = 42; fire.fire_host_ts_us = 99999999ULL;
    fire.rpm_l = 12000; fire.rpm_r = 12000;
    fire.pitch_ddeg = 365; fire.yaw_ddeg = -85;
    fire.mode = 2; fire.speed_limit_pct = 70;
    write_bin(dir + "/fire.bin", &fire, sizeof(fire));

    EjectorEventPacket evp{};
    badbus_fill_header(evp.header, PKT_EJECTOR_EVENT, DEV_SHUTTLE_EJECTOR, 1,
                       sizeof(evp) - sizeof(BadBusHeader), 13, 12345681ULL);
    evp.shot_id = 42; evp.event_code = EVENT_FIRED;
    evp.retry_cnt = 1; evp.aux_val = 8800; evp.event_device_ts_us = 12345681ULL;
    write_bin(dir + "/event.bin", &evp, sizeof(evp));

    EjectorEstopPacket est{};
    badbus_fill_header(est.header, PKT_EJECTOR_ESTOP, DEV_SHUTTLE_EJECTOR, 0,
                       sizeof(est) - sizeof(BadBusHeader), 14, 12345682ULL);
    est.action = ESTOP_ACTION_RESET_FAULT; est.reason_code = 2; est.reserved = 0;
    write_bin(dir + "/estop.bin", &est, sizeof(est));

    // 2. Test EjectorSafetyCore behavioral state machine
    EjectorSafetyCore core(1);
    uint64_t t = 1000000ULL;
    auto out = core.step(t, false, 12000, 65535, false);
    assert(core.state() == STATE_DISARMED);
    assert(out.rpm_l == 0 && out.rpm_r == 0);

    // ARM -> 2.0s countdown -> IDLE_ARMED
    EjectorEstopPacket arm_cmd{}; arm_cmd.action = ESTOP_ACTION_ARM;
    core.handle_estop_cmd(arm_cmd, t, false);
    assert(core.state() == STATE_ARMING_COUNTDOWN);
    for (int i = 0; i < 45; ++i) {
        t += 50000ULL;
        core.handle_heartbeat(t);
        out = core.step(t, false, 12000, 65535, false);
    }
    assert(core.state() == STATE_IDLE_ARMED);

    // PREPARE slew/ramp
    EjectorPreparePacket pr{};
    pr.target_rpm_l = 8000; pr.target_rpm_r = 8000;
    pr.pitch_ddeg = 300; pr.yaw_ddeg = 150;
    core.handle_prepare_cmd(pr);
    assert(core.state() == STATE_PREPARING);
    for (int i = 0; i < 20; ++i) {
        t += 50000ULL;
        core.handle_heartbeat(t);
        out = core.step(t, false, 12000, 65535, false);
    }
    assert(core.state() == STATE_IDLE_ARMED);
    assert(out.rpm_l == 8000);

    // FIRE with speed_limit_pct=60% clamping (max = 8700 RPM)
    EjectorFirePacket fr{};
    fr.shot_id = 7; fr.fire_host_ts_us = 0;
    fr.rpm_l = 14000; fr.rpm_r = 14000;
    fr.pitch_ddeg = 350; fr.yaw_ddeg = 0;
    fr.speed_limit_pct = 60;
    core.handle_fire_cmd(fr, t);
    assert(core.state() == STATE_FIRING);
    for (int i = 0; i < 8; ++i) {
        t += 50000ULL;
        core.handle_heartbeat(t);
        out = core.step(t, false, 12000, 65535, false);
    }
    assert(core.state() == STATE_IDLE_ARMED);
    assert(core.shot_count() == 1);
    assert(out.rpm_l <= 8700);

    // Watchdog 1.5s timeout -> FAULT_ESTOP & rpm=0
    for (int i = 0; i < 34; ++i) {
        t += 50000ULL;
        out = core.step(t, false, 12000, 65535, false);
    }
    assert(core.state() == STATE_FAULT_ESTOP);
    assert((core.fault_mask() & FAULT_WATCHDOG_TIMEOUT) != 0);
    assert(out.rpm_l == 0 && out.rpm_r == 0);

    // Hardware E-Stop blocks RESET_FAULT and ARM while latched
    EjectorEstopPacket rst{}; rst.action = ESTOP_ACTION_RESET_FAULT;
    core.handle_estop_cmd(rst, t, true);
    assert(core.state() == STATE_FAULT_ESTOP);
    core.handle_estop_cmd(rst, t, false);
    assert(core.state() == STATE_DISARMED);

    // Phase-2 optical jam recovery (2 retries -> FAULT_JAM_DETECTED)
    core.configure_optional_sensors(true, true);
    core.handle_heartbeat(t);
    core.handle_estop_cmd(arm_cmd, t, false);
    for (int i = 0; i < 45; ++i) {
        t += 50000ULL;
        core.handle_heartbeat(t);
        core.step(t, false, 12000, 3000, false);
    }
    assert(core.state() == STATE_IDLE_ARMED);

    // Ultrasonic proximity < 1500mm -> PROXIMITY_PAUSE -> clear resumes
    core.step(t + 50000ULL, false, 12000, 900, false);
    t += 50000ULL;
    assert(core.state() == STATE_PROXIMITY_PAUSE);
    core.handle_heartbeat(t);
    core.step(t + 50000ULL, false, 12000, 2600, false);
    t += 50000ULL;
    assert(core.state() == STATE_IDLE_ARMED);

    // Trigger jam with photo_gate_blocked always false
    core.handle_fire_cmd(fr, t);
    for (int i = 0; i < 60; ++i) {
        t += 50000ULL;
        core.handle_heartbeat(t);
        core.step(t, false, 12000, 2600, false);
        if (core.state() == STATE_FAULT_ESTOP) break;
    }
    assert(core.state() == STATE_FAULT_ESTOP);
    assert((core.fault_mask() & FAULT_JAM_DETECTED) != 0);
    return 0;
}
"""
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            src_file = tmp_path / "harness.cpp"
            bin_file = tmp_path / "harness"
            src_file.write_text(harness_cpp, encoding="utf-8")

            comp = subprocess.run(
                [
                    "g++", "-std=c++17", "-Wall", "-Wextra", "-Werror",
                    f"-I{PIO_INC}", str(src_file), "-o", str(bin_file),
                ],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(comp.returncode, 0, f"g++ compile failed:\n{comp.stderr}")

            run = subprocess.run([str(bin_file), tmp], capture_output=True, text=True, check=False)
            self.assertEqual(run.returncode, 0, f"C++ harness failed:\n{run.stderr}")

            # Decode C++ binary frames directly with Python backend/badbus.py
            raw_tel = (tmp_path / "tel.bin").read_bytes()
            h = unpack_header(raw_tel)
            self.assertEqual(h.pkt_type, PacketType.EJECTOR_TELEMETRY)
            tel = unpack_ejector_telemetry(h, raw_tel[HEADER_SIZE:], 12345700)
            self.assertEqual(tel.state, EjectorState.IDLE_ARMED)
            self.assertEqual(tel.rpm_l, 8800)
            self.assertAlmostEqual(tel.pitch_deg, 32.5, places=1)
            self.assertAlmostEqual(tel.yaw_deg, -14.2, places=1)
            self.assertEqual(tel.uptime_ms, 98765)

            raw_prep = (tmp_path / "prep.bin").read_bytes()
            hp = unpack_header(raw_prep)
            self.assertEqual(hp.pkt_type, PacketType.EJECTOR_CMD_PREPARE)
            pr = unpack_ejector_prepare(raw_prep[HEADER_SIZE:])
            self.assertEqual(pr.cmd_id, 77)
            self.assertEqual(pr.slew_ms, 320)

            raw_fire = (tmp_path / "fire.bin").read_bytes()
            hf = unpack_header(raw_fire)
            self.assertEqual(hf.pkt_type, PacketType.EJECTOR_CMD_FIRE)
            fr = unpack_ejector_fire(raw_fire[HEADER_SIZE:])
            self.assertEqual(fr.shot_id, 42)
            self.assertEqual(fr.speed_limit_pct, 70)

            raw_ev = (tmp_path / "event.bin").read_bytes()
            he = unpack_header(raw_ev)
            self.assertEqual(he.pkt_type, PacketType.EJECTOR_EVENT)
            ev = unpack_ejector_event(he, raw_ev[HEADER_SIZE:], 12345700)
            self.assertEqual(ev.event_code, EjectorEventCode.FIRED)
            self.assertEqual(ev.retry_cnt, 1)

            raw_es = (tmp_path / "estop.bin").read_bytes()
            hs = unpack_header(raw_es)
            self.assertEqual(hs.pkt_type, PacketType.EJECTOR_ESTOP)
            es = unpack_ejector_estop(raw_es[HEADER_SIZE:])
            self.assertEqual(es.action, EstopAction.RESET_FAULT)
            self.assertEqual(es.reason_code, 2)


if __name__ == "__main__":
    unittest.main()
