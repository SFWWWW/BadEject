# BadEject Phase-1 Universal Carrier PCB (`badeject_carrier_v1`)

> **板卡规格**：`86.0 × 62.0 mm` 2 层板（`1.6 mm` FR4）｜**单面 Top 嘉立创经济型 SMT**｜**与 `BadStep` / `BadArm` 100% 复用 `ESP32-S3 SuperMini` 引脚排布**

本目录包含 **BadEject 一期轻量双轴羽毛球发球机主控载板** 的完整 KiCad 7/8 工程、嘉立创 BOM/CPL 贴片清单及自动化 DRC/LVS 验证工具：

- [generate_carrier_kicad.py](generate_carrier_kicad.py)：一键生成工程并内置**器件零重叠断言（margin ≥ 0.25 mm）+ 全网络 LVS 连通校验 + ≥ 0.14 mm 铜皮间距检查**。
- [badeject_carrier_v1.kicad_pro](badeject_carrier_v1.kicad_pro) / [badeject_carrier_v1.kicad_sch](badeject_carrier_v1.kicad_sch) / [badeject_carrier_v1.kicad_pcb](badeject_carrier_v1.kicad_pcb)：KiCad 工程、原理图与双层布线 PCB（`B.Cu` 全板铺地）。
- [bom_jlcpcb.csv](bom_jlcpcb.csv)（18 行唯一物料）/ [cpl_jlcpcb.csv](cpl_jlcpcb.csv)（40 颗 **100% Top 面** 贴片坐标）。
- [render_pcb_preview.py](render_pcb_preview.py)：读取真实几何与网络数据渲染 [badeject_pcb_layout_2d.png](badeject_pcb_layout_2d.png) 与 [badeject_schematic_block.png](badeject_schematic_block.png)。

---

## 1. 核心安全与抗干扰电路设计亮点

1. **强弱电物理隔离（严防 25A 走薄板）**：两颗 30A 无刷电调的 `12V` 主干电流在板外通过 **14 AWG 硅胶线 + 30A 保险丝 + 蘑菇头急停继电器** 直连；载板仅接入经 `SMBJ15A` TVS 保护的 `12V` 电压检测（`J_12V_IN` → `47k/10k` 分压至 `GPIO1` `ADC1_CH0`）与独立外置 6V 5A UBEC 供电（`J_BEC_6V`）。
2. **肖特基抗掉电隔离（杜绝舵机堵转重启 ESP32）**：`SERVO_6V` 经由 `SS34`（`C8678`）单向肖特基二极管 + `100 µF` 储能电容（`C_ISO`）后供给 `AMS1117-3.3`（`C6186`），即使三路大扭力舵机同时瞬时拉低 6V 轨，ESP32-S3 仍能稳态运行不掉线。
3. **全通道上电防误转保护**：`J_ESC_L`、`J_ESC_R`、`J_PITCH`、`J_YAW`、`J_FEED` 全部 5 路执行器信号均串联 `330 Ω` 限流保护并并联 **`10 kΩ` 下拉到 GND**，确保 ESP32 上电复位/刷机期间引脚高阻态不会触发无刷轮意外起转；且 `J_ESC_L / J_ESC_R` 中间针留空（`NC`），彻底避免航模电调自带 BEC 与板载 6V UBEC 冲突倒灌。
4. **硬件急停回采与声光警示**：`J_ESTOP`（`GPIO7`）接入急停开关辅助常闭回路（含 `10kΩ` 上拉 + `100 nF` 硬件消抖）；板载 `WS2812B` 三色状态灯（`GPIO9`）与 `S8050` 低边三极管驱动的有源蜂鸣器口（`J_BUZ`，`GPIO8`）提供 2 秒发球前声光倒计时。
5. **二期旧球防卡与安全联锁 DNP 预留（一期零花费）**：顶部边缘 100% 布线连通但明确排除在一期 BOM/CPL 之外的 4 组接口：
   - `J_PHOTO`（`GPIO11` + `R_PHOTO`）：发射膛对射光电过球/防卡传感器；
   - `J_AUX_FEED`（`GPIO12` + `SERVO_6V`）：旧球主动剥离/搅动辅助舵机；
   - `J_USONIC`（`GPIO13` + `GPIO43` 经 `10k/20k` 5V→3.3V 分压）：前方 1.5 m 人体近距防误射联锁；
   - `J_TACHO`（`GPIO44`）：可选无刷轮霍尔/光电测速反馈。

---

## 2. 嘉立创（JLCPCB）下单指引

1. **打样参数**：2 层板、`1.6 mm` FR4、尺寸 `86.0 × 62.0 mm`（落在国内 100×100 mm 低价优惠区间内），喷锡（HASL）或沉金均可。
2. **经济型单面 SMT**：勾选 **仅 Top 面贴片 -> 经济型**，上传 [bom_jlcpcb.csv](bom_jlcpcb.csv) 与 [cpl_jlcpcb.csv](cpl_jlcpcb.csv)。
   - 阻容、LDO、二极管、三极管、按键、LED 均已绑定核验的立创基础/扩展库编号（`C6186`, `C8678`, `C115357`, `C2146`, `C127329`, `C2761795`, `C318884` 等）；
   - `2.54 mm` 贴片排母/排针与 `3.96 mm` 电源座可直接在嘉立创贴片界面一键匹配对应贴片座（也可选择不贴插接件、到手自行简单焊接排针进一步省费）。
   - 确认顶部 7 颗 `*_DNP` 器件未进入贴片清单（默认已排除）。

---

## 3. 2D PCB 布局与电气架构图

![BadEject 一期载板 2D PCB 布局图](badeject_pcb_layout_2d.png)

![BadEject 一期电气架构与安全联锁信号链](badeject_schematic_block.png)
