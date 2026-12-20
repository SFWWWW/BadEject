#pragma once

#include <cmath>
#include <cstdint>
#include <cstring>

#include "badbus_protocol.h"
#include "pin_config.h"

// ============================================================================
// Pure Standard C++17 Hardware-Agnostic Ejector Safety & Control State Machine
// Runs identically on ESP32-S3 Arduino and on Linux host g++ unit tests.
// ============================================================================

struct EjectorEventRecord {
    uint32_t shot_id;
    uint8_t  event_code;
    uint8_t  retry_cnt;
    uint16_t aux_val;
    uint64_t event_device_ts_us;
};

struct ActuatorOutputs {
    int16_t rpm_l;
    int16_t rpm_r;
    float   pitch_deg;
    float   yaw_deg;
    float   feed_deg;
    float   aux_feed_deg;
    bool    buzzer_on;
    uint8_t led_r;
    uint8_t led_g;
    uint8_t led_b;
};

class EjectorSafetyCore {
public:
    static constexpr size_t EVENT_QUEUE_CAP = 16;

    explicit EjectorSafetyCore(uint8_t device_id = 1)
        : device_id_(device_id) {}

    void configure_optional_sensors(bool photo_gate_present, bool usonic_present) {
        photo_gate_present_ = photo_gate_present;
        usonic_present_ = usonic_present;
    }

    void set_clock_sync(int64_t offset_us, uint32_t rtt_us) {
        clock_offset_us_ = offset_us;
        rtt_us_ = rtt_us;
    }

    int64_t clock_offset_us() const { return clock_offset_us_; }
    uint32_t rtt_us() const { return rtt_us_; }
    EjectorState state() const { return state_; }
    uint16_t fault_mask() const { return fault_mask_; }
    uint16_t shot_count() const { return shot_count_; }

    void handle_heartbeat(uint64_t now_us) {
        last_host_hb_us_ = now_us;
    }

    void handle_estop_cmd(const EjectorEstopPacket& cmd, uint64_t now_us, bool hw_estop_tripped) {
        if (cmd.action == ESTOP_ACTION_ESTOP) {
            trip_fault(FAULT_HOST_ESTOP_ACTIVE, EVENT_ESTOP_TRIGGERED, 0, now_us);
            return;
        }
        if (cmd.action == ESTOP_ACTION_DISARM) {
            cancel_active_fire();
            target_rpm_l_ = 0.0f;
            target_rpm_r_ = 0.0f;
            feed_deg_ = FEED_HOLD_DEG;
            aux_feed_deg_ = 0.0f;
            if (state_ != STATE_FAULT_ESTOP) {
                state_ = STATE_DISARMED;
            }
            push_event(0, EVENT_DISARMED, 0, 0, now_us);
            return;
        }
        if (cmd.action == ESTOP_ACTION_ARM) {
            if (hw_estop_tripped) {
                trip_fault(FAULT_HW_ESTOP_ACTIVE, EVENT_ESTOP_TRIGGERED, 0, now_us);
                return;
            }
            if (state_ == STATE_FAULT_ESTOP) {
                push_event(0, EVENT_ESTOP_TRIGGERED, 0, fault_mask_, now_us);
                return;
            }
            if (state_ == STATE_DISARMED) {
                last_host_hb_us_ = now_us;
                arming_until_us_ = now_us + static_cast<uint64_t>(ARMING_COUNTDOWN_MS) * 1000ULL;
                state_ = STATE_ARMING_COUNTDOWN;
            }
            return;
        }
        if (cmd.action == ESTOP_ACTION_RESET_FAULT) {
            if (hw_estop_tripped) {
                return; // Hardware E-Stop still latched physically
            }
            cancel_active_fire();
            fault_mask_ = FAULT_NONE;
            state_ = STATE_DISARMED;
            rpm_l_ = 0.0f;
            rpm_r_ = 0.0f;
            target_rpm_l_ = 0.0f;
            target_rpm_r_ = 0.0f;
            feed_deg_ = FEED_HOLD_DEG;
            aux_feed_deg_ = 0.0f;
            push_event(0, EVENT_FAULT_RESET, 0, 0, now_us);
        }
    }

    void handle_prepare_cmd(const EjectorPreparePacket& cmd) {
        if (state_ != STATE_IDLE_ARMED && state_ != STATE_PREPARING) return;
        target_rpm_l_ = clampf(static_cast<float>(cmd.target_rpm_l), 0.0f, static_cast<float>(ESC_MAX_RPM));
        target_rpm_r_ = clampf(static_cast<float>(cmd.target_rpm_r), 0.0f, static_cast<float>(ESC_MAX_RPM));
        target_pitch_deg_ = clampf(cmd.pitch_ddeg * 0.1f, PITCH_MIN_DEG, PITCH_MAX_DEG);
        target_yaw_deg_ = clampf(cmd.yaw_ddeg * 0.1f, YAW_MIN_DEG, YAW_MAX_DEG);
        state_ = STATE_PREPARING;
    }

    void handle_fire_cmd(const EjectorFirePacket& cmd, uint64_t now_us) {
        if (usonic_present_ && last_proximity_mm_ < PROXIMITY_PAUSE_MM) {
            state_ = STATE_PROXIMITY_PAUSE;
            fault_mask_ |= FAULT_PROXIMITY_BLOCKED;
            push_event(cmd.shot_id, EVENT_PROXIMITY_PAUSE, 0, last_proximity_mm_, now_us);
            return;
        }
        if (state_ != STATE_IDLE_ARMED && state_ != STATE_PREPARING) return;

        // Enforce novice speed-fence clamp strictly inside firmware
        const uint8_t lim_pct = (cmd.speed_limit_pct < 40) ? 40 : ((cmd.speed_limit_pct > 100) ? 100 : cmd.speed_limit_pct);
        const float max_rpm_allowed = static_cast<float>(ESC_MAX_RPM) * (static_cast<float>(lim_pct) / 100.0f);
        target_rpm_l_ = clampf(static_cast<float>(cmd.rpm_l), 0.0f, max_rpm_allowed);
        target_rpm_r_ = clampf(static_cast<float>(cmd.rpm_r), 0.0f, max_rpm_allowed);
        target_pitch_deg_ = clampf(cmd.pitch_ddeg * 0.1f, PITCH_MIN_DEG, PITCH_MAX_DEG);
        target_yaw_deg_ = clampf(cmd.yaw_ddeg * 0.1f, YAW_MIN_DEG, YAW_MAX_DEG);

        active_shot_id_ = cmd.shot_id;
        jam_retries_ = 0;
        photo_seen_for_shot_ = false;

        // Support NTP-synchronized scheduled fire timestamp
        uint64_t start_us = now_us;
        if (cmd.fire_host_ts_us > 0) {
            const int64_t dev_target = static_cast<int64_t>(cmd.fire_host_ts_us) - clock_offset_us_;
            if (dev_target > static_cast<int64_t>(now_us) &&
                (dev_target - static_cast<int64_t>(now_us)) < 5000000LL) {
                start_us = static_cast<uint64_t>(dev_target);
            }
        }
        fire_scheduled_us_ = start_us;
        fire_phase_ = FIRE_WAIT_RELEASE;
        state_ = STATE_FIRING;
    }

    ActuatorOutputs step(
        uint64_t now_us,
        bool hw_estop_tripped,
        uint16_t bus_mv,
        uint16_t proximity_mm,
        bool photo_gate_blocked
    ) {
        if (!initialized_) {
            initialized_ = true;
            last_step_us_ = now_us;
            last_host_hb_us_ = now_us;
        }
        const float dt = clampf(static_cast<float>(now_us - last_step_us_) * 1e-6f, 0.0f, 0.1f);
        last_step_us_ = now_us;
        last_bus_mv_ = bus_mv;
        last_proximity_mm_ = usonic_present_ ? proximity_mm : 65535;

        // 1. Hardware E-Stop ALWAYS wins immediately
        if (hw_estop_tripped) {
            if (state_ != STATE_FAULT_ESTOP || !(fault_mask_ & FAULT_HW_ESTOP_ACTIVE)) {
                trip_fault(FAULT_HW_ESTOP_ACTIVE, EVENT_ESTOP_TRIGGERED, active_shot_id_, now_us);
            }
        } else {
            fault_mask_ &= ~static_cast<uint16_t>(FAULT_HW_ESTOP_ACTIVE);
        }

        // 2. 12V bus voltage advisory bits (only when real voltage > 2V is sensed)
        if (bus_mv > 2000) {
            if (bus_mv < VBUS_UNDERVOLT_MV) fault_mask_ |= FAULT_UNDERVOLTAGE_12V;
            else fault_mask_ &= ~static_cast<uint16_t>(FAULT_UNDERVOLTAGE_12V);
            if (bus_mv > VBUS_OVERVOLT_MV) fault_mask_ |= FAULT_OVERVOLTAGE_12V;
            else fault_mask_ &= ~static_cast<uint16_t>(FAULT_OVERVOLTAGE_12V);
        }

        // 3. Watchdog check (enforced in every active/armed state)
        const bool is_active_state = (
            state_ == STATE_ARMING_COUNTDOWN ||
            state_ == STATE_IDLE_ARMED ||
            state_ == STATE_PREPARING ||
            state_ == STATE_FIRING ||
            state_ == STATE_JAM_RECOVERY
        );
        if (is_active_state && (now_us - last_host_hb_us_) > static_cast<uint64_t>(WATCHDOG_TIMEOUT_MS) * 1000ULL) {
            trip_fault(FAULT_WATCHDOG_TIMEOUT, EVENT_WATCHDOG_TIMEOUT, active_shot_id_, now_us);
        }

        // 4. Phase-2 ultrasonic human proximity interlock
        if (usonic_present_) {
            if (proximity_mm < PROXIMITY_PAUSE_MM) {
                if (state_ == STATE_IDLE_ARMED || state_ == STATE_PREPARING || state_ == STATE_FIRING) {
                    cancel_active_fire();
                    state_ = STATE_PROXIMITY_PAUSE;
                    fault_mask_ |= FAULT_PROXIMITY_BLOCKED;
                    push_event(active_shot_id_, EVENT_PROXIMITY_PAUSE, 0, proximity_mm, now_us);
                }
            } else if (state_ == STATE_PROXIMITY_PAUSE) {
                fault_mask_ &= ~static_cast<uint16_t>(FAULT_PROXIMITY_BLOCKED);
                state_ = STATE_IDLE_ARMED;
                push_event(0, EVENT_PROXIMITY_CLEAR, 0, proximity_mm, now_us);
            }
        }

        // 5. State machine progression
        if (state_ == STATE_ARMING_COUNTDOWN) {
            if (now_us >= arming_until_us_) {
                state_ = STATE_IDLE_ARMED;
                push_event(0, EVENT_ARMED, 0, 0, now_us);
            }
        } else if (state_ == STATE_FIRING) {
            if (fire_phase_ == FIRE_WAIT_RELEASE && now_us >= fire_scheduled_us_) {
                feed_deg_ = FEED_RELEASE_DEG;
                fire_phase_end_us_ = now_us + static_cast<uint64_t>(FEED_RELEASE_MS) * 1000ULL;
                fire_phase_ = FIRE_RELEASING;
            } else if (fire_phase_ == FIRE_RELEASING) {
                if (photo_gate_present_ && photo_gate_blocked) {
                    photo_seen_for_shot_ = true;
                }
                if (now_us >= fire_phase_end_us_) {
                    feed_deg_ = FEED_HOLD_DEG;
                    if (photo_gate_present_) {
                        fire_phase_end_us_ = now_us + static_cast<uint64_t>(PHOTO_GATE_WINDOW_MS) * 1000ULL;
                        fire_phase_ = FIRE_WAIT_PHOTO;
                    } else {
                        complete_shot(now_us);
                    }
                }
            } else if (fire_phase_ == FIRE_WAIT_PHOTO) {
                if (photo_gate_blocked) {
                    photo_seen_for_shot_ = true;
                }
                if (photo_seen_for_shot_) {
                    push_event(active_shot_id_, EVENT_PHOTO_GATE_PASS, jam_retries_, 1, now_us);
                    complete_shot(now_us);
                } else if (now_us >= fire_phase_end_us_) {
                    if (jam_retries_ < MAX_JAM_RETRIES) {
                        jam_retries_++;
                        state_ = STATE_JAM_RECOVERY;
                        recovery_until_us_ = now_us + 220000ULL;
                        aux_feed_deg_ = (jam_retries_ % 2 == 1) ? 20.0f : -20.0f;
                        push_event(active_shot_id_, EVENT_JAM_RETRY, jam_retries_, 0, now_us);
                    } else {
                        trip_fault(FAULT_JAM_DETECTED, EVENT_JAM_DETECTED, active_shot_id_, now_us);
                    }
                }
            }
        } else if (state_ == STATE_JAM_RECOVERY) {
            if (photo_gate_present_ && photo_gate_blocked) {
                photo_seen_for_shot_ = true;
                aux_feed_deg_ = 0.0f;
                push_event(active_shot_id_, EVENT_PHOTO_GATE_PASS, jam_retries_, 1, now_us);
                complete_shot(now_us);
            } else if (now_us >= recovery_until_us_) {
                aux_feed_deg_ = 0.0f;
                feed_deg_ = FEED_RELEASE_DEG;
                fire_phase_end_us_ = now_us + static_cast<uint64_t>(FEED_RELEASE_MS) * 1000ULL;
                fire_phase_ = FIRE_RELEASING;
                state_ = STATE_FIRING;
            }
        }

        // 6. Smooth actuator ramping (zeroed instantaneously in FAULT_ESTOP)
        if (state_ == STATE_FAULT_ESTOP) {
            rpm_l_ = 0.0f;
            rpm_r_ = 0.0f;
            target_rpm_l_ = 0.0f;
            target_rpm_r_ = 0.0f;
            feed_deg_ = FEED_HOLD_DEG;
            aux_feed_deg_ = 0.0f;
        } else {
            rpm_l_ = move_toward(rpm_l_, target_rpm_l_, RPM_RAMP_PER_SEC * dt);
            rpm_r_ = move_toward(rpm_r_, target_rpm_r_, RPM_RAMP_PER_SEC * dt);
            pitch_deg_ = move_toward(pitch_deg_, target_pitch_deg_, GIMBAL_SLEW_DEG_PER_SEC * dt);
            yaw_deg_ = move_toward(yaw_deg_, target_yaw_deg_, GIMBAL_SLEW_DEG_PER_SEC * dt);
        }

        if (state_ == STATE_PREPARING &&
            std::fabs(pitch_deg_ - target_pitch_deg_) < 0.4f &&
            std::fabs(yaw_deg_ - target_yaw_deg_) < 0.4f &&
            std::fabs(rpm_l_ - target_rpm_l_) < 120.0f) {
            state_ = STATE_IDLE_ARMED;
            push_event(0, EVENT_PREPARE_DONE, 0, 0, now_us);
        }

        // 7. Safety LED & buzzer indication
        ActuatorOutputs out{};
        out.rpm_l = static_cast<int16_t>(std::lround(rpm_l_));
        out.rpm_r = static_cast<int16_t>(std::lround(rpm_r_));
        out.pitch_deg = pitch_deg_;
        out.yaw_deg = yaw_deg_;
        out.feed_deg = feed_deg_;
        out.aux_feed_deg = aux_feed_deg_;

        const uint32_t blink_ms = static_cast<uint32_t>((now_us / 1000ULL) % 500ULL);
        switch (state_) {
            case STATE_DISARMED:
                out.led_r = 0; out.led_g = 64; out.led_b = 0;
                out.buzzer_on = false;
                break;
            case STATE_ARMING_COUNTDOWN:
                out.led_r = 120; out.led_g = 80; out.led_b = 0;
                out.buzzer_on = (blink_ms < 180);
                break;
            case STATE_IDLE_ARMED:
            case STATE_PREPARING:
            case STATE_FIRING:
                out.led_r = 140; out.led_g = 40; out.led_b = 0;
                out.buzzer_on = false;
                break;
            case STATE_JAM_RECOVERY:
            case STATE_PROXIMITY_PAUSE:
                out.led_r = (blink_ms < 250) ? 140 : 0; out.led_g = 0; out.led_b = 0;
                out.buzzer_on = (blink_ms < 120);
                break;
            case STATE_FAULT_ESTOP:
            default:
                out.led_r = (blink_ms < 250) ? 180 : 0; out.led_g = 0; out.led_b = 0;
                out.buzzer_on = false;
                break;
        }
        return out;
    }

    bool pop_event(EjectorEventRecord& ev_out) {
        if (ev_head_ == ev_tail_) return false;
        ev_out = ev_queue_[ev_tail_];
        ev_tail_ = (ev_tail_ + 1) % EVENT_QUEUE_CAP;
        return true;
    }

    void build_telemetry_packet(EjectorTelemetryPacket& pkt, uint32_t seq, uint64_t now_us, uint32_t uptime_ms) const {
        std::memset(&pkt, 0, sizeof(pkt));
        const uint16_t payload_len = static_cast<uint16_t>(sizeof(pkt) - sizeof(BadBusHeader));
        badbus_fill_header(pkt.header, PKT_EJECTOR_TELEMETRY, DEV_SHUTTLE_EJECTOR, device_id_, payload_len, seq, now_us);

        uint8_t flags = 0;
        if (state_ == STATE_IDLE_ARMED || state_ == STATE_PREPARING || state_ == STATE_FIRING) {
            flags |= FLAG_ARMED;
        }
        if (!(fault_mask_ & FAULT_HW_ESTOP_ACTIVE)) flags |= FLAG_HW_ESTOP_CLOSED_OK;
        if (photo_gate_present_) flags |= FLAG_PHOTO_GATE_PRESENT;
        if (usonic_present_) flags |= FLAG_USONIC_PRESENT;
        if ((now_us - last_host_hb_us_) <= static_cast<uint64_t>(WATCHDOG_TIMEOUT_MS) * 1000ULL) {
            flags |= FLAG_HOST_HEARTBEAT_OK;
        }
        flags |= FLAG_SHUTTLE_IN_BREECH;

        pkt.state = static_cast<uint8_t>(state_);
        pkt.flags = flags;
        pkt.rpm_l = static_cast<int16_t>(std::lround(rpm_l_));
        pkt.rpm_r = static_cast<int16_t>(std::lround(rpm_r_));
        pkt.pitch_ddeg = static_cast<int16_t>(std::lround(pitch_deg_ * 10.0f));
        pkt.yaw_ddeg = static_cast<int16_t>(std::lround(yaw_deg_ * 10.0f));
        pkt.bus_mv = last_bus_mv_;
        pkt.shot_count = shot_count_;
        pkt.fault_mask = fault_mask_;
        pkt.proximity_mm = last_proximity_mm_;
        pkt.uptime_ms = uptime_ms;
    }

private:
    enum FirePhase : uint8_t {
        FIRE_IDLE = 0,
        FIRE_WAIT_RELEASE = 1,
        FIRE_RELEASING = 2,
        FIRE_WAIT_PHOTO = 3,
    };

    static float clampf(float v, float lo, float hi) {
        return (v < lo) ? lo : ((v > hi) ? hi : v);
    }

    static float move_toward(float cur, float tgt, float max_delta) {
        const float diff = tgt - cur;
        if (std::fabs(diff) <= max_delta) return tgt;
        return cur + ((diff > 0.0f) ? max_delta : -max_delta);
    }

    void cancel_active_fire() {
        fire_phase_ = FIRE_IDLE;
        feed_deg_ = FEED_HOLD_DEG;
        aux_feed_deg_ = 0.0f;
    }

    void complete_shot(uint64_t now_us) {
        shot_count_++;
        push_event(active_shot_id_, EVENT_FIRED, jam_retries_, static_cast<uint16_t>(std::lround(rpm_l_)), now_us);
        fire_phase_ = FIRE_IDLE;
        state_ = STATE_IDLE_ARMED;
    }

    void trip_fault(uint16_t bit, uint8_t ev_code, uint32_t shot_id, uint64_t now_us) {
        cancel_active_fire();
        state_ = STATE_FAULT_ESTOP;
        fault_mask_ |= bit;
        target_rpm_l_ = 0.0f;
        target_rpm_r_ = 0.0f;
        rpm_l_ = 0.0f;
        rpm_r_ = 0.0f;
        push_event(shot_id, ev_code, jam_retries_, fault_mask_, now_us);
    }

    void push_event(uint32_t shot_id, uint8_t code, uint8_t retry_cnt, uint16_t aux_val, uint64_t now_us) {
        const size_t next = (ev_head_ + 1) % EVENT_QUEUE_CAP;
        if (next == ev_tail_) {
            ev_tail_ = (ev_tail_ + 1) % EVENT_QUEUE_CAP;
        }
        ev_queue_[ev_head_] = {shot_id, code, retry_cnt, aux_val, now_us};
        ev_head_ = next;
    }

    uint8_t device_id_;
    bool initialized_ = false;
    bool photo_gate_present_ = false;
    bool usonic_present_ = false;

    EjectorState state_ = STATE_DISARMED;
    uint16_t fault_mask_ = FAULT_NONE;
    uint16_t shot_count_ = 0;
    uint16_t last_bus_mv_ = 12000;
    uint16_t last_proximity_mm_ = 65535;

    float rpm_l_ = 0.0f;
    float rpm_r_ = 0.0f;
    float target_rpm_l_ = 0.0f;
    float target_rpm_r_ = 0.0f;
    float pitch_deg_ = 15.0f;
    float yaw_deg_ = 0.0f;
    float target_pitch_deg_ = 15.0f;
    float target_yaw_deg_ = 0.0f;
    float feed_deg_ = FEED_HOLD_DEG;
    float aux_feed_deg_ = 0.0f;

    uint64_t last_step_us_ = 0;
    uint64_t last_host_hb_us_ = 0;
    uint64_t arming_until_us_ = 0;
    uint64_t fire_scheduled_us_ = 0;
    uint64_t fire_phase_end_us_ = 0;
    uint64_t recovery_until_us_ = 0;
    int64_t  clock_offset_us_ = 0;
    uint32_t rtt_us_ = 0;

    uint32_t active_shot_id_ = 0;
    uint8_t  jam_retries_ = 0;
    bool     photo_seen_for_shot_ = false;
    FirePhase fire_phase_ = FIRE_IDLE;

    EjectorEventRecord ev_queue_[EVENT_QUEUE_CAP]{};
    size_t ev_head_ = 0;
    size_t ev_tail_ = 0;
};
