# 04 RK4 羽毛球弹道解算、九宫格标定与双模离线 AI 设计

> 对应实现：[backend/ballistics.py](../backend/ballistics.py) · [backend/ai_engine.py](../backend/ai_engine.py)

---

## 一、RK4 二次空气阻力 3D 弹道模型（与 `RallyPaw` 同源）

标准羽毛球飞行由二次空气阻力主导，取特征阻力长度 $L_\text{drag} = 4.60\,\text{m}$、重力加速度 $g = 9.81\,\text{m/s}^2$：

$$\frac{d\mathbf{p}}{dt} = \mathbf{v}, \qquad \frac{d\mathbf{v}}{dt} = (0, 0, -g) - \frac{\|\mathbf{v}\|}{L_\text{drag}}\mathbf{v}$$

- **默认发球机坐标**：上半场 `(3.05, 4.70, 1.18) m`（距网 `2.00 m`，枪口离地 `1.18 m`），面向下半场 `y ∈ [6.70, 13.40] m`。
- **摩擦轮转速换算**：轮径 `D = 0.068 m`、滑动加速系数 `η = 0.62`：
  $$v_0 = \eta \cdot \pi D \cdot \frac{\text{RPM}}{60}$$
- **两级逆向求解器**：
  1. 水平偏角直解 `yaw = clamp(atan2(dx, dy), -32°, +32°)`；
  2. 按球种设定合理仰角带（例如网前球 `18°–30°` 以越过 `1.524 m` 网高、高远球 `30°–44°`、平抽 `10°–20°`），先粗网格搜索再局部缩放精搜 `(v0, pitch)`，**硬性优先保证过网净高 `net_clearance_m >= 0.06 m`**，再最小化落点误差与球种风格偏离；
  3. 施加新手软限速百分比（`speed_limit_pct ∈ [40, 100]`）与 **9 宫格实机标定查表（`CalibrationLUT`）** 偏置。

---

## 二、九宫格编码（1:1 对齐 `RallyPaw` `LandingZoneStats`）

| 行 \ 列 | 左（`x < 2.033 m`） | 中（`2.033..4.067 m`） | 右（`x > 4.067 m`） |
| :--- | :---: | :---: | :---: |
| **前场（距网 `< 2.20 m`）** | `Z1` `(1.25, 7.85)` | `Z2` `(3.05, 7.85)` | `Z3` `(4.85, 7.85)` |
| **中场（距网 `2.20..4.60 m`）** | `Z4` `(1.25, 10.10)` | `Z5` `(3.05, 10.10)` | `Z6` `(4.85, 10.10)` |
| **后场（距网 `>= 4.60 m`）** | `Z7` `(1.25, 12.35)` | `Z8` `(3.05, 12.35)` | `Z9` `(4.85, 12.35)` |

> 说明：目标点中心按单打安全边线（内缩 `0.46 m`）设置，避免标定微偏时直接出界。

---

## 三、双模全离线 AI 智能训练架构

### 3.1 `AIPlannerProvider` 可插拔接口
`backend/ai_engine.py` 定义抽象基类 `AIPlannerProvider`，一期默认实现 `LocalRuleAIPlanner`（100% 离线确定性运行，断网体育馆可用），二期可零侵入挂载云端 LLM 生成更丰富的周期化训练处方。

### 3.2 Mode B｜数据驱动纠错训练计划
融合三端输入自动生成诊断结论（`diagnoses`）与渐进式球路序列（`steps`）：
- **`RallyPaw`**：`biomechanics.lower.top_tips`（肘角/击球点高度/架拍/鞭打速度/转体）、`tactical_metrics.lower`（步法直达率、效率分、攻击九宫格均衡度）、`landing_zones.lower_half`（薄弱区域）；
- **`BadStep`**：后跟压力占比（`>45%` 判定站桩/重心偏后）、分腿启动反应延迟（`>360 ms`）、外翻预警；
- **`BadArm`**：前臂僵硬指数 `CCI`（`>=0.50` 提醒握拍过紧）、鞭打内旋峰值角速度、中值频率疲劳下降（`MDF drop >= 15%` 时自动将处方软限速下调保护）。

### 3.3 Mode C｜实时动作预判与两阶段前馈（`PREPARE` + `FIRE`）
针对一期 25–35 kg 金属舵机转向延迟（约 150–350 ms）与拨球落入延迟（约 180 ms）：
1. 基于实时站位与速度矢量进行 `0.45 s` 前向位置外推；
2. 支持三种策略自由切换：
   - **`anti_recovery`（反回位调动）**：向球员回位移动方向的对侧空当区喂球；
   - **`weakness_attack`（弱点打击）**：优先压制历史/实时薄弱区（如反手后场 `Z7` 或右前网前 `Z3`）；
   - **`corrective_feed`（动作纠错喂球）**：检测到肘角偏小/握拍僵硬/后跟偏重时，自动降低球速并喂送舒适击球点配合语音提示纠错；
3. 拍间提前下发 **`EJECTOR_CMD_PREPARE (0x31)`** 预偏云台并预热摩擦轮，待到达击发窗口立即下发 **`EJECTOR_CMD_FIRE (0x32)`**，显著压缩体感响应延迟。

---

## 四、自由训练模拟对手模式与机身少帧预测（`simulated_opponent`）

> 对应实现：[backend/incoming_predictor.py](../backend/incoming_predictor.py) · [backend/opponent_engine.py](../backend/opponent_engine.py)

为尽可能还原真实有对手对打节奏，Mode C 新增 `policy="simulated_opponent"`，将“球员来球少帧早预测 → 对手球风混合决策 → 硬件延迟前馈调度”串联成闭环：

### 4.1 机身摄像头少帧早锁预测（`FewFrameShuttlePredictor`）
- **对称对手半场九宫格（`U1–U9`）**：与下半场 `Z1–Z9` 镜像对齐（`y ∈ [0, 6.70] m`，行按距网 `<2.20 / 2.20..4.60 / ≥4.60 m` 划分，列按左/中/右三分场地）。
- **纯标准库 RK4 + Levenberg–Marquardt 拟合**：仅需 **3–5 帧（30 FPS 下约 67–133 ms）** 即可完成初速与落点锁定（`early_lock` / `refined`）：
  - **3D 观测模式（`x, y, z`）**：先用二次空气阻力解析反演速度初值，再做 6 轮阻尼高斯–牛顿迭代；
  - **机身单目像素模式（`u_px, v_px`）**：经机身前向针孔模型 `BodyCameraModel` 投射射线，结合球员击球纵深先验 `player_y_hint` 与多起点初速搜索（`-10 / -17 / -25 / -34 m/s`）最小化像素重投影误差；
  - 输出预测落点、对手可击球拦截点 `(strike_x, strike_y, strike_z, strike_t_s)`、`U1–U9` 高斯概率分布及来球分类（`tight_net` / `short_loose` / `flat_drive` / `deep_clear` / `drop_push` / `out_or_net`）。

### 4.2 预设对手风格与遵循比例混合采样（`SimulatedOpponentEngine`）
内置 5 种典型球风画像（`OPPONENT_STYLES`）：
- `balanced`（全能均衡型）
- `aggressive_attacker`（进攻压迫型）
- `defensive_puller`（四方球拉吊消耗型）
- `net_trickster`（网前控球/变速型）
- `backhand_hunter`（反手弱点压制型）

每次决策按以下四层联合打分：
1. **物理可行回球矩阵**：例如来球为贴网小球（`tight_net`）时仅允许放网/挑球/高远，严禁不合理的下压平抽；
2. **阻尼回位外推与空当/反回位评分**：依据球员当前位置与速度 `(vx, vy)` 在阻尼时间 `tau_eff = tau * exp(-0.45 * tau)` 外推对方击球瞬间站位，奖励拉开空当与反向牵制并惩罚连续同区重复；
3. **风格遵循百分比（`style_adherence_pct ∈ [0, 100]`）**：以该概率从风格效用 Softmax 分布 `P_style` 采样，否则从弱化风格偏置的变线分布 `P_variation` 采样，既体现球风又保留真实对抗的随机变化；
4. **穿戴护栏**：融合 `BadArm`（疲劳 `MDF drop >= 15%` 限速 `<= 68%`、僵硬 `CCI >= 0.50` 限速 `<= 75%`）与 `BadStep`（后跟重心/外翻预警）进行自动降速保护。

### 4.3 硬件延迟预算与两阶段前馈对齐（`TimingBudget`）
结合实机云台角速度（`180°/s`）、摩擦轮升速斜率（`18,000 RPM/s`）与分球下落延迟（`180 ms`）：
- 在第 3 帧 `early_lock` 瞬间**立即**下发 `PREPARE (0x31)` 让舵机与双轮与来球飞行并行预偏；
- 计算 `ideal_fire_delay_ms = max(0, remaining_flight_ms - feeder_drop_ms)` 与 `scheduled_fire_delay_ms = max(hw_prep_ms, ideal_fire_delay_ms)`，并标记 `can_match_real_opponent`（`cadence_lag_ms <= 60 ms`）；
- 若预测出界或下网则自动取消击发并重开回合；若第 4 帧 `refined` 发生落区切换且距击发 `> 150 ms`，支持动态微调重发 `PREPARE`。

