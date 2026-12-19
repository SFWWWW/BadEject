# BadEject —— 校园部活智能羽毛球发球与多端协同训练系统

> 面向高校羽毛球社团实训与大学生科研立项的低成本、开源可复现智能发球机系统，与 [`BadStep`](https://github.com/SFWWWW/BadStep)（步法压力鞋垫）、[`BadArm`](https://github.com/SFWWWW/BadArm)（前臂肌电与挥拍手环）、[`RallyPaw`](https://github.com/SFWWWW/RallyPaw)（端侧手机 AI 视觉分析）共同构成四端羽毛球生物力学与技战术闭环训练生态。

![BadEject 一期产品实景效果图（双轮全封闭发射头 + 双轴云台 + 透明球筒 + 物理急停）](docs/assets/badeject_v1_product_render.jpg)

![BadEject × BadStep × BadArm × RallyPaw 四端校园部活协同训练概念图](docs/assets/badeject_ecosystem_concept.jpg)

---

## 🎯 核心特性与一期边界

- **一期极致低成本纯自研（≤ ¥1,000，目标 ¥677–927）**：标准羽毛球真实半场/全场轻量双轴机（双 2212 无刷摩擦轮 + Pitch/Yaw 25–35 kg 舵机 + `608ZZ` 副轴承云台 + 20~30 球极简擒纵分球筒 + 12V 开关电源），摆放在对场发球线附近（距网 1.5–2.5 m），覆盖高远/吊球/平抽/网前多点组合球路；载板与结构同步预留二期旧球防卡光电/拨球与人体近距急停（DNP）接口。
- **四端统一 `BadBus v1` 协议**：向后兼容 `BadArm` / `BadStep` 的 20 B 帧头、≤250 B UDP/ESP-NOW 载荷与 `±1.5 ms` 四时间戳对表，新增 `device_type=6` 与 `0x30–0x34` 发球机遥测/前馈预偏/击发/事件/急停包；同时支持导入 `RallyPaw` 的 `shot_analytics.json` 及局域网实时位姿协同。
- **全离线双模 AI 智能训练（可自由切换，云端后期可选）**：
  - **基础/标定模式**：定点、组合球路脚本与 3×3 九宫格实机弹道标定；
  - **数据驱动计划模式**：融合 `RallyPaw` + `BadStep` + `BadArm` 数据自动诊断动作与球路短板，生成纠错训练套餐；
  - **实时预判调动模式**：融合实时姿态/重心/挥拍状态预判回位空当，通过 `PREPARE` 前馈预偏补偿云台转向延迟，实现动态调动与实时纠错。
- **硬性安全红线**：物理 12V 主干急停开关（配 40A 继电器与 `J_ESTOP` 状态回采）+ 全封闭 3D 打印转轮防护罩 + 全通道 `330Ω + 10kΩ` 上电防误转下拉 + `SS34` 肖特基抗舵机掉电隔离 + 1.5 s 心跳看门狗 + 2 秒声光倒计时。

---

## 🛠️ 一期硬件工程总览（`HW v0.1.0` 已验证）

- **硬件总览与一键校验**：[hardware/README.md](hardware/README.md) · 版本号真源：[hardware/VERSION](hardware/VERSION)
- **一期 ¥677–927 淘宝采购 BOM、6 大避坑与二期防卡设计**：[docs/02_bom_and_mechanical_guide.md](docs/02_bom_and_mechanical_guide.md)
- **嘉立创经济型单面 SMT 载板（`86.0 × 62.0 mm` 2 层 FR4，47 封装 / 40 Top 贴片 / 7 颗二期 DNP 预留，零重叠 + 100% LVS + 线距 DRC 通过）**：
  - 下单说明与引脚表：[hardware/carrier_pcb_phase1/README.md](hardware/carrier_pcb_phase1/README.md)
  - KiCad 工程与贴片清单：[badeject_carrier_v1.kicad_pcb](hardware/carrier_pcb_phase1/badeject_carrier_v1.kicad_pcb) · [bom_jlcpcb.csv](hardware/carrier_pcb_phase1/bom_jlcpcb.csv) · [cpl_jlcpcb.csv](hardware/carrier_pcb_phase1/cpl_jlcpcb.csv)
- **4 份已校验水密流形 3D 打印结构件（PETG）与 OpenSCAD 源码**：
  - 打印参数与组装指南：[hardware/mechanical/README.md](hardware/mechanical/README.md) · [badeject_mech.scad](hardware/mechanical/badeject_mech.scad)
  - STL 模型：[friction_wheel_hub_68mm.stl](hardware/mechanical/friction_wheel_hub_68mm.stl) · [launch_chute_shroud.stl](hardware/mechanical/launch_chute_shroud.stl) · [feeder_escapement_base.stl](hardware/mechanical/feeder_escapement_base.stl) · [pitch_yaw_gimbal_yoke.stl](hardware/mechanical/pitch_yaw_gimbal_yoke.stl)

### 一期载板 2D 布局与电气安全架构

![BadEject 一期载板 2D PCB 布局图](docs/assets/badeject_pcb_layout_2d.png)

![BadEject 一期电气架构与安全联锁信号链](docs/assets/badeject_schematic_block.png)

### 一期机械总装与防卡光电预留几何

![BadEject 一期机械总装与尺寸图](docs/assets/badeject_mech_overview.png)

---

## 📚 项目文档

1. **[01 需求分析、系统架构与开发顺序定稿](docs/01_requirements_architecture_and_roadmap.md)** —— 完整记录需求边界、商用改装 vs 纯自研成本论证、`BadBus v1` 扩展契约、`RallyPaw` 协同方案、安全红线与分阶段开发路线图。
2. **[02 一期采购 BOM（¥677–927）、机械设计与防卡预留指南](docs/02_bom_and_mechanical_guide.md)** —— 淘宝选品关键词、6 大避坑指南、发射速度动力学验算与二期旧球三级防卡预留设计。

---

## 🗺️ 开发路线图（Roadmap）

- [x] **Step 0**：对齐四端架构与成本边界，完成《需求分析、系统架构与开发顺序定稿》
- [x] **Step 1B**：完成 **¥677–927 淘宝采购与避坑 BOM**、**4 份水密 3D 打印结构件（OpenSCAD/STL）+ 二期防卡设计方案**、**嘉立创经济型 ESP32-S3 载板（KiCad/BOM/CPL/DRC/LVS）** 与自动化硬件校验测试
- [ ] **Step 1A**：搭建与 `BadArm`/`BadStep` 同源的 **Python FastAPI 聚合中控 + RK4 羽毛球弹道物理仿真器 + 零构建 Web 看板 + 双模 AI 引擎 + `BadBus v1` 扩展协议与自动化测试**（零硬件即可完整体验与联调）
- [ ] **Step 1C**：完成 **ESP32-S3 双版本固件（PlatformIO + Arduino）**、实机组装、安全四级自检与球场 9 宫格弹道标定
- [ ] **Step 1D**：打通 `BadStep` + `BadArm` + `RallyPaw` 四端协同与单人精训 HDF5 科研对照实验
- [ ] **Phase 2（经费到位后）**：独立边缘算力（Jetson/RK3588）+ 旧球主动防卡 100+ 球大容量仓 + 锂电池便携化 + 高速重杀升级 + 部活多人队列轮换 + 可选云端 LLM 教练
