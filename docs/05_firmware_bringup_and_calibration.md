# 05 ESP32-S3 固件烧录、四级安全上电与九宫格实机标定指南

> **适用版本**：`SW v0.1.0` × `HW v0.1.0`（`badeject_carrier_v1`）  
> **安全铁律**：**未装严全封闭防护罩前严禁装轮通电加速；一切首测必须先拆下摩擦轮！**

---

## 一、零门槛烧录方式（任选其一）

### 方式 A：Arduino IDE 图形化烧录（推荐零基础同学）
1. 安装 Arduino IDE 2.x，并在 `Preferences → Additional Boards Manager URLs` 添加 Espressif ESP32 源，安装 **`esp32` 开发板包**（兼容 Core 2.x 与 3.x）。
2. 双击打开 [`firmware/arduino_ide_quickstart/BadEject_ESP32S3/BadEject_ESP32S3.ino`](../firmware/arduino_ide_quickstart/BadEject_ESP32S3/BadEject_ESP32S3.ino)。
3. 仅修改文件最顶部 5 行参数（`OPERATION_MODE`、`WIFI_SSID`、`WIFI_PASS`、`HOST_UDP_IP`、`DEVICE_ID`）。
4. 开发板选择 **`ESP32S3 Dev Module`**，开启 **`USB CDC On Boot: Enabled`**，点击上传即可。

### 方式 B：PlatformIO 命令行烧录
```bash
cd firmware/ejector_esp32s3
pio run -t upload && pio device monitor -b 115200
```
如需切换模式或二期 DNP 传感器（`ENABLE_PHOTO_GATE` / `ENABLE_AUX_FEED` / `ENABLE_USONIC`），直接修改 [`platformio.ini`](../firmware/ejector_esp32s3/platformio.ini) 中的 `build_flags`。

---

## 二、四级渐进安全上电与验收程序

### Level 1｜空载裸板与安全联调（零旋转件）
1. 先用 `OPERATION_MODE=0` 仅插 USB-C 连电脑热点，启动 `BADEJECT_SIMULATOR=0 bash scripts/run_demo.sh` 确认浏览器中 `BadEject` 徽章变绿在线、NTP 对表偏移收敛至 `±2 ms`。
2. 拔掉摩擦轮，将 ESP32-S3 插入 `badeject_carrier_v1` 载板，切到 `OPERATION_MODE=1` 打开 `115200` 串口菜单：
   - 选 **`[1]`** 确认 12V 读数在 `11.5–12.5 V`，按下红帽蘑菇头急停确认显示 **触发断开(告警!)**；
   - 选 **`[2]`** 验证蜂鸣器与 `WS2812B` 绿→黄→红三色灯；
   - 选 **`[3]`** 确认 `Pitch`/`Yaw`/`Feed` 三个舵机转向正确且无机械顶死。

### Level 2｜无刷电调校准与防护罩动平衡
1. 保持**拆掉摩擦轮**状态，在 `OPERATION_MODE=1` 串口菜单选 **`[4]`** 完成 `2000 µs → 1000 µs` 电调油门行程校准，确认 ESP32 复位瞬间两颗电机绝不自转。
2. 低油门确认左轮 **CW 顺时针**、右轮 **CCW 逆时针**（面向出球方向把球向前吐出；反了任意对调两根相线）。
3. 装上缠好 4 mm EVA 的 `friction_wheel_hub_68mm.stl` 并**锁严 `launch_chute_shroud.stl` 全封闭防护罩**。
4. 切回 `OPERATION_MODE=2`，测试：
   - 点击网页 **解锁上膛** → 确认 `2.0 s` 黄灯蜂鸣倒计时后才进入 `已武装待命`；
   - 拔掉网线/关闭电脑后端 → 确认 **`1.5 s` 内自动拉停双轮并红灯快闪锁死（`WATCHDOG_TIMEOUT`）**；
   - 拍下红帽急停 → 确认瞬间物理断电且网页/串口显示 `HW_ESTOP_ACTIVE`，未旋起物理急停前点击“故障复位”必须被固件拒绝。

### Level 3｜球场摆放与 3×3 九宫格 `CalibrationLUT` 标定
1. 按规范将发球机置于对场发球线附近（距网 **`2.0 m`**，默认 `(3.05, 4.70, 1.18)`，正面加装带 `Ø90 mm` 开孔的亚克力防回球护网）。
2. 在 Web 控制台切换 **`Mode A → 九宫格逐点标定巡航`**，新手软限速先设 `80%`，逐区单发测试 `Z1..Z9`（推荐先用状况较好的新球/尼龙球）。
3. 若某区域落点偏短/偏左/偏低，在右侧 **9 宫格实机标定查表 (LUT)** 中输入微调值并保存（`calibration_lut.json` 自动落盘）：
   - 落点偏短 → `ΔRPM +150 ~ +400`（或 `ΔPitch +1.0°`）；
   - 落点偏长 → `ΔRPM -150 ~ -400`；
   - 落点偏左/右 → `ΔYaw ±0.8° ~ ±2.0°`。
4. 验收目标：全部 `Z1..Z9` 稳定过网且落入对应九宫格目标区域（中心半径 `≤ 0.6 m`）。

### Level 4｜20–30 球连续稳定性验收
装满透明球筒（20–30 颗新球/尼龙球），运行 **`拉吊突击三角球路`**，确认连续击发无挂网、无卡球、无舵机过热掉电重启；记录下 `t_fire` 与母线电压跌落（正常应 `>= 11.2 V`）。

---

## 三、常见调试排错表

| 现象 | 常见原因 | 排查与解决 |
| :--- | :--- | :--- |
| 裸板 `MODE=0` 一上电就报 `HW_ESTOP_ACTIVE` | 误刷了 `MODE=2`，悬空 `GPIO7` 被读作急停触发 | 改为 `OPERATION_MODE=0` 重刷，或插回载板闭合 `J_ESTOP` |
| 舵机一动 ESP32 就重启掉线 | 误用了 USB 或小电流 LDO 给 25kg 舵机供电 | 必须使用独立 `6V 5A+ UBEC` 接入 `J_BEC_6V` |
| 电机反向往后喷球 | 无刷电机三相线相序相反 | **先拆摩擦轮**，任意对调该电机三根相线中的两根 |
| 按“故障复位”没反应 | 物理蘑菇头急停仍处于拍下锁死状态 | 顺时针旋起红帽急停按钮，确认 `GPIO7` 回到 `LOW` 后再复位 |
| `Mode B/C` 遥测能连但延迟偏大 | 场馆公共 Wi-Fi 拥塞干扰 UDP | 优先用场边笔记本自建 2.4 GHz 热点直连，后期可切 ESP-NOW |
