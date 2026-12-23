# 06 大学生科研立项申请书与文献综述（Proposal）

> **申报项目名称**：**BadEject：面向校园羽毛球部活的开源低成本智能发球机与多模态生物力学闭环训练系统**  
> **英文题目**：*BadEject: An Open-Source, Low-Cost Intelligent Badminton Shuttlecock Launcher with Multimodal Biomechanical Closed-Loop Training for University Clubs*  
> **所属总课题生态**：智能羽毛球四端协同训练平台（[`BadEject`](https://github.com/SFWWWW/BadEject) × [`BadStep`](https://github.com/SFWWWW/BadStep) × [`BadArm`](https://github.com/SFWWWW/BadArm) × [`RallyPaw`](https://github.com/SFWWWW/RallyPaw)）  
> **适配申报类型**：大学生创新创业训练计划（国家级/省级/校级大创）、高校本科生科研立项、“挑战杯”课外学术科技作品竞赛、工程实训与体育科技交叉专项  
> **当前技术底座版本**：`HW v0.1.0` + `SW v0.1.0`（一期硬件工程、中控仿真平台与 ESP32-S3 双版本固件均已建成并通过 20/20 项自动化测试）

---

## 一、项目基本信息与摘要

### 1.1 项目概况表

| 项目属性 | 内容 |
| :--- | :--- |
| **项目中文名** | BadEject：面向校园羽毛球部活的开源低成本智能发球机与多模态生物力学闭环训练系统 |
| **学科交叉领域** | 体育工程 / 嵌入式机电一体化 / 运动生物力学 / 边缘计算机视觉与人工智能 |
| **研发周期** | 12 个月（第 1–4 月一期样机标定与四端闭环验证；第 5–9 月校园部活对照实验与二期旧球防卡/算力升级；第 10–12 月开源发布、论文与软著结题） |
| **预算分级** | **一期纯自研验证样机**：¥677–927（严格 ≤ ¥1,000，已形成完整淘宝 BOM 与嘉立创贴片清单）；<br>**立项申报总预算（含二期升级与部活实验）**：¥5,000 |
| **四端生态定位** | 作为总课题的**唯一物理执行端（Cyber-Physical Actuator）**：将 `RallyPaw`（视觉动作/球路分析）、`BadStep`（足底压力与启动步）、`BadArm`（前臂 sEMG 肌电与 IMU 挥拍）的感知诊断结果转化为毫秒级同步的实体发球干预 |

### 1.2 中文摘要

高校羽毛球社团（校园部活）与业余进阶群体长期面临“高水平多球喂球人稀缺、商用智能发球机售价高昂（¥3,500–10,000+）且封闭不可编程、传统发球机开环盲喂无法实现动作纠错与球路自适应”的突出矛盾。同时，近年来体育人工智能领域虽涌现了 TrackNetV2/V3、MonoTrack、ShuttleNet 等高精度视觉追踪与战术预测模型，但普遍停留于离线转播视频复盘，缺乏低成本物理执行端及实时运动生物力学反馈闭环。

针对上述痛点与学术空白，本项目研制了一套**总成本控制在 ¥1,000 以内（一期 BOM ¥677–927）、完全开源可复现的智能羽毛球发球与四端协同训练系统——BadEject**。系统在硬件层采用双 2212 无刷摩擦轮、双轴金属齿舵机配合 `608ZZ` 副轴承卸载结构、极简双叉擒纵分球筒及嘉立创经济型单面 SMT `ESP32-S3` 通用载板，并内建物理 12V 急停继电器、全封闭轮罩、1.5 s 心跳看门狗等多重硬性安全机制，同时在电路与 3D 结构中预留二期旧球主动防卡（偏心剥离 + 红外对射过球检测）与人体近距急停（DNP）接口；在算法与协议层，系统向后兼容团队既有 `BadBus v1` 协议（`±1.5 ms` 四时间戳对表），建立基于二次空气阻力（$L_\text{drag} = 4.60\,\text{m}$）的 RK4 三维弹道反演与 9 宫格查表（LUT）标定模型，并设计全离线双模 AI 训练引擎——**Mode B（数据驱动纠错处方）**与**Mode C（实时运动外推 + `PREPARE`/`FIRE` 两阶段前馈预偏）**。通过整合发球机、足底压力鞋垫（`BadStep`）、前臂肌电手环（`BadArm`）与手机视觉（`RallyPaw`），系统首次在百元级开源硬件平台上实现了“**发球触发 ($t_\text{fire}$) → 分腿启动 ($t_\text{split}$) → 击球鞭打 ($t_\text{stroke}$) → AI 处方更新**”的毫秒级完整因果训练闭环。本项目旨在为高校体育社团提供可复制的低成本智慧训练装备，并为开放式羽毛球多模态运动生物力学研究提供高质量同步数据集。

**关键词**：羽毛球发球机；运动生物力学；四端闭环训练；RK4 空气阻力弹道；多模态同步（`BadBus`）；表面肌电（sEMG）；足底压力；边缘视觉

### 1.3 Abstract

University badminton clubs and amateur learners routinely suffer from a scarcity of skilled multi-shuttle feeders, prohibitive commercial launcher prices (RMB 3,500–10,000+) with closed proprietary controllers, and open-loop fixed-pattern drills that fail to correct biomechanical flaws. Meanwhile, recent advances in badminton computer vision and tactical forecasting (e.g., TrackNetV2/V3, MonoTrack, ShuttleNet) remain largely confined to offline broadcast video analytics without a low-cost cyber-physical actuator or real-time wearable biomechanical feedback.

To bridge this gap, this project develops **BadEject**, an open-source, reproducible intelligent badminton shuttlecock launcher targeting an ultra-low Phase-1 BOM cost under RMB 1,000 (RMB 677–927). Its hardware architecture combines counter-rotating 2212 brushless friction wheels, dual-axis high-torque servos with `608ZZ` load-sharing bearings, an escapement gravity feeder, and a single-sided SMT `ESP32-S3` carrier PCB featuring hardware-level safety interlocks (12V physical E-stop relay, enclosed wheel shroud, and 1.5 s heartbeat watchdog) alongside DNP expansion ports for Phase-2 worn-shuttle anti-jam and ultrasonic proximity sensing. On the software side, BadEject extends the team's `BadBus v1` protocol (`±1.5 ms` NTP-style clock sync), implements a quadratic-drag ($L_\text{drag} = 4.60\,\text{m}$) 3D RK4 inverse ballistics solver with 9-zone LUT calibration, and provides a fully offline dual-mode AI planner: **Mode B** (data-driven corrective drills fusing vision, plantar pressure, and sEMG diagnostics) and **Mode C** (real-time pose extrapolation with two-stage `PREPARE`/`FIRE` gimbal pre-slewing). By integrating `BadEject` with `BadStep`, `BadArm`, and `RallyPaw`, the system establishes a millisecond-synchronized causal closed loop ($t_\text{fire} \rightarrow t_\text{split} \rightarrow t_\text{stroke}$) suitable for university club training and reproducible sports biomechanics research.

**Keywords**: Badminton shuttlecock launcher; Sports biomechanics; Closed-loop training; RK4 aerodynamic ballistics; Multimodal synchronization; sEMG; Plantar pressure

---

## 二、立项背景与校园部活核心痛点

羽毛球是高校普及率最高的挥拍隔网对抗运动之一。Phomsoupha & Laffaye (2015) 在 *Sports Medicine* 的系统综述中指出，现代羽毛球比赛呈现高强度间歇对抗、极短反应窗口与高频变向跨步特征，高水平技战术的养成高度依赖**大球量、多点位、节奏可控的“多球训练”（Multi-shuttle training）**以及**及时的动作反馈纠错**。

然而，在高校羽毛球社团（校园部活）与普通大学生训练场景中，存在以下四大结构性痛点：

1. **高质量人工多球喂球严重稀缺**：稳定、连续、落点精准地喂出高远、吊球、平抽与网前搓放组合球，需要高水平老队员或专职教练长期配合；校园部活普遍处于“老带新”人力紧缺状态，新手难以获得系统性高密度重复训练。
2. **商用发球机成本高昂且软件封闭**：市面具备双轴可编程落点的商用羽毛球发球机售价普遍在 **¥3,500–10,000+**，超出高校社团年度经费与学生团队承受能力；而千元以下的低价发球机多为单点弹簧/定速机械结构，无法控制多点球路，且商用设备普遍封闭协议，无法接入视觉算法或可穿戴传感器。
3. **传统发球机“开环盲喂”，无法与动作纠错联动**：现有发球机仅按预设固定序列或纯随机模式发球，既“看不见”球员是否完成回位、挥拍架拍是否塌肘，也“感知不到”球员是否出现握拍过紧（前臂共收缩僵硬）、站桩重心偏后（后跟压力过大）或肌肉疲劳，容易在错误动作模式下不断强化错误动力定型，甚至增加膝踝劳损风险。
4. **动作诊断碎片化，缺乏统一因果时间轴**：社团训练中即便使用手机录像复盘或单独佩戴运动手环，发球时刻、启动步响应时刻与击球发力时刻彼此割裂，难以定量评估“某次喂球策略调整后，球员启动反应加快了多少毫秒、动作指标改善了多少”。

在此背景下，团队前期已初步构建了步法鞋垫 **`BadStep`**、前臂肌电与挥拍手环 **`BadArm`** 及端侧手机视觉分析 **`RallyPaw`**。**BadEject** 作为该生态的“物理执行闭环”，将彻底打通“感知 → 诊断 → 预测 → 实体喂球干预 → 效果验证”的完整链路。

---

## 三、国内外研究现状与系统文献综述（Literature Review）

围绕本项目涉及的四个关键交叉方向——**① 羽毛球气动特性与弹道建模、② 自动羽毛球发球机与视觉控制装置、③ 羽毛球下肢步法与上肢肌电生物力学、④ 计算机视觉追踪与 AI 战术预测**，课题组系统检索并梳理了国际代表性同行评审文献如下：

### 3.1 羽毛球气动特性与非线性弹道建模

与网球、乒乓球等马格努斯（Magnus）效应显著的球体不同，羽毛球是一种由高密度软木球头与轻质多孔羽裙构成的典型**钝体高阻力气动飞行器**。

- **Chen, Pan, & Chen (2009)** 在 *Journal of Sports Science and Medicine* 中结合高速实验观测与气动阻力方程，系统建模并验证了羽毛球飞行轨迹对速度平方阻力的强敏感性，为早期羽毛球发球机落点预测奠定了流体力学模型基础。
- **Cohen, Darbois Texier, Quéré, & Clanet (2015)** 在 *New Journal of Physics* 发表的经典研究《*The physics of badminton*》定量揭示了羽毛球的双重物理特性：一方面，羽毛球具有极短的特征阻力长度（$L_\text{drag} \approx 4.6\,\text{m}$）与极低的终端下落速度（约 $6.7\,\text{m/s}$），导致其飞行轨迹严重偏离真空抛物线，后段呈陡峭近垂直坠落；另一方面，球头与羽裙的质心—压力中心偏置使其具备极强的静态与动态气动稳定性，击球后约 $0.08\,\text{s}$ 完成翻转（flip）并在约 $0.16\,\text{s}$ 内阻尼收敛稳定。
- **Clanet (2015)** 在 *Annual Review of Fluid Mechanics* 的综述《*Sports ballistics*》中进一步将羽毛球归类为“阻力主导型运动弹道”的极端代表，指出其射程随初速呈对数饱和增长特性——这意味着**仅靠无限提高电机转速来弥补远距离发射的能量衰减效率极低**。

> **对本项目的直接工程启示**：上述空气动力学规律直接决定了 `BadEject` 的两项核心架构决策：① **采用 RK4 二次空气阻力三维数值积分（$L_\text{drag} = 4.60\,\text{m}$）配合 9 宫格实机查表（LUT）**，替代误差巨大的简谐抛物线近似；② **将一期低成本发球机部署于对场发球线附近（距网 1.8–2.2 m）而非对场底线**，在保持 `¥700–950` 级轻量 2212 无刷动力的前提下，依然能以 `10–32 m/s` 初速完整覆盖对面全半场网前、中场与后场高远球路。

### 3.2 自动羽毛球发球机机械结构与视觉控制研究

围绕自动化羽毛球喂球装备，国内外工程与机器人领域主要沿“发射机构优化”与“视觉感知控球”两条主线演进：

- **发射机构演进（击打式 vs 对转双摩擦轮）**：早期研究如 **Yousif & Yeh (2011)** 探索了基于机械臂/冲击击打机构的羽毛球训练机，虽可模拟击球瞬间，但结构冲击大、球速调节非线性强且机构体积庞大；后续研究普遍转向**对转双摩擦轮（Counter-rotating dual friction wheels）**构型。**Aslam et al. (2019)** 论证了面向低成本羽毛球训练的双轮推进结构优化方案；**De Alwis et al. (2020)** 在 IEEE ICCRE 会议上设计了可复现真实多类球路的双轮多轴羽毛球喂球机，验证了通过调节轮速与双轴倾角复现平抽、吊球、高远球的可行性，但同时也指出**连续分球与防止羽裙卡滞的供球机构复杂度高、整机成本与可靠性仍是瓶颈**。
- **视觉引导智能发球机**：近年研究开始引入摄像头与姿态估计实现“智能发球”。**Jiang et al. (2024)** 在 *Machines* (MDPI) 上提出了一种基于视觉感知与多模态控制的智能羽毛球发球装置，采用 STM32F103C8T6 控制器、橡胶拨片分球、带防护罩的双摩擦轮，并利用改进 BlazePose 识别人体姿态触发不同发球模式，体现了发球机由纯机械定时向“视觉感知—交互控球”演进的趋势。

> **现有发球机研究的关键局限**：尽管上述设备迈出了“视觉+发球机”的第一步，但仍停留在**孤立单机与姿态/位置浅层映射**层面：其一，缺少物理气动弹道逆向求解与云台转向延迟前馈补偿；其二，完全未接入下肢足底力学或上肢表面肌电等内部运动生物力学信号，无法判断球员是“动作正确但步法慢”还是“握拍僵硬/重心错误”；其三，缺少面向校园社团的开源硬件、低成本复现文档与严格软硬件联锁安全规范。

### 3.3 羽毛球下肢步法与上肢挥拍运动生物力学

羽毛球动作纠错并非主观经验问题，其背后有明确的定量生物力学判据支撑：

- **下肢跨步冲击与分腿启动步（Split-step）**：**Kuntze, Mansfield, & Sellers (2010)** 在 *Journal of Sports Sciences* 中率先系统分析了羽毛球常见跨步（lunge）的关节运动学与地面反作用力（GRF）特征；**Lam, Wong, & Lee (2020)** 在 *PeerJ* 的系统范围综述中指出，羽毛球高频急停跨步使下肢承受显著的垂直与水平冲击载荷，不合理的着地足底压力分布与下肢疲劳是膝踝慢性损伤的重要诱因；近期 **Wang et al. (2024)** 在 *Bioengineering* (MDPI) 上基于 VICON 光学动捕与 Kistler 测力台（$n=18$）量化证实，规范的**分腿启动步（split-step）**能显著改善前场跨步时的髋/膝/踝关节运动学与初始地面反作用力加载率。
- **上肢前臂肌电（sEMG）与放松—鞭打时序**：**Sakurai & Ohtsuki (2000)** 在 *Journal of Sports Sciences* 的里程碑研究中对比了高水平与初级选手杀球时的上肢肌电活动，发现高水平选手在击球前具备高度一致的远端肌群激活时序，并在击球后迅速放松桡侧腕屈肌与肱三头肌；而新手普遍表现为**长时间的拮抗肌共收缩（握拍过紧/发力僵硬）**，导致鞭打效率低下且易引发前臂劳损。

> **对本项目的直接科学依据**：上述生物力学实证直接确立了 `BadEject` 融合 `BadStep` 与 `BadArm` 的核心诊断指标与闭环干预阈值——例如通过 `t_fire → t_split` 量化分腿启动反应时、通过后跟承重占比识别“站桩重心偏后”、通过前臂共收缩僵硬指数（`CCI ≥ 0.50`）与中值频率疲劳下降（`MDF drop ≥ 15%`）自动触发降速纠错喂球或疲劳保护。

### 3.4 计算机视觉追踪、单目三维重建与 AI 战术预测

过去五年，羽毛球计算机视觉与体育 AI 取得了突破性进展：

- **高速小球追踪**：针对羽毛球体积小、运动模糊严重及背景遮挡难题，**Sun et al. (2020)** 在 IEEE ICPAI 提出了基于 U-Net 多帧热图回归的 **TrackNetV2**，在保持 31.84 FPS 实时性的同时大幅提升了小球检出率；**Chen & Wang (2023)** 在 ACM MMAsia 提出 **TrackNetV3**，引入背景估计、混合数据增强与轨迹修复（trajectory rectification），将羽毛球追踪精度从 87.72% 提升至 **97.51%**。
- **物理引导单目三维重建**：**Liu & Wang (2022)** 在 IEEE/CVF CVPRW 提出 **MonoTrack**，将单目视觉检测与羽毛球二次空气阻力飞行方程耦合，仅凭普通单视角视频即可重建三维飞行轨迹与落点——这与本团队 `RallyPaw` 的端侧单目球路分析及 `BadEject` 的逆向 RK4 弹道模型在数学物理层高度同源。
- **AI 球路与战术预测**：**Wang, Shuai, Chang, & Peng (2022)** 在 AAAI-22 提出 **ShuttleNet**，融合回合进展与球员风格实现位置感知的下一拍球路预测；**Wang, Huang, Ik, & Peng (2023)** 在 ACM SIGKDD 2023 发布大规模人工标注单打战术数据集 **ShuttleSet**，推动了以 CoachAI 为代表的羽毛球战术分析生态。

### 3.5 国内外研究对比与三大研究空白（Research Gaps）

| 对比维度 | 传统商用双轴发球机 | 学术视觉发球机<br>(De Alwis 2020; Jiang et al. 2024) | 视觉/AI 战术分析<br>(TrackNetV3; MonoTrack; ShuttleNet) | 实验室生物力学系统<br>(VICON + 测力台 + 医用 EMG) | **本项目 BadEject 四端生态** |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **硬件成本** | ¥3,500–10,000+ | 约 ¥2,000–5,000（未开源） | 仅软件（多依赖 GPU 服务器） | ¥300,000+ | **一期 ¥677–927（全开源）** |
| **物理弹道逆解** | 经验查表，无开源模型 | 经验映射，无 RK4 气动反演 | 正向轨迹拟合（无执行端） | 无执行端 | **RK4 气动逆解 + 9 宫格 LUT** |
| **视觉动作/球路融合** | ❌ 无 | ⚠️ 姿态触发模式切换 | ✅ 高精度（离线/单向） | ✅ 光学动捕（不可便携） | **✅ 离线导入 + 实时位姿前馈** |
| **穿戴生物力学闭环** | ❌ 无 | ❌ 无 | ❌ 无 | ✅ 仅离线采集评估 | **✅ `BadStep` + `BadArm` 毫秒同步** |
| **校园部活可复现性** | 低（价格门槛高） | 低（无 PCB/STL/固件开源） | 中（无现场喂球闭环） | 极低（需专业实验室） | **极高（KiCad/STL/固件/Web 全开源）** |

综合文献综述，当前领域明确存在 **三大研究空白（Research Gaps）**：

1. **Gap 1｜物理发球装备与人体动力链生物力学反馈割裂**：现有智能发球机（如 Jiang et al., 2024）只关注发球机自身机械控制或简单视觉手势触发，缺乏对下肢足底压力（`BadStep`）和上肢肌电（`BadArm`）的同步感知，无法形成“以内部生理/力学指标驱动外部球路纠错”的闭环。
2. **Gap 2｜前沿羽毛球视觉与 AI 预测模型缺乏低成本物理执行端**：TrackNetV2/V3、MonoTrack、ShuttleNet/ShuttleSet 等工作将羽毛球视觉与战术建模推向极高水平，却止步于离线比赛分析，未能反哺普通校园训练者的现场多球喂球与“预判—前馈预偏”动态调动。
3. **Gap 3｜低成本开源硬件安全体系与同步实验基准缺失**：高校社团与中小型课题组缺乏一套成本控制在千元级、软硬件完全开源、满足电气与机械硬安全红线，并能直接输出毫秒级对齐多模态科研数据集（HDF5/JSONL）的开放实验平台。

---

## 四、研究目标、核心技术路线与创新点

### 4.1 研究目标

1. **低成本开源机电本体目标**：在 **≤ ¥1,000** 一期硬约束下（实测 BOM ¥677–927），完成具备双轴控点（Pitch `-5°..+45°`、Yaw `-32°..+32°`）、`10–32 m/s` 宽速域、硬安全联锁与二期防卡预留的实体发球机样机。
2. **高精度气动弹道与前馈控点目标**：实现 RK4 二次空气阻力三维逆解 + 9 宫格实机 LUT 标定，球场实测九宫格落点有效命中率 **≥ 80%**（单次目标区半径 `±0.45 m` 内），并通过 `PREPARE`/`FIRE` 两阶段前馈显著降低云台转向等待延迟。
3. **四端毫秒级同步与双模离线 AI 目标**：依托 `BadBus v1` 协议实现发球机与 `BadStep`/`BadArm`/`RallyPaw` 时钟同步误差 **≤ ±2 ms**，全离线稳定运行 Mode A（脚本/标定）、Mode B（多端诊断纠错套餐）、Mode C（实时预判调动与语音纠错）。
4. **校园部活实证研究目标**：在高校羽毛球社团开展 6–12 人受控前后测对照实验，定量验证四端闭环训练对分腿启动反应时、动作规范率及肌电放松控制的提升效果，形成开源多模态科研数据集。

### 4.2 总体四端闭环系统架构

```mermaid
flowchart LR
    subgraph SENSING["感知与分析层（体育馆全离线运行）"]
        RP["RallyPaw 手机视觉<br/>动作骨架 + 落点九宫格"]
        BS["BadStep 压力鞋垫<br/>足底分区 + 分腿启动 t_split"]
        BA["BadArm 肌电手环<br/>4ch sEMG CCI/MDF + 挥拍 t_stroke"]
    end

    subgraph HUB["BadEject 聚合中控（Python FastAPI + 局域网 Web）"]
        BUS["BadBus v1 异步 UDP 引擎<br/>四时间戳对表 ±1.5 ms"]
        AI["双模离线 AI 引擎<br/>Mode B 处方 / Mode C 前馈预判"]
        BAL["RK4 气动弹道反演器<br/>L_drag=4.60 m + 9 宫格 LUT"]
        REC["HDF5 / JSONL 多模态录制器<br/>t_fire -> t_split -> t_stroke"]
    end

    subgraph ACTUATOR["BadEject 物理执行层（ESP32-S3 + 载板 + 双轮云台）"]
        MCU["ESP32-S3 固件状态机<br/>1.5 s 看门狗 + 软限速围栏"]
        SAFE["硬件安全联锁<br/>12V 物理急停继电器 + 全封闭罩"]
        MECH["双 2212 无刷摩擦轮<br/>双轴舵机 + 擒纵分球筒"]
    end

    RP -->|"shot_analytics.json / 实时位姿"| AI
    BS -->|"UDP BadBus 0x01/0x20"| BUS
    BA -->|"UDP BadBus 0x01/0x21"| BUS
    BUS --> REC
    BUS --> AI
    AI --> BAL
    BAL -->|"0x31 PREPARE 预偏 / 0x32 FIRE 击发"| BUS
    BUS <-->|"UDP <= 250 B"| MCU
    MCU --> SAFE --> MECH
    MECH -.->|"实球落点与节奏刺激"| SENSING
```

### 4.3 核心技术路线与关键创新点

#### 创新点 1：千元级开源机电架构 + “硬件前置”五重安全与二期零改板预留
- **商用改装 vs 纯自研成本突破**：如 [`docs/02_bom_and_mechanical_guide.md`](02_bom_and_mechanical_guide.md) 核算，商用双轴可编程机加装改装需 **¥3,800–8,300**，且破坏保修、协议封闭；本方案采用双 2212 1400KV 无刷电机 + 双 30A 电调 + `Ø68 mm` 高弹 EVA 包胶轮（咽喉净距 `24 mm` 黄金压缩量）+ 25–35 kg·cm 金属齿舵机配合 `608ZZ` 副轴承卸载 + 嘉立创单面经济型 SMT 载板（`86.0 × 62.0 mm`），将一期整机成本压至 **¥677–927**。
- **五重硬性安全红线**：① 12V 主电源干路串联 22 mm 红帽物理急停开关 + 40A 继电器（`J_ESTOP` 同步回采）；② 全封闭 PETG 3D 打印转轮防护罩与正面亚克力防回球护板；③ 全 PWM 通道 `330 Ω + 10 kΩ` 上电下拉防误转；④ `SS34` 肖特基隔离舵机电源防 MCU 掉电重启；⑤ 固件层 1.5 s 心跳看门狗 + 2.0 s 声光解锁倒计时 + 40%–100% 新手软限速围栏。
- **一期极简与二期抗卡球无痛演进**：一期以单颗 `MG996R` 驱动双叉擒纵机构实现 20–30 球快速落地；同时在载板预留 4 组 DNP 接口（`J_AUX_FEED`、`J_PHOTO`、`J_PROX`、`J_OLED`）并在发射膛 STL 预留 `Ø5 mm` 对射光电孔，二期经费到位后无需重打 PCB 即可直接升级“偏心硅胶剥离拨轮 + 红外过球确认 + 自动反转清卡”旧球防卡闭环。

#### 创新点 2：物理同源的 RK4 二次阻力逆向弹道与 9 宫格 LUT 实机标定
基于 Cohen et al. (2015) 与 `RallyPaw` MonoTrack 同源的二次空气阻力动力学方程：

$$\frac{d\mathbf{p}}{dt} = \mathbf{v}, \qquad \frac{d\mathbf{v}}{dt} = (0, 0, -g) - \frac{\|\mathbf{v}\|}{L_\text{drag}}\mathbf{v}, \qquad L_\text{drag} = 4.60\,\text{m}$$

系统通过两级粗/精网格数值反演求得兼顾**过网净高 $\ge 0.06\,\text{m}$**、球种弧线风格与目标落点误差最小的 $(v_0, \theta_\text{pitch}, \psi_\text{yaw})$，并叠加摩擦轮滑移映射 $v_0 = \eta \pi D \cdot \text{RPM}/60$ 与 `Z1–Z9` 九宫格实机偏置查找表（`CalibrationLUT`），有效吸收不同批次羽毛球球速（76/77/78 速）、海拔湿度与包胶磨损带来的系统偏差。

#### 创新点 3：四端统一 `BadBus v1` 毫秒因果链与“两阶段前馈”全离线双模 AI
- **统一协议与毫秒因果链**：严格向后兼容 `BadArm` / `BadStep` 的 20 B `BadBus v1` 帧头与 NTP 式四时间戳对表（`±1.5 ms`），新增 `device_type=6` 与 `0x30–0x34` 发球控制/遥测/事件/急停包，完整记录每一拍的 `t_fire → t_split → t_stroke → landing_zone` 因果时间轴并支持 HDF5/JSONL 导出。
- **双模可插拔离线 AI（`AIPlannerProvider`）**：
  - **Mode B（数据驱动纠错处方）**：融合 `RallyPaw`（肘角/击球高度/架拍/落点短板）、`BadStep`（后跟压占比 `>45%`、启动延迟 `>360 ms`、外翻风险）与 `BadArm`（`CCI ≥ 0.50` 握拍僵硬、`MDF drop ≥ 15%` 肌肉疲劳），自动输出靶向纠错多球处方与实时语音提示，并在疲劳阈值触发时自动下调软限速实现过载保护；
  - **Mode C（实时动作预判 + 两阶段前馈）**：针对低成本舵机 `150–350 ms` 转向延迟，基于实时站位与速度矢量进行 `0.45 s` 前向外推，提供 **反回位调动（`anti_recovery`）**、**弱点打击（`weakness_attack`）**、**动作纠错喂球（`corrective_feed`）** 三种策略，在拍间提前下发 `0x31 PREPARE` 预偏云台并预热双轮，到达击发点即时下发 `0x32 FIRE`，将体感发球响应延迟压缩一半以上。

---

## 五、已有研究基础与阶段性成果（立项可行性支撑）

与仅停留在概念阶段的立项申请不同，课题组目前已完成 **Step 0、Step 1A、Step 1B、Step 1C** 四个阶段的完整软硬件工程研发与自动化验证，具备极高的落地确定性：

| 已有成果模块 | 具体交付物与技术指标 | 仓库证据路径 |
| :--- | :--- | :--- |
| **硬件载板设计<br>(`HW v0.1.0`)** | `86.0 × 62.0 mm` 2 层 FR4 嘉立创经济型单面 SMT 载板（47 封装 / 40 Top 贴片 / 7 颗二期 DNP 预留），自动化检验 **0 丝印/器件重叠、100% 29 路网络 LVS 一致、铜皮间距 ≥ 0.14 mm** | [`hardware/carrier_pcb_phase1/`](../hardware/carrier_pcb_phase1/README.md)<br>[`bom_jlcpcb.csv`](../hardware/carrier_pcb_phase1/bom_jlcpcb.csv) · [`cpl_jlcpcb.csv`](../hardware/carrier_pcb_phase1/cpl_jlcpcb.csv) |
| **3D 打印结构件<br>(`HW v0.1.0`)** | 4 份 OpenSCAD 参数化源码与水密流形 STL（双轮毂、全封闭发射膛+光电孔、擒纵分球座、双轴 `608ZZ` 云台），自动化检验 **0 开放边、0 非流形边** | [`hardware/mechanical/badeject_mech.scad`](../hardware/mechanical/badeject_mech.scad)<br>[`hardware/mechanical/README.md`](../hardware/mechanical/README.md) |
| **中控仿真与双模 AI<br>(`SW v0.1.0`)** | 纯标准库 + FastAPI/Uvicorn 聚合后端（零 `numpy`/`h5py` 硬依赖）、RK4 弹道引擎、Mode A/B/C 离线 AI、四端本地 UDP 联合仿真器、零构建手机/PC 响应式 Web 控制台（实机浏览器端到端验收通过） | [`backend/app.py`](../backend/app.py) · [`backend/ballistics.py`](../backend/ballistics.py) · [`backend/ai_engine.py`](../backend/ai_engine.py) · [`backend/static/`](../backend/static/index.html) |
| **ESP32-S3 双版本固件<br>(`SW v0.1.0`)** | PlatformIO 工程 + 字节级完全一致的 Arduino IDE 零门槛版，支持 `MODE 0/1/2` 与二期 DNP 宏开关，内建 1.5 s 看门狗、物理急停与四级安全上电流程 | [`firmware/ejector_esp32s3/`](../firmware/ejector_esp32s3/platformio.ini)<br>[`docs/05_firmware_bringup_and_calibration.md`](05_firmware_bringup_and_calibration.md) |
| **跨语言自动化验证** | **20/20 项单元测试全绿**：含 Python/C++17 (`g++ -Wall -Wextra -Werror`) 字节级协议互操作校验、PCB 引脚一致性校验、STL 流形校验、1.5 s 看门狗与急停联锁实时回归测试 | [`tests/`](../tests/) |
| **前期生态基础** | 同课题组已拥有 [`BadStep`](https://github.com/SFWWWW/BadStep)、[`BadArm`](https://github.com/SFWWWW/BadArm)（含嘉立创四层模拟前端载板与科研设计文档）及 [`RallyPaw`](https://github.com/SFWWWW/RallyPaw) 端侧视觉分析器 | 共享 `BadBus v1` 协议与九宫格编码标准 |

---

## 六、校园部活验证实验设计（Step 1D 可执行科研方案）

项目立项后，将在本校标准室内羽毛球馆分两阶段开展严谨的工程标定与运动科学对照实验：

### 6.1 实验一：机电安全、弹道精度与通信同步台架/球场验证
- **安全与看门狗测试**：按 [`docs/05_firmware_bringup_and_calibration.md`](05_firmware_bringup_and_calibration.md) 执行 Level 1–4 渐进上电，测试物理急停断电响应（目标 `< 30 ms`）、拔网线/断 Wi-Fi 后 1.5 s 看门狗自动停轮成功率（目标 `100%`，连续 20 次无失效）。
- **9 宫格落点重复精度测试**：将样机置于对场距网 `2.00 m` 处，依次对 `Z1–Z9` 九个区域各连续发射 20 颗标准 77 速羽毛球（共 180 球），使用高速手机录像 + 地标标尺测量实际落点均值偏差（MAE）与散布半径（CEP），对比“无 LUT 理论 RK4”与“9 宫格 LUT 标定后”的命中率提升。
- **四端时钟与前馈延迟测试**：同时接入 `BadEject`、`BadStep`、`BadArm` 节点，连续采集 10 分钟评估 `BadBus v1` 四时间戳漂移误差（目标 `≤ ±2.0 ms`），并对比 `Mode C` 启用 `PREPARE` 预偏前后的单拍响应延迟降幅。

### 6.2 实验二：校园部活多模态生物力学分组对照训练实验
- **受试者招募**：在本校羽毛球社团招募 **12 名健康大学生志愿者**（签署知情同意书，近 6 个月无急性膝/踝/肩肘损伤），按运动水平与随机分配构建以下对照：
  - **横向基线对比**：初学者组（球龄 < 1 年，$n=6$） vs 校队/进阶组（球龄 ≥ 3 年，$n=6$），验证四端系统对不同水平运动员在分腿反应时、后跟压占比与前臂 `CCI` 指标上的区分效度；
  - **纵向干预对照（4 周，每周 2 次，每次 30 min）**：将初学者/进阶者配对随机分为 **对照组（传统开环固定序列喂球，$n=6$）** 与 **实验组（BadEject Mode B/C + 四端生物力学语音纠错闭环，$n=6$）**。
- **核心量化评估指标**：

| 维度 | 数据来源 | 定量指标 | 预期统计验证假设 |
| :--- | :--- | :--- | :--- |
| **步法启动与负荷** | `BadEject` × `BadStep` | 分腿启动反应时 $\Delta t_\text{split} = t_\text{split} - t_\text{fire}$ (ms)；前掌/后跟压力比；着地冲击峰值 | 实验组 $\Delta t_\text{split}$ 显著缩短，后跟偏重比例下降 |
| **上肢肌电放松控制** | `BadArm` (4-ch sEMG + IMU) | 拮抗肌共收缩僵硬指数 `CCI`；内旋鞭打峰值角速度 (°/s)；疲劳段 `MDF` 衰减斜率 | 实验组 `CCI` 显著降低（减少死握拍），鞭打角速度提升 |
| **动作形态与球路质量** | `RallyPaw`（端侧视觉） | 击球点高度、架拍肘角达标率、回球落点九宫格命中率与步法直达率 | 实验组动作达标率与薄弱区回球稳定性优于对照组 |
| **主观体验与安全** | 训练问卷 + 系统日志 | NASA-TLX 认知负荷评分、主观动作理解度（5 级 Likert）、有效安全事件数（目标 0 伤害） | 实验组具备更高训练投入度与零安全事故 |

- **统计分析方法**：采用 Shapiro–Wilk 检验正态性；组内前后测采用**配对样本 $t$ 检验**（非正态采用 **Wilcoxon 符号秩检验**）；组间差值采用**独立样本 $t$ 检验 / Mann–Whitney $U$ 检验**（显著性水平 $\alpha = 0.05$，同时报告 Cohen's $d$ 效应量）。

---

## 七、分阶段进度安排与经费预算表

### 7.1 12 个月研发与实施计划

| 阶段 | 时间周期 | 核心任务与里程碑交付物 |
| :--- | :---: | :--- |
| **阶段一：一期样机装配与场馆标定** | 第 1–3 月 | 嘉立创打板贴片 `badeject_carrier_v1` + PETG 结构件打印组装；完成 Level 1–4 安全验收与 9 宫格 LUT 实机落点标定，输出台架精度报告 |
| **阶段二：四端联调与闭环打通（Step 1D）** | 第 4–6 月 | 联调 `BadEject` × `BadStep` × `BadArm` × `RallyPaw` 毫秒级对表与 Mode B/C 实时调动；完成 12 人预实验与 HDF5 录制管线压测 |
| **阶段三：部活对照实验与二期升级** | 第 7–9 月 | 开展 4 周校园部活分组对照实验；利用一期预留 DNP 接口完成**二期旧球主动防卡套件（剥离拨轮 + 红外对射过球）**与**便携锂电/大球仓**升级，支持社团多人队列轮换 |
| **阶段四：数据分析、开源发布与结题** | 第 10–12 月 | 完成统计分析与消融评估；公开发布脱敏多模态羽毛球训练数据集与完整软硬件开源包；完成论文投稿、软件著作权登记与项目结题答辩 |

### 7.2 经费预算表（双档透明列支）

#### A. 一期最小可复现样机实支预算（≤ ¥1,000 硬约束，详见 [`docs/02_bom_and_mechanical_guide.md`](02_bom_and_mechanical_guide.md)）
- 机电动力总成（双 2212 无刷电机/30A 电调/包胶层/3 颗舵机/透明球筒）：**¥224–301**
- 电控供电与强制安全件（ESP32-S3/嘉立创单面 SMT 载板/12V 30A 电源/6V UBEC/物理急停继电器/保险线束）：**¥208–291**
- 机架、三脚架、PETG 耗材、防回球护板与 `608ZZ` 轴承：**¥195–265**
- 运费与损耗预备金：**¥50–70**
- **一期整机合计：¥677–927**（满足高校社团和本科生团队零资助也能自研启动）。

#### B. 大学生科研立项 / 大创申报建议总预算（¥5,000 档，覆盖一期复刻 + 二期升级 + 科研实验）

| 预算科目 | 明细内容 | 预算金额（¥） | 占比 |
| :--- | :--- | :---: | :---: |
| **1. 一期双样机与核心备件** | 主验证机（¥900）+ 备件/易损件（备用 2212 电机、30A 电调、25 kg 舵机、摩擦轮 EVA 胶带、30A 保险与载板复打） | 1,450 | 29% |
| **2. 二期旧球防卡与便携升级** | 偏心硅胶剥离辅助舵机/步进套件、红外对射光电管 + 超声波近距安全模块、100+ 球大容量球仓耗材、4S/12V 大容量磷酸铁锂便携电池与充电器 | 1,150 | 23% |
| **3. 边缘算力与网络联调设备** | 便携式 Wi-Fi 6 体育馆局域网路由器、三脚架与双机位手机高速拍摄支架、二期边缘算力板（RK3588 / Jetson Orin Nano 入门套件补贴） | 1,000 | 20% |
| **4. 球场实验耗材与受试者保障** | 标准 77 速羽毛球（标定用新球 + 防卡测试旧球共 15 筒）、地标网格贴纸、医用级 sEMG 一次性凝胶电极片与酒精消毒耗材 | 800 | 16% |
| **5. 论文版面/软著/竞赛材料费** | 学术会议注册或期刊审稿辅助、软件著作权代理/材料打印、展板海报与答辩耗材 | 600 | 12% |
| **申报总计** | — | **5,000** | **100%** |

---

## 八、预期成果、风险评估与安全伦理保障

### 8.1 预期成果清单
1. **实物装备**：开源可复现 `BadEject` 智能羽毛球发球机样机 1–2 台（含一期极简版与二期防卡便携版），长期服务本校羽毛球社团日常训练。
2. **开源软硬件与标准数据集**：在 GitHub 开源全套 KiCad PCB/BOM/CPL、OpenSCAD/STL 结构、ESP32-S3 双版本固件、FastAPI 聚合中控与 Web 控制台；发布首批脱敏的 **Badminton Multimodal Closed-Loop Dataset（`BadEject × BadStep × BadArm × RallyPaw` 同步 HDF5/JSONL 数据集）**。
3. **知识产权与学术产出**：申请软件著作权 **1–2 项**（《BadEject 智能羽毛球弹道解算与多端协同训练中控系统》等）、实用新型专利 **1 项**（针对低成本双叉擒纵与旧球主动防卡机构），并撰写投稿 IEEE 体育工程/智能硬件国际会议或中文核心期刊论文 **1 篇**。

### 8.2 关键技术风险与应对预案

| 风险类型 | 具体表现 | 工程与实验应对措施 |
| :--- | :--- | :--- |
| **旧羽毛球炸毛卡球** | 羽裙互相勾连导致重力下料失败 | 一期严格使用状态良好的新球/尼龙球验证算法与闭环；载板与 3D 发射膛已预留二期 `GPIO11` 光电与 `GPIO12` 剥离舵机接口，二期上线主动剥离+反转清卡闭环 |
| **高速出球与机电安全** | 无刷摩擦轮夹伤手指或误击近距人员 | 硬性落实“物理 12V 蘑菇头急停 + 全封闭轮罩 + 1.5 s 断网看门狗 + 2 s 声光倒计时 + 新手软限速”，实验现场发球机前方 2 m 划定安全警戒线并配置正面防回球亚克力护板 |
| **体育馆弱网与延迟抖动** | 公共 Wi-Fi 丢包导致四端时钟漂移 | 采用独立便携路由器组建纯本地封闭局域网；中控与 AI 引擎 100% 离线确定性运行，不依赖任何云端外网 |
| **受试者运动疲劳与伦理** | 连续多球训练引发肌肉拉伤或数据隐私问题 | 纳入标准排除近期伤病者，全程签署知情同意书；`BadArm` 监测到 `MDF drop ≥ 15%` 自动降速休息；公开数据集严格匿名化处理，仅保留脱敏骨架与传感器时序 |

---

## 九、参考文献（References）

> 以下参考文献均对应本研究核心理论、机械控制、运动生物力学与体育视觉算法，按主题顺序以标准学术格式著录。

1. **Chen, L. M., Pan, Y. H., & Chen, Y. J. (2009).** A study of shuttlecock's trajectory in badminton. *Journal of Sports Science and Medicine*, 8(4), 657–662.
2. **Cohen, C., Darbois Texier, B., Quéré, D., & Clanet, C. (2015).** The physics of badminton. *New Journal of Physics*, 17(6), 063001. https://doi.org/10.1088/1367-2630/17/6/063001
3. **Clanet, C. (2015).** Sports ballistics. *Annual Review of Fluid Mechanics*, 47, 455–478.
4. **Phomsoupha, M., & Laffaye, G. (2015).** The science of badminton: Game characteristics, anthropometry, physiology, visual fitness and biomechanics. *Sports Medicine*, 45(4), 473–495. https://doi.org/10.1007/s40279-014-0287-2
5. **Yousif, B. F., & Yeh, K.-S. (2011).** Badminton training machine with impact mechanism. *Journal of Engineering Science and Technology (JESTEC)*, 6(1), 61–68.
6. **Aslam, M. U., Bashir, A., Draz, W. U., Raja, H. M. M., & Kamran. (2019).** Optimized shuttlecock propulsion machine to facilitate badminton training. *2019 International Conference on Electrical Engineering (ICEE)*.
7. **De Alwis, A. D., Dehikumbura, C., Konthawardana, M., Lalitharatne, T., & Dassanayake, V. (2020).** Design and development of a badminton shuttlecock feeding machine to reproduce actual badminton shots. *2020 5th International Conference on Control and Robotics Engineering (ICCRE)*, IEEE.
8. **Jiang, F., Lin, Y., Ming, R., Qin, C., Wu, Y., Liu, Y., & Luo, H. (2024).** Visual perception and multimodal control: A novel approach to designing an intelligent badminton serving device. *Machines*, 12(5), 331. https://www.mdpi.com/2075-1702/12/5/331
9. **Kuntze, G., Mansfield, N., & Sellers, W. (2010).** A biomechanical analysis of common lunge tasks in badminton. *Journal of Sports Sciences*, 28(2), 183–191.
10. **Lam, W.-K., Wong, D. W.-C., & Lee, W. C.-C. (2020).** Biomechanics of lower limb in badminton lunge: A systematic scoping review. *PeerJ*, 8, e10300. https://doi.org/10.7717/peerj.10300
11. **Wang, Y., et al. (2024).** Biomechanical effects of the badminton split-step on forecourt lunging footwork. *Bioengineering*, 11(5), 501. https://doi.org/10.3390/bioengineering11050501
12. **Sakurai, S., & Ohtsuki, T. (2000).** Muscle activity and accuracy of performance of the smash stroke in badminton with reference to skill and practice. *Journal of Sports Sciences*, 18(11), 901–914. https://doi.org/10.1080/026404100750017832
13. **Sun, N.-E., Lin, Y.-C., Chuang, S.-P., Hsu, T.-H., Yu, D.-R., Chung, H.-Y., & Ik, T.-U. (2020).** TrackNetV2: Efficient shuttlecock tracking network. *2020 International Conference on Pervasive Artificial Intelligence (ICPAI)*, IEEE, pp. 86–91. https://doi.org/10.1109/ICPAI51961.2020.00023
14. **Liu, P., & Wang, J.-H. (2022).** MonoTrack: Shuttle trajectory reconstruction from monocular badminton video. *2022 IEEE/CVF Conference on Computer Vision and Pattern Recognition Workshops (CVPRW)*, pp. 3512–3521. https://doi.org/10.1109/CVPRW56347.2022.00395
15. **Chen, Y.-J., & Wang, Y.-S. (2023).** TrackNetV3: Enhancing shuttlecock tracking with augmentations and trajectory rectification. *Proceedings of the 5th ACM International Conference on Multimedia in Asia (MMAsia '23)*.
16. **Wang, W.-Y., Shuai, H.-H., Chang, K.-S., & Peng, W.-C. (2022).** ShuttleNet: Position-aware fusion of rally progress and player styles for stroke forecasting in badminton. *Proceedings of the AAAI Conference on Artificial Intelligence (AAAI-22)*, pp. 4219–4227.
17. **Wang, W.-Y., Huang, Y.-C., Ik, T.-U., & Peng, W.-C. (2023).** ShuttleSet: A human-annotated stroke-level singles dataset for badminton tactical analysis. *Proceedings of the 29th ACM SIGKDD Conference on Knowledge Discovery and Data Mining (KDD '23)*.
