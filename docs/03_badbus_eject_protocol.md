# 03 BadBus v1 发球机扩展协议与 RallyPaw 协同契约

> **机器可读真源**：[protocol/badbus_eject_schema.json](../protocol/badbus_eject_schema.json)  
> **兼容性承诺**：100% 向后兼容 `BadArm` / `BadStep` 既有 `20 B` 包头、`<2sBBBBHIQ` 小端序列、单包 `≤ 250 B`（原生兼容 Wi-Fi UDP 与 ESP-NOW）及四时间戳 `±1.5 ms` 授时机制。

---

## 一、通用帧头与设备枚举

| 偏移 | 字段 | 类型 | 大小 | 说明 |
| :---: | :--- | :---: | :---: | :--- |
| `0..1` | `magic` | `char[2]` | 2 B | 固定 `"BA"` |
| `2` | `version` | `uint8` | 1 B | 固定 `1` |
| `3` | `pkt_type` | `uint8` | 1 B | `0x01..0x20` 沿用既有定义，`0x30..0x34` 为发球机专段 |
| `4` | `device_type` | `uint8` | 1 B | `1=ARMBAND`, `2=INSOLE_L`, `3=INSOLE_R`, `4=RACKET_IMU`, `5=CAMERA_NODE`, **`6=SHUTTLE_EJECTOR`** |
| `5` | `device_id` | `uint8` | 1 B | `0` 为场边上位机主机，`1..254` 为场内节点 |
| `6..7` | `payload_len` | `uint16` | 2 B | 负载长度（`20 + payload_len <= 250`） |
| `8..11` | `seq` | `uint32` | 4 B | 单调递增包序号，上位机统计丢包率 |
| `12..19` | `timestamp_us` | `uint64` | 8 B | 发包方单调微秒时钟 |

---

## 二、新增 `BadEject` 专段包定义（`0x30–0x34`）

| `pkt_type` | 名称 | 方向 | 小端格式 | 负载 | 总长 | 核心用途 |
| :---: | :--- | :---: | :--- | :---: | :---: | :--- |
| `0x30` | `EJECTOR_TELEMETRY` | Device → Host (20 Hz) | `<BBhhhhHHHHI` | 22 B | **42 B** | 状态机、标志位、双轮转速、Pitch/Yaw（0.1°）、12V 母线电压、发球计数、故障位图、二期测距 `proximity_mm`、运行毫秒 |
| `0x31` | `EJECTOR_CMD_PREPARE` | Host → Device | `<IhhhhH` | 14 B | **34 B** | **前馈预偏**：提前转舵机并预热转速，不落球 |
| `0x32` | `EJECTOR_CMD_FIRE` | Host → Device | `<IQhhhhBB` | 22 B | **42 B** | **定拍/立即击发**：携带 `shot_id`、计划主机微秒时间、转速/角度、模式、软限速百分比 |
| `0x33` | `EJECTOR_EVENT` | Device → Host | `<IBBHQ` | 16 B | **36 B** | 精确上报 `ARMED`、`FIRED`、`PHOTO_GATE_PASS`、`JAM_RETRY`、`JAM_DETECTED`、`ESTOP_TRIGGERED`、`WATCHDOG_TIMEOUT`、`PROXIMITY_PAUSE` |
| `0x34` | `EJECTOR_ESTOP` | Host → Device | `<BBH` | 4 B | **24 B** | 高优先级 `0=ESTOP`、`1=DISARM`、`2=ARM`、`3=RESET_FAULT` |

> **安全心跳约束**：主机侧以 `5 Hz` 发送 `HEARTBEAT (0x01, device_id=0)`；一旦发球机处于武装状态且连续 **`1,500 ms`** 未收到主机心跳，必须强制切入 `FAULT_ESTOP`、将两路电调拉回停转并上报 `WATCHDOG_TIMEOUT (9)`。

---

## 三、与 `RallyPaw` 的两级协同接口

### 3.1 Level 1：`POST /api/v1/import/rallypaw`（离线/课间零改动导入）
直接接收 `RallyPaw` 导出的 `shot_analytics.json`（兼容部分字段缺失），重点解析：
- `summary`：`total_hits`、`overall_spread_entropy`
- `landing_zones.{overall|upper_half|lower_half}`：`grid_counts[9]`、`grid_ratios[9]`、出界计数
- `tactical_metrics.{upper|lower}`：`efficiency_score`、`step_directness`、`arrival_quality`、`shot_type_counts`、`avg_launch_speed_kmh`、`avg_net_clearance_m`
- `biomechanics.{upper|lower}`：`avg_overall_score`、`avg_elbow_extension_deg`、`avg_contact_height_ratio`、`preparation_ready_ratio`、`top_tips`

### 3.2 Level 2：`WS /ws/v1/vision/rallypaw` 与 `POST /api/v1/vision/frame`（实时 Mode C）
每帧 JSON（建议 10–15 Hz）：
```json
{
  "timestamp_us": 1730000000000,
  "player_x": 3.05,
  "player_y": 10.6,
  "vx": -1.4,
  "vy": -0.8,
  "elbow_deg": 146.5,
  "preparation_ready": true,
  "stroke_event": false
}
```
坐标系与 `RallyPaw` 1:1 一致：球场宽 `x ∈ [0, 6.10] m`，总长 `y ∈ [0, 13.40] m`，球网 `y = 6.70 m`；发球机默认置于上半场 `(3.05, 4.70, 1.18)`，面向下半场 `y ∈ [6.70, 13.40]` 喂球。

---

## 四、四端因果时间轴对齐

每次发球以唯一 `shot_id` 为主键，聚合以下精确微秒时间戳并写入 `HDF5` / `stream.jsonl` 的 `/analysis/causal_chain`：
1. **`t_fire_us`**：`BadEject` 上报 `EJECTOR_EVENT(FIRED / PHOTO_GATE_PASS)`（经 NTP 对表换算到主机轴）；
2. **`t_split_us`**：`BadStep` 左右压力鞋垫检测到发球后首次分腿垫步起蹬峰；
3. **`t_stroke_us`**：`BadArm` 肌电手环（或 `RallyPaw` 实时击球事件）检测到挥拍角速度峰值。

由此直接算出：`split_reaction_ms = (t_split_us - t_fire_us) / 1000` 与 `kinetic_chain_ms = (t_stroke_us - t_split_us) / 1000`。
