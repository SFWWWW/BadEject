# BadEject —— 校园部活智能羽毛球发球与多端协同训练系统

> 面向高校羽毛球社团实训与大学生科研立项的低成本、开源可复现智能发球机系统，与 [`BadStep`](https://github.com/SFWWWW/BadStep)（步法压力鞋垫）、[`BadArm`](https://github.com/SFWWWW/BadArm)（前臂肌电与挥拍手环）、[`RallyPaw`](https://github.com/SFWWWW/RallyPaw)（端侧手机 AI 视觉分析）共同构成四端羽毛球生物力学与技战术闭环训练生态。

![BadEject 一期产品实景效果图（双轮全封闭发射头 + 双轴云台 + 透明球筒 + 物理急停）](docs/assets/badeject_v1_product_render.jpg)

![BadEject × BadStep × BadArm × RallyPaw 四端校园部活协同训练概念图](docs/assets/badeject_ecosystem_concept.jpg)

---

## ⚡ 零硬件先体验：一行命令启动仿真中控与 Web 看板（Step 1A）

无需购买任何电机、舵机或开发板，现在就可以直接跑通完整 **`BadBus v1` 真实本地 UDP 仿真 + RK4 弹道求解 + 四端因果时间轴 + 双模离线 AI 引擎**：

- **Linux / 终端运行**：`bash scripts/run_demo.sh`（见 [scripts/run_demo.sh](scripts/run_demo.sh)）
- **Windows**：双击 [scripts/run_demo.bat](scripts/run_demo.bat)
- **macOS**：双击 [scripts/run_demo.command](scripts/run_demo.command)

启动后打开浏览器访问 **`http://localhost:8000`**（同一 Wi-Fi 下手机/平板访问 `http://<电脑局域网IP>:8000`）：
- 顶部 **红帽急停（快捷键 `Esc`/`Space`）** + **2.0 s 安全解锁倒计时** + **新手软限速围栏（40%–100%）**；
- 左侧实时渲染 **2D 九宫格点击选点球场** 与 **侧视 RK4 气动阻力飞行弧线 / 过网净高**；
- 右侧自由切换 **Mode A（基础/标定/LUT）**、**Mode B（导入 `RallyPaw` `shot_analytics.json` 自动诊断套餐）**、**Mode C（实时位姿外推 + `PREPARE/FIRE` 前馈预偏）**，内置语音纠错播报开关与 **断网 1.5 s 看门狗 / 急停 / 二期卡球 / 近距人影** 故障注入实验。

---

## 🎯 核心特性与一期边界

- **一期极致低成本纯自研（≤ ¥1,000，目标 ¥677–927）**：标准羽毛球真实半场/全场轻量双轴机（双 2212 无刷摩擦轮 + Pitch/Yaw 25–35 kg 舵机 + `608ZZ` 副轴承云台 + 20~30 球极简擒纵分球筒 + 12V 开关电源），摆放在对场发球线附近（距网 1.5–2.5 m），覆盖高远/吊球/平抽/网前多点组合球路；载板与结构同步预留二期旧球防卡光电/拨球与人体近距急停（DNP）接口。
- **四端统一 `BadBus v1` 协议**：向后兼容 `BadArm` / `BadStep` 的 20 B 帧头、≤250 B UDP/ESP-NOW 载荷与 `±1.5 ms` 四时间戳对表，新增 `device_type=6` 与 `0x30–0x34` 发球机遥测/前馈预偏/击发/事件/急停包；同时支持导入 `RallyPaw` 的 `shot_analytics.json` 及局域网实时位姿协同。
- **全离线双模 AI 智能训练（可自由切换，云端后期可选）**：
  - **Mode A｜基础/标定模式**：定点、组合球路脚本与 3×3 九宫格实机弹道标定 LUT；
  - **Mode B｜数据驱动计划模式**：融合 `RallyPaw` + `BadStep` + `BadArm` 数据自动诊断动作与球路短板，生成纠错训练套餐；
  - **Mode C｜实时预判与模拟对手自由对打**：内置反回位/弱点压制/纠错喂球及 **模拟对手自由对打（`simulated_opponent`）**，通过机身摄像头少帧（3–5 帧）早锁来球 `U1–U9` 落区，按 **5 种预设球风 + 遵循比例（0–100%）** 与球员回位速度联合决策，并依据硬件转向/下落延迟预算提前 `PREPARE` 预偏再 `FIRE`。
- **硬性安全红线**：物理 12V 主干急停开关（配 40A 继电器与 `J_ESTOP` 状态回采）+ 全封闭 3D 打印转轮防护罩 + 全通道 `330Ω + 10kΩ` 上电防误转下拉 + `SS34` 肖特基抗舵机掉电隔离 + 1.5 s 心跳看门狗 + 2 秒声光倒计时。

---

## 🛠️ 一期硬件工程总览（`HW v0.1.0` 已验证）

- **硬件总览与一键校验**：[hardware/README.md](hardware/README.md) · 版本号真源：[hardware/VERSION](hardware/VERSION)
- **一期 ¥677–927 淘宝采购 BOM、6 大避坑与二期防卡设计**：[docs/02_bom_and_mechanical_guide.md](docs/02_bom_and_mechanical_guide.md)
- **嘉立创经济型单面 SMT 载板（`86.0 × 62.0 mm` 2 层 FR4，47 封装 / 40 Top 贴片 / 7 颗二期 DNP 预留，零重叠 + 100% LVS + 线距 DRC 通过）**：
  - 下单说明与引脚表：[hardware/carrier_pcb_phase1/README.md](hardware/carrier_pcb_phase1/README.md)
  - KiCad 工程与贴片清单：[badeject_carrier_v1.kicad_pcb](hardware/carrier_pcb_phase1/badeject_carrier_v1.kicad_pcb) · [bom_jlcpcb.csv](hardware/carrier_pcb_phase1/bom_jlcpcb.csv) · [cpl_jlcpcb.csv](hardware/carrier_pcb_phase1/cpl_jlcpcb.csv)
  - **立创EDA v2 MCP 重画指令与一键下载**：**[EASYEDA_MCP_REBUILD_INSTRUCTION.md](hardware/easyeda/EASYEDA_MCP_REBUILD_INSTRUCTION.md)**（闭环 13 项第三方审查，调用官方系统库重画；v1 合成 [BadEject_Carrier_v1.epro](hardware/easyeda/BadEject_Carrier_v1.epro) 仅作参考，勿直接打样） · [hardware/easyeda/README.md](hardware/easyeda/README.md) · PowerShell 一键下载至 `D:\AI\PCB1\BadEject`：[scripts/download_easyeda_to_d.ps1](scripts/download_easyeda_to_d.ps1)（旧版批处理：[download_easyeda_to_d.bat](scripts/download_easyeda_to_d.bat)）
- **4 份已校验水密流形 3D 打印结构件（PETG）与 OpenSCAD 源码**：
  - 打印参数与组装指南：[hardware/mechanical/README.md](hardware/mechanical/README.md) · [badeject_mech.scad](hardware/mechanical/badeject_mech.scad)
  - STL 模型：[friction_wheel_hub_68mm.stl](hardware/mechanical/friction_wheel_hub_68mm.stl) · [launch_chute_shroud.stl](hardware/mechanical/launch_chute_shroud.stl) · [feeder_escapement_base.stl](hardware/mechanical/feeder_escapement_base.stl) · [pitch_yaw_gimbal_yoke.stl](hardware/mechanical/pitch_yaw_gimbal_yoke.stl)

### 一期载板 2D 布局与电气安全架构

![BadEject 一期载板 2D PCB 布局图](docs/assets/badeject_pcb_layout_2d.png)

![BadEject 一期电气架构与安全联锁信号链](docs/assets/badeject_schematic_block.png)

### 一期机械总装与防卡光电预留几何

![BadEject 一期机械总装与尺寸图](docs/assets/badeject_mech_overview.png)

---

## 💻 软件与固件源码地图（`SW v0.1.0`）

- **版本与变更日志**：[backend/VERSION](backend/VERSION) · [CHANGELOG_SW.md](CHANGELOG_SW.md) · [requirements.txt](requirements.txt)
- **统一协议真源**：[protocol/badbus_eject_schema.json](protocol/badbus_eject_schema.json)
- **Python FastAPI 后端（纯标准库 + FastAPI/Uvicorn，零 `numpy`/`h5py` 硬依赖）**：
  - 入口与 REST/WS 接口：[backend/app.py](backend/app.py) · 全局配置与九宫格：[backend/config.py](backend/config.py)
  - `BadBus v1` 编解码与异步 UDP 服务：[backend/badbus.py](backend/badbus.py)
  - RK4 二次空气阻力 3D 弹道与 LUT：[backend/ballistics.py](backend/ballistics.py)
  - 离线双模 AI 引擎（Mode A/B/C）：[backend/ai_engine.py](backend/ai_engine.py)
  - 真实 UDP 硬件与运动员联合仿真器：[backend/simulator.py](backend/simulator.py)
  - 多模态科研录制器（HDF5/JSONL）：[backend/storage.py](backend/storage.py)
- **零构建响应式 Web 控制台**：[index.html](backend/static/index.html) · [styles.css](backend/static/styles.css) · [app.js](backend/static/app.js)
- **ESP32-S3 双版本主控固件（`MODE 0/1/2` + 二期 DNP 开关）**：
  - 总览：[firmware/README.md](firmware/README.md) · Arduino 零门槛版：[BadEject_ESP32S3.ino](firmware/arduino_ide_quickstart/BadEject_ESP32S3/BadEject_ESP32S3.ino)
  - PlatformIO 工程：[platformio.ini](firmware/ejector_esp32s3/platformio.ini) · [main.cpp](firmware/ejector_esp32s3/src/main.cpp) · [ejector_core.h](firmware/ejector_esp32s3/include/ejector_core.h) · [badbus_protocol.h](firmware/ejector_esp32s3/include/badbus_protocol.h) · [pin_config.h](firmware/ejector_esp32s3/include/pin_config.h) · [actuator_hal.h](firmware/ejector_esp32s3/include/actuator_hal.h)
- **自动化测试套件**：[tests/](tests)（协议、弹道、AI/安全、实时 API/WebSocket/1.5s 看门狗、硬件 DRC/LVS/STL、C++17 跨语言协议与固件状态机校验）

---

## 📚 项目文档

1. **[01 需求分析、系统架构与开发顺序定稿](docs/01_requirements_architecture_and_roadmap.md)** —— 完整记录需求边界、商用改装 vs 纯自研成本论证、`BadBus v1` 扩展契约、`RallyPaw` 协同方案、安全红线与分阶段开发路线图。
2. **[02 一期采购 BOM（¥677–927）、机械设计与防卡预留指南](docs/02_bom_and_mechanical_guide.md)** —— 淘宝选品关键词、6 大避坑指南、发射速度动力学验算与二期旧球三级防卡预留设计。
3. **[03 BadBus v1 扩展协议与 RallyPaw 协同契约](docs/03_badbus_eject_protocol.md)** —— 20 B 包头、`0x30–0x34` 精确结构、Level 1/2 `RallyPaw` 接口与四端因果时间轴对齐。
4. **[04 RK4 弹道反演、九宫格标定与双模离线 AI 设计](docs/04_ballistics_and_ai_modes.md)** —— 二次空气阻力 RK4 模型、`RallyPaw` 对齐九宫格编码、`Mode B/C` 算法说明。
5. **[05 ESP32-S3 固件烧录、四级安全上电与九宫格实机标定指南](docs/05_firmware_bringup_and_calibration.md)** —— Arduino/PlatformIO 双方式烧录、Level 1–4 渐进上电验收、LUT 偏置标定与排错表。
6. **[06 大学生科研立项申请书与文献综述（Proposal）](docs/06_grant_proposal_and_literature_review.md)** —— 完整立项申报书（中英文摘要、四主题 17 篇同行评审文献综述、三大研究空白、四端技术路线、已有工程基础、部活对照实验设计、双档预算与参考文献）。

---

## 🗺️ 开发路线图（Roadmap）

- [x] **Step 0**：对齐四端架构与成本边界，完成《需求分析、系统架构与开发顺序定稿》
- [x] **Step 1B**：完成 **¥677–927 淘宝采购与避坑 BOM**、**4 份水密 3D 打印结构件（OpenSCAD/STL）+ 二期防卡设计方案**、**嘉立创经济型 ESP32-S3 载板（KiCad/BOM/CPL/DRC/LVS）** 与自动化硬件校验测试
- [x] **Step 1A**：完成 **`BadBus v1` 扩展协议与 Schema**、**RK4 羽毛球弹道物理仿真器与 9 宫格 LUT**、**FastAPI 聚合中控**、**双模离线 AI 引擎（Mode A/B/C）**、**零构建 Web 看板** 与全链路自动化测试
- [x] **Step 1C**：完成 **ESP32-S3 双版本固件（PlatformIO + Arduino）**、C++17 跨语言字节级校验与安全状态机测试、四级上电与球场 9 宫格标定指南
- [ ] **Step 1D**：打通 `BadStep` + `BadArm` + `RallyPaw` 四端协同与单人精训 HDF5 科研对照实验
- [ ] **Phase 2（经费到位后）**：独立边缘算力（Jetson/RK3588）+ 旧球主动防卡 100+ 球大容量仓 + 锂电池便携化 + 高速重杀升级 + 部活多人队列轮换 + 可选云端 LLM 教练
