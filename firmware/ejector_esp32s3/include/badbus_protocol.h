#pragma once

#include <stdint.h>
#include <stddef.h>

// ============================================================================
// BadBus v1 + BadEject (0x30..0x34) 二进制协议结构体
// 与 protocol/badbus_eject_schema.json 及 backend/badbus.py 逐字节严格一致！
// 所有结构体小端序 (Little-Endian) 紧密打包，无内存对齐填充。
// ============================================================================

#define BADEJECT_SW_VERSION        "0.1.0"
#define BADEJECT_TARGET_HW_VERSION "0.1.0"

static constexpr uint8_t  BADBUS_MAGIC_0          = 'B';
static constexpr uint8_t  BADBUS_MAGIC_1          = 'A';
static constexpr uint8_t  BADBUS_VERSION          = 1;
static constexpr uint16_t BADBUS_MAX_PACKET_BYTES = 250;

enum BadBusPktType : uint8_t {
    PKT_HEARTBEAT           = 0x01,
    PKT_SYNC_REQ            = 0x02,
    PKT_SYNC_RESP           = 0x03,
    PKT_ARMBAND_BATCH       = 0x10,
    PKT_INSOLE_BATCH        = 0x20,
    PKT_EJECTOR_TELEMETRY   = 0x30,
    PKT_EJECTOR_CMD_PREPARE = 0x31,
    PKT_EJECTOR_CMD_FIRE    = 0x32,
    PKT_EJECTOR_EVENT       = 0x33,
    PKT_EJECTOR_ESTOP       = 0x34,
};

enum BadBusDeviceType : uint8_t {
    DEV_ARMBAND_4CH_IMU = 1,
    DEV_INSOLE_LEFT     = 2,
    DEV_INSOLE_RIGHT    = 3,
    DEV_RACKET_IMU      = 4,
    DEV_CAMERA_NODE     = 5,
    DEV_SHUTTLE_EJECTOR = 6,
};

enum EjectorState : uint8_t {
    STATE_DISARMED         = 0,
    STATE_ARMING_COUNTDOWN = 1,
    STATE_IDLE_ARMED       = 2,
    STATE_PREPARING        = 3,
    STATE_FIRING           = 4,
    STATE_JAM_RECOVERY     = 5,
    STATE_FAULT_ESTOP      = 6,
    STATE_PROXIMITY_PAUSE  = 7,
};

enum EjectorEventCode : uint8_t {
    EVENT_ARMED            = 1,
    EVENT_DISARMED         = 2,
    EVENT_PREPARE_DONE     = 3,
    EVENT_FIRED            = 4,
    EVENT_PHOTO_GATE_PASS  = 5,
    EVENT_JAM_RETRY        = 6,
    EVENT_JAM_DETECTED     = 7,
    EVENT_ESTOP_TRIGGERED  = 8,
    EVENT_WATCHDOG_TIMEOUT = 9,
    EVENT_PROXIMITY_PAUSE  = 10,
    EVENT_PROXIMITY_CLEAR  = 11,
    EVENT_FAULT_RESET      = 12,
};

enum EstopAction : uint8_t {
    ESTOP_ACTION_ESTOP       = 0,
    ESTOP_ACTION_DISARM      = 1,
    ESTOP_ACTION_ARM         = 2,
    ESTOP_ACTION_RESET_FAULT = 3,
};

enum FaultBit : uint16_t {
    FAULT_NONE              = 0,
    FAULT_HW_ESTOP_ACTIVE   = (1u << 0),
    FAULT_WATCHDOG_TIMEOUT  = (1u << 1),
    FAULT_JAM_DETECTED      = (1u << 2),
    FAULT_PROXIMITY_BLOCKED = (1u << 3),
    FAULT_UNDERVOLTAGE_12V  = (1u << 4),
    FAULT_OVERVOLTAGE_12V   = (1u << 5),
    FAULT_HOST_ESTOP_ACTIVE = (1u << 6),
};

enum TelemetryFlagBit : uint8_t {
    FLAG_ARMED              = (1u << 0),
    FLAG_HW_ESTOP_CLOSED_OK = (1u << 1),
    FLAG_PHOTO_GATE_PRESENT = (1u << 2),
    FLAG_USONIC_PRESENT     = (1u << 3),
    FLAG_HOST_HEARTBEAT_OK  = (1u << 4),
    FLAG_SHUTTLE_IN_BREECH  = (1u << 5),
};

#pragma pack(push, 1)

struct BadBusHeader {
    char     magic[2];      // 'B', 'A'
    uint8_t  version;       // 1
    uint8_t  pkt_type;      // BadBusPktType
    uint8_t  device_type;   // BadBusDeviceType
    uint8_t  device_id;     // 0=host, 1..254=field node
    uint16_t payload_len;   // bytes following header
    uint32_t seq;           // monotonic sequence counter
    uint64_t timestamp_us;  // local microsecond monotonic clock
};

struct BadBusHeartbeatPacket {
    BadBusHeader header;
    uint16_t flags;
    uint16_t battery_mv;
};

struct BadBusSyncPacket {
    BadBusHeader header;
    uint64_t t1_device_us;
    uint64_t t2_host_rx_us;
    uint64_t t3_host_tx_us;
};

struct EjectorTelemetryPacket {
    BadBusHeader header;
    uint8_t  state;
    uint8_t  flags;
    int16_t  rpm_l;
    int16_t  rpm_r;
    int16_t  pitch_ddeg;    // 0.1 deg per LSB
    int16_t  yaw_ddeg;      // 0.1 deg per LSB
    uint16_t bus_mv;
    uint16_t shot_count;
    uint16_t fault_mask;
    uint16_t proximity_mm;  // 65535 when Phase-2 sensor absent
    uint32_t uptime_ms;
};

struct EjectorPreparePacket {
    BadBusHeader header;
    uint32_t cmd_id;
    int16_t  target_rpm_l;
    int16_t  target_rpm_r;
    int16_t  pitch_ddeg;
    int16_t  yaw_ddeg;
    uint16_t slew_ms;
};

struct EjectorFirePacket {
    BadBusHeader header;
    uint32_t shot_id;
    uint64_t fire_host_ts_us;
    int16_t  rpm_l;
    int16_t  rpm_r;
    int16_t  pitch_ddeg;
    int16_t  yaw_ddeg;
    uint8_t  mode;
    uint8_t  speed_limit_pct;
};

struct EjectorEventPacket {
    BadBusHeader header;
    uint32_t shot_id;
    uint8_t  event_code;
    uint8_t  retry_cnt;
    uint16_t aux_val;
    uint64_t event_device_ts_us;
};

struct EjectorEstopPacket {
    BadBusHeader header;
    uint8_t  action;
    uint8_t  reason_code;
    uint16_t reserved;
};

#pragma pack(pop)

// Compile-time wire-format guarantees matching protocol/badbus_eject_schema.json
static_assert(sizeof(BadBusHeader) == 20, "BadBusHeader must be 20 bytes");
static_assert(sizeof(BadBusHeartbeatPacket) == 24, "BadBusHeartbeatPacket must be 24 bytes");
static_assert(sizeof(BadBusSyncPacket) == 44, "BadBusSyncPacket must be 44 bytes");
static_assert(sizeof(EjectorTelemetryPacket) == 42, "EjectorTelemetryPacket must be 42 bytes");
static_assert(sizeof(EjectorPreparePacket) == 34, "EjectorPreparePacket must be 34 bytes");
static_assert(sizeof(EjectorFirePacket) == 42, "EjectorFirePacket must be 42 bytes");
static_assert(sizeof(EjectorEventPacket) == 36, "EjectorEventPacket must be 36 bytes");
static_assert(sizeof(EjectorEstopPacket) == 24, "EjectorEstopPacket must be 24 bytes");

static_assert(sizeof(EjectorTelemetryPacket) <= BADBUS_MAX_PACKET_BYTES, "Telemetry exceeds 250B");
static_assert(sizeof(EjectorPreparePacket) <= BADBUS_MAX_PACKET_BYTES, "Prepare exceeds 250B");
static_assert(sizeof(EjectorFirePacket) <= BADBUS_MAX_PACKET_BYTES, "Fire exceeds 250B");
static_assert(sizeof(EjectorEventPacket) <= BADBUS_MAX_PACKET_BYTES, "Event exceeds 250B");
static_assert(sizeof(EjectorEstopPacket) <= BADBUS_MAX_PACKET_BYTES, "Estop exceeds 250B");

inline void badbus_fill_header(
    BadBusHeader& h,
    uint8_t pkt_type,
    uint8_t device_type,
    uint8_t device_id,
    uint16_t payload_len,
    uint32_t seq,
    uint64_t timestamp_us
) {
    h.magic[0] = static_cast<char>(BADBUS_MAGIC_0);
    h.magic[1] = static_cast<char>(BADBUS_MAGIC_1);
    h.version = BADBUS_VERSION;
    h.pkt_type = pkt_type;
    h.device_type = device_type;
    h.device_id = device_id;
    h.payload_len = payload_len;
    h.seq = seq;
    h.timestamp_us = timestamp_us;
}

inline bool badbus_validate_header(const BadBusHeader& h, size_t total_len) {
    if (total_len < sizeof(BadBusHeader)) return false;
    if (h.magic[0] != static_cast<char>(BADBUS_MAGIC_0) || h.magic[1] != static_cast<char>(BADBUS_MAGIC_1)) {
        return false;
    }
    if (h.version != BADBUS_VERSION) return false;
    if (total_len < sizeof(BadBusHeader) + h.payload_len) return false;
    if (sizeof(BadBusHeader) + h.payload_len > BADBUS_MAX_PACKET_BYTES) return false;
    return true;
}
