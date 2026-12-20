#pragma once

#include <stdint.h>
#include "pin_config.h"

#ifdef ARDUINO
#include <Arduino.h>

// ESP32 Arduino Core 2.x / 3.x compatible LEDC 50 Hz (20 ms) 14-bit PWM helper
// Duty = (pulse_us / 20000) * 16383
namespace BadEjectHAL {

static constexpr uint32_t PWM_FREQ_HZ   = 50;
static constexpr uint8_t  PWM_RES_BITS  = 14;
static constexpr uint32_t PWM_PERIOD_US = 20000;
static constexpr uint32_t PWM_MAX_DUTY  = (1u << PWM_RES_BITS) - 1u;

static inline uint32_t pulse_us_to_duty(uint16_t pulse_us) {
    return (static_cast<uint32_t>(pulse_us) * PWM_MAX_DUTY) / PWM_PERIOD_US;
}

static inline void attach_pwm_50hz(int pin, uint8_t ch, uint16_t initial_us) {
#if defined(ESP_ARDUINO_VERSION_MAJOR) && (ESP_ARDUINO_VERSION_MAJOR >= 3)
    (void)ch;
    ledcAttach(pin, PWM_FREQ_HZ, PWM_RES_BITS);
    ledcWrite(pin, pulse_us_to_duty(initial_us));
#else
    ledcSetup(ch, PWM_FREQ_HZ, PWM_RES_BITS);
    ledcAttachPin(pin, ch);
    ledcWrite(ch, pulse_us_to_duty(initial_us));
#endif
}

static inline void write_pwm_us(int pin, uint8_t ch, uint16_t pulse_us) {
#if defined(ESP_ARDUINO_VERSION_MAJOR) && (ESP_ARDUINO_VERSION_MAJOR >= 3)
    (void)ch;
    ledcWrite(pin, pulse_us_to_duty(pulse_us));
#else
    (void)pin;
    ledcWrite(ch, pulse_us_to_duty(pulse_us));
#endif
}

static inline uint16_t rpm_to_esc_us(int16_t rpm) {
    if (rpm < 500) return ESC_MIN_US;
    if (rpm >= ESC_MAX_RPM) return ESC_MAX_US;
    const float t = static_cast<float>(rpm - ESC_MIN_RPM) / static_cast<float>(ESC_MAX_RPM - ESC_MIN_RPM);
    const float clamped = (t < 0.0f) ? 0.0f : ((t > 1.0f) ? 1.0f : t);
    return static_cast<uint16_t>(ESC_IDLE_SPIN_US + clamped * static_cast<float>(ESC_MAX_US - ESC_IDLE_SPIN_US));
}

static inline uint16_t deg_to_servo_us(float deg, float min_deg, float max_deg) {
    const float clamped = (deg < min_deg) ? min_deg : ((deg > max_deg) ? max_deg : deg);
    const float t = (clamped - min_deg) / (max_deg - min_deg);
    return static_cast<uint16_t>(SERVO_MIN_US + t * static_cast<float>(SERVO_MAX_US - SERVO_MIN_US));
}

static inline void init_safe_boot() {
    // 1. Pull ESC outputs strictly to 1000us STOP before Wi-Fi starts
    attach_pwm_50hz(PIN_ESC_L, 0, ESC_MIN_US);
    attach_pwm_50hz(PIN_ESC_R, 1, ESC_MIN_US);

    // 2. Attach gimbal & feeder servos at neutral safe angles
    attach_pwm_50hz(PIN_SRV_PITCH, 2, deg_to_servo_us(15.0f, -90.0f, 90.0f));
    attach_pwm_50hz(PIN_SRV_YAW,   3, deg_to_servo_us(0.0f,  -90.0f, 90.0f));
    attach_pwm_50hz(PIN_SRV_FEED,  4, deg_to_servo_us(FEED_HOLD_DEG, 0.0f, 180.0f));

#if ENABLE_AUX_FEED
    attach_pwm_50hz(PIN_SRV_AUX_FEED, 5, deg_to_servo_us(90.0f, 0.0f, 180.0f));
#endif

    // 3. Safety inputs & HMI outputs
    pinMode(PIN_ESTOP_SENSE, INPUT_PULLUP);
    pinMode(PIN_BTN_ARM, INPUT_PULLUP);
    pinMode(PIN_BUZZER, OUTPUT);
    digitalWrite(PIN_BUZZER, LOW);
    pinMode(PIN_LED_RGB, OUTPUT);

#if ENABLE_PHOTO_GATE
    pinMode(PIN_PHOTO_GATE, INPUT_PULLUP);
#endif
#if ENABLE_USONIC
    pinMode(PIN_USONIC_TRIG, OUTPUT);
    digitalWrite(PIN_USONIC_TRIG, LOW);
    pinMode(PIN_USONIC_ECHO, INPUT);
#endif
#if ENABLE_TACHO
    pinMode(PIN_RPM_TACHO, INPUT_PULLUP);
#endif
}

static inline void write_esc_rpm(int16_t rpm_l, int16_t rpm_r) {
    write_pwm_us(PIN_ESC_L, 0, rpm_to_esc_us(rpm_l));
    write_pwm_us(PIN_ESC_R, 1, rpm_to_esc_us(rpm_r));
}

static inline void write_esc_raw_us(uint16_t us_l, uint16_t us_r) {
    write_pwm_us(PIN_ESC_L, 0, us_l);
    write_pwm_us(PIN_ESC_R, 1, us_r);
}

static inline void write_servos(float pitch_deg, float yaw_deg, float feed_deg, float aux_deg) {
    write_pwm_us(PIN_SRV_PITCH, 2, deg_to_servo_us(pitch_deg, -90.0f, 90.0f));
    write_pwm_us(PIN_SRV_YAW,   3, deg_to_servo_us(yaw_deg,   -90.0f, 90.0f));
    write_pwm_us(PIN_SRV_FEED,  4, deg_to_servo_us(feed_deg,   0.0f, 180.0f));
#if ENABLE_AUX_FEED
    write_pwm_us(PIN_SRV_AUX_FEED, 5, deg_to_servo_us(90.0f + aux_deg, 0.0f, 180.0f));
#else
    (void)aux_deg;
#endif
}

static inline void set_buzzer(bool on) {
    digitalWrite(PIN_BUZZER, on ? HIGH : LOW);
}

static inline void set_status_rgb(uint8_t r, uint8_t g, uint8_t b) {
#if defined(RGB_BUILTIN) || (defined(ESP_ARDUINO_VERSION_MAJOR) && (ESP_ARDUINO_VERSION_MAJOR >= 3))
    rgbLedWrite(PIN_LED_RGB, r, g, b);
#else
    digitalWrite(PIN_LED_RGB, (r > 0 || g > 0 || b > 0) ? HIGH : LOW);
#endif
}

static inline uint16_t read_bus_mv(bool bench_sim_mode) {
    if (bench_sim_mode) return 12050;
    uint32_t acc = 0;
    for (int i = 0; i < 8; ++i) {
        acc += static_cast<uint32_t>(analogReadMilliVolts(PIN_VBUS_12V_ADC));
    }
    const float avg_pin_mv = static_cast<float>(acc) / 8.0f;
    return static_cast<uint16_t>(avg_pin_mv * VBUS_DIVIDER_RATIO);
}

static inline bool read_hw_estop_tripped(bool bench_sim_mode) {
    if (bench_sim_mode) return false; // Bare ESP32-S3 without carrier board has floating GPIO7
    return digitalRead(PIN_ESTOP_SENSE) == HIGH;
}

static inline bool read_photo_gate_blocked() {
#if ENABLE_PHOTO_GATE
    return digitalRead(PIN_PHOTO_GATE) == LOW;
#else
    return false;
#endif
}

static inline uint16_t read_ultrasonic_mm() {
#if ENABLE_USONIC
    digitalWrite(PIN_USONIC_TRIG, LOW);
    delayMicroseconds(2);
    digitalWrite(PIN_USONIC_TRIG, HIGH);
    delayMicroseconds(10);
    digitalWrite(PIN_USONIC_TRIG, LOW);
    const unsigned long dur_us = pulseIn(PIN_USONIC_ECHO, HIGH, 25000UL);
    if (dur_us == 0) return 65535;
    return static_cast<uint16_t>((dur_us * 343UL) / 2000UL);
#else
    return 65535;
#endif
}

} // namespace BadEjectHAL

#endif // ARDUINO
