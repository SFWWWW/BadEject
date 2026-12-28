# BadEject 立创EDA 原生原理图与 PCB 工程（`EasyEDA Pro V2.2` + `标准版 JSON`）

> 本目录收录由单一硬件真源 [generate_carrier_kicad.py](../carrier_pcb_phase1/generate_carrier_kicad.py) 自动派生并完成 LVS / 几何一致性校验的 **立创EDA（EasyEDA）原生工程文件**，覆盖 **立创EDA 专业版（`.epro`）** 与 **立创EDA 标准版（`.json` / `.zip`）** 双格式，可直接导入打开、重建铺铜并对接嘉立创打样与经济型单面 SMT 贴片。

---

## 一、文件清单

| 文件 | 格式 / 用途 | 说明 |
| :--- | :--- | :--- |
| [BadEject_Carrier_v1.epro](BadEject_Carrier_v1.epro) | **立创EDA 专业版 V2.2 原生工程** | 完整打包 A3 原理图（5 大功能分区，19 个符号）、86.0 × 62.0 mm 双层 PCB（15 个去重封装、232 段铜线、58 个过孔、29 条有效网络、4 个 M3 NPTH 安装孔、`BOT_GND` 底层铺铜）、JLCPCB 两层板 DRC 规则及器件属性（40 颗一期贴片 + 7 颗二期 DNP） |
| [std_edition/BadEject_Carrier_v1_SCH_Std.json](std_edition/BadEject_Carrier_v1_SCH_Std.json) | 立创EDA 标准版原理图（`docType=1`） | 兼容标准版直接打开导入的 JSON 原理图 |
| [std_edition/BadEject_Carrier_v1_PCB_Std.json](std_edition/BadEject_Carrier_v1_PCB_Std.json) | 立创EDA 标准版 PCB（`docType=3`） | 兼容标准版直接打开导入的 86.0 × 62.0 mm PCB（含全部焊盘、走线、过孔与底层铺铜边界） |
| [std_edition/BadEject_Carrier_v1_EasyEDA_Std.zip](std_edition/BadEject_Carrier_v1_EasyEDA_Std.zip) | 标准版打包压缩包 | 包含上述标准版原理图与 PCB 两份 JSON 文件 |
| [bom_jlcpcb.csv](bom_jlcpcb.csv) | 嘉立创 SMT 物料清单 | 与 [carrier_pcb_phase1/bom_jlcpcb.csv](../carrier_pcb_phase1/bom_jlcpcb.csv) 字节级一致（仅含一期 40 颗贴片件，二期 7 颗 DNP 默认排除） |
| [cpl_jlcpcb.csv](cpl_jlcpcb.csv) | 嘉立创 SMT 贴片坐标文件 | 与 [carrier_pcb_phase1/cpl_jlcpcb.csv](../carrier_pcb_phase1/cpl_jlcpcb.csv) 字节级一致（Top-Only 经济型单面贴片） |
| [badeject_easyeda_schematic.png](badeject_easyeda_schematic.png) | 原理图 2D 渲染预览 | 由程序直接解析 `.epro` 归档内的 `1.esch` 与 `.esym` 生成 |
| [badeject_easyeda_pcb.png](badeject_easyeda_pcb.png) | PCB 2D 渲染预览 | 由程序直接解析 `.epro` 归档内的 `.epcb` 与 `.efoo` 生成 |
| [generate_easyeda.py](generate_easyeda.py) | 自动化生成脚本 | 读取 KiCad 主真源并生成 `.epro`、标准版 JSON/ZIP 及同步 BOM/CPL |
| [render_easyeda_preview.py](render_easyeda_preview.py) | 预览渲染脚本 | 纯 Python + Pillow 直接解析 `.epro` 绘制上述两张 PNG |

---

## 二、预览图

### 原理图预览（A3 · 5 大功能分区）

![BadEject 立创EDA 专业版原理图预览](badeject_easyeda_schematic.png)

### PCB 2D 预览（`86.0 × 62.0 mm` · 2 层 FR4 · Top-Only SMT）

![BadEject 立创EDA 专业版 PCB 预览](badeject_easyeda_pcb.png)

---

## 三、如何打开与打样

### 1. Windows 一键下载到本地 `D:\AI\PCB1\BadEject`

双击运行仓库中的 [scripts/download_easyeda_to_d.bat](../../scripts/download_easyeda_to_d.bat)，脚本会自动创建 `D:\AI\PCB1\BadEject` 及 `std_edition\` 子目录，从 GitHub 下载本目录全部 9 个工程与预览文件并校验文件完整性，完成后自动打开文件夹。

### 2. 在立创EDA 专业版（推荐）中打开

1. 打开 **立创EDA 专业版（EasyEDA Pro V2.2+）**。
2. 选择菜单：**文件 → 打开 → 工程文件（`.epro`）**，选中 `D:\AI\PCB1\BadEject\BadEject_Carrier_v1.epro`。
3. 切换至 PCB 文档后，**按 `Shift + B` 重建铺铜**，使底层 `BOT_GND` 实心铺铜按避让规则生成完整铜皮。
4. 点击 **设计 → 检查 DRC（检验设计规则）**，确认与预设的 `JLCPCB Capability(Two Layers Board)` 规则一致。
5. 如需下单打样：选择 **导出 → PCB 制板文件（Gerber）**；贴片下单时直接上传本目录下的 `bom_jlcpcb.csv` 与 `cpl_jlcpcb.csv`（二期 DNP 的 7 颗器件在原理图与 BOM 中均已标记 `"Add into BOM": "no"`）。

### 3. 在立创EDA 标准版中打开

1. 打开 **立创EDA 标准版（EasyEDA Std）**。
2. 选择 **文件 → 打开 → EasyEDA...**，分别导入：
   - `std_edition\BadEject_Carrier_v1_SCH_Std.json`（原理图）
   - `std_edition\BadEject_Carrier_v1_PCB_Std.json`（PCB）
3. 在 PCB 界面执行 **工具 → 铺铜 → 重建所有铺铜（`Shift + B`）**，再检查 DRC。

---

## 四、一键重新生成与校验

```bash
# 重新生成立创EDA 专业版 .epro 与标准版 JSON/ZIP，并同步 BOM/CPL
python3 hardware/easyeda/generate_easyeda.py

# 直接从 .epro 重新渲染 2D PNG 预览
python3 hardware/easyeda/render_easyeda_preview.py

# 运行全套软硬件与立创EDA 一致性校验测试
python3 -m unittest discover -s tests -v
```
