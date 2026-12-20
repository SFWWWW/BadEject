# BadEject ESP32-S3 主控固件（`SW v0.1.0` / 目标 `HW v0.1.0`）

> 本目录提供 **PlatformIO 专业版** 与 **Arduino IDE 零门槛图形化版** 双版本固件，底层状态机（[`ejector_core.h`](ejector_esp32s3/include/ejector_core.h)）、引脚映射（[`pin_config.h`](ejector_esp32s3/include/pin_config.h)）、协议结构（[`badbus_protocol.h`](ejector_esp32s3/include/badbus_protocol.h)）与硬件抽象层（[`actuator_hal.h`](ejector_esp32s3/include/actuator_hal.h)）100% 字节级同步。

---

## 目录结构

- **[`ejector_esp32s3/`](ejector_esp32s3/)**：PlatformIO 工程（含 `platformio.ini`、`include/*.h`、`src/main.cpp`）
- **[`arduino_ide_quickstart/BadEject_ESP32S3/`](arduino_ide_quickstart/BadEject_ESP32S3/)**：Arduino IDE 双击即开版（只需改 `.ino` 顶部 5 行 Wi-Fi/模式宏即可点击上传）

---

## 三种运行模式（`OPERATION_MODE`）

| 模式值 | 名称 | 适用阶段 | 行为特征 |
| :---: | :--- | :--- | :--- |
| **`0`** | **桌面 Wi-Fi 仿真联调** | 刚收到 ¥20 ESP32-S3 裸板，未插载板/电机 | 忽略浮空 `GPIO7` 急停脚，直接连电脑 Wi-Fi 发送 `BadBus v1` 遥测与 NTP 对表，可测试完整 `ARM` 2s 倒计时、`PREPARE`/`FIRE`、`E-STOP` 与 1.5s 看门狗 |
| **`1`** | **中文串口体检与电调校准** | 插上 `badeject_carrier_v1` 载板后（**先拆摩擦轮！**） | 波特率 `115200` 输出中文菜单：`[1]`读 12V 电压与急停/按键 `[2]`测蜂鸣器/三色灯 `[3]`舵机点动 `[4]`电调 2000→1000µs 行程校准 `[5]`引脚表 |
| **`2`** | **球场正式运行模式** | 完成 Level 1/2 体检、装严全封闭防护罩后 | 200 Hz 安全控制环 + 20 Hz `0x30` 遥测 + 2s NTP 对表；默认上电 `DISARMED`、双电调锁死 `1000 µs`、强制生效 `1.5 s` 心跳看门狗与硬件急停锁死 |

详细烧录、四级渐进上电与 9 宫格弹道标定步骤见：[docs/05_firmware_bringup_and_calibration.md](../docs/05_firmware_bringup_and_calibration.md)。
