import asyncio
import json
import struct
import unittest
from pathlib import Path

from backend.badbus import (
    BadBusUDPServer,
    DeviceType,
    EjectorEventCode,
    EjectorState,
    EstopAction,
    FaultBit,
    HEADER_SIZE,
    MAX_PACKET_BYTES,
    PacketType,
    TelemetryFlag,
    now_us,
    pack_armband_batch,
    pack_ejector_estop,
    pack_ejector_event,
    pack_ejector_fire,
    pack_ejector_prepare,
    pack_ejector_telemetry,
    pack_heartbeat,
    pack_insole_batch,
    pack_sync_packet,
    unpack_armband_batch,
    unpack_ejector_estop,
    unpack_ejector_event,
    unpack_ejector_fire,
    unpack_ejector_prepare,
    unpack_ejector_telemetry,
    unpack_header,
    unpack_heartbeat,
    unpack_insole_batch,
    unpack_sync_payload,
)

ROOT = Path(__file__).resolve().parent.parent


class TestBadBusProtocol(unittest.TestCase):
    def test_schema_json_and_packet_size_bounds(self) -> None:
        schema = json.loads((ROOT / "protocol/badbus_eject_schema.json").read_text(encoding="utf-8"))
        self.assertEqual(schema["schema_name"], "BadBus")
        self.assertEqual(schema["schema_version"], 1)
        self.assertEqual(schema["max_packet_bytes"], 250)
        self.assertEqual(struct.calcsize(schema["header"]["struct_format"]), schema["header"]["size_bytes"])
        self.assertEqual(schema["header"]["size_bytes"], 20)

        for name, spec in schema["payloads"].items():
            with self.subTest(payload=name):
                if "struct_format" in spec:
                    sz = struct.calcsize(spec["struct_format"])
                    self.assertEqual(sz, spec["payload_bytes"])
                    self.assertEqual(HEADER_SIZE + sz, spec["total_packet_bytes"])
                self.assertLessEqual(spec["total_packet_bytes"], MAX_PACKET_BYTES)

    def test_roundtrip_all_packet_types(self) -> None:
        t0 = now_us()

        # 0x01 HEARTBEAT
        pkt = pack_heartbeat(DeviceType.SHUTTLE_EJECTOR, 0, 11, t0, flags=1, battery_mv=0)
        self.assertEqual(len(pkt), 24)
        h = unpack_header(pkt)
        self.assertEqual(h.pkt_type, PacketType.HEARTBEAT)
        self.assertEqual(unpack_heartbeat(pkt[HEADER_SIZE:]), (1, 0))

        # 0x02/0x03 SYNC
        pkt = pack_sync_packet(PacketType.SYNC_REQ, DeviceType.SHUTTLE_EJECTOR, 1, 12, t0, t0, 100, 1200)
        self.assertEqual(len(pkt), 44)
        h = unpack_header(pkt)
        self.assertEqual(unpack_sync_payload(pkt[HEADER_SIZE:]), (t0, 100, 1200))

        # 0x10 ARMBAND_BATCH
        emg = [(10.5, -20.0, 30.2, 40.8) for _ in range(10)]
        imu = [(0.1, -0.2, 1.0, 12.5, 450.0, -33.2) for _ in range(5)]
        pkt = pack_armband_batch(1, 13, t0, emg, imu, lead_off_mask=2, electrode_mode="wet", charging_lock=False, battery_mv=4010)
        self.assertEqual(len(pkt), 246)
        h = unpack_header(pkt)
        ab = unpack_armband_batch(h, pkt[HEADER_SIZE:], t0 + 500)
        self.assertEqual(len(ab.emg_uv), 10)
        self.assertEqual(ab.electrode_mode, "wet")
        self.assertEqual(ab.lead_off_mask, 2)
        self.assertAlmostEqual(ab.emg_uv[0][0], 10.5, places=1)
        self.assertAlmostEqual(ab.imu[0][4], 450.0, places=1)

        # 0x20 INSOLE_BATCH
        zones = [[12.3, 25.0, 30.5, 8.1, 7.2, 45.6, 40.2, 50.0] for _ in range(4)]
        ins_imu = [(0.0, 0.1, 1.2, 5.0, -6.0, 7.0) for _ in range(4)]
        pkt = pack_insole_batch(DeviceType.INSOLE_LEFT, 1, 14, t0, zones, ins_imu, flags=1, battery_mv=3960)
        self.assertEqual(len(pkt), 138)
        h = unpack_header(pkt)
        ib = unpack_insole_batch(h, pkt[HEADER_SIZE:], t0 + 400)
        self.assertEqual(len(ib.zones_kpa), 4)
        self.assertAlmostEqual(ib.zones_kpa[0][7], 50.0, places=1)

        # 0x30 EJECTOR_TELEMETRY
        pkt = pack_ejector_telemetry(
            1, 15, t0, EjectorState.IDLE_ARMED,
            int(TelemetryFlag.ARMED | TelemetryFlag.HW_ESTOP_CLOSED_OK),
            8500, 8450, 26.4, -14.8, 11980, 7, int(FaultBit.NONE), 65535, 123456
        )
        self.assertEqual(len(pkt), 42)
        h = unpack_header(pkt)
        tel = unpack_ejector_telemetry(h, pkt[HEADER_SIZE:], t0 + 300)
        self.assertEqual(tel.state, EjectorState.IDLE_ARMED)
        self.assertAlmostEqual(tel.pitch_deg, 26.4, places=1)
        self.assertAlmostEqual(tel.yaw_deg, -14.8, places=1)
        self.assertEqual(tel.proximity_mm, 65535)
        self.assertEqual(tel.uptime_ms, 123456)

        # 0x31 EJECTOR_CMD_PREPARE
        pkt = pack_ejector_prepare(16, t0, 99, 9200, 9200, 32.5, 18.2, 350)
        self.assertEqual(len(pkt), 34)
        prep = unpack_ejector_prepare(pkt[HEADER_SIZE:])
        self.assertEqual(prep.cmd_id, 99)
        self.assertAlmostEqual(prep.pitch_deg, 32.5, places=1)
        self.assertEqual(prep.slew_ms, 350)

        # 0x32 EJECTOR_CMD_FIRE
        pkt = pack_ejector_fire(17, t0, 42, t0 + 50_000, 9500, 9500, 35.1, -9.4, 2, 80)
        self.assertEqual(len(pkt), 42)
        fire = unpack_ejector_fire(pkt[HEADER_SIZE:])
        self.assertEqual(fire.shot_id, 42)
        self.assertEqual(fire.mode, 2)
        self.assertEqual(fire.speed_limit_pct, 80)
        self.assertAlmostEqual(fire.yaw_deg, -9.4, places=1)

        # 0x33 EJECTOR_EVENT
        pkt = pack_ejector_event(1, 18, t0, 42, EjectorEventCode.FIRED, retry_cnt=1, aux_val=9500)
        self.assertEqual(len(pkt), 36)
        h = unpack_header(pkt)
        ev = unpack_ejector_event(h, pkt[HEADER_SIZE:], t0 + 100)
        self.assertEqual(ev.shot_id, 42)
        self.assertEqual(ev.event_code, EjectorEventCode.FIRED)
        self.assertEqual(ev.retry_cnt, 1)

        # 0x34 EJECTOR_ESTOP
        pkt = pack_ejector_estop(19, t0, EstopAction.RESET_FAULT, reason_code=3)
        self.assertEqual(len(pkt), 24)
        es = unpack_ejector_estop(pkt[HEADER_SIZE:])
        self.assertEqual(es.action, EstopAction.RESET_FAULT)
        self.assertEqual(es.reason_code, 3)

    def test_udp_server_sync_and_telemetry(self) -> None:
        async def run() -> None:
            received_tel = []
            server = BadBusUDPServer(host="127.0.0.1", port=0, on_ejector_telemetry=lambda t: received_tel.append(t))
            port = await server.start()
            got_sync = asyncio.get_running_loop().create_future()

            class ClientProto(asyncio.DatagramProtocol):
                def datagram_received(self, data: bytes, addr) -> None:
                    h = unpack_header(data)
                    if h.pkt_type == PacketType.SYNC_RESP and not got_sync.done():
                        got_sync.set_result(unpack_sync_payload(data[HEADER_SIZE:]))

            transport, _ = await asyncio.get_running_loop().create_datagram_endpoint(ClientProto, local_addr=("127.0.0.1", 0))
            try:
                t1 = now_us()
                transport.sendto(
                    pack_sync_packet(PacketType.SYNC_REQ, DeviceType.SHUTTLE_EJECTOR, 1, 1, t1, t1, 0, 0),
                    ("127.0.0.1", port),
                )
                resp_t1, t2, t3 = await asyncio.wait_for(got_sync, timeout=2.0)
                self.assertEqual(resp_t1, t1)
                self.assertGreaterEqual(t3, t2)

                transport.sendto(
                    pack_ejector_telemetry(1, 2, now_us(), EjectorState.DISARMED, 2, 0, 0, 12.0, 0.0, 12000, 0, 0, 65535, 500),
                    ("127.0.0.1", port),
                )
                await asyncio.sleep(0.08)
                self.assertEqual(len(received_tel), 1)
                self.assertIsNotNone(server.ejector_addr)
            finally:
                transport.close()
                await server.stop()

        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
