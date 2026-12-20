#pragma once

#include <stdint.h>

// ============================================================================
// BadEject Phase-1 Carrier PCB (badeject_carrier_v1) 引脚与物理参数唯一真源
// 与 hardware/carrier_pcb_phase1/generate_carrier_kicad.py 100% 逐脚一致！
// 自动化测试 tests/test_firmware_artifacts.py 会自动比对校验。
// ============================================================================

// --- Phase-1 核心必接引脚（U1A / U1B，ESP32-S3 SuperMini 逆时针 90° 插装）---
static constexpr int PIN_VBUS_12V_ADC = 1;   // GPIO1  (ADC1_CH0): 12V 母线 47k/10k 分压监测
static constexpr int PIN_ESC_L        = 2;   // GPIO2  (330R+10k PD): 左摩擦轮 30A 无刷电调 PWM
static constexpr int PIN_ESC_R        = 3;   // GPIO3  (330R+10k PD): 右摩擦轮 30A 无刷电调 PWM
static constexpr int PIN_SRV_PITCH    = 4;   // GPIO4  (330R+10k PD): 俯仰 Pitch 舵机 (-5°..+45°)
static constexpr int PIN_SRV_YAW      = 5;   // GPIO5  (330R+10k PD): 水平 Yaw 舵机 (-32°..+32°)
static constexpr int PIN_SRV_FEED     = 6;   // GPIO6  (330R+10k PD): 一期极简擒纵分球舵机 (MG996R)
static constexpr int PIN_ESTOP_SENSE  = 7;   // GPIO7  (10k PU+100nF): 硬件急停辅助触点 (LOW=正常闭合, HIGH=急停断开)
static constexpr int PIN_BUZZER       = 8;   // GPIO8  (S8050 NPN 低边驱动): 有源蜂鸣器 (HIGH=鸣叫)
static constexpr int PIN_LED_RGB      = 9;   // GPIO9  (WS2812B-5050): 三色安全状态灯
static constexpr int PIN_BTN_ARM      = 10;  // GPIO10 (10k PU): 板载测试/解除武装微动按键 (LOW=按下)

// --- Phase-2 DNP 预留引脚（一期载板已布线连通，未焊插件，默认不启用）---
static constexpr int PIN_PHOTO_GATE   = 11;  // GPIO11 (10k PU): 对射式红外光电过球/防卡传感器 (LOW=遮挡)
static constexpr int PIN_SRV_AUX_FEED = 12;  // GPIO12 (6V轨): 旧羽毛球主动剥离/搅动辅助舵机
static constexpr int PIN_USONIC_TRIG  = 13;  // GPIO13: 超声波/ToF 测距触发脚
static constexpr int PIN_USONIC_ECHO  = 43;  // GPIO43 (10k/20k 5V->3.3V分压): 超声波回波脚
static constexpr int PIN_RPM_TACHO    = 44;  // GPIO44: 无刷轮霍尔/光电测速反馈脚

// --- 电气与母线保护阈值 ---
static constexpr float VBUS_DIVIDER_RATIO   = 5.7f;    // (47k + 10k) / 10k = 5.7
static constexpr uint16_t VBUS_UNDERVOLT_MV = 10200;   // 12V 开关电源跌落报警阈值 (10.2V)
static constexpr uint16_t VBUS_OVERVOLT_MV  = 14800;   // 12V 电源过压报警阈值 (14.8V)

// --- PWM 与机械安全限位 ---
static constexpr uint16_t ESC_MIN_US         = 1000;   // 最小油门停转脉宽 (us)
static constexpr uint16_t ESC_IDLE_SPIN_US   = 1060;   // 起转最小有效脉宽 (us)
static constexpr uint16_t ESC_MAX_US         = 2000;   // 满油门脉宽 (us)
static constexpr int16_t  ESC_MIN_RPM        = 3000;
static constexpr int16_t  ESC_MAX_RPM        = 14500;

static constexpr uint16_t SERVO_MIN_US       = 500;
static constexpr uint16_t SERVO_MAX_US       = 2500;
static constexpr float    PITCH_MIN_DEG      = -5.0f;
static constexpr float    PITCH_MAX_DEG      = 45.0f;
static constexpr float    YAW_MIN_DEG        = -32.0f;
static constexpr float    YAW_MAX_DEG        = 32.0f;
static constexpr float    FEED_HOLD_DEG      = 0.0f;   // 擒纵待机托球角
static constexpr float    FEED_RELEASE_DEG   = 75.0f;  // 擒纵放球角

// --- 运动学与安全时序常量（与 backend/config.py 严格同步）---
static constexpr float    GIMBAL_SLEW_DEG_PER_SEC = 180.0f;
static constexpr float    RPM_RAMP_PER_SEC        = 18000.0f;
static constexpr uint32_t FEED_RELEASE_MS         = 220;
static constexpr uint32_t PHOTO_GATE_WINDOW_MS    = 450;
static constexpr uint8_t  MAX_JAM_RETRIES         = 2;
static constexpr uint32_t WATCHDOG_TIMEOUT_MS     = 1500;
static constexpr uint32_t ARMING_COUNTDOWN_MS     = 2000;
static constexpr uint16_t PROXIMITY_PAUSE_MM      = 1500;
static constexpr uint32_t TELEMETRY_PERIOD_MS     = 50;   // 20 Hz
static constexpr uint32_t SYNC_PERIOD_MS          = 2000; // 每 2 秒跑一次四时间戳授时
