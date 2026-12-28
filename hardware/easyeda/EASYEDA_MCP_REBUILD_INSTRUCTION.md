# BadEject Carrier v2.0 —— 立创EDA 专业版 MCP 原生重画工程指令书

> **适用对象**：本地已连接 **立创EDA 专业版（EasyEDA Pro V2.2+）MCP** 的执行 Agent。  
> **参考目录（只读）**：`D:\AI\PCB1\BadEject\reference_v1\`（含 v1 原理图/PCB/KiCad、`pin_config.h`、`bom_jlcpcb.csv`、`cpl_jlcpcb.csv`）。  
> **输出目录**：`D:\AI\PCB1\BadEject\v2_mcp_output\`。  
> **工程名**：新建独立工程 **`BadEject_Carrier_v2`**（**严禁**在旧合成文件 `BadEject_Carrier_v1.epro` 上修补直接打样）。

---

## 一、任务目标与核心铁律

1. **彻底放弃 v1 合成 `.epro` 文件，从零重画真工程**：
   - `reference_v1\BadEject_Carrier_v1.epro` 与 `reference_v1\kicad\` **仅作布局参考与引脚对照**，绝不可直接导出 Gerber 下单。
   - 必须通过 MCP 在立创EDA 专业版客户端内 **新建工程 `BadEject_Carrier_v2`**，建立真实原理图 `SCH_v2` 与真实双层 PCB `PCB_v2`。
2. **100% 调用立创官方真实系统库元件（Real LCSC `Cxxxxx` Devices）**：
   - **严禁**自绘通用方框符号或手写假封装。
   - 每颗器件必须通过 MCP 搜索立创官方系统库（绑定真实 `Cxxxxx` 编号与官方符号/封装/3D 模型）；若本文给出的备选料号缺货或编号变动，按"规格参数 + 封装"搜索同规格现货基础库/常用扩展库器件，并 **先读取官方符号真实引脚编号与名称，确认无误后再连线**。
3. **板卡物理与制造约束**：
   - 尺寸：**`95.0 × 68.0 mm`**（严格落在嘉立创 `100 × 100 mm` 低价优惠区间内），圆角 `R = 2.0 mm`。
   - 层数与板厚：**2 层板、`1.6 mm` FR4、1 oz 铜厚**（可选 2 oz 提升舵机载流裕量）。
   - 工艺：**Top-Only 经济型单面 SMT（仅顶层贴片）**；所有二期预留件（DNP）均须正常摆放、布线并纳入 DRC，同时在属性中设为 **`Add into BOM: No`** 与 **`Convert to PCB: Yes`**（DNP 标记）。
4. **强制工程闭环流程（不可跳步）**：
   - 画真原理图 → **跑客户端真实 ERC（必须 `0 Error`）** → **由原理图转 PCB / 更新 PCB**（严禁手工篡改网表）→ 布局与布线 → 顶底层 `GND` 铺铜 + **`Shift+B` 重建铺铜** + 删除孤岛 → **跑客户端真实 DRC（必须 `0 Error`、`0` 未连接飞线）** → 导出全部生产与归档文件至 `D:\AI\PCB1\BadEject\v2_mcp_output\`。

---

## 二、第三方审查 13 项问题全量闭环对照表（P0 / P1 / P2）

> 说明：针对 **#2 与 #12** 保持客观核查——v1 预览脚本 `render_easyeda_preview.py` 把所有底层（`B.Cu`）走线（含 `SERVO_6V`、`VIN_ISO`、`+3V3`）统一渲染成蓝色，且省略了排针功能丝印，因此在静态图上极易被误读为全并进 `GND` 蓝线；**但合成工程未经真客户端 ERC/DRC 验证、缺乏防反接/保险/真硬急停/电平转换/散热铺铜，确属不可打样状态**。v2.0 全部 13 项彻底闭环如下：

| 审查项 | 级别 | v1 审查问题（含根因核查） | v2.0 根治方案 |
| :---: | :---: | :--- | :--- |
| **#1** | 🔴 P0 | `U1A` `3V3` 与 `GND` 旗标竖向叠放疑似/造成短接 | `U1A` Pin 1(`5V`) 标官方 `X`（NC），Pin 2(`GND`) 与 Pin 3(`+3V3`) 引线**水平错开不同长度**、电源旗标严禁重叠，强制 ERC `0 Error` |
| **#2** | 🔴 P0 | 预览图中蓝线（`B.Cu`）混杂 `VIN_ISO`/`+3V3`/`SERVO_6V`/`GND`，`R_BUZ` 右端与 `ESTOP_SENSE` 走线易混淆；合成文件未过真客户端 DRC | 放弃手写网表；由真原理图导网表到 PCB；独立颜色/线宽区分电源干线（`SERVO_6V ≥ 2.5 mm` 铜皮/粗线，`VIN_ISO ≥ 0.8 mm`，`+3V3`/`+5V_AUX ≥ 0.6 mm`）；顶底层 `GND` 铺铜；强制 `0` 飞线、`0` 短路 DRC |
| **#3** | 🟠 P1 | `SW_ARM` 四脚轻触开关符号/封装脚位对应存在接错常通风险 | 调用官方库 `TS-1187A-B-A-B`（**`C318884`**），**先核对符号内部短接对**，同一内部导通侧两脚接 `BTN_ARM`、另一导通侧两脚接 `GND`，并补 `C_BTN = 100 nF` 硬件消抖 |
| **#4** | 🟠 P1 | `R_PHOTO` 原理图下端悬空无网络名，与 PCB 图板不一致 | 取消悬空短线；`R_PHOTO`（`10 kΩ`, DNP）一端显式连 `+3V3`、另一端通过完整导线 + 网络标签显式连 `PHOTO_GATE`（`J_PHOTO` Pin 3 与 `GPIO11`），图板 100% 一致 |
| **#5** | 🟠 P1 | `ECHO` 分压 `10k/20k`（0.667）在 `5.5 V` 下达 `3.67 V`，超 ESP32-S3 IO 上限 | `J_USONIC` 改由纯净 **`+5V_AUX`（`5.00 V`）** 供电，分压改为 **`R_ECHO1 = 10 kΩ`（串联）+ `R_ECHO2 = 15 kΩ`（对地）** → `5.0 V × 15/25 = 3.00 V`（即使 `5.2 V` 也仅 `3.12 V`，安全低于 `3.3 V`） |
| **#6** | 🟠 P1 | `D_RGB`（WS2812B）直连 `VIN_ISO ≈ 5.5 V` 超推荐值、无去耦、`3.3 V` DIN 低于 `0.7×VDD` | 新增 **`U3` `SPX3819M5-L-5-0`** 产生稳压 **`+5V_AUX`（`5.00 V`）**；新增 **`U_LVL` `SN74AHCT1G125DBVR`** 电平转换（`3.3 V → 5.0 V`）+ `R_RGB_S = 330 Ω`；紧贴 `D_RGB` 放置 **`C_RGB1 = 100 nF` + `C_RGB2 = 10 µF`** |
| **#7** | 🟠 P1 | `AMS1117-3.3` 在 Wi-Fi 峰值下压差大、发热 1 W+、输出电容仅 `10 µF` | **直接替换为 `U2` `SY8113BADC`（`C78989`）3A 同步降压 Buck**（效率 >90%、`L1 = 4.7 µH` 屏蔽电感），输出配 **`2 × 22 µF/10 V X5R + 100 nF`** |
| **#8** | 🟡 P2 | `SMBJ15A`（`V_RWM=15V`）不兼容二期 4S 锂电（16.8 V） | **`D_TVS` 升级为 `SMBJ18A`**（`V_RWM = 18.0 V`），同时兼容一期 12V 开关电源（12.0 V→`2.11 V`）、3S（12.6 V→`2.21 V`）与二期 4S 锂电（16.8 V→`2.95 V`） |
| **#9** | 🟡 P2 | 有源/电磁蜂鸣器缺少续流二极管，关断反峰可能击穿 `S8050` | 在 `J_BUZ` 两端反并 **`D_BUZ = 1N4148W`**（`C81598`，阴极接 `+5V_AUX`，阳极接 `BUZZER_K`），`Q1` 基极加 `R_BUZ_PD = 10 kΩ` 下拉，`J_BUZ` 改接 `+5V_AUX` |
| **#10** | 🟡 P2 | v1 `J_ESTOP` 仅作 `GPIO7` 软检测，不切断舵机电源 | 升级为 **真实失电即断高边硬急停开关**：`Q_ESTOP`（`AO4407A` P-MOS）串接 `6V_IN → SERVO_6V`，配合 `BAV70`（`D_EST`）实现 `J_ESTOP`（`NC_LOOP`）**常闭导通、断开/拔掉即硬件断电 + `GPIO7` 高电平告警且零倒灌** |
| **#11** | 🟡 P2 | `GPIO3`/`GPIO43`/`GPIO44` 选脚与启动日志/Strapping 提醒 | **保持与 `firmware/ejector_esp32s3/include/pin_config.h` 100% 兼容**（核查事实：原工程中 **`GPIO13` 才是 `USONIC_TRIG`**，`GPIO43` 是 `USONIC_ECHO` **输入**，不会发出启动脉冲）；`GPIO3` 出厂 eFuse `STRAP_JTAG_SEL=0` 且带 `10 kΩ` 下拉安全；`GPIO44` 串联 **`R_TACHO_S = 1 kΩ`（DNP）** 防止影响串口下载 |
| **#12** | 🟡 P2 | 3P 排针线序与丝印标识不直观（易插错） | 全部 3P 排针统一为 **`1=GND, 2=PWR(NC on ESC), 3=SIG`** 标准 RC 线序（`J_ESC_L/R` 标 `G NC S`，舵机口标 `G 6V S`，光电/测速口标 `G 3V S`），并注明电调自带供电或外接 12V 主电调电源 |
| **#13** | 🟡 P2 | 6V 输入无保险无反接保护、H1–H4 仅丝印无孔/无禁布、地回流细 | 新增 **`F_BEC = 8A` SMD 保险丝** + **`Q_REV = AO4407A` P-MOS 防反接** + `D_TVS_6V = SMBJ7.0A`；H1–H4 改为真实 **`Ø3.2 mm` M3 NPTH 安装孔（`Ø6.0 mm` 禁布圈）**；顶底层双面 `GND` 铺铜 + `≥ 25` 颗缝合过孔 |

---

## 三、6 大原理图功能区精确设计规范（A3 图框）

> **绘图防错铁律**：
> - 所有电源旗标（`+3V3`、`+5V_AUX`、`SERVO_6V`、`6V_IN`、`VIN_ISO`、`V12_SENSE`、`GND`）必须 **水平错开或拉出独立短线（≥ 200 mil）摆放**，禁止两个符号背靠背压在同一个节点上。
> - 未连接引脚一律放置立创官方 **`×` 非连接标识（No-Connect Flag）**，严禁悬空。

### Zone 1：12V 母线监测与 TVS 浪涌保护

- `J_12V_IN`（`VH3.96-2P` 或 `KF301-2P`，**丝印标 `+` `-`、`12V_SENSE`**）：Pin 1 = `V12_SENSE`，Pin 2 = `GND`。
- `D_TVS` = **`SMBJ18A`**（`SMB` / `DO-214AA`，单向 TVS，`V_RWM = 18.0 V`）：**阴极（带色环）→ `V12_SENSE`**，阳极 → `GND`。
- `R_DIV1` = `47 kΩ (1%, 0805)`：`V12_SENSE` → `VBUS_12V_ADC`。
- `R_DIV2` = `10 kΩ (1%, 0805)`：`VBUS_12V_ADC` → `GND`。
- `C_DIV` = `100 nF (25 V/50 V, 0805)`：`VBUS_12V_ADC` → `GND`。
- 分压校验：$\text{ratio} = (47 + 10) / 10 = 5.7$，`12.0 V → 2.11 V`，`16.8 V → 2.95 V`（接 `U1B` `GPIO1` `ADC1_CH0`）。

### Zone 2：6V 输入保护 + 真实失电即断硬急停 + 抗掉电隔离 + 3.3V Buck + 5.0V LDO

#### 2A. 6V UBEC 输入保险、P-MOS 防反接与浪涌吸收
- `J_BEC_6V`（`VH3.96-2P` 或板载 `XT30` 贴片座，丝印标 `+6V` `-`、`6V 5A UBEC`）：Pin 1 = `+6V_RAW`，Pin 2 = `GND`。
- `F_BEC` = **`8A` 贴片保险丝**（`2410` / `1812` 快断或慢断，耐压 ≥ 32 V）：`+6V_RAW` → `+6V_FUSED`。
- `Q_REV` = **`AO4407A`**（SOP-8 P-MOSFET，`-30 V / -12 A`，`R_DS(on) ≈ 12 mΩ`）防反接：
  - **【极性警告——防反接必须“反向接法”】**：**`Drain`（Pin 5,6,7,8 并联）→ `+6V_FUSED`（输入侧）**，**`Source`（Pin 1,2,3 并联）→ `6V_IN`（后级受保护母线）**！这样正常供电时体二极管先导通使 `Source` 抬升、`Gate` 拉低从而导通 MOS 管；接反时体二极管反偏彻底截断。
  - `R_REV_G` = `100 kΩ (0805)`：`Q_REV Gate`（Pin 4）→ `GND`。
  - `D_REV_Z` = **`BZT52C10`**（`10 V` 稳压管，`SOD-123`）：**阴极 → `Source (6V_IN)`**，**阳极 → `Gate`**（钳位保护 `|V_GS| ≤ 10 V`）。
- `D_TVS_6V` = **`SMBJ7.0A`**（`SMB`，单向 TVS）：阴极 → `6V_IN`，阳极 → `GND`。
- `C_6VIN_1` = `100 µF / 16 V` 贴片铝电解 + `C_6VIN_2` = `100 nF (0805)`：`6V_IN` → `GND`。

#### 2B. 真实失电即断高边硬急停开关（`Q_ESTOP` + `BAV70` 隔离）
- `Q_ESTOP` = **`AO4407A`**（SOP-8 P-MOSFET）高边负载开关：
  - **【极性确认——负载开关为“正向接法”】**：**`Source`（Pin 1,2,3 并联）→ `6V_IN`**，**`Drain`（Pin 5,6,7,8 并联）→ `SERVO_6V`**（供 `J_PITCH`、`J_YAW`、`J_FEED`、`J_AUX_FEED`）。
- `R_EST_G` = `10 kΩ (0805)` 与 `C_EST_SS` = `100 nF (0805)` **并联**接在 `Q_ESTOP Source (6V_IN)` 与 `Gate` 之间（`R_EST_G` 确保急停断开默认关断，`C_EST_SS` 缓启动抑制上电浪涌）。
- `R_EST_GLIM` = `1 kΩ (0805)`：`Q_ESTOP Gate` → `D_EST` Pin 2。
- `D_EST` = **`BAV70`**（`SOT-23`，**双共阴极低漏电硅开关二极管**，反向漏电 `< 25 nA`，`C85097`；**务必对照官方符号确认脚号**）：
  - Pin 1（`Anode 1`）→ `ESTOP_SENSE`（接 `U1B` `GPIO7`）
  - Pin 2（`Anode 2`）→ 接 `R_EST_GLIM` 另一端
  - Pin 3（`Common Cathode`）→ `ESTOP_LOOP`
- `R_ESTOP` = `22 kΩ (0805)`：`+3V3` → `ESTOP_SENSE`；`C_ESTOP` = `100 nF (0805)`：`ESTOP_SENSE` → `GND`。
- `J_ESTOP` = **`XH2.54-2P`**（丝印明确标注 **`NC_LOOP (SHORT TO RUN)`**）：Pin 1 = `GND`，Pin 2 = `ESTOP_LOOP`。
- `SERVO_6V` 下游：`C_SRV1` = `220 µF / 16 V` 贴片铝电解 + `C_SRV2` = `100 nF (0805)` + `R_SRV_BLEED` = `100 kΩ (0805)`（泄放电阻，确保急停断开后迅速掉电）均接 `SERVO_6V → GND`。
- **工作原理自检**：
  - **正常闭合（`J_ESTOP` 接常闭急停触点并短接到 `GND`）**：`ESTOP_LOOP = 0 V`；`Q_ESTOP` `V_GS ≈ -4.8 ~ -5.2 V` 彻底导通，`SERVO_6V` 得电；同时 `D_EST` Pin 1 导通将 `ESTOP_SENSE`（`GPIO7`）钳位在 **`≈ 0.47–0.55 V`（`LOW`）**。
  - **急停拍下 / 线缆脱落（`J_ESTOP` 断开）**：`R_EST_G` 将 `Q_ESTOP Gate` 拉至 `6V_IN`（`V_GS = 0 V`），**无需 MCU 参与即硬件切断 `SERVO_6V`**；`D_EST` 阳极 2 把公共阴极抬到 `~5.3 V`，二极管 1 反偏（漏电 `< 25 nA`）**绝无 `6 V` 倒灌进 `3.3 V` IO**，`ESTOP_SENSE` 被 `R_ESTOP` 拉到 **`3.3 V`（`HIGH`）** 报警。

#### 2C. 抗舵机掉电肖特基隔离（急停时保持 MCU 在线报警）
- `D_ISO` = **`SS34`**（`SMA`, `C8678`）：**阳极 → `6V_IN`**（取自 `Q_ESTOP` 前级，确保拍急停后 ESP32 / LED / 蜂鸣器不断电继续报错！），**阴极 → `VIN_ISO`**（约 `5.55 V`）。
- `C_ISO_1` = `220 µF / 16 V` 贴片铝电解 + `C_ISO_2` = `100 nF (0805)`：`VIN_ISO` → `GND`。

#### 2D. 3.3V 3A 同步降压 Buck（`U2`）——替代 `AMS1117-3.3`
- 主选器件：**`U2` = `SY8113BADC`**（`SOT-23-6`，立创编号 `C78989`，输入 `4.5–18 V`，最大输出 `3 A`，基准 **`V_FB = 0.600 V`**）：
  - `Pin 5 (IN)` → `VIN_ISO`（紧贴芯片放 **`C_3V_IN1 = 22 µF / 16 V X5R (0805/1206)` + `C_3V_IN2 = 100 nF (0805)`**）
  - `Pin 2 (GND)` → `GND`
  - `Pin 4 (EN)` → 经 `R_EN = 100 kΩ (0805)` 上拉至 `VIN_ISO`
  - `Pin 1 (BS)` → 经 **`C_BS = 100 nF (25 V, 0603/0805)`** 接至 `LX`
  - `Pin 6 (LX)` → **`L1 = 4.7 µH` 一体成型屏蔽功率电感（饱和电流 `I_sat ≥ 3.5 A`，如 `0630/0530`）** → **`+3V3`**
  - 输出滤波：**`C_3V3_1 = 22 µF / 10 V X5R` + `C_3V3_2 = 22 µF / 10 V X5R` + `C_3V3_3 = 100 nF`**（紧贴 `L1` 与 `GND`）
  - 反馈分压：`Pin 3 (FB)` ← **`R_FB1 = 100 kΩ (1%, 0805)`** 接 `+3V3`；**`R_FB2 = 22 kΩ (1%, 0805)`** 接 `GND`
    - 输出验算：$V_{\text{out}} = 0.600 \times (1 + 100 / 22) = \mathbf{3.327\text{ V}}$（可在 `R_FB1` 并联 `C_FF = 10–22 pF` 前馈电容改善瞬态响应，预留位）。
- **备选替换说明**：若 `SY8113BADC` 无库存，可替换为 `MP1584EN`（`C14259`, `V_FB = 0.800 V`）或 `TPS54302DDCR`（`C286943`, `V_FB = 0.596 V`），**但必须按官方 datasheet 重算 `R_FB1/R_FB2` 并遵循推荐外围电路，严禁照搬 `100k/22k`！**

#### 2E. 5.0V 低压差纯净 LDO（`U3`）——专供 WS2812B / 电平转换 / 超声波 / 蜂鸣器
- 主选器件：**`U3` = `SPX3819M5-L-5-0`**（`SOT-23-5`，参考编号 `C9055`，`V_in_max = 16 V`，`500 mA`，满载压差 `≤ 0.25–0.34 V`）：
  - **【必核】** 在立创库确认实际符号脚号（常见为 `1=IN, 2=GND, 3=EN, 4=BYP, 5=OUT`）。
  - `IN` → `VIN_ISO`（`~5.55 V`），`C_5V_IN = 1 µF (16 V, 0805)` → `GND`
  - `EN` → `VIN_ISO`
  - `BYP` → `C_5V_BYP = 10 nF (0805)` → `GND`
  - `OUT` → **`+5V_AUX`（`5.00 V ±2%`）**，`C_5V_OUT1 = 10 µF (10 V, 0805)` + `C_5V_OUT2 = 100 nF (0805)` → `GND`
- **备选器件**：`MIC5219-5.0YM5` 或 `ME6217C50M5G`（要求 `V_in_max ≥ 12 V` 且 `I_out ≥ 300 mA`、`V_DO ≤ 0.35 V`）。

---

### Zone 3：ESP32-S3 SuperMini 核心插座（与固件 `pin_config.h` 逐脚一致）

- **封装与机械**：两排 `1 × 9P` `2.54 mm` 贴片/插件母座（**`U1A`、`U1B`**），**排距 `15.24 mm`（`600 mil`）**；逆时针旋转 `90°` 插装，**USB-C 口朝板左缘（丝印标 `USB-C ←`）**。

#### `U1A`（上排 9 脚，从左到右 Pin 1 → Pin 9）

| 引脚 | 开发板丝印 | 网络名 | 原理图防短路要求 / 备注 |
| :---: | :---: | :--- | :--- |
| 1 | `5V` | *不接（NC）* | **必须放官方 `×` 非连接标识**，严禁与 6V/5V 相连 |
| 2 | `GND` | `GND` | 水平拉线 `300 mil` 后接向下 `GND` 符号 |
| 3 | `3V3` | `+3V3` | 水平拉线 `600 mil` 后接向上 `+3V3` 旗标（**与 Pin 2 `GND` 水平错开 `300 mil`，严禁叠放！**） |
| 4 | `GPIO13` | `USONIC_TRIG` | 超声波触发输出（DNP，上电无启动日志干扰） |
| 5 | `GPIO12` | `SRV_AUX_FEED` | 二期辅助拨球舵机 PWM（DNP） |
| 6 | `GPIO11` | `PHOTO_GATE` | 二期红外光电过球输入（DNP） |
| 7 | `GPIO10` | `BTN_ARM` | 板载武装/测试按键（低电平有效） |
| 8 | `GPIO9` | `LED_RGB_DIN` | 送入 `U_LVL` 电平转换（`3.3 V → 5.0 V`）驱动 WS2812B |
| 9 | `GPIO8` | `BUZZER_MCU` | 高电平导通 `Q1` 驱动蜂鸣器 |

#### `U1B`（下排 9 脚，从左到右 Pin 1 → Pin 9）

| 引脚 | 开发板丝印 | 网络名 | 备注 |
| :---: | :---: | :--- | :--- |
| 1 | `GPIO43` | `USONIC_ECHO_3V3` | **U0TXD / 输入脚**（经 `10k/15k` 分压接 `J_USONIC` ECHO，非 `TRIG` 输出） |
| 2 | `GPIO44` | `RPM_TACHO` | **U0RXD**（经 `R_TACHO_S = 1 kΩ` DNP 串联接 `J_TACHO`，防止外接强驱影响串口下载） |
| 3 | `GPIO1` | `VBUS_12V_ADC` | `ADC1_CH0`（`47k/10k` 分压，`12 V → 2.11 V`，`16.8 V → 2.95 V`） |
| 4 | `GPIO2` | `ESC_L_MCU` | 左摩擦轮电调 PWM（`330 Ω + 10 kΩ` 下拉） |
| 5 | `GPIO3` | `ESC_R_MCU` | 右摩擦轮电调 PWM（`330 Ω + 10 kΩ` 下拉；见下方 Strapping 说明） |
| 6 | `GPIO4` | `SRV_PITCH_MCU` | Pitch 俯仰舵机 PWM（`330 Ω + 10 kΩ` 下拉） |
| 7 | `GPIO5` | `SRV_YAW_MCU` | Yaw 偏航舵机 PWM（`330 Ω + 10 kΩ` 下拉） |
| 8 | `GPIO6` | `SRV_FEED_MCU` | 分球舵机 PWM（`330 Ω + 10 kΩ` 下拉） |
| 9 | `GPIO7` | `ESTOP_SENSE` | 硬急停状态回采（`LOW` = 正常闭合，`HIGH` = 急停断开） |

> **选脚核查说明（回应审查 #11）**：
> - `USONIC_TRIG` 在固件 `pin_config.h` 中实际位于 **`GPIO13`**，**不是** `GPIO43`；`GPIO43`（`U0TXD`）接的是 `USONIC_ECHO_3V3` 输入，其上还隔着 `10 kΩ` 分压电阻，因此不会给超声波触发端打随机脉冲（若 `J_USONIC` 模块接入，上电瞬态 UART TX 会碰触 ECHO 分压电阻，必要时二期可在固件中保持 `USB-CDC` 打印并禁用 `UART0`）。
> - `GPIO3` 仅在烧录 `STRAP_JTAG_SEL` eFuse 后才作为 JTAG 选择脚，量产 ESP32-S3 出厂默认 `0` 且本板有 `10 kΩ` 下拉，完全安全；同时保持与仓库 `firmware/ejector_esp32s3/include/pin_config.h` **100% 无需改固件即可上板**。

---

### Zone 4：5 路防误转执行器接口（统一 RC 线序）

所有 3P 执行器排针均采用 **`1 = GND`、`2 = SERVO_6V`（电调留空 NC）、`3 = SIG`** 标准航模/舵机防插反顺序：

| 位号 | 规格 | Pin 1 | Pin 2 | Pin 3 | 串联电阻 (`0805`) | 下拉电阻 (`0805`) | 丝印 |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `J_ESC_L` | `1×3P 2.54 mm` 贴片针 | `GND` | `NC`（打 `×`） | `ESC_L_OUT` | `R_EL_S = 330 Ω`（`ESC_L_MCU → ESC_L_OUT`） | `R_EL_PD = 10 kΩ`（`ESC_L_OUT → GND`） | `ESC_L  G NC S` |
| `J_ESC_R` | `1×3P 2.54 mm` 贴片针 | `GND` | `NC`（打 `×`） | `ESC_R_OUT` | `R_ER_S = 330 Ω`（`ESC_R_MCU → ESC_R_OUT`） | `R_ER_PD = 10 kΩ`（`ESC_R_OUT → GND`） | `ESC_R  G NC S` |
| `J_PITCH` | `1×3P 2.54 mm` 贴片针 | `GND` | `SERVO_6V` | `SRV_PITCH_OUT` | `R_SP_S = 330 Ω`（`SRV_PITCH_MCU → SRV_PITCH_OUT`） | `R_SP_PD = 10 kΩ`（`SRV_PITCH_OUT → GND`） | `PITCH  G 6V S` |
| `J_YAW` | `1×3P 2.54 mm` 贴片针 | `GND` | `SERVO_6V` | `SRV_YAW_OUT` | `R_SY_S = 330 Ω`（`SRV_YAW_MCU → SRV_YAW_OUT`） | `R_SY_PD = 10 kΩ`（`SRV_YAW_OUT → GND`） | `YAW    G 6V S` |
| `J_FEED` | `1×3P 2.54 mm` 贴片针 | `GND` | `SERVO_6V` | `SRV_FEED_OUT` | `R_SF_S = 330 Ω`（`SRV_FEED_MCU → SRV_FEED_OUT`） | `R_SF_PD = 10 kΩ`（`SRV_FEED_OUT → GND`） | `FEED   G 6V S` |

> `J_ESC_L / J_ESC_R` 的 Pin 2 悬空避免电调自带 BEC 与板载 `6V UBEC` 倒灌冲突；请在板边丝印备注 `ESC 12V OFF-BOARD`。

---

### Zone 5A：状态指示 HMI、电平转换 WS2812B 与带续流保护蜂鸣器

1. **武装/测试微动按键 `SW_ARM`**：
   - 选用 **`TS-1187A-B-A-B`（`C318884`）**，**先核对立创官方符号的内部短接关系**：将内部已短接的一对脚（通常是同侧两脚）全部接 `BTN_ARM`，另一侧内部短接的两脚全部接 `GND`。
   - `R_BTN` = `10 kΩ (0805)`：`+3V3` → `BTN_ARM`；`C_BTN` = `100 nF (0805)`：`BTN_ARM` → `GND`（硬件消抖）。
2. **3.3V 电源指示灯**：
   - `R_PWR_LED` = `1.0 kΩ (0805)`：`+3V3` → `LED_PWR_A`；`D_PWR` = `0603` 绿色 LED（`C2297`）：阳极 `LED_PWR_A`，阴极 `GND`。
3. **5V 电平转换 + WS2812B 状态灯**：
   - `U_LVL` = **`SN74AHCT1G125DBVR`**（`SOT-23-5`，参考立创编号 `C7851` / `C145158`，下单前确认库存；`V_IH(min) = 2.0 V` TTL 电平兼容 `3.3 V` 输入）：
     - `Pin 5 (VCC)` → **`+5V_AUX`**（紧贴脚放 **`C_LVL = 100 nF (0805)`** 到 `GND`）
     - `Pin 3 (GND)` → `GND`
     - `Pin 1 (/OE)` → `GND`（常使能）
     - `Pin 2 (A)` → `LED_RGB_DIN`（来自 `GPIO9`）
     - `Pin 4 (Y)` → 经 **`R_RGB_S = 330 Ω (0805)`** → `RGB_DIN_5V` → `D_RGB` Pin 4 (`DIN`)
   - `D_RGB` = **`WS2812B-5050`（`C2761795`）**：
     - `Pin 1 (VDD)` → **`+5V_AUX`（`5.00 V`）**；紧贴 `D_RGB` 放 **`C_RGB1 = 100 nF (0805)` + `C_RGB2 = 10 µF (10 V, 0805)`** 到 `GND`
     - `Pin 2 (DOUT)` → 官方 `×`（NC）
     - `Pin 3 (GND)` → `GND`
     - `Pin 4 (DIN)` → `RGB_DIN_5V`
4. **有源蜂鸣器驱动（带续流保护二极管）**：
   - `R_BUZ` = `1.0 kΩ (0805)`：`BUZZER_MCU`（`GPIO8`）→ `BUZZER_BASE`。
   - `R_BUZ_PD` = `10 kΩ (0805)`：`BUZZER_BASE` → `GND`（防复位期误鸣）。
   - `Q1` = **`S8050`（`SOT-23`, `C2146`）**：`B (1) = BUZZER_BASE`，`E (2) = GND`，`C (3) = BUZZER_K`。
   - `J_BUZ` = **`XH2.54-2P`**（丝印标 `+5V_AUX` / `BUZ-`）：Pin 1 = **`+5V_AUX`**，Pin 2 = `BUZZER_K`。
   - **`D_BUZ` = `1N4148W`（`SOD-123`, `C81598`）**：反并续流保护，**阴极（色环）→ `+5V_AUX`（`J_BUZ` Pin 1）**，**阳极 → `BUZZER_K`（`J_BUZ` Pin 2）**。

---

### Zone 5B：二期 DNP 预留扩展区（全部布线连通、过 DRC、默认不贴片）

> 原理图与 PCB 上均用红色虚线框标注 **`Phase-2 DNP`**；器件属性设 `Add into BOM: No` / DNP 标记，但 **必须全部连线且过 ERC/DRC**。

| 接口 / 器件 | 规格（DNP） | 完整引脚 / 网络定义（严禁悬空） | 丝印 |
| :--- | :--- | :--- | :--- |
| `J_USONIC` | `XH2.54-4P` | `1 = +5V_AUX`，`2 = USONIC_TRIG (G13)`，`3 = USONIC_ECHO_5V`，`4 = GND` | `USONIC 5V T E G` |
| `R_ECHO1` | `10 kΩ (0805, 1%)` | `USONIC_ECHO_5V` → `USONIC_ECHO_3V3`（`5.0 V → 3.00 V` 上臂） | `DNP` |
| `R_ECHO2` | `15 kΩ (0805, 1%)` | `USONIC_ECHO_3V3` → `GND`（`5.0 V → 3.00 V` 下臂） | `DNP` |
| `J_AUX_FEED` | `1×3P 2.54 mm` 贴片针 | `1 = GND`，`2 = SERVO_6V`，`3 = SRV_AUX_OUT` | `AUX_FD  G 6V S` |
| `R_AF_S` / `R_AF_PD` | `330 Ω` / `10 kΩ` (`0805`) | `SRV_AUX_FEED (G12)` → `R_AF_S` → `SRV_AUX_OUT`；`R_AF_PD` → `GND` | `DNP` |
| `J_PHOTO` | `XH2.54-3P` | `1 = GND`，`2 = +3V3`，`3 = PHOTO_GATE (G11)` | `PHOTO  G 3V S` |
| **`R_PHOTO`** | `10 kΩ (0805)` | **上端完整连 `+3V3`、下端完整连 `PHOTO_GATE`（网络标签与连线必须闭合，严禁悬空！）** | `DNP` |
| `J_TACHO` | `XH2.54-3P` | `1 = GND`，`2 = +3V3`，`3 = RPM_TACHO_EXT` | `TACHO  G 3V S` |
| `R_TACHO_S` | `1.0 kΩ (0805)` | `RPM_TACHO_EXT` → `RPM_TACHO (G44)`（隔离保护 `U0RXD`） | `DNP` |

---

## 四、立创官方真实元件 BOM 选型参考表

> 编号为常见立创现货参考号；**MCP Agent 必须先通过库搜索确认实时封装、脚位、库存与价格**，尤其标注"请复核"的料号。

| 位号 | 型号 / 参数 | 推荐封装 | 参考 LCSC 编号 | 搜索关键词 | 一期装配 |
| :--- | :--- | :--- | :--- | :--- | :---: |
| `U1A`, `U1B` | `1×9P 2.54 mm` 贴片/插件排母 | `PinSocket 1x09 P2.54` | 请复核 | `2.54mm 1x9P 母座 贴片` | 贴/焊 |
| `U2` | **`SY8113BADC`**（3A Buck） | `SOT-23-6` | **`C78989`** | `SY8113BADC`（备选 `MP1584EN` `C14259`） | 贴片 |
| `L1` | `4.7 µH`, `I_sat ≥ 3.5 A` 屏蔽电感 | `0630` / `0530` SMD | 请复核 | `4.7uH 功率电感 一体成型 3.5A` | 贴片 |
| `U3` | **`SPX3819M5-L-5-0`**（5V LDO） | `SOT-23-5` | **`C9055`** | `SPX3819M5-L-5-0`（备选 `MIC5219-5.0YM5`） | 贴片 |
| `U_LVL` | **`SN74AHCT1G125DBVR`** | `SOT-23-5` | **`C7851`** / **`C145158`**（请复核） | `SN74AHCT1G125DBVR SOT-23-5` | 贴片 |
| `Q_REV`, `Q_ESTOP` | **`AO4407A`**（-30V -12A P-MOS） | `SOP-8` | 请复核 | `AO4407A SOP-8` | 贴片 |
| `D_REV_Z` | **`BZT52C10`**（10V 稳压管） | `SOD-123` | 请复核 | `BZT52C10 SOD-123` | 贴片 |
| `D_EST` | **`BAV70`**（共阴极低漏电双二极管） | `SOT-23` | **`C85097`** | `BAV70 SOT-23` | 贴片 |
| `D_ISO` | **`SS34`**（肖特基 40V 3A） | `SMA` | **`C8678`** | `SS34 SMA` | 贴片 |
| `D_TVS` | **`SMBJ18A`**（18V TVS） | `SMB` | 请复核 | `SMBJ18A SMB` | 贴片 |
| `D_TVS_6V` | **`SMBJ7.0A`**（7.0V TVS） | `SMB` | 请复核 | `SMBJ7.0A SMB` | 贴片 |
| `D_BUZ` | **`1N4148W`**（续流二极管） | `SOD-123` | **`C81598`** | `1N4148W SOD-123` | 贴片 |
| `F_BEC` | `8A ≥ 32V` 贴片保险丝 | `2410` / `1812` | 请复核 | `8A 贴片保险丝 2410` | 贴片 |
| `Q1` | **`S8050`**（NPN） | `SOT-23` | **`C2146`** | `S8050 SOT-23` | 贴片 |
| `D_RGB` | **`WS2812B-5050`** | `PLCC-4 5.0×5.0` | **`C2761795`** | `WS2812B-5050` | 贴片 |
| `D_PWR` | 绿色 LED | `0603` | **`C2297`** | `0603 绿灯 LED` | 贴片 |
| `SW_ARM` | **`TS-1187A-B-A-B`** | `5.1×5.1 mm` SMD | **`C318884`** | `TS-1187A-B-A-B` | 贴片 |
| `J_12V_IN`, `J_BEC_6V` | `VH3.96-2P` 贴片座（或 `XT30`） | 3.96mm 2P SMD | 请复核 | `VH3.96 2P 卧贴/立贴` | 贴/焊 |
| `J_ESC_*`, `J_PITCH/YAW/FEED` | `1×3P 2.54 mm` 贴片/插件排针 | `PinHeader 1x03 P2.54` | 请复核 | `2.54mm 1x3P 排针 贴片` | 贴/焊 |
| `J_ESTOP`, `J_BUZ` | `XH2.54-2P` 防反插座 | `XH2.54 2P` | 请复核 | `XH2.54 2P 立贴` | 贴/焊 |
| 电解电容 | `100µF/16V`, `220µF/16V` | `6.3×7.7` SMD | `C127329` / 请复核 | `220uF 16V 贴片铝电解` | 贴片 |
| 陶瓷电容 | `22µF/16V`, `22µF/10V`, `10µF/10V`, `1µF`, `100nF`, `10nF` | `0805` / `1206` | `C15850`, `C49678` 等 | 常规 X5R/X7R 贴片电容 | 贴片 |
| 电阻 | `330Ω`, `1kΩ`, `10kΩ`, `15kΩ(1%)`, `22kΩ(1%)`, `47kΩ(1%)`, `100kΩ(1%)` | `0805` | `C17630`, `C17513`, `C17414`, `C17713` 等 | 0805 1% 厚膜电阻 | 贴片 |
| `J_USONIC`, `J_PHOTO`, `J_TACHO`, `J_AUX_FEED`, `R_ECHO1/2`, `R_AF_*`, `R_PHOTO`, `R_TACHO_S` | 二期 DNP 预留套件 | 见 Zone 5B | **DNP（不进 BOM）** | — | **DNP** |

---

## 五、PCB 布局、布线、铺铜、丝印与机械规范

1. **板框与安装孔**：
   - 外框：**`95.0 × 68.0 mm`**，四角 `R = 2.0 mm` 圆角。
   - **4 颗真实 M3 NPTH 安装孔**（钻孔直径 **`3.2 mm`**，非金属化，**周围 `Ø6.0 mm` 铜皮/器件禁布区**）：坐标 `(4.5, 4.5)`、`(90.5, 4.5)`、`(4.5, 63.5)`、`(90.5, 63.5)` mm（相对板左下或左上角对齐，丝印标 `H1`–`H4`）。
2. **分区布局原则**：
   - **左侧功率区**：`J_12V_IN` + `D_TVS` + 分压（左上）；`J_BEC_6V` → `F_BEC` → `Q_REV` → `Q_ESTOP` → `D_ISO`（左下到中左），功率电流路径尽量短粗直。
   - **电源转换区**：`U2`（`SY8113BADC`）+ `L1` + 输入/输出 `22 µF` 电容必须组成**极小高 di/dt 开关环路**，`FB` 反馈线远离 `LX` 节点并包地；`U3`（`SPX3819M5-L-5-0`）紧跟 `VIN_ISO`。
   - **中央核心区**：`U1A/U1B`（`15.24 mm` 排距，`USB-C` 朝板左缘留出插拔空间）。
   - **底部执行器排**：`J_ESC_L`、`J_ESC_R`、`J_PITCH`、`J_YAW`、`J_FEED`、`J_ESTOP` 一字排开，`330 Ω + 10 kΩ` 就近贴放在对应排针上方。
   - **右侧 HMI 区**：`SW_ARM`、`D_PWR`、`U_LVL + D_RGB + C_RGB1/2`（顶边或右侧便于观察）、`R_BUZ + Q1 + D_BUZ + J_BUZ`。
   - **顶部二期 DNP 区**：`J_USONIC` + `R_ECHO1/2`、`J_AUX_FEED` + `R_AF_*`、`J_PHOTO` + `R_PHOTO`、`J_TACHO` + `R_TACHO_S`，周围画丝印虚线框并注明 `PHASE-2 DNP`。
3. **线宽与安全间距规则（DRC Rules）**：
   - 最小安全间距（Copper-to-Copper / Pad-to-Track）：**`≥ 0.20 mm`（`8 mil`）**；板边铜皮内缩：**`≥ 0.40 mm`**。
   - **`+6V_RAW` / `+6V_FUSED` / `6V_IN` / `SERVO_6V`**：**`≥ 2.5 mm` 线宽或顶/底层大面积铜皮 + 多颗并联过孔（每路 ≥ 4 颗 `0.6/0.3 mm` 过孔，满足 5A 温升要求）**。
   - **`VIN_ISO`**：**`≥ 0.8 mm`**；**`+3V3` / `+5V_AUX`**：**`≥ 0.6 mm`**；**`V12_SENSE` / `BUZZER_K`**：**`≥ 0.5 mm`**；普通信号线：`0.25–0.30 mm`。
   - `Q_REV` / `Q_ESTOP` 的 `Source`/`Drain` 大焊盘直接连接铜皮区域，避免细线颈缩。
4. **铺铜与过孔**：
   - **顶层（Top）与底层（Bottom）双面全板 `GND` 实心铺铜**（散热焊盘采用十字连接，铜皮到不同网络间距 `≥ 0.25 mm`）。
   - 在 `U2` 附近、板边四周、`SERVO_6V` 接插件旁放置 **`≥ 25` 颗 `GND` 缝合过孔（`0.6 mm / 0.3 mm`）**。
   - 开启**移除死铜/孤岛**，执行 **`Shift+B` 重建全部铺铜**。
5. **必填丝印清单**：
   - 板名版本：`BadEject Carrier v2.0 | 95x68mm | 2L Top-SMT`
   - 核心朝向：`USB-C <-`（指向板左缘）
   - 电源极性：`+12V_SENSE -`、`+6V_5A -`、`+5V BUZ -`
   - 急停提示：**`J_ESTOP: NC_LOOP (SHORT TO RUN)`**
   - 排针顺序：**`ESC_L/R: G NC S`**（加注 `ESC 12V OFF-BOARD`）、**`PITCH/YAW/FEED/AUX: G 6V S`**、**`PHOTO/TACHO: G 3V S`**、**`USONIC: 5V T E G`**
   - DNP 标识：`PHASE-2 DNP` 虚线框；所有有极性二极管、电解电容、`WS2812B` 1 脚必须清晰标出极性/圆点。

---

## 六、MCP Agent 逐步执行流程与验收门禁（Definition of Done）

请本地 MCP Agent **严格按以下顺序执行并逐项汇报结果**：

1. **Step 1 — 读取与准备**：读取本文件与 `D:\AI\PCB1\BadEject\reference_v1\pin_config.h`，在立创EDA 专业版客户端新建工程 **`BadEject_Carrier_v2`**，创建 A3 原理图 `SCH_v2` 与 PCB `PCB_v2`。
2. **Step 2 — 真实元件检索与脚位核验**：逐颗调用 MCP 库搜索接口获取上述真实系统库元件，重点核对 `SY8113BADC`、`SPX3819M5-L-5-0`、`SN74AHCT1G125DBVR`、`AO4407A`、`BAV70`、`TS-1187A-B-A-B`（`C318884`）、`WS2812B-5050`、`1N4148W` 的**真实脚号与内部连接**；如遇缺货替代，先汇报所选 LCSC 编号与外围参数重算结果。
3. **Step 3 — 绘制 6 分区原理图并跑 ERC**：按第三章完成全部连线、网络标签、水平错开旗标与官方 `×` NC 标识；运行 **客户端真实 ERC**，清零所有 Error（**`0 Error`**），核查无悬空引脚、无电源对地短接、`R_PHOTO` 闭合、`U1A` `3V3/GND` 分离。
4. **Step 4 — 原理图转 PCB**：执行客户端 **"设计 → 原理图转 PCB / 更新 PCB"**（严禁手工改网表），设置 `95.0 × 68.0 mm` 圆角板框与 4 颗真实 M3 NPTH 孔。
5. **Step 5 — 布局、布线、铺铜与丝印**：按第五章完成分区布局、大电流铺铜/粗线、`U2` Buck 紧凑环路、顶底层 `GND` 实心铺铜、`≥ 25` 颗缝合过孔、全部强制丝印；执行 **`Shift+B` 重建铺铜**并移除死铜。
6. **Step 6 — 真实 DRC 与 10 大网络独立性自检**：
   - 运行 **客户端真实 DRC**，必须达到 **`0 Error`、`0` 未连接飞线**（Warning 须逐条解释确认无电气风险）。
   - 在 PCB 网表/飞线检查中逐条确认 **`GND`、`V12_SENSE`、`+6V_RAW`、`+6V_FUSED`、`6V_IN`、`SERVO_6V`、`VIN_ISO`、`+5V_AUX`、`+3V3`、`ESTOP_SENSE`、`ESTOP_LOOP`** 共 11 条核心电源/安全网络 **彼此完全独立、零误短接**。
   - 用客户端核验 `BOM` 视图，确认所有 `Phase-2 DNP` 器件未进入一期采购 BOM。
7. **Step 7 — 导出交付物至 `D:\AI\PCB1\BadEject\v2_mcp_output\`**：
   - 原生工程：`BadEject_Carrier_v2.epro`
   - 制板与贴片：`Gerber_BadEject_Carrier_v2.zip`、`BOM_BadEject_Carrier_v2.csv`（或 `.xlsx`）、`CPL_BadEject_Carrier_v2.csv`
   - 检查截图：`schematic_v2.png`、`pcb_top_v2.png`、`pcb_bottom_v2.png`、`pcb_3d_v2.png`
   - 报告文件：`erc_drc_report_v2.md`（附 ERC/DRC 结果截图或原始输出摘要、实际选用 LCSC 料号表、替代器件说明）。

---

## 七、后续固件衔接提醒（打样前核对）

- v2.0 **完全兼容** 现有 `firmware/ejector_esp32s3/include/pin_config.h`（15 个 GPIO 零变更）。
- 实板回板后首次上电必须**按四级流程测试**：
  1. 不插 ESP32、不接舵机，先用万用表通断档测 `+3V3`、`+5V_AUX`、`VIN_ISO`、`SERVO_6V`、`6V_IN` 对 `GND` 无短路；
  2. 短接 `J_ESTOP`（模拟常闭急停），上 `6V` 限流电源（`0.5 A`），测 `VIN_ISO ≈ 5.5 V`、`+5V_AUX = 5.00 V ±2%`、`+3V3 = 3.33 V ±2%`、`SERVO_6V ≈ 5.9–6.0 V`、`ESTOP_SENSE ≤ 0.6 V`；
  3. **断开 `J_ESTOP`**，确认 `SERVO_6V` 在数十 ms 内硬件跌至 `0 V`，而 **`VIN_ISO` / `+5V_AUX` / `+3V3` 仍正常供电**，且 `ESTOP_SENSE = 3.3 V`；
  4. 拆下摩擦轮再插装 ESP32-S3 与执行器，验证 `SW_ARM`、`D_RGB`、`J_BUZ` 及 `ESC_L/R` 复位零误转。
