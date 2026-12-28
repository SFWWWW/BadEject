# BadEject 硬件工程总览（`HW v0.1.0`）

> 本目录收纳 **BadEject 一期（≤ ¥1,000 纯自研轻量双轴羽毛球发球机）** 的全部可复现硬件工程文件：嘉立创经济型单面 SMT 载板（KiCad / BOM / CPL / 2D 预览与原理图）以及核心 3D 打印结构件（OpenSCAD 源码 / 水密二值 STL / 结构示意图）。

---

## 目录导航

| 模块 | 路径 | 说明 |
| :--- | :--- | :--- |
| **硬件版本号真源** | [VERSION](VERSION) | 当前为 `0.1.0`（与 `BadArm` 保持同源软硬件独立版本管理） |
| **一期采购 BOM 与防卡设计指南** | [docs/02_bom_and_mechanical_guide.md](../docs/02_bom_and_mechanical_guide.md) | ¥677–927 淘宝采购清单、6 大避坑指南、球场动力学验算与二期旧球防卡预留方案 |
| **嘉立创 ESP32-S3 通用载板** | [carrier_pcb_phase1/](carrier_pcb_phase1/) | `86.0 × 62.0 mm` 2 层 FR4 单面经济型 SMT，含 `ESP32-S3 SuperMini` 插座、双 ESC / 三路舵机防误转下拉、肖特基抗掉电隔离、物理急停检测及 4 组二期 DNP 预留口（光电防卡/辅助拨球/超声波近距/测速） |
| **立创EDA 工程与 v2 MCP 重画指令** | [easyeda/](easyeda/) | 含 **[EASYEDA_MCP_REBUILD_INSTRUCTION.md](easyeda/EASYEDA_MCP_REBUILD_INSTRUCTION.md)**（闭环 13 项审查问题，供本地立创EDA 专业版 MCP 调用官方系统库从零重画 `BadEject_Carrier_v2`）与 v1 合成参考文件（**勿直接打样**）；Windows 用 [scripts/download_easyeda_to_d.ps1](../scripts/download_easyeda_to_d.ps1) 一键下载至 `D:\AI\PCB1\BadEject` |
| **核心 3D 打印机械件** | [mechanical/](mechanical/) | Ø68 mm 摩擦轮毂、全封闭双轮安全防护发射膛（含光电孔预留）、Ø75 mm 极简分球座、双轴云台支架（OpenSCAD + 4 份已校验水密流形 STL） |

---

## 一键重新生成与自动化校验

```bash
# 1. 重新生成 KiCad 工程 + BOM/CPL（自动执行零重叠/LVS/线距 DRC 检查）
python3 hardware/carrier_pcb_phase1/generate_carrier_kicad.py

# 2. 重新渲染 2D PCB 布局图与系统原理框图
python3 hardware/carrier_pcb_phase1/render_pcb_preview.py

# 3. 重新生成立创EDA 专业版 .epro 与标准版 JSON/ZIP 并渲染预览
python3 hardware/easyeda/generate_easyeda.py
python3 hardware/easyeda/render_easyeda_preview.py

# 4. 重新生成 4 份水密二值 STL 与机械总览图
python3 hardware/mechanical/generate_mech_stl.py

# 5. 运行全套软硬件与立创EDA 自动化校验测试
python3 -m unittest discover -s tests -v
```
