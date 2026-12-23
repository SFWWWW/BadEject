/* BadEject Zero-Build Web Console Client */
(() => {
  const ZONES = [
    { id: 1, r: 0, c: 0, code: "Z1", name: "左前网前", x: 1.25, y: 7.85, shot: "net_shot" },
    { id: 2, r: 0, c: 1, code: "Z2", name: "中前网前", x: 3.05, y: 7.85, shot: "net_shot" },
    { id: 3, r: 0, c: 2, code: "Z3", name: "右前网前", x: 4.85, y: 7.85, shot: "net_shot" },
    { id: 4, r: 1, c: 0, code: "Z4", name: "左中平抽", x: 1.25, y: 10.10, shot: "drive" },
    { id: 5, r: 1, c: 1, code: "Z5", name: "中场回位", x: 3.05, y: 10.10, shot: "drop" },
    { id: 6, r: 1, c: 2, code: "Z6", name: "右中平抽", x: 4.85, y: 10.10, shot: "drive" },
    { id: 7, r: 2, c: 0, code: "Z7", name: "反手后场", x: 1.25, y: 12.35, shot: "clear" },
    { id: 8, r: 2, c: 1, code: "Z8", name: "中后底线", x: 3.05, y: 12.35, shot: "clear" },
    { id: 9, r: 2, c: 2, code: "Z9", name: "正手后场", x: 4.85, y: 12.35, shot: "clear" },
  ];

  const COURT_W = 6.10;
  const COURT_L = 13.40;
  const NET_Y = 6.70;
  const NET_H = 1.524;

  let selectedZoneId = 5;
  let latestState = null;
  let lutData = {};
  let lastSpokenCue = "";
  let simFlags = {
    inject_hw_estop: false,
    inject_heartbeat_loss: false,
    inject_jam: false,
    inject_proximity_person: false,
  };

  const $ = (id) => document.getElementById(id);

  async function apiPost(path, body = {}) {
    const res = await fetch(path, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    if (!res.ok) throw new Error(`${path} HTTP ${res.status}`);
    return res.json();
  }

  async function apiGet(path) {
    const res = await fetch(path);
    if (!res.ok) throw new Error(`${path} HTTP ${res.status}`);
    return res.json();
  }

  function speakCue(text) {
    if (!$("voice-enabled").checked || !text || text === lastSpokenCue) return;
    lastSpokenCue = text;
    if ("speechSynthesis" in window) {
      window.speechSynthesis.cancel();
      const u = new SpeechSynthesisUtterance(text);
      u.lang = "zh-CN";
      u.rate = 1.05;
      window.speechSynthesis.speak(u);
    }
  }

  function updateZoneUi(zoneId) {
    selectedZoneId = zoneId;
    const z = ZONES.find((item) => item.id === zoneId) || ZONES[4];
    $("selected-zone-label").value = `${z.code} ${z.name}`;
    $("lut-zone-tag").textContent = z.code;
    const entry = lutData[String(zoneId)] || { delta_rpm: 0, delta_pitch_deg: 0, delta_yaw_deg: 0 };
    $("lut-rpm").value = entry.delta_rpm;
    $("lut-pitch").value = entry.delta_pitch_deg;
    $("lut-yaw").value = entry.delta_yaw_deg;
  }

  function renderPlan(plan) {
    if (!plan) return;
    $("plan-title").textContent = `${plan.title_zh}（共 ${plan.total_balls} 球 · 软限速 ${plan.safety_speed_limit_pct}%）`;
    const ul = $("diag-list");
    ul.innerHTML = "";
    (plan.diagnoses || []).forEach((d) => {
      const li = document.createElement("li");
      li.textContent = d;
      ul.appendChild(li);
    });
    const stepsDiv = $("plan-steps");
    stepsDiv.innerHTML = "";
    (plan.steps || []).forEach((s) => {
      const span = document.createElement("span");
      span.className = "step-chip";
      span.textContent = `${s.zone_code} ${s.shot_label_zh} ×${s.reps}`;
      stepsDiv.appendChild(span);
    });
  }

  const UPPER_ZONES = [
    { id: 1, r: 0, c: 0, code: "U1", x0: 0, y0: 4.50, w: COURT_W / 3, h: 2.20 },
    { id: 2, r: 0, c: 1, code: "U2", x0: COURT_W / 3, y0: 4.50, w: COURT_W / 3, h: 2.20 },
    { id: 3, r: 0, c: 2, code: "U3", x0: (COURT_W * 2) / 3, y0: 4.50, w: COURT_W / 3, h: 2.20 },
    { id: 4, r: 1, c: 0, code: "U4", x0: 0, y0: 2.10, w: COURT_W / 3, h: 2.40 },
    { id: 5, r: 1, c: 1, code: "U5", x0: COURT_W / 3, y0: 2.10, w: COURT_W / 3, h: 2.40 },
    { id: 6, r: 1, c: 2, code: "U6", x0: (COURT_W * 2) / 3, y0: 2.10, w: COURT_W / 3, h: 2.40 },
    { id: 7, r: 2, c: 0, code: "U7", x0: 0, y0: 0.0, w: COURT_W / 3, h: 2.10 },
    { id: 8, r: 2, c: 1, code: "U8", x0: COURT_W / 3, y0: 0.0, w: COURT_W / 3, h: 2.10 },
    { id: 9, r: 2, c: 2, code: "U9", x0: (COURT_W * 2) / 3, y0: 0.0, w: COURT_W / 3, h: 2.10 },
  ];

  function drawCourt(state) {
    const canvas = $("court-canvas");
    const ctx = canvas.getContext("2d");
    const W = canvas.width;
    const H = canvas.height;
    ctx.clearRect(0, 0, W, H);

    // Full-court viewport maps y in [-0.35, 13.75], x in [-0.35, 6.45]
    const xMin = -0.35, xMax = COURT_W + 0.35;
    const yMin = -0.35, yMax = COURT_L + 0.35;
    const pad = 22;
    const sx = (W - pad * 2) / (xMax - xMin);
    const sy = (H - pad * 2) / (yMax - yMin);
    const toX = (x) => pad + (x - xMin) * sx;
    const toY = (y) => pad + (y - yMin) * sy;

    // Green court surface
    ctx.fillStyle = "#0e3b2e";
    ctx.fillRect(toX(0), toY(0), COURT_W * sx, COURT_L * sy);

    // Subtle upper-half U1-U9 grid for incoming shot prediction
    const inc = state?.latest_incoming_prediction;
    const incActiveZone = inc && inc.stage !== "collecting" ? inc.upper_zone_id : -1;
    UPPER_ZONES.forEach((uz) => {
      const ux0 = toX(uz.x0);
      const uy0 = toY(uz.y0);
      const uw = uz.w * sx;
      const uh = uz.h * sy;
      const isHit = uz.id === incActiveZone;
      ctx.fillStyle = isHit ? "rgba(244, 114, 182, 0.25)" : "rgba(148, 163, 184, 0.03)";
      ctx.fillRect(ux0, uy0, uw, uh);
      ctx.strokeStyle = isHit ? "#f472b6" : "rgba(226, 232, 240, 0.14)";
      ctx.lineWidth = isHit ? 2.0 : 0.8;
      ctx.strokeRect(ux0, uy0, uw, uh);
      ctx.fillStyle = isHit ? "#f9a8d4" : "rgba(148, 163, 184, 0.55)";
      ctx.font = isHit ? "bold 11px sans-serif" : "10px sans-serif";
      ctx.fillText(uz.code, ux0 + 6, uy0 + 14);
    });

    // 9-grid overlay on lower half (y >= 6.70)
    const rowBounds = [NET_Y, NET_Y + 2.20, NET_Y + 4.60, COURT_L];
    const colBounds = [0, COURT_W / 3, (COURT_W * 2) / 3, COURT_W];
    ZONES.forEach((z) => {
      const x0 = toX(colBounds[z.c]);
      const y0 = toY(rowBounds[z.r]);
      const cw = (colBounds[z.c + 1] - colBounds[z.c]) * sx;
      const ch = (rowBounds[z.r + 1] - rowBounds[z.r]) * sy;
      ctx.fillStyle = z.id === selectedZoneId ? "rgba(250, 204, 21, 0.24)" : "rgba(34, 211, 238, 0.05)";
      ctx.fillRect(x0, y0, cw, ch);
      ctx.strokeStyle = z.id === selectedZoneId ? "#facc15" : "rgba(226, 232, 240, 0.22)";
      ctx.lineWidth = z.id === selectedZoneId ? 2.2 : 1;
      ctx.strokeRect(x0, y0, cw, ch);

      ctx.fillStyle = z.id === selectedZoneId ? "#fde047" : "#94a3b8";
      ctx.font = "bold 12px sans-serif";
      ctx.fillText(z.code, x0 + 8, y0 + 17);
      ctx.font = "11px sans-serif";
      ctx.fillText(z.name, x0 + 8, y0 + 32);
    });

    // Court boundary lines
    ctx.strokeStyle = "#e2e8f0";
    ctx.lineWidth = 2;
    ctx.strokeRect(toX(0), toY(0), COURT_W * sx, COURT_L * sy);
    // Singles side lines
    ctx.strokeStyle = "rgba(226, 232, 240, 0.5)";
    ctx.lineWidth = 1.2;
    ctx.beginPath();
    ctx.moveTo(toX(0.46), toY(0)); ctx.lineTo(toX(0.46), toY(COURT_L));
    ctx.moveTo(toX(COURT_W - 0.46), toY(0)); ctx.lineTo(toX(COURT_W - 0.46), toY(COURT_L));
    ctx.stroke();

    // Net line
    ctx.strokeStyle = "#f8fafc";
    ctx.lineWidth = 3.5;
    ctx.setLineDash([8, 5]);
    ctx.beginPath();
    ctx.moveTo(toX(-0.2), toY(NET_Y)); ctx.lineTo(toX(COURT_W + 0.2), toY(NET_Y));
    ctx.stroke();
    ctx.setLineDash([]);
    ctx.fillStyle = "#f8fafc";
    ctx.font = "bold 11px sans-serif";
    ctx.fillText("球网 NET (1.524m)", toX(0.1), toY(NET_Y) - 6);

    // Launcher marker & yaw aim ray (clipped cleanly inside court boundary)
    const lx = 3.05, ly = 4.70;
    const yawDeg = state?.telemetry?.yaw_deg ?? 0;
    const yawRad = (yawDeg * Math.PI) / 180;
    const sYaw = Math.sin(yawRad), cYaw = Math.cos(yawRad);
    let rayLen = 8.2;
    if (sYaw > 1e-4) rayLen = Math.min(rayLen, (COURT_W - lx) / sYaw);
    if (sYaw < -1e-4) rayLen = Math.min(rayLen, (0 - lx) / sYaw);
    if (cYaw > 1e-4) rayLen = Math.min(rayLen, (COURT_L - ly) / cYaw);
    ctx.strokeStyle = "rgba(56, 189, 248, 0.55)";
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.moveTo(toX(lx), toY(ly));
    ctx.lineTo(toX(lx + sYaw * rayLen), toY(ly + cYaw * rayLen));
    ctx.stroke();

    ctx.fillStyle = "#38bdf8";
    ctx.beginPath();
    ctx.arc(toX(lx), toY(ly), 9, 0, Math.PI * 2);
    ctx.fill();
    ctx.fillStyle = "#e0f2fe";
    ctx.font = "bold 10px sans-serif";
    ctx.fillText("BadEject", toX(lx) - 22, toY(ly) - 12);

    // Incoming shuttle few-frame predicted arc (pink)
    if (inc?.predicted_points_3d?.length > 1) {
      ctx.strokeStyle = "#f472b6";
      ctx.lineWidth = 2.2;
      ctx.setLineDash([5, 3]);
      ctx.beginPath();
      inc.predicted_points_3d.forEach((p, idx) => {
        if (idx === 0) ctx.moveTo(toX(p.x), toY(p.y));
        else ctx.lineTo(toX(p.x), toY(p.y));
      });
      ctx.stroke();
      ctx.setLineDash([]);

      // Observed 3D points (if available)
      (inc.observed_points || []).forEach((pt) => {
        if (pt.x != null && pt.y != null) {
          ctx.fillStyle = "#fbcfe8";
          ctx.beginPath();
          ctx.arc(toX(pt.x), toY(pt.y), 3.2, 0, Math.PI * 2);
          ctx.fill();
        }
      });

      // Predicted landing marker
      ctx.strokeStyle = "#f472b6";
      ctx.lineWidth = 2;
      ctx.beginPath();
      ctx.arc(toX(inc.predicted_landing_x), toY(inc.predicted_landing_y), 6.5, 0, Math.PI * 2);
      ctx.stroke();
    }

    // Active solved trajectory top-down line
    const sol = state?.latest_solution;
    if (sol?.trajectory?.points_3d?.length) {
      ctx.strokeStyle = "#22d3ee";
      ctx.lineWidth = 2.5;
      ctx.beginPath();
      sol.trajectory.points_3d.forEach((p, idx) => {
        if (idx === 0) ctx.moveTo(toX(p.x), toY(p.y));
        else ctx.lineTo(toX(p.x), toY(p.y));
      });
      ctx.stroke();

      ctx.strokeStyle = "#facc15";
      ctx.lineWidth = 2;
      ctx.beginPath();
      ctx.arc(toX(sol.target_x), toY(sol.target_y), 7, 0, Math.PI * 2);
      ctx.stroke();
    }

    // Recent simulated landings scatter
    (state?.recent_landings || []).forEach((pt, idx) => {
      ctx.fillStyle = `rgba(249, 115, 22, ${Math.max(0.22, 1 - idx * 0.045)})`;
      ctx.beginPath();
      ctx.arc(toX(pt.x), toY(pt.y), 4.2, 0, Math.PI * 2);
      ctx.fill();
    });

    // Virtual athlete position + Mode C prediction arrow
    const pose = state?.latest_pose;
    if (pose) {
      ctx.fillStyle = "#34d399";
      ctx.beginPath();
      ctx.arc(toX(pose.player_x), toY(pose.player_y), 8, 0, Math.PI * 2);
      ctx.fill();
      ctx.strokeStyle = "#052e1e";
      ctx.lineWidth = 2;
      ctx.stroke();

      const oppDec = state?.latest_opponent_decision;
      const dec = state?.last_decision;
      const predPt = state?.coach_policy === "simulated_opponent" && oppDec
        ? { x: oppDec.predicted_player_x, y: oppDec.predicted_player_y }
        : (dec ? { x: dec.predicted_x, y: dec.predicted_y } : null);
      if (predPt) {
        ctx.strokeStyle = "#a78bfa";
        ctx.setLineDash([4, 4]);
        ctx.beginPath();
        ctx.moveTo(toX(pose.player_x), toY(pose.player_y));
        ctx.lineTo(toX(predPt.x), toY(predPt.y));
        ctx.stroke();
        ctx.setLineDash([]);
      }
    }
  }

  function drawElevation(state) {
    const canvas = $("elevation-canvas");
    const ctx = canvas.getContext("2d");
    const W = canvas.width;
    const H = canvas.height;
    ctx.clearRect(0, 0, W, H);

    const yMin = 0.0, yMax = COURT_L + 0.4;
    const zMin = 0.0, zMax = 4.6;
    const padL = 34, padR = 16, padT = 18, padB = 26;
    const toX = (y) => padL + ((y - yMin) / (yMax - yMin)) * (W - padL - padR);
    const toZ = (z) => H - padB - ((z - zMin) / (zMax - zMin)) * (H - padT - padB);

    // Ground & grid
    ctx.strokeStyle = "#1e293b";
    ctx.lineWidth = 1;
    for (let z = 1; z <= 4; z++) {
      ctx.beginPath();
      ctx.moveTo(padL, toZ(z));
      ctx.lineTo(W - padR, toZ(z));
      ctx.stroke();
      ctx.fillStyle = "#64748b";
      ctx.font = "10px sans-serif";
      ctx.fillText(`${z}m`, 8, toZ(z) + 3);
    }
    ctx.strokeStyle = "#475569";
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.moveTo(padL, toZ(0));
    ctx.lineTo(W - padR, toZ(0));
    ctx.stroke();

    // Net post
    ctx.strokeStyle = "#f8fafc";
    ctx.lineWidth = 3;
    ctx.beginPath();
    ctx.moveTo(toX(NET_Y), toZ(0));
    ctx.lineTo(toX(NET_Y), toZ(NET_H));
    ctx.stroke();
    ctx.fillStyle = "#e2e8f0";
    ctx.font = "10px sans-serif";
    ctx.fillText("NET 1.52m", toX(NET_Y) - 24, toZ(0) + 15);

    // Launcher height marker
    ctx.fillStyle = "#38bdf8";
    ctx.fillRect(toX(4.70) - 4, toZ(1.18), 8, toZ(0) - toZ(1.18));

    // Incoming player return arc (pink)
    const inc = state?.latest_incoming_prediction;
    if (inc?.predicted_points_3d?.length > 1) {
      ctx.strokeStyle = "#f472b6";
      ctx.lineWidth = 2.0;
      ctx.setLineDash([5, 3]);
      ctx.beginPath();
      inc.predicted_points_3d.forEach((p, i) => {
        if (i === 0) ctx.moveTo(toX(p.y), toZ(p.z));
        else ctx.lineTo(toX(p.y), toZ(p.z));
      });
      ctx.stroke();
      ctx.setLineDash([]);
    }

    const sol = state?.latest_solution;
    if (sol?.trajectory?.points_3d?.length) {
      const tr = sol.trajectory;
      ctx.strokeStyle = tr.clears_net ? "#22d3ee" : "#ef4444";
      ctx.lineWidth = 2.6;
      ctx.beginPath();
      tr.points_3d.forEach((p, i) => {
        if (i === 0) ctx.moveTo(toX(p.y), toZ(p.z));
        else ctx.lineTo(toX(p.y), toZ(p.z));
      });
      ctx.stroke();

      $("traj-meta").textContent =
        `过网净高: ${tr.net_clearance_m ?? "--"} m · 弧顶: ${tr.apex_height_m} m · 误差: ${sol.landing_error_m} m`;
    }
  }

  function applyState(state) {
    latestState = state;
    $("meta-ver").textContent = `SW v${state.sw_version} · HW v${state.hw_spec_version} · ${state.protocol_version}`;

    const tel = state.telemetry;
    const led = $("state-led");
    led.className = "logo-dot";
    if (tel) {
      $("state-label").textContent = tel.state_label_zh;
      if (tel.state === 6 || tel.state === 7 || tel.state === 5) led.classList.add("red");
      else if (tel.state === 1 || tel.state === 3 || tel.state === 4) led.classList.add("yellow");
      $("tel-rpm").textContent = `RPM: ${tel.rpm_l} / ${tel.rpm_r}`;
      $("tel-angles").textContent = `俯仰 ${tel.pitch_deg.toFixed(1)}° · 偏角 ${tel.yaw_deg.toFixed(1)}°`;
      $("tel-bus").textContent = `${tel.bus_v.toFixed(1)}V · ${tel.shot_count}球`;
      $("fault-status").textContent = tel.faults?.length ? `故障: ${tel.faults.join(", ")}` : "无故障";
    }

    // Device pills
    const onlineTypes = new Set((state.devices || []).filter((d) => d.online).map((d) => String(d.device_type)));
    document.querySelectorAll("#device-pills .pill[data-dev]").forEach((el) => {
      const ok = onlineTypes.has(el.dataset.dev);
      el.classList.toggle("online", ok);
      el.classList.toggle("offline", !ok);
    });

    // Cue & voice
    if (state.latest_cue_zh) {
      $("cue-text").textContent = state.latest_cue_zh;
      speakCue(state.latest_cue_zh);
    }

    // Mode C decision (simulated opponent or classic predictive coach)
    if (state.coach_policy === "simulated_opponent" && state.latest_opponent_decision) {
      const od = state.latest_opponent_decision;
      const tag = od.followed_style ? "按风格" : "变线";
      $("dec-target").textContent = od.should_hold_fire
        ? `暂不回球（${od.style_name_zh}）`
        : `${od.zone_code} ${od.zone_name_zh} · ${od.shot_label_zh} [${od.style_name_zh}/${tag}] (限速 ${od.speed_limit_pct}%)`;
      $("dec-reason").textContent = od.reason_zh;
      if (od.timing) {
        const tm = od.timing;
        const ok = tm.can_match_real_opponent;
        const pill = $("dec-timing");
        pill.className = ok ? "timing-pill" : "timing-pill lag";
        pill.textContent = `PREPARE ${tm.hw_prep_ms}ms · 延迟击发 ${tm.scheduled_fire_delay_ms}ms · 剩余飞行 ${tm.remaining_flight_ms}ms · ${ok ? "实时跟得上" : `滞后 +${tm.cadence_lag_ms}ms`}`;
      } else {
        $("dec-timing").className = "timing-pill";
        $("dec-timing").textContent = "开球/预备回合";
      }
    } else if (state.last_decision) {
      const d = state.last_decision;
      $("dec-target").textContent = `${d.zone_code} ${d.zone_name_zh} · ${d.shot_label_zh} (限速 ${d.speed_limit_pct}%)`;
      $("dec-reason").textContent = d.reason_zh;
      $("dec-timing").className = "timing-pill";
      $("dec-timing").textContent = `前馈预偏 lead=${d.lead_time_s}s`;
    }

    const inc = state.latest_incoming_prediction;
    if (inc) {
      $("dec-incoming").textContent =
        `来球预测 [${inc.stage} · ${inc.frames_used}帧/${inc.observation_window_ms}ms/${inc.observation_mode}]：` +
        `${inc.upper_zone_code} ${inc.upper_zone_name_zh} · ${inc.incoming_shot_label_zh} (置信度 ${Math.round((inc.confidence || 0) * 100)}%, ±${inc.uncertainty_m}m)`;
    }

    // Causal KPIs
    const chain = (state.recent_chains || [])[0];
    $("kpi-split").textContent = chain?.split_reaction_ms != null ? `${chain.split_reaction_ms} ms` : "-- ms";
    $("kpi-chain").textContent = chain?.kinetic_chain_ms != null ? `${chain.kinetic_chain_ms} ms` : "-- ms";
    $("kpi-heel").textContent = `${Math.round((state.step_summary?.heel_ratio ?? 0) * 100)}%`;
    $("kpi-arm").textContent = `CCI ${state.arm_summary?.cci?.toFixed(2) ?? "--"} · -${state.arm_summary?.mdf_drop_pct?.toFixed(0) ?? 0}%`;

    // Recording badge
    const rec = state.recording;
    if (rec) {
      $("rec-badge").textContent = rec.active ? `录制中 (${rec.storage_backend})` : "未录制";
      const total = Object.values(rec.counts || {}).reduce((a, b) => a + b, 0);
      $("rec-count").textContent = `${total} 样本`;
    }

    // Event log
    const log = $("event-log");
    log.innerHTML = (state.latest_events || [])
      .map((e) => `[#${e.shot_id}] ${e.event_name} (retry=${e.retry_cnt}, aux=${e.aux_val})`)
      .join("<br/>");

    drawCourt(state);
    drawElevation(state);
  }

  // Click court canvas to select lower-half 9-grid zone
  $("court-canvas").addEventListener("click", (ev) => {
    const rect = ev.target.getBoundingClientRect();
    const cx = ((ev.clientX - rect.left) / rect.width) * ev.target.width;
    const cy = ((ev.clientY - rect.top) / rect.height) * ev.target.height;
    const pad = 22;
    const xMin = -0.35, xMax = COURT_W + 0.35;
    const yMin = -0.35, yMax = COURT_L + 0.35;
    const x = xMin + ((cx - pad) / (ev.target.width - pad * 2)) * (xMax - xMin);
    const y = yMin + ((cy - pad) / (ev.target.height - pad * 2)) * (yMax - yMin);
    if (y >= NET_Y && y <= COURT_L && x >= 0 && x <= COURT_W) {
      const d = y - NET_Y;
      const r = d < 2.2 ? 0 : (d < 4.6 ? 1 : 2);
      const c = x < COURT_W / 3 ? 0 : (x <= (COURT_W * 2) / 3 ? 1 : 2);
      const z = ZONES.find((it) => it.r === r && it.c === c);
      if (z) {
        updateZoneUi(z.id);
        $("shot-type").value = z.shot;
        apiPost("/api/v1/ejector/solve", { zone_id: z.id, shot_type: z.shot });
      }
    }
  });

  // Tabs
  document.querySelectorAll(".tab").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".tab").forEach((b) => b.classList.remove("active"));
      document.querySelectorAll(".tab-body").forEach((p) => p.classList.remove("active"));
      btn.classList.add("active");
      $(`tab-${btn.dataset.tab}`).classList.add("active");
    });
  });

  // Safety bar actions
  $("speed-limit-slider").addEventListener("input", (e) => {
    $("speed-limit-val").textContent = `${e.target.value}%`;
  });
  $("speed-limit-slider").addEventListener("change", (e) => {
    apiPost("/api/v1/training/mode", {
      mode: latestState?.active_mode || "mode_a",
      running: Boolean(latestState?.drill_running),
      speed_limit_pct: Number(e.target.value),
    });
  });
  $("btn-arm").onclick = () => apiPost("/api/v1/ejector/arm");
  $("btn-disarm").onclick = () => apiPost("/api/v1/ejector/disarm");
  $("btn-reset").onclick = () => apiPost("/api/v1/ejector/reset_fault");
  $("btn-estop").onclick = () => apiPost("/api/v1/ejector/estop", { reason_code: 1 });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" || (e.key === " " && e.target.tagName !== "INPUT")) {
      e.preventDefault();
      apiPost("/api/v1/ejector/estop", { reason_code: 1 });
    }
  });

  // Mode A actions
  $("btn-solve").onclick = () =>
    apiPost("/api/v1/ejector/solve", { zone_id: selectedZoneId, shot_type: $("shot-type").value });
  $("btn-prepare").onclick = () =>
    apiPost("/api/v1/ejector/prepare", { zone_id: selectedZoneId, shot_type: $("shot-type").value });
  $("btn-fire").onclick = () =>
    apiPost("/api/v1/ejector/fire", { zone_id: selectedZoneId, shot_type: $("shot-type").value, mode: 0 });
  $("btn-start-preset").onclick = () =>
    apiPost("/api/v1/training/mode", {
      mode: "mode_a",
      running: true,
      preset_id: $("preset-select").value,
      speed_limit_pct: Number($("speed-limit-slider").value),
    }).then((r) => renderPlan(r.active_plan));
  $("btn-stop-drill").onclick = () =>
    apiPost("/api/v1/training/mode", { mode: latestState?.active_mode || "mode_a", running: false });

  // LUT controls
  $("btn-lut-save").onclick = async () => {
    const r = await apiPost("/api/v1/calibration/lut", {
      zone_id: selectedZoneId,
      delta_rpm: Number($("lut-rpm").value || 0),
      delta_pitch_deg: Number($("lut-pitch").value || 0),
      delta_yaw_deg: Number($("lut-yaw").value || 0),
    });
    lutData = r.lut;
  };
  $("btn-lut-reset").onclick = async () => {
    const r = await apiPost("/api/v1/calibration/lut/reset");
    lutData = r.lut;
    updateZoneUi(selectedZoneId);
  };

  // Mode B actions
  $("btn-rp-novice").onclick = async () => {
    const r = await apiPost("/api/v1/import/rallypaw", { sample_id: "novice_backhand_weak", side: "lower" });
    renderPlan(r.plan);
  };
  $("btn-rp-varsity").onclick = async () => {
    const r = await apiPost("/api/v1/import/rallypaw", { sample_id: "varsity_fatigue_timing", side: "lower" });
    renderPlan(r.plan);
  };
  $("rp-file-input").addEventListener("change", async (e) => {
    const file = e.target.files[0];
    if (!file) return;
    const text = await file.text();
    const parsed = JSON.parse(text);
    const r = await apiPost("/api/v1/import/rallypaw", { analytics: parsed, side: "lower" });
    renderPlan(r.plan);
  });
  $("btn-start-modeb").onclick = () =>
    apiPost("/api/v1/training/mode", { mode: "mode_b", running: true });
  $("btn-stop-modeb").onclick = () =>
    apiPost("/api/v1/training/mode", { mode: "mode_b", running: false });

  // Mode C & Simulated Opponent actions
  $("coach-policy").addEventListener("change", (e) => {
    apiPost("/api/v1/training/mode", {
      mode: "mode_c",
      running: Boolean(latestState?.drill_running),
      policy: e.target.value,
      opponent_style: $("opponent-style").value,
      style_adherence_pct: Number($("style-adherence-slider").value),
      min_predict_frames: Number($("min-frames-select").value),
    });
  });
  $("opponent-style").addEventListener("change", (e) => {
    apiPost("/api/v1/opponent/config", { style_id: e.target.value });
  });
  $("style-adherence-slider").addEventListener("input", (e) => {
    $("style-adherence-val").textContent = `${e.target.value}%`;
  });
  $("style-adherence-slider").addEventListener("change", (e) => {
    apiPost("/api/v1/opponent/config", { style_adherence_pct: Number(e.target.value) });
  });
  $("min-frames-select").addEventListener("change", (e) => {
    apiPost("/api/v1/opponent/config", { min_predict_frames: Number(e.target.value) });
  });
  $("sim-cam-mode").addEventListener("change", (e) => {
    apiPost("/api/v1/simulator/config", { sim_camera_mode: e.target.value });
  });
  $("athlete-profile").addEventListener("change", (e) => {
    apiPost("/api/v1/simulator/config", { athlete_profile: e.target.value });
  });
  $("btn-start-modec").onclick = () =>
    apiPost("/api/v1/training/mode", {
      mode: "mode_c",
      running: true,
      policy: $("coach-policy").value,
      opponent_style: $("opponent-style").value,
      style_adherence_pct: Number($("style-adherence-slider").value),
      min_predict_frames: Number($("min-frames-select").value),
      speed_limit_pct: Number($("speed-limit-slider").value),
    });
  $("btn-stop-modec").onclick = () =>
    apiPost("/api/v1/training/mode", { mode: "mode_c", running: false });

  // Recording actions
  $("btn-rec-start").onclick = () =>
    apiPost("/api/v1/recording/start", {
      athlete_name: $("rec-athlete").value || "社团精训队员",
      mode: latestState?.active_mode || "mode_a",
    });
  $("btn-rec-stop").onclick = () => apiPost("/api/v1/recording/stop");

  // Fault injection toggles
  const faultBtns = [
    ["btn-inj-wd", "inject_heartbeat_loss"],
    ["btn-inj-hw", "inject_hw_estop"],
    ["btn-inj-jam", "inject_jam"],
    ["btn-inj-prox", "inject_proximity_person"],
  ];
  faultBtns.forEach(([id, key]) => {
    $(id).onclick = async () => {
      simFlags[key] = !simFlags[key];
      $(id).classList.toggle("active", simFlags[key]);
      await apiPost("/api/v1/simulator/config", { [key]: simFlags[key] });
    };
  });

  // WebSocket live stream with auto-reconnect
  function connectWs() {
    const proto = location.protocol === "https:" ? "wss" : "ws";
    const ws = new WebSocket(`${proto}://${location.host}/ws/v1/stream`);
    ws.onmessage = (ev) => {
      try { applyState(JSON.parse(ev.data)); } catch (_) {}
    };
    ws.onclose = () => setTimeout(connectWs, 1200);
  }

  async function init() {
    try {
      const lutRes = await apiGet("/api/v1/calibration/lut");
      lutData = lutRes.lut || {};
      updateZoneUi(5);
      await apiPost("/api/v1/ejector/solve", { zone_id: 5, shot_type: "drop" });
    } catch (_) {}
    connectWs();
  }
  init();
})();
