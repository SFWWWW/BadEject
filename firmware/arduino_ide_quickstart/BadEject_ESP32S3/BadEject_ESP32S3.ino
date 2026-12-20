// ============================================================================
// BadEject ESP32-S3 SuperMini 零门槛图形化烧录版（Arduino IDE 直接打开）
//
// 只需要改下方 5 行配置即可点击「上传」：
//   1. OPERATION_MODE:
//        0 = 桌面 Wi-Fi 仿真联调（裸板插电脑 USB-C，不接电机/载板）
//        1 = 中文串口体检与电调校准（务必先拆下摩擦轮！）
//        2 = 球场正式运行（装好载板、急停、全封闭防护罩后再使用）
//   2. WIFI_SSID / WIFI_PASS : 电脑热点或场馆 Wi-Fi 名称密码
//   3. HOST_UDP_IP           : 跑 backend/app.py 那台电脑的局域网 IP
// ============================================================================

#define OPERATION_MODE     0
#define WIFI_SSID          "BadEject_Court"
#define WIFI_PASS          "12345678"
#define HOST_UDP_IP        "192.168.137.1"
#define HOST_UDP_PORT      9000
#define DEVICE_ID          1

// Phase-2 DNP 预留开关（一期硬件未焊接，全部保持 0）
#define ENABLE_PHOTO_GATE  0
#define ENABLE_AUX_FEED    0
#define ENABLE_USONIC      0
#define ENABLE_TACHO       0

// ----------------------------------------------------------------------------
// 以下逻辑与 PlatformIO 版 src/main.cpp 100% 同源，请勿随意改动
// ----------------------------------------------------------------------------
#include <Arduino.h>
#include <WiFi.h>
#include <WiFiUdp.h>

#include "actuator_hal.h"
#include "badbus_protocol.h"
#include "ejector_core.h"
#include "pin_config.h"

static WiFiUDP g_udp;
static EjectorSafetyCore g_core(DEVICE_ID);
static uint32_t g_seq = 0;
static uint32_t g_last_tel_ms = 0;
static uint32_t g_last_sync_ms = 0;
static uint32_t g_last_btn_ms = 0;
static bool     g_last_btn_pressed = false;

static void send_udp_bytes(const void* data, size_t len) {
    g_udp.beginPacket(HOST_UDP_IP, HOST_UDP_PORT);
    g_udp.write(reinterpret_cast<const uint8_t*>(data), len);
    g_udp.endPacket();
}

static void send_sync_req() {
    BadBusSyncPacket pkt{};
    const uint64_t t1 = static_cast<uint64_t>(micros());
    badbus_fill_header(
        pkt.header, PKT_SYNC_REQ, DEV_SHUTTLE_EJECTOR, DEVICE_ID,
        static_cast<uint16_t>(sizeof(pkt) - sizeof(BadBusHeader)), ++g_seq, t1
    );
    pkt.t1_device_us = t1;
    pkt.t2_host_rx_us = static_cast<uint64_t>(g_core.clock_offset_us());
    pkt.t3_host_tx_us = static_cast<uint64_t>(g_core.rtt_us());
    send_udp_bytes(&pkt, sizeof(pkt));
}

static void flush_events() {
    EjectorEventRecord ev{};
    while (g_core.pop_event(ev)) {
        EjectorEventPacket pkt{};
        badbus_fill_header(
            pkt.header, PKT_EJECTOR_EVENT, DEV_SHUTTLE_EJECTOR, DEVICE_ID,
            static_cast<uint16_t>(sizeof(pkt) - sizeof(BadBusHeader)), ++g_seq, ev.event_device_ts_us
        );
        pkt.shot_id = ev.shot_id;
        pkt.event_code = ev.event_code;
        pkt.retry_cnt = ev.retry_cnt;
        pkt.aux_val = ev.aux_val;
        pkt.event_device_ts_us = ev.event_device_ts_us;
        send_udp_bytes(&pkt, sizeof(pkt));
    }
}

static void poll_udp_rx(uint64_t now_us, bool hw_estop_tripped) {
    int pkt_len = g_udp.parsePacket();
    while (pkt_len > 0) {
        uint8_t buf[BADBUS_MAX_PACKET_BYTES];
        const int n = g_udp.read(buf, (pkt_len > BADBUS_MAX_PACKET_BYTES) ? BADBUS_MAX_PACKET_BYTES : pkt_len);
        if (n >= static_cast<int>(sizeof(BadBusHeader))) {
            BadBusHeader h{};
            memcpy(&h, buf, sizeof(h));
            if (badbus_validate_header(h, static_cast<size_t>(n))) {
                if (h.pkt_type == PKT_HEARTBEAT) {
                    g_core.handle_heartbeat(now_us);
                } else if (h.pkt_type == PKT_SYNC_RESP && n == static_cast<int>(sizeof(BadBusSyncPacket))) {
                    BadBusSyncPacket sp{};
                    memcpy(&sp, buf, sizeof(sp));
                    const int64_t t1 = static_cast<int64_t>(sp.t1_device_us);
                    const int64_t t2 = static_cast<int64_t>(sp.t2_host_rx_us);
                    const int64_t t3 = static_cast<int64_t>(sp.t3_host_tx_us);
                    const int64_t t4 = static_cast<int64_t>(now_us);
                    const int64_t rtt = (t4 - t1) - (t3 - t2);
                    if (rtt >= 0 && rtt < 500000) {
                        const int64_t offset = ((t2 - t1) + (t3 - t4)) / 2;
                        g_core.set_clock_sync(offset, static_cast<uint32_t>(rtt));
                    }
                } else if (h.pkt_type == PKT_EJECTOR_ESTOP && n == static_cast<int>(sizeof(EjectorEstopPacket))) {
                    EjectorEstopPacket cmd{};
                    memcpy(&cmd, buf, sizeof(cmd));
                    g_core.handle_estop_cmd(cmd, now_us, hw_estop_tripped);
                } else if (h.pkt_type == PKT_EJECTOR_CMD_PREPARE && n == static_cast<int>(sizeof(EjectorPreparePacket))) {
                    EjectorPreparePacket cmd{};
                    memcpy(&cmd, buf, sizeof(cmd));
                    g_core.handle_prepare_cmd(cmd);
                } else if (h.pkt_type == PKT_EJECTOR_CMD_FIRE && n == static_cast<int>(sizeof(EjectorFirePacket))) {
                    EjectorFirePacket cmd{};
                    memcpy(&cmd, buf, sizeof(cmd));
                    g_core.handle_fire_cmd(cmd, now_us);
                }
            }
        }
        pkt_len = g_udp.parsePacket();
    }
}

static void print_selftest_menu() {
    Serial.println("\n================ BadEject 中文串口体检菜单 (MODE=1) ================");
    Serial.println("  [1] 读取 12V 母线电压、急停开关(GPIO7) 与 测试键(GPIO10)");
    Serial.println("  [2] 测试蜂鸣器(GPIO8) 与 三色状态灯(GPIO9)");
    Serial.println("  [3] Pitch/Yaw/Feed 舵机安全限位点动（请确保机构无卡阻）");
    Serial.println("  [4] 无刷电调行程校准 2000->1000us（警告：务必先拆下摩擦轮！）");
    Serial.println("  [5] 打印 badeject_carrier_v1 引脚映射表");
    Serial.println("  输入数字后回车执行：");
}

static void run_selftest_loop() {
    if (!Serial.available()) return;
    const char ch = static_cast<char>(Serial.read());
    if (ch == '\r' || ch == '\n') return;

    if (ch == '1') {
        const uint16_t mv = BadEjectHAL::read_bus_mv(false);
        const bool estop = BadEjectHAL::read_hw_estop_tripped(false);
        const bool btn = (digitalRead(PIN_BTN_ARM) == LOW);
        Serial.printf("母线电压: %.2f V | 急停(GPIO7): %s | 测试键(GPIO10): %s\n",
                      mv / 1000.0f, estop ? "触发断开(告警!)" : "正常闭合(OK)", btn ? "按下" : "释放");
    } else if (ch == '2') {
        Serial.println("鸣叫蜂鸣器并依次点亮 绿->黄->红 三色灯...");
        BadEjectHAL::set_status_rgb(0, 120, 0); BadEjectHAL::set_buzzer(true); delay(150);
        BadEjectHAL::set_buzzer(false); delay(250);
        BadEjectHAL::set_status_rgb(140, 90, 0); delay(350);
        BadEjectHAL::set_status_rgb(160, 0, 0); delay(350);
        BadEjectHAL::set_status_rgb(0, 64, 0);
        Serial.println("[OK] 声光测试完成。");
    } else if (ch == '3') {
        Serial.println("舵机点动: Pitch(0->30->15) / Yaw(-20->20->0) / Feed(0->75->0)...");
        BadEjectHAL::write_servos(0.0f, -20.0f, FEED_HOLD_DEG, 0.0f); delay(500);
        BadEjectHAL::write_servos(30.0f, 20.0f, FEED_RELEASE_DEG, 0.0f); delay(500);
        BadEjectHAL::write_servos(15.0f, 0.0f, FEED_HOLD_DEG, 0.0f);
        Serial.println("[OK] 舵机点动完成，请确认转向与机械限位无干涉。");
    } else if (ch == '4') {
        Serial.println("[警告] 正在输出 2000us 满油门 3 秒校准 ESC！请确认已拆除摩擦轮且无异物！");
        BadEjectHAL::write_esc_raw_us(ESC_MAX_US, ESC_MAX_US);
        delay(3000);
        Serial.println("切回 1000us 最小油门保持 3 秒...");
        BadEjectHAL::write_esc_raw_us(ESC_MIN_US, ESC_MIN_US);
        delay(3000);
        Serial.println("[OK] 电调油门行程校准完成。");
    } else if (ch == '5') {
        Serial.printf("G1=VBUS_ADC | G2=ESC_L | G3=ESC_R | G4=PITCH | G5=YAW | G6=FEED\n");
        Serial.printf("G7=ESTOP | G8=BUZZER | G9=RGB_LED | G10=BTN_ARM\n");
        Serial.printf("[DNP] G11=PHOTO | G12=AUX_FEED | G13=US_TRIG | G43=US_ECHO | G44=TACHO\n");
    }
    print_selftest_menu();
}

void setup() {
    BadEjectHAL::init_safe_boot();
    BadEjectHAL::set_status_rgb(0, 64, 0);

    Serial.begin(115200);
    delay(250);
    Serial.printf("\n[BadEject] SW v%s | HW v%s | BadBus v%d | MODE=%d\n",
                  BADEJECT_SW_VERSION, BADEJECT_TARGET_HW_VERSION, BADBUS_VERSION, OPERATION_MODE);

    g_core.configure_optional_sensors(ENABLE_PHOTO_GATE != 0, ENABLE_USONIC != 0);

    if (OPERATION_MODE == 1) {
        print_selftest_menu();
        return;
    }

    WiFi.mode(WIFI_STA);
    WiFi.begin(WIFI_SSID, WIFI_PASS);
    Serial.printf("[Wi-Fi] 正在连接 %s ", WIFI_SSID);
    uint32_t t0 = millis();
    while (WiFi.status() != WL_CONNECTED && (millis() - t0) < 15000) {
        delay(300);
        Serial.print(".");
    }
    if (WiFi.status() == WL_CONNECTED) {
        Serial.printf("\n[Wi-Fi] 已连接 IP=%s，目标上位机 %s:%d\n",
                      WiFi.localIP().toString().c_str(), HOST_UDP_IP, HOST_UDP_PORT);
        g_udp.begin(0);
    } else {
        Serial.println("\n[Wi-Fi] 连接超时，保持安全停机状态，稍后将自动重试。");
    }
}

void loop() {
    if (OPERATION_MODE == 1) {
        run_selftest_loop();
        delay(20);
        return;
    }

    const bool bench_sim = (OPERATION_MODE == 0);
    const uint64_t now_us = static_cast<uint64_t>(micros());
    const uint32_t now_ms = millis();

    const bool hw_estop = BadEjectHAL::read_hw_estop_tripped(bench_sim);
    const uint16_t bus_mv = BadEjectHAL::read_bus_mv(bench_sim);
    const uint16_t prox_mm = bench_sim ? 65535 : BadEjectHAL::read_ultrasonic_mm();
    const bool photo_blk = bench_sim ? false : BadEjectHAL::read_photo_gate_blocked();

    const bool btn_pressed = (digitalRead(PIN_BTN_ARM) == LOW);
    if (btn_pressed && !g_last_btn_pressed && (now_ms - g_last_btn_ms) > 250) {
        g_last_btn_ms = now_ms;
        EjectorEstopPacket local_cmd{};
        local_cmd.action = (g_core.state() == STATE_DISARMED) ? ESTOP_ACTION_ARM : ESTOP_ACTION_DISARM;
        g_core.handle_estop_cmd(local_cmd, now_us, hw_estop);
    }
    g_last_btn_pressed = btn_pressed;

    if (WiFi.status() == WL_CONNECTED) {
        poll_udp_rx(now_us, hw_estop);
    }

    const ActuatorOutputs out = g_core.step(now_us, hw_estop, bus_mv, prox_mm, photo_blk);
    if (!bench_sim) {
        BadEjectHAL::write_esc_rpm(out.rpm_l, out.rpm_r);
        BadEjectHAL::write_servos(out.pitch_deg, out.yaw_deg, out.feed_deg, out.aux_feed_deg);
    }
    BadEjectHAL::set_buzzer(out.buzzer_on);
    BadEjectHAL::set_status_rgb(out.led_r, out.led_g, out.led_b);

    if (WiFi.status() == WL_CONNECTED) {
        flush_events();
        if ((now_ms - g_last_tel_ms) >= TELEMETRY_PERIOD_MS) {
            g_last_tel_ms = now_ms;
            EjectorTelemetryPacket tel{};
            g_core.build_telemetry_packet(tel, ++g_seq, now_us, now_ms);
            send_udp_bytes(&tel, sizeof(tel));
        }
        if ((now_ms - g_last_sync_ms) >= SYNC_PERIOD_MS) {
            g_last_sync_ms = now_ms;
            send_sync_req();
        }
    }

    delay(5);
}
