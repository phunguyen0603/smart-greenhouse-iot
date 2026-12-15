/**
 * Smart Greenhouse — Frontend Application Logic
 * Swiss Precision Lab UI: zero-flicker polling, focus preservation, safe DOM updates.
 */
(function () {
  "use strict";

  const VALID_TABS = ["overview", "nodes", "analytics", "irrigation", "settings"];

  const state = {
    activeTab: "overview",
    hours: 6,
    snapshot: null,
    pollTimer: null,
    lastCommandSig: "",
    lastControlSig: "",
    lastNodesSig: "",
    activeSliderKey: null,
    sliderValues: {},
    confirmHandler: null,
    lastAiRecommendations: null,
    settingsLoaded: false,
    irrigationLoaded: false,
    alertsLoaded: false,
    fastPollUntil: 0,
    pendingCommandIds: new Set(),
    refreshInFlight: false,
    refreshQueued: false,
    expandedControlNodes: {},
  };

  // ---------------- Utilities ----------------

  function esc(val) {
    if (val === null || val === undefined) return "";
    return String(val)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function $(id) {
    return document.getElementById(id);
  }

  function showToast(msg, kind) {
    const stack = $("toast-stack");
    if (!stack) return;
    const el = document.createElement("div");
    el.className = "toast" + (kind === "warn" ? " toast-warn" : kind === "danger" ? " toast-danger" : "");
    el.textContent = msg;
    stack.appendChild(el);
    setTimeout(() => {
      if (el.parentNode) el.parentNode.removeChild(el);
    }, 3600);
  }

  async function apiJson(url, opts) {
    const res = await fetch(url, {
      headers: { "Content-Type": "application/json" },
      ...opts,
    });
    const text = await res.text();
    let data = {};
    try {
      data = text ? JSON.parse(text) : {};
    } catch (_) {
      data = { detail: text };
    }
    if (!res.ok) {
      const err = new Error(data.detail || `HTTP ${res.status}`);
      err.status = res.status;
      err.data = data;
      throw err;
    }
    return data;
  }

  function openConfirm(title, desc, onConfirm, danger) {
    const dlg = $("confirm-dialog");
    $("confirm-title").textContent = title;
    $("confirm-desc").textContent = desc;
    const okBtn = $("confirm-ok");
    okBtn.className = danger ? "btn btn-danger" : "btn btn-primary";
    state.confirmHandler = onConfirm;
    if (typeof dlg.showModal === "function") {
      dlg.showModal();
    } else {
      dlg.setAttribute("open", "open");
    }
  }

  function closeConfirm() {
    const dlg = $("confirm-dialog");
    state.confirmHandler = null;
    if (typeof dlg.close === "function") {
      if (dlg.open) dlg.close();
    } else {
      dlg.removeAttribute("open");
    }
  }

  function fmtTime(ms) {
    if (!ms) return "--:--:--";
    const d = new Date(Number(ms));
    if (Number.isNaN(d.getTime())) return "--:--:--";
    return d.toLocaleTimeString("vi-VN", { hour12: false });
  }

  function isFocusedInside(el) {
    return el && document.activeElement && el.contains(document.activeElement);
  }

  // ---------------- Tab Routing ----------------

  function setTab(tabName, updateHash) {
    const next = VALID_TABS.includes(tabName) ? tabName : "overview";
    state.activeTab = next;
    if (updateHash !== false && window.location.hash !== `#${next}`) {
      history.replaceState(null, "", `#${next}`);
    }

    document.querySelectorAll(".nav-tab").forEach((btn) => {
      const active = btn.dataset.tab === next;
      btn.classList.toggle("active", active);
      btn.setAttribute("aria-selected", active ? "true" : "false");
    });

    VALID_TABS.forEach((t) => {
      const panel = $(`tab-${t}`);
      if (panel) panel.hidden = t !== next;
    });

    if (next === "analytics" && state.snapshot) {
      requestAnimationFrame(() => drawChartsFromSnapshot(state.snapshot));
    } else if (next === "irrigation") {
      loadIrrigation();
      loadAlerts();
    } else if (next === "settings") {
      loadSettings(true);
    }
  }

  // ---------------- Command & Preference Actions ----------------

  async function sendCommand(nodeId, method, params, label, switchManual) {
    try {
      const res = await apiJson("/api/command", {
        method: "POST",
        body: JSON.stringify({
          node_id: nodeId,
          method,
          params,
          switch_manual: Boolean(switchManual),
        }),
      });
      if (res && res.command_id !== undefined && res.command_id !== null) {
        state.pendingCommandIds.add(Number(res.command_id));
      }
      state.fastPollUntil = Date.now() + 4000;
      showToast(`Đã gửi lệnh ${label} — đang chờ thiết bị xác nhận.`);
      setTimeout(() => refreshSnapshot(true), 120);
    } catch (err) {
      showToast(err.message || "Không thể gửi lệnh điều khiển.", "danger");
      await refreshSnapshot(true);
    }
  }

  async function setControlMode(mode) {
    try {
      await apiJson("/api/control-mode", {
        method: "POST",
        body: JSON.stringify({ mode }),
      });
      showToast(mode === "AUTO" ? "Đã bật chế độ TỰ ĐỘNG (100% do CoreIOT RuleChain điều khiển)." : "Đã chuyển sang chế độ THỦ CÔNG (Người vận hành làm chủ).");
      await refreshSnapshot(true);
    } catch (err) {
      showToast(err.message, "danger");
    }
  }

  async function updatePreferences(payload, toastMsg) {
    try {
      await apiJson("/api/preferences", {
        method: "POST",
        body: JSON.stringify(payload),
      });
      if (toastMsg) showToast(toastMsg);
      await refreshSnapshot(true);
    } catch (err) {
      showToast(err.message, "danger");
    }
  }

  // ---------------- Snapshot Rendering ----------------

  function renderTopBarAndBanners(snap) {
    const conn = snap.connection || {};
    const prefs = snap.preferences || {};

    $("dot-gateway").className = "dot " + (conn.gateway_online ? "dot-ok" : "dot-danger");
    $("dot-usb").className = "dot " + (conn.serial_connected ? "dot-ok" : "dot-warn");
    $("dot-mqtt").className = "dot " + (conn.mqtt_connected ? "dot-ok" : "dot-warn");
    $("demo-pill").hidden = !prefs.demo_mode;
    $("demo-banner").hidden = !prefs.demo_mode;

    const showConnWarn = !prefs.demo_mode && !conn.is_live;
    $("conn-banner").hidden = !showConnWarn;
    if (showConnWarn) {
      $("conn-banner-text").textContent = conn.summary || "Gateway ngoại tuyến.";
    }

    const unack = (snap.alerts_summary && snap.alerts_summary.unack_count) || 0;
    const badge = $("nav-alert-badge");
    badge.hidden = unack <= 0;
    badge.textContent = unack > 99 ? "99+" : String(unack);

    // Zone dropdown
    const zoneSel = $("nav-zone-select");
    if (!isFocusedInside(zoneSel.parentElement)) {
      const zHtml = (snap.zones || [])
        .map((z) => `<option value="${esc(z.zone_id)}">${esc(z.name || z.zone_id)}</option>`)
        .join("");
      if (zoneSel.innerHTML !== zHtml) zoneSel.innerHTML = zHtml;
      zoneSel.value = snap.active_zone ? snap.active_zone.zone_id : prefs.active_zone;
      const curZoneObj = (snap.zones || []).find((z) => z.zone_id === zoneSel.value);
      zoneSel.title = curZoneObj ? `${curZoneObj.name} (${curZoneObj.zone_id})` : zoneSel.value;
    }

    $("btn-estop").disabled = Boolean(prefs.demo_mode);
  }

  function renderOverviewKPIs(snap) {
    const latest = snap.latest || {};
    const prefs = snap.preferences || {};
    const th = (snap.active_zone && snap.active_zone.thresholds) || {};

    // TinyML Pill
    const aiPill = $("ov-tinyml-pill");
    if (!latest.has_valid_climate) {
      aiPill.className = "pill pill-muted";
      aiPill.textContent = "TinyML: Chưa có dữ liệu";
    } else if (latest.ai_state === 1) {
      aiPill.className = "pill pill-warn";
      aiPill.textContent = "TinyML: Sốc nhiệt / Khô (HEAT_STRESS_DRY)";
    } else if (latest.ai_state === 2) {
      aiPill.className = "pill pill-danger";
      aiPill.textContent = "TinyML: Nguy cơ nấm mốc (DISEASE_MOLD_RISK)";
    } else {
      aiPill.className = "pill pill-ok";
      aiPill.textContent = "TinyML: Tối ưu (OPTIMAL)";
    }

    $("ov-crop-name").textContent = prefs.crop_profile || "General Greenhouse";
    $("ov-source-name").textContent = latest.active_source || "Chưa xác định";
    $("ov-updated-at").textContent = latest.updated_at_str || "--:--:--";

    const isAuto = prefs.control_mode === "AUTO";
    const authority = (snap.connection && snap.connection.control_authority) || (isAuto ? "AUTO_CLOUD" : "MANUAL");
    const mqttOnline = Boolean(snap.connection && snap.connection.mqtt_connected);
    $("ctrl-mode-manual").classList.toggle("active", !isAuto);
    $("ctrl-mode-auto").classList.toggle("active", isAuto);
    $("ctrl-mode-manual").disabled = Boolean(prefs.demo_mode);
    $("ctrl-mode-auto").disabled = Boolean(prefs.demo_mode);

    const authPill = $("ctrl-authority-pill");
    if (authPill) {
      if (authority === "AUTO_CLOUD") {
        if (!prefs.demo_mode && !mqttOnline) {
          authPill.className = "pill pill-warn";
          authPill.textContent = "Chủ quyền: CoreIOT RuleChain (Mất mạng)";
        } else {
          authPill.className = "pill pill-info";
          authPill.textContent = "Chủ quyền: CoreIOT RuleChain";
        }
      } else {
        authPill.className = "pill pill-muted";
        authPill.textContent = "Chủ quyền: Thủ công";
      }
    }

    if (latest.has_valid_climate && typeof latest.temperature === "number") {
      $("kpi-temp").textContent = latest.temperature.toFixed(1);
      const dt = Number(latest.temp_delta || 0);
      $("kpi-temp-delta").textContent = `Δ ${dt >= 0 ? "+" : ""}${dt.toFixed(2)} °C`;
      $("kpi-humi").textContent = latest.humidity.toFixed(1);
      const dh = Number(latest.humi_delta || 0);
      $("kpi-humi-delta").textContent = `Δ ${dh >= 0 ? "+" : ""}${dh.toFixed(2)} %`;
      $("kpi-vpd").textContent = latest.vpd.toFixed(2);
      const vLo = Number(th.vpd_low ?? 0.45);
      const vHi = Number(th.vpd_high ?? 1.8);
      $("kpi-vpd-state").textContent =
        latest.vpd < vLo ? "Quá ẩm (dễ nấm)" : latest.vpd > vHi ? "Quá khô (stress)" : "Trong vùng tối ưu";
    } else {
      $("kpi-temp").textContent = "--";
      $("kpi-temp-delta").textContent = "Δ --";
      $("kpi-humi").textContent = "--";
      $("kpi-humi-delta").textContent = "Δ --";
      $("kpi-vpd").textContent = "--";
      $("kpi-vpd-state").textContent = "Chưa có dữ liệu";
    }

    $("kpi-temp-target").textContent = `Mục tiêu: ${Number(th.temp_low ?? 18).toFixed(0)}–${Number(th.temp_high ?? 33).toFixed(0)}°C`;
    $("kpi-humi-target").textContent = `Mục tiêu: ${Number(th.humi_low ?? 45).toFixed(0)}–${Number(th.humi_high ?? 88).toFixed(0)}%`;
    $("kpi-vpd-target").textContent = `Mục tiêu: ${Number(th.vpd_low ?? 0.45).toFixed(2)}–${Number(th.vpd_high ?? 1.8).toFixed(2)}`;

    if (typeof latest.soil_moisture === "number") {
      $("kpi-soil").textContent = latest.soil_moisture.toFixed(1);
      $("kpi-soil-unit").hidden = false;
      $("kpi-soil-source").textContent = latest.soil_source || "Đầu dò đất";
    } else {
      $("kpi-soil").textContent = "Chưa gắn";
      $("kpi-soil-unit").hidden = true;
      $("kpi-soil-source").textContent = "Không phát hiện cảm biến đất";
    }

    // Secondary extended sensors (Lux, CO2, RS485 Air/Soil NPK/EC/pH)
    const extItems = [];
    if (typeof latest.lux === "number") {
      extItems.push(`<div class="ext-item">Ánh sáng: <strong>${latest.lux.toFixed(0)} lux</strong></div>`);
    }
    if (typeof latest.co2 === "number") {
      extItems.push(`<div class="ext-item">CO2: <strong>${latest.co2.toFixed(0)} ppm</strong></div>`);
    }
    (latest.all_rs485 || []).forEach(({ host, probe }) => {
      if (!probe) return;
      const meta = formatRs485LabelAndMetrics(probe);
      const ec = meta.hasEcPh ? ` · EC ${Number(probe.ec || 0).toFixed(0)} µS/cm` : "";
      const ph = meta.hasEcPh ? ` · pH ${Number(probe.ph || 0).toFixed(1)}` : "";
      const npk = meta.hasNpk
        ? ` · NPK ${Number(probe.n || 0).toFixed(0)}-${Number(probe.p || 0).toFixed(0)}-${Number(probe.k || 0).toFixed(0)}`
        : "";
      extItems.push(
        `<div class="ext-item">${esc(meta.label)} (${esc(host)}): <strong>${Number(probe.temp || 0).toFixed(1)}°C / ${Number(probe.moist || 0).toFixed(1)}%</strong>${esc(ec + ph + npk)}</div>`
      );
    });

    const extRow = $("ext-metrics-row");
    extRow.hidden = extItems.length === 0;
    extRow.innerHTML = extItems.join("");
  }

  function formatRs485LabelAndMetrics(probe) {
    const tId = Number(probe.type || 0);
    const rawName = String(probe.name || probe.type_name || "");
    const isAir = probe.role === "air" || tId === 4 || /air/i.test(rawName);
    const label = isAir ? "Nhiệt/Ẩm không khí RS485" : rawName || "RS485";
    const hasEcPh = !isAir && (tId === 1 || tId === 2 || Number(probe.ec || 0) > 0 || Number(probe.ph || 0) > 0.1);
    const hasNpk = !isAir && (tId === 1 || Number(probe.n || 0) > 0 || Number(probe.p || 0) > 0 || Number(probe.k || 0) > 0);
    return { isAir, label, hasEcPh, hasNpk };
  }

  function renderDeviceControlCard(node, isMaster, demoMode, isAuto, isSim = false) {
    const caps = new Set(node.caps_list || []);
    const online = Boolean(node.online);
    const lockAct = demoMode || isAuto || (!isMaster && !online);
    const lockLightLcd = demoMode || (!isMaster && !online);
    const nodeKey = isMaster ? "Master-YoloUNO" : node.mac;
    const showAllPorts = Boolean(state.expandedControlNodes[nodeKey]);

    const simMasterFallback = isMaster && isSim && node.caps_mask === 0;
    const hasFan = caps.has("fan") || Boolean(node.fan_state) || simMasterFallback || showAllPorts;
    const hasPump = caps.has("pump") || Boolean(node.pump_state) || simMasterFallback || showAllPorts;
    const hasLight = caps.has("grow_light") || Boolean(node.light_state) || simMasterFallback || showAllPorts;
    const hasLcd = caps.has("lcd");
    const missingOptionalPorts =
      online && (!caps.has("fan") || !caps.has("pump") || !caps.has("grow_light"));
    const portToggleBtn =
      missingOptionalPorts || showAllPorts
        ? `<button type="button" class="btn btn-sm" data-toggle-ports="${esc(nodeKey)}">${showAllPorts ? "Thu gọn cổng" : "Hiện đủ cổng D3/D5/D7"}</button>`
        : "";

    const sliderKey = isMaster ? "master_fan" : `slave_${node.mac}_fan`;
    const curFanSpd =
      state.activeSliderKey === sliderKey && state.sliderValues[sliderKey] !== undefined
        ? state.sliderValues[sliderKey]
        : Number(node.fan_speed ?? (node.fan_state ? 100 : 0));

    const capLabels = (node.caps_list || []).join(", ") || (isSim ? "Mô phỏng" : "Chưa phát hiện ngoại vi");
    const metricBits = [];
    if (typeof node.temp === "number") metricBits.push(`${node.temp.toFixed(1)}°C`);
    if (typeof node.humi === "number") metricBits.push(`${node.humi.toFixed(1)}%RH`);
    if (typeof node.soil === "number") metricBits.push(`Đất ${node.soil.toFixed(1)}%`);

    let rowsHtml = "";
    if (hasFan) {
      rowsHtml += `
        <div class="actuator-row">
          <div class="actuator-info">
            <span class="actuator-label">Quạt thông gió (PWM)</span>
            <span class="pill ${node.fan_state ? "pill-ok" : "pill-muted"} mono">${node.fan_state ? `BẬT ${Number(node.fan_speed || 0)}%` : "TẮT"}</span>
          </div>
          <div class="actuator-controls">
            <div class="range-wrap">
              <input type="range" min="0" max="100" step="10" value="${curFanSpd}"
                data-slider-key="${esc(sliderKey)}" ${lockAct ? "disabled" : ""} aria-label="Tốc độ quạt ${esc(node.device_id)}" />
              <span class="mono" data-slider-val="${esc(sliderKey)}" style="min-width:36px; text-align:right;">${curFanSpd}%</span>
            </div>
            <button type="button" class="btn btn-sm" data-cmd-fan="${esc(isMaster ? "Master" : node.mac)}" data-slider-key="${esc(sliderKey)}" ${lockAct ? "disabled" : ""}>Áp dụng</button>
            <button type="button" class="btn btn-sm" data-cmd="1" data-node="${esc(isMaster ? "Master" : node.mac)}" data-method="${isMaster ? "setStateFAN" : "SLAVE_CMD"}" data-kind="fan" data-val="0" ${lockAct ? "disabled" : ""}>Tắt</button>
          </div>
        </div>`;
    }

    if (hasPump) {
      rowsHtml += `
        <div class="actuator-row">
          <div class="actuator-info">
            <span class="actuator-label">Máy bơm tưới</span>
            <span class="pill ${node.pump_state ? "pill-ok" : "pill-muted"}">${node.pump_state ? "ĐANG BẬT" : "ĐANG TẮT"}</span>
          </div>
          <div class="actuator-controls">
            <button type="button" class="btn btn-sm btn-primary" data-pump-on="1" data-node="${esc(isMaster ? "Master" : node.mac)}" data-name="${esc(node.device_id)}" data-is-master="${isMaster ? "1" : "0"}" ${lockAct ? "disabled" : ""}>Bật bơm</button>
            <button type="button" class="btn btn-sm" data-cmd="1" data-node="${esc(isMaster ? "Master" : node.mac)}" data-method="${isMaster ? "setStatePUMP" : "SLAVE_CMD"}" data-kind="pump" data-val="0" ${lockAct ? "disabled" : ""}>Tắt bơm</button>
          </div>
        </div>`;
    }

    if (hasLight) {
      rowsHtml += `
        <div class="actuator-row">
          <div class="actuator-info">
            <span class="actuator-label">Đèn quang hợp (RGB · D7)</span>
            <span class="pill ${node.light_state ? "pill-ok" : "pill-muted"}">${node.light_state ? "ĐANG BẬT" : "ĐANG TẮT"}</span>
          </div>
          <div class="actuator-controls">
            <button type="button" class="btn btn-sm" data-cmd="1" data-node="${esc(isMaster ? "Master" : node.mac)}" data-method="${isMaster ? "setStateLED" : "SLAVE_CMD"}" data-kind="light" data-val="1" ${lockLightLcd ? "disabled" : ""}>Bật đèn</button>
            <button type="button" class="btn btn-sm" data-cmd="1" data-node="${esc(isMaster ? "Master" : node.mac)}" data-method="${isMaster ? "setStateLED" : "SLAVE_CMD"}" data-kind="light" data-val="0" ${lockLightLcd ? "disabled" : ""}>Tắt đèn</button>
          </div>
        </div>`;
    }

    if (hasLcd) {
      rowsHtml += `
        <div class="actuator-row">
          <div class="actuator-info">
            <span class="actuator-label">Đèn nền LCD</span>
            <span class="pill ${node.lcd_state ? "pill-ok" : "pill-muted"}">${node.lcd_state ? "BẬT" : "TẮT"}</span>
          </div>
          <div class="actuator-controls">
            <button type="button" class="btn btn-sm" data-cmd="1" data-node="${esc(isMaster ? "Master" : node.mac)}" data-method="${isMaster ? "setStateLCD" : "SLAVE_CMD"}" data-kind="lcd" data-val="1" ${lockLightLcd ? "disabled" : ""}>Bật LCD</button>
            <button type="button" class="btn btn-sm" data-cmd="1" data-node="${esc(isMaster ? "Master" : node.mac)}" data-method="${isMaster ? "setStateLCD" : "SLAVE_CMD"}" data-kind="lcd" data-val="0" ${lockLightLcd ? "disabled" : ""}>Tắt LCD</button>
          </div>
        </div>`;
    }

    if (!rowsHtml) {
      rowsHtml = `<p class="muted">Node này không có cơ cấu chấp hành nào được gắn.</p>`;
    }

    return `
      <article class="card">
        <div class="device-card-head">
          <div>
            <div class="device-title-row">
              <span class="dot ${online ? "dot-ok" : "dot-danger"}"></span>
              <span>${esc(node.device_id)}</span>
              <span class="pill pill-muted">${esc(node.zone_id || "ZONE_A")}</span>
            </div>
            <div class="device-sub">
              ${isMaster ? "Master USB Serial" : `MAC <span class="mono">${esc(node.mac)}</span>`}
              · Thiết bị: ${esc(capLabels)}
              ${metricBits.length ? ` · <span class="mono">${esc(metricBits.join(" | "))}</span>` : ""}
            </div>
          </div>
          <div class="toolbar-group">
            ${portToggleBtn}
            <span class="pill ${online ? "pill-ok" : "pill-danger"}">${online ? "Trực tuyến" : "Mất kết nối"}</span>
          </div>
        </div>
        <div class="actuator-list">${rowsHtml}</div>
      </article>`;
  }

  function renderOverviewControls(snap) {
    const prefs = snap.preferences || {};
    const demoMode = Boolean(prefs.demo_mode);
    const isSim = !demoMode && Boolean(snap.connection && snap.connection.mode === "SIMULATION");
    const isAuto = prefs.control_mode === "AUTO";
    const mqttOnline = Boolean(snap.connection && snap.connection.mqtt_connected);
    const slaves = snap.slaves || [];
    const activeZoneId = snap.active_zone ? snap.active_zone.zone_id : prefs.active_zone;

    $("ov-ctrl-hint").textContent = demoMode
      ? "Chế độ Demo đang bật — các nút điều khiển phần cứng tạm khóa để bảo vệ thiết bị."
      : isAuto && !mqttOnline
      ? "Chế độ TỰ ĐỘNG (100% CoreIOT RuleChain) — đang mất kết nối CoreIOT nên tự động hóa tạm dừng (Gateway đang lưu đệm SQLite T15). Chuyển sang THỦ CÔNG nếu cần điều khiển trực tiếp tại chỗ."
      : isAuto
      ? "Chế độ TỰ ĐỘNG — CoreIOT RuleChain đảm nhận 100% điều khiển quạt & bơm (Gateway không chạy logic tự động cục bộ). Chuyển sang THỦ CÔNG để điều khiển tay."
      : "Chế độ THỦ CÔNG đang bật — bạn có toàn quyền bật/tắt Master và từng ESP-NOW Slave trên cả Local Dashboard và CoreIOT.";

    const zoneSlaves =
      (snap.zones || []).length > 1 && !demoMode
        ? slaves.filter((s) => s.zone_id === activeZoneId)
        : slaves;
    const displaySlaves = zoneSlaves.length > 0 ? zoneSlaves : slaves;

    const sig = JSON.stringify({
      demoMode,
      isSim,
      isAuto,
      master: snap.master,
      slaves: displaySlaves,
      expanded: state.expandedControlNodes,
    });

    const grid = $("device-controls-grid");
    if (!state.activeSliderKey && sig !== state.lastControlSig) {
      state.lastControlSig = sig;
      let html = renderDeviceControlCard(snap.master || {}, true, demoMode, isAuto, isSim);
      displaySlaves.forEach((s) => {
        html += renderDeviceControlCard(s, false, demoMode, isAuto, isSim);
      });
      grid.innerHTML = html;
    }

    // Mesh broadcast bar
    const meshBar = $("mesh-broadcast-bar");
    if (slaves.length > 0) {
      meshBar.hidden = false;
      const lockMesh = demoMode || isAuto;
      if (!isFocusedInside(meshBar) && state.activeSliderKey !== "mesh_fan") {
        const meshSpd = state.sliderValues["mesh_fan"] ?? 50;
        meshBar.innerHTML = `
          <div>
            <strong>Điều khiển đồng loạt (${slaves.length} Slave ESP-NOW)</strong>
            <div class="muted">Gửi lệnh chung tới toàn bộ Slave đang ghép nối (không tác động Master).</div>
          </div>
          <div class="actuator-controls">
            <div class="range-wrap">
              <input type="range" min="0" max="100" step="10" value="${meshSpd}" data-slider-key="mesh_fan" ${lockMesh ? "disabled" : ""} aria-label="Tốc độ quạt tất cả Slave" />
              <span class="mono" data-slider-val="mesh_fan" style="min-width:36px;">${meshSpd}%</span>
            </div>
            <button type="button" class="btn btn-sm" id="btn-mesh-fan" ${lockMesh ? "disabled" : ""}>Quạt tất cả Slave</button>
            <button type="button" class="btn btn-sm btn-primary" id="btn-mesh-pump-on" ${lockMesh ? "disabled" : ""}>Bật bơm tất cả</button>
            <button type="button" class="btn btn-sm" id="btn-mesh-pump-off" ${lockMesh ? "disabled" : ""}>Tắt bơm tất cả</button>
          </div>`;
      }
    } else {
      meshBar.hidden = true;
    }

    // Command ledger
    $("ov-buffer-cnt").textContent = String((snap.connection && snap.connection.offline_buffer_count) || 0);
    const cmds = (snap.commands || []).slice(0, 6);
    const cmdSig = JSON.stringify(cmds);
    if (cmdSig !== state.lastCommandSig) {
      state.lastCommandSig = cmdSig;
      const tbody = $("ov-command-rows");
      if (!cmds.length) {
        tbody.innerHTML = `<tr><td colspan="6" class="muted">Chưa có lệnh điều khiển nào được gửi.</td></tr>`;
      } else {
        const stMap = {
          CONFIRMED: ["pill-ok", "Đã xác nhận"],
          SENT: ["pill-info", "Đã gửi"],
          PENDING: ["pill-warn", "Đang chờ"],
          TIMEOUT: ["pill-danger", "Hết thời gian"],
          FAILED: ["pill-danger", "Thất bại"],
        };
        tbody.innerHTML = cmds
          .map((c) => {
            const st = String(c.status || "PENDING").toUpperCase();
            const [cls, lbl] = stMap[st] || ["pill-muted", st];
            return `
              <tr>
                <td class="mono">${fmtTime(c.updated_at || c.created_at)}</td>
                <td class="mono">${esc(c.node_id)}</td>
                <td class="mono">${esc(c.method)}</td>
                <td class="mono">${esc(c.params_json)}</td>
                <td><span class="pill ${cls}">${lbl}</span></td>
                <td class="muted">${esc(c.error_msg || "—")}</td>
              </tr>`;
          })
          .join("");
      }
    }
  }

  function renderNodesTab(snap) {
    const prefs = snap.preferences || {};
    const fusionSel = $("fusion-select");
    if (!isFocusedInside(fusionSel.parentElement)) {
      const fHtml = (snap.fusion_options || [])
        .map((o) => `<option value="${esc(o.value)}">${esc(o.label)}</option>`)
        .join("");
      if (fusionSel.innerHTML !== fHtml) fusionSel.innerHTML = fHtml;
      fusionSel.value = prefs.sensor_fusion_mode || "auto";
    }

    const roleSel = $("rs485-role-select");
    if (!isFocusedInside(roleSel.parentElement)) {
      roleSel.value = prefs.rs485_2reg_role || "auto";
    }

    const zones = snap.zones || [];
    const nodes = [
      { ...(snap.master || {}), isMaster: true, mac: "USB-Serial" },
      ...(snap.slaves || []).map((s) => ({ ...s, isMaster: false })),
    ];

    const sig = JSON.stringify({ nodes, zones });
    const tbody = $("nodes-table-rows");
    if (!isFocusedInside(tbody) && sig !== state.lastNodesSig) {
      state.lastNodesSig = sig;
      tbody.innerHTML = nodes
        .map((n) => {
          const nodeKey = n.isMaster ? "Master-YoloUNO" : n.mac;
          const zoneOpts = zones
            .map(
              (z) =>
                `<option value="${esc(z.zone_id)}" ${z.zone_id === n.zone_id ? "selected" : ""}>${esc(z.zone_id)}</option>`
            )
            .join("");

          const extParts = [];
          if (typeof n.lux === "number") extParts.push(`Lux: ${n.lux.toFixed(0)}`);
          if (typeof n.co2 === "number") extParts.push(`CO2: ${n.co2.toFixed(0)} ppm`);
          if (n.rs485) {
            const r = n.rs485;
            const meta = formatRs485LabelAndMetrics(r);
            const parts = [];
            if (meta.hasEcPh) parts.push(`EC:${Number(r.ec || 0).toFixed(0)}`, `pH:${Number(r.ph || 0).toFixed(1)}`);
            if (meta.hasNpk) parts.push(`NPK:${Number(r.n || 0)}-${Number(r.p || 0)}-${Number(r.k || 0)}`);
            if (parts.length) {
              extParts.push(`${meta.label} (${parts.join(", ")})`);
            } else {
              extParts.push(`${meta.label}: ${Number(r.temp || 0).toFixed(1)}°C / ${Number(r.moist || 0).toFixed(1)}%`);
            }
          }

          return `
            <tr>
              <td><strong>${esc(n.device_id)}</strong></td>
              <td>${n.isMaster ? "Master (ESP32-S3)" : "Slave (ESP-NOW)"}</td>
              <td class="mono">${esc(n.mac)}</td>
              <td>
                <select class="select node-zone-assign" style="height:28px; padding:0 6px; font-size:12.5px;" data-node-id="${esc(nodeKey)}" ${prefs.demo_mode ? "disabled" : ""} aria-label="Gán vùng cho ${esc(n.device_id)}">
                  ${zoneOpts}
                </select>
              </td>
              <td><span class="pill ${n.online ? "pill-ok" : "pill-danger"}">${n.online ? "Trực tuyến" : "Ngoại tuyến"}</span></td>
              <td class="mono">${typeof n.temp === "number" ? n.temp.toFixed(1) + "°C" : "—"}</td>
              <td class="mono">${typeof n.humi === "number" ? n.humi.toFixed(1) + "%" : "—"}</td>
              <td class="mono">${typeof n.vpd === "number" ? n.vpd.toFixed(2) : "—"}</td>
              <td class="mono">${typeof n.soil === "number" ? n.soil.toFixed(1) + "%" : "—"}</td>
              <td class="muted">${esc(extParts.join(" · ") || "—")}</td>
              <td class="mono">${n.isMaster ? (snap.latest && snap.latest.updated_at_str ? esc(snap.latest.updated_at_str) : "—") : fmtTime(n.updated_at_ms)}</td>
            </tr>`;
        })
        .join("");
    }
  }

  function drawChartsFromSnapshot(snap) {
    if (!window.GreenhouseCharts) return;
    const th = (snap.active_zone && snap.active_zone.thresholds) || {};
    window.GreenhouseCharts.renderClimateChart($("chart-climate"), $("tooltip-climate"), snap.series || [], th);
    window.GreenhouseCharts.renderVpdChart($("chart-vpd"), $("tooltip-vpd"), snap.series || [], th);
  }

  function renderAnalyticsTab(snap) {
    const latest = snap.latest || {};
    const prefs = snap.preferences || {};

    $("fc-temp").textContent = typeof latest.predicted_temp_60m === "number" ? latest.predicted_temp_60m.toFixed(1) : "--";
    $("fc-vpd").textContent = typeof latest.predicted_vpd_60m === "number" ? latest.predicted_vpd_60m.toFixed(2) : "--";

    const shockPill = $("fc-shock-pill");
    shockPill.className = "pill " + (latest.thermal_shock_risk ? "pill-danger" : "pill-ok");
    shockPill.textContent = latest.thermal_shock_risk ? "Nguy cơ sốc nhiệt cao" : "Bình thường";

    const dewPill = $("fc-dew-pill");
    dewPill.className = "pill " + (latest.dew_risk ? "pill-warn" : "pill-ok");
    dewPill.textContent = latest.dew_risk ? "Có nguy cơ đọng sương" : "An toàn";

    // Crop select & description
    const cropSel = $("ai-crop-select");
    const crops = snap.crop_profiles || [];
    if (!isFocusedInside(cropSel.parentElement)) {
      const cHtml = crops.map((c) => `<option value="${esc(c.name)}">${esc(c.name)}</option>`).join("");
      if (cropSel.innerHTML !== cHtml) cropSel.innerHTML = cHtml;
      cropSel.value = prefs.crop_profile || "General Greenhouse";
    }
    const pickedCrop = crops.find((c) => c.name === (cropSel.value || prefs.crop_profile));
    if (pickedCrop) {
      $("ai-crop-spec").textContent = `Ngưỡng tối ưu: ${pickedCrop.temp_opt[0]}–${pickedCrop.temp_opt[1]}°C · ${pickedCrop.humi_opt[0]}–${pickedCrop.humi_opt[1]}% RH · VPD ${pickedCrop.vpd_opt[0]}–${pickedCrop.vpd_opt[1]} kPa`;
    }

    $("ai-key-hint").textContent = snap.has_env_gemini_key
      ? "Đã phát hiện GEMINI_API_KEY từ biến môi trường (có thể để trống ô trên)."
      : "Chưa thấy GEMINI_API_KEY trong môi trường — vui lòng nhập khóa API.";

    if (state.activeTab === "analytics") {
      drawChartsFromSnapshot(snap);
    }
  }

  // ---------------- Safe Markdown Renderer for Gemini Output ----------------

  function formatInlineMd(text) {
    let s = esc(text);
    s = s.replace(/`([^`]+)`/g, "<code>$1</code>");
    s = s.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
    return s;
  }

  function renderSafeMarkdown(mdText) {
    const lines = String(mdText || "").split(/\r?\n/);
    const out = [];
    let inList = false;

    for (const rawLine of lines) {
      const line = rawLine.trim();
      if (!line) {
        if (inList) {
          out.push("</ul>");
          inList = false;
        }
        continue;
      }
      if (line.startsWith("### ")) {
        if (inList) {
          out.push("</ul>");
          inList = false;
        }
        out.push(`<h3>${formatInlineMd(line.slice(4))}</h3>`);
      } else if (line.startsWith("## ") || line.startsWith("# ")) {
        if (inList) {
          out.push("</ul>");
          inList = false;
        }
        out.push(`<h4>${formatInlineMd(line.replace(/^#+\s+/, ""))}</h4>`);
      } else if (line.startsWith("- ") || line.startsWith("* ")) {
        if (!inList) {
          out.push("<ul>");
          inList = true;
        }
        out.push(`<li>${formatInlineMd(line.slice(2))}</li>`);
      } else if (/^\d+\.\s+/.test(line)) {
        if (!inList) {
          out.push("<ul>");
          inList = true;
        }
        out.push(`<li>${formatInlineMd(line.replace(/^\d+\.\s+/, ""))}</li>`);
      } else {
        if (inList) {
          out.push("</ul>");
          inList = false;
        }
        out.push(`<p>${formatInlineMd(line)}</p>`);
      }
    }
    if (inList) out.push("</ul>");
    return out.join("");
  }

  // ---------------- Tab 4: Irrigation & Alerts ----------------

  async function loadIrrigation() {
    try {
      const data = await apiJson("/api/irrigation");
      state.irrigationLoaded = true;
      const sum = data.summary || {};
      $("irr-enabled-cnt").textContent = `${sum.enabled_count || 0}/${sum.total_rules || 0}`;
      $("irr-cycles-cnt").textContent = String(sum.total_cycles || 0);
      $("irr-liters-cnt").textContent = `${Number(sum.est_liters || 0).toFixed(2)} L`;

      // Populate node options for irrigation form
      const sel = $("irr-target");
      if (state.snapshot && !isFocusedInside(sel.parentElement)) {
        const opts = [`<option value="MASTER">Master-YoloUNO (MASTER)</option>`];
        (state.snapshot.slaves || []).forEach((s) => {
          opts.push(`<option value="${esc(s.mac)}">${esc(s.device_id)} (${esc(s.mac)})</option>`);
        });
        const oHtml = opts.join("");
        if (sel.innerHTML !== oHtml) sel.innerHTML = oHtml;
      }

      const rBody = $("irr-rules-rows");
      if (!data.rules.length) {
        rBody.innerHTML = `<tr><td colspan="5" class="muted">Chưa có quy tắc tưới tự động nào.</td></tr>`;
      } else {
        rBody.innerHTML = data.rules
          .map((r) => {
            const conds = [];
            if (r.auto_mode) conds.push(`Ẩm đất < ${Number(r.moisture_threshold).toFixed(0)}%`);
            if (r.schedule_enabled) conds.push(`Hẹn ${esc(r.schedule_time)}`);
            conds.push(`${r.duration_sec}s / nghỉ ${r.cooldown_min}p`);
            return `
              <tr>
                <td><strong>${esc(r.name)}</strong></td>
                <td class="mono">${esc(r.target_mac)}</td>
                <td>${esc(conds.join(" · "))}</td>
                <td><span class="pill ${r.enabled ? "pill-ok" : "pill-muted"}">${r.enabled ? "Đang bật" : "Tạm dừng"}</span></td>
                <td>
                  <div class="toolbar-group">
                    <button type="button" class="btn btn-sm" data-irr-toggle="${r.id}">${r.enabled ? "Tạm dừng" : "Bật"}</button>
                    <button type="button" class="btn btn-sm btn-danger-outline" data-irr-del="${r.id}" data-irr-name="${esc(r.name)}">Xóa</button>
                  </div>
                </td>
              </tr>`;
          })
          .join("");
      }

      const lBody = $("irr-logs-rows");
      if (!data.logs.length) {
        lBody.innerHTML = `<tr><td colspan="8" class="muted">Chưa ghi nhận chu kỳ tưới tự động nào.</td></tr>`;
      } else {
        lBody.innerHTML = data.logs
          .map(
            (l) => `
            <tr>
              <td class="mono">${esc(l.timestamp_str)}</td>
              <td>${esc(l.rule_name)}</td>
              <td class="mono">${esc(l.target_mac)}</td>
              <td>${esc(l.trigger_reason)}</td>
              <td class="mono">${l.moisture_pct !== null && l.moisture_pct !== undefined ? Number(l.moisture_pct).toFixed(1) : "—"}</td>
              <td class="mono">${esc(l.duration_sec)}</td>
              <td class="mono">${Number(l.water_estimate_ml || 0).toFixed(0)}</td>
              <td><span class="pill pill-info">${esc(l.status)}</span></td>
            </tr>`
          )
          .join("");
      }
    } catch (err) {
      showToast(err.message, "danger");
    }
  }

  async function loadAlerts() {
    const sev = $("al-sev-filter").value || "ALL";
    const etype = $("al-type-filter").value || "ALL";
    const ack = $("al-ack-filter").value || "ALL";
    const qs = new URLSearchParams({ severity: sev, event_type: etype, ack }).toString();
    $("link-export-csv").href = `/api/alerts/export.csv?${qs}`;

    try {
      const data = await apiJson(`/api/alerts?${qs}`);
      state.alertsLoaded = true;

      const typeSel = $("al-type-filter");
      if (!isFocusedInside(typeSel.parentElement)) {
        const prev = typeSel.value;
        const tOpts = [`<option value="ALL">Loại: Tất cả</option>`].concat(
          (data.event_types || []).map((t) => `<option value="${esc(t)}">${esc(t)}</option>`)
        );
        const tHtml = tOpts.join("");
        if (typeSel.innerHTML !== tHtml) {
          typeSel.innerHTML = tHtml;
          typeSel.value = (data.event_types || []).includes(prev) ? prev : "ALL";
        }
      }

      $("btn-ack-all").disabled = (data.unack_count || 0) === 0;

      const tbody = $("al-events-rows");
      if (!data.events.length) {
        tbody.innerHTML = `<tr><td colspan="6" class="muted">Không có cảnh báo hoặc sự kiện phù hợp bộ lọc.</td></tr>`;
      } else {
        const sevMap = {
          CRITICAL: ["pill-danger", "Nghiêm trọng"],
          WARNING: ["pill-warn", "Cảnh báo"],
          INFO: ["pill-info", "Thông tin"],
        };
        tbody.innerHTML = data.events
          .map((e) => {
            const [cls, lbl] = sevMap[e.severity] || ["pill-muted", e.severity];
            const isAck = Number(e.acknowledged) === 1;
            return `
              <tr>
                <td class="mono">${esc(e.timestamp_str)}</td>
                <td class="mono">${esc(e.node_id)}</td>
                <td class="mono">${esc(e.event_type)}</td>
                <td><span class="pill ${cls}">${lbl}</span></td>
                <td>${esc(e.description)}</td>
                <td>
                  ${
                    isAck
                      ? `<span class="muted">Đã xem</span>`
                      : `<button type="button" class="btn btn-sm" data-ack-id="${e.id}">Đã xem</button>`
                  }
                </td>
              </tr>`;
          })
          .join("");
      }
    } catch (err) {
      showToast(err.message, "danger");
    }
  }

  // ---------------- Tab 5: Settings & Zones ----------------

  async function loadSettings(forceFields) {
    try {
      const data = await apiJson("/api/settings");
      state.settingsLoaded = true;

      $("cfg-file-path").textContent = data.config_path || "gateway/config.yaml";
      $("info-broker").textContent = `${data.coreiot.broker}:${data.coreiot.port}`;
      $("info-token").textContent = data.coreiot.masked_token || "Chưa cấu hình";

      if (forceFields || !isFocusedInside($("form-gateway-config"))) {
        const ai = data.ai || {};
        const ser = data.serial || {};
        const gw = data.gateway_sync || {};
        $("cfg-temp-low").value = ai.temp_low_threshold ?? 18;
        $("cfg-temp-high").value = ai.temp_high_threshold ?? 33;
        $("cfg-humi-low").value = ai.humi_low_threshold ?? 45;
        $("cfg-humi-high").value = ai.humi_high_threshold ?? 88;
        $("cfg-vpd-low").value = ai.vpd_low_threshold ?? 0.45;
        $("cfg-vpd-high").value = ai.vpd_high_threshold ?? 1.8;
        $("cfg-sample-sec").value = ai.sample_interval_sec ?? 2;
        $("cfg-serial-port").value = ser.port || "COM3";
        $("cfg-req-hw").checked = Boolean(ser.require_hardware ?? true);
        $("cfg-auto-detect").checked = Boolean(ser.auto_detect ?? true);
        $("cfg-gw-sync").checked = Boolean(gw.enabled ?? false);
      }

      if (forceFields || !isFocusedInside($("form-preferences"))) {
        const p = data.preferences || {};
        $("pref-operator").value = p.operator_name || "Kỹ sư vận hành";
        $("pref-refresh").value = String(p.refresh_sec || 2);
        $("pref-demo-mode").checked = Boolean(p.demo_mode);
      }

      if (state.snapshot) {
        const zCrop = $("zone-crop-in");
        if (!isFocusedInside(zCrop.parentElement)) {
          const cHtml = (state.snapshot.crop_profiles || [])
            .map((c) => `<option value="${esc(c.name)}">${esc(c.name)}</option>`)
            .join("");
          if (zCrop.innerHTML !== cHtml) zCrop.innerHTML = cHtml;
        }
        renderZonesTable(state.snapshot.zones || []);
      }
    } catch (err) {
      showToast(err.message, "danger");
    }
  }

  function renderZonesTable(zones) {
    const tbody = $("zones-table-rows");
    if (!tbody) return;
    tbody.innerHTML = zones
      .map(
        (z) => `
        <tr>
          <td class="mono"><strong>${esc(z.zone_id)}</strong></td>
          <td>${esc(z.name)}</td>
          <td>${esc(z.crop_profile)}</td>
          <td class="mono">${Number(z.temp_low).toFixed(0)}–${Number(z.temp_high).toFixed(0)}°C · ${Number(z.humi_low).toFixed(0)}–${Number(z.humi_high).toFixed(0)}% · ${Number(z.vpd_low).toFixed(2)}–${Number(z.vpd_high).toFixed(2)}</td>
          <td>
            ${
              z.zone_id === "ZONE_A"
                ? `<span class="muted">Mặc định</span>`
                : `<button type="button" class="btn btn-sm btn-danger-outline" data-zone-del="${esc(z.zone_id)}">Xóa</button>`
            }
          </td>
        </tr>`
      )
      .join("");
  }

  // ---------------- Polling Loop ----------------

  async function refreshSnapshot(force) {
    if (state.refreshInFlight) {
      if (force) state.refreshQueued = true;
      return;
    }
    state.refreshInFlight = true;
    try {
      const zoneSel = $("nav-zone-select");
      const reqZone = zoneSel && zoneSel.value ? zoneSel.value : "";
      const qs = new URLSearchParams({ hours: String(state.hours) });
      if (reqZone) qs.set("zone_id", reqZone);

      const snap = await apiJson(`/api/snapshot?${qs.toString()}`);
      state.snapshot = snap;

      const cmdMap = new Map((snap.commands || []).map((c) => [Number(c.id), String(c.status || "").toUpperCase()]));
      for (const cid of Array.from(state.pendingCommandIds)) {
        const st = cmdMap.get(cid);
        if (st && st !== "PENDING" && st !== "SENT") {
          state.pendingCommandIds.delete(cid);
        }
      }
      const hasActiveCmd = (snap.commands || []).some((c) => {
        const st = String(c.status || "").toUpperCase();
        return st === "PENDING" || st === "SENT";
      });
      if (!hasActiveCmd && state.pendingCommandIds.size === 0 && state.fastPollUntil > Date.now()) {
        state.fastPollUntil = 0;
      }

      renderTopBarAndBanners(snap);
      renderOverviewKPIs(snap);
      renderOverviewControls(snap);
      renderNodesTab(snap);
      renderAnalyticsTab(snap);
      if (state.activeTab === "irrigation") {
        const irrSel = $("irr-target");
        if (irrSel && !isFocusedInside(irrSel.parentElement)) {
          const opts = [`<option value="MASTER">Master-YoloUNO (MASTER)</option>`];
          (snap.slaves || []).forEach((s) => {
            opts.push(`<option value="${esc(s.mac)}">${esc(s.device_id)} (${esc(s.mac)})</option>`);
          });
          const oHtml = opts.join("");
          if (irrSel.innerHTML !== oHtml) irrSel.innerHTML = oHtml;
        }
      }
      if (state.activeTab === "settings") {
        const zCrop = $("zone-crop-in");
        if (zCrop && !isFocusedInside(zCrop.parentElement)) {
          const cHtml = (snap.crop_profiles || [])
            .map((c) => `<option value="${esc(c.name)}">${esc(c.name)}</option>`)
            .join("");
          if (zCrop.innerHTML !== cHtml) zCrop.innerHTML = cHtml;
        }
        renderZonesTable(snap.zones || []);
      }
      scheduleNextPoll((snap.preferences && snap.preferences.refresh_sec) || 2, hasActiveCmd);
    } catch (_) {
      scheduleNextPoll(4, false);
    } finally {
      state.refreshInFlight = false;
      if (state.refreshQueued) {
        state.refreshQueued = false;
        setTimeout(() => refreshSnapshot(false), 50);
      }
    }
  }

  function scheduleNextPoll(sec, hasActiveCmd) {
    if (state.pollTimer) clearTimeout(state.pollTimer);
    const inBurst = Boolean(hasActiveCmd) || state.pendingCommandIds.size > 0 || Date.now() < state.fastPollUntil;
    const delayMs = inBurst ? 200 : Math.max(1000, Number(sec || 2) * 1000);
    state.pollTimer = setTimeout(() => refreshSnapshot(false), delayMs);
  }

  // ---------------- Event Wiring ----------------

  function bindEvents() {
    // Tab switching + keyboard arrow support
    const tabBtns = Array.from(document.querySelectorAll(".nav-tab"));
    tabBtns.forEach((btn, idx) => {
      btn.addEventListener("click", () => setTab(btn.dataset.tab, true));
      btn.addEventListener("keydown", (e) => {
        if (e.key === "ArrowRight") {
          const next = tabBtns[(idx + 1) % tabBtns.length];
          next.focus();
          setTab(next.dataset.tab, true);
        } else if (e.key === "ArrowLeft") {
          const prev = tabBtns[(idx - 1 + tabBtns.length) % tabBtns.length];
          prev.focus();
          setTab(prev.dataset.tab, true);
        }
      });
    });

    window.addEventListener("hashchange", () => {
      const h = (window.location.hash || "").replace("#", "");
      if (VALID_TABS.includes(h)) setTab(h, false);
    });

    // Global confirmation modal
    $("confirm-cancel").addEventListener("click", closeConfirm);
    $("confirm-ok").addEventListener("click", async () => {
      const fn = state.confirmHandler;
      closeConfirm();
      if (typeof fn === "function") await fn();
    });

    // Topbar controls
    $("nav-zone-select").addEventListener("change", (e) => {
      updatePreferences({ active_zone: e.target.value }, `Đã chuyển sang vùng ${e.target.value}`);
    });

    $("btn-exit-demo").addEventListener("click", () => {
      updatePreferences({ demo_mode: false }, "Đã tắt chế độ Demo — quay lại dữ liệu thực tế.");
    });

    $("btn-estop").addEventListener("click", () => {
      openConfirm(
        "Xác nhận Dừng khẩn cấp (E-STOP)",
        "Tắt ngay lập tức toàn bộ Quạt, Máy bơm, Đèn trên Master và tất cả ESP-NOW Slave, đồng thời chuyển sang chế độ THỦ CÔNG.",
        () => sendCommand("ALL_NODES", "EMERGENCY_STOP", { all_off: true }, "Dừng khẩn cấp", true),
        true
      );
    });

    // Segmented control mode
    $("ctrl-mode-manual").addEventListener("click", () => setControlMode("MANUAL"));
    $("ctrl-mode-auto").addEventListener("click", () => setControlMode("AUTO"));

    // Delegated device controls + slider tracking (Tab 1)
    document.addEventListener("input", (e) => {
      const slider = e.target.closest("input[data-slider-key]");
      if (!slider) return;
      const key = slider.dataset.sliderKey;
      state.activeSliderKey = key;
      state.sliderValues[key] = Number(slider.value);
      const labelEl = document.querySelector(`[data-slider-val="${CSS.escape(key)}"]`);
      if (labelEl) labelEl.textContent = `${slider.value}%`;
    });

    document.addEventListener("change", (e) => {
      const slider = e.target.closest("input[data-slider-key]");
      if (slider) {
        state.sliderValues[slider.dataset.sliderKey] = Number(slider.value);
        setTimeout(() => {
          if (state.activeSliderKey === slider.dataset.sliderKey) {
            state.activeSliderKey = null;
          }
        }, 120);
      }

      const zoneAssign = e.target.closest(".node-zone-assign");
      if (zoneAssign) {
        const nodeId = zoneAssign.dataset.nodeId;
        const zoneId = zoneAssign.value;
        apiJson("/api/nodes/zone", {
          method: "POST",
          body: JSON.stringify({ node_id: nodeId, zone_id: zoneId }),
        })
          .then(() => {
            showToast(`Đã gán ${nodeId} vào ${zoneId}.`);
            refreshSnapshot();
          })
          .catch((err) => showToast(err.message, "danger"));
      }
    });

    document.addEventListener("click", (e) => {
      // Toggle optional manual Grove ports on device card
      const portBtn = e.target.closest("button[data-toggle-ports]");
      if (portBtn) {
        const nk = portBtn.dataset.togglePorts;
        state.expandedControlNodes[nk] = !state.expandedControlNodes[nk];
        if (state.snapshot) renderOverviewControls(state.snapshot);
        return;
      }

      // Fan Apply button
      const fanBtn = e.target.closest("button[data-cmd-fan]");
      if (fanBtn) {
        const nodeId = fanBtn.dataset.cmdFan;
        const key = fanBtn.dataset.sliderKey;
        const slider = document.querySelector(`input[data-slider-key="${CSS.escape(key)}"]`);
        const spd = slider ? Number(slider.value) : 50;
        const isMaster = nodeId === "Master";
        sendCommand(
          nodeId,
          isMaster ? "setStateFAN" : "SLAVE_CMD",
          isMaster ? spd : { mac: nodeId, target: "fan", state: spd },
          `Quạt ${nodeId} ${spd}%`
        );
        return;
      }

      // Pump ON (requires confirmation modal)
      const pumpOnBtn = e.target.closest("button[data-pump-on]");
      if (pumpOnBtn) {
        const nodeId = pumpOnBtn.dataset.node;
        const name = pumpOnBtn.dataset.name;
        const isMaster = pumpOnBtn.dataset.isMaster === "1";
        openConfirm(
          `Bật máy bơm trên ${name}`,
          `Xác nhận kích hoạt máy bơm tưới trên ${name}. Hãy đảm bảo có đủ nước trong bồn và hệ thống thoát nước thông thoáng.`,
          () =>
            sendCommand(
              nodeId,
              isMaster ? "setStatePUMP" : "SLAVE_CMD",
              isMaster ? true : { mac: nodeId, target: "pump", state: 1 },
              `Bật bơm ${name}`
            ),
          false
        );
        return;
      }

      // Standard direct commands (Fan Off, Pump Off, Light On/Off, LCD On/Off)
      const cmdBtn = e.target.closest("button[data-cmd]");
      if (cmdBtn) {
        const nodeId = cmdBtn.dataset.node;
        const method = cmdBtn.dataset.method;
        const kind = cmdBtn.dataset.kind;
        const val = Number(cmdBtn.dataset.val);
        const params =
          method === "SLAVE_CMD"
            ? { mac: nodeId, target: kind, state: val }
            : method === "setStateFAN"
            ? val
            : Boolean(val);
        sendCommand(nodeId, method, params, `${kind.toUpperCase()} ${val ? "BẬT" : "TẮT"} (${nodeId})`);
        return;
      }

      // Mesh Broadcast buttons
      if (e.target.id === "btn-mesh-fan") {
        const spd = Number(state.sliderValues["mesh_fan"] ?? 50);
        sendCommand("MESH", "MESH_CMD", { target: "fan", state: spd }, `Quạt tất cả Slave (${spd}%)`);
        return;
      }
      if (e.target.id === "btn-mesh-pump-on") {
        openConfirm(
          "Bật bơm tất cả Slave ESP-NOW",
          "Xác nhận bật máy bơm đồng loạt trên toàn bộ các Slave đang ghép nối.",
          () => sendCommand("MESH", "MESH_CMD", { target: "pump", state: 1 }, "Bật bơm tất cả Slave"),
          false
        );
        return;
      }
      if (e.target.id === "btn-mesh-pump-off") {
        sendCommand("MESH", "MESH_CMD", { target: "pump", state: 0 }, "Tắt bơm tất cả Slave");
        return;
      }

      // Irrigation rule toggle / delete
      const togBtn = e.target.closest("button[data-irr-toggle]");
      if (togBtn) {
        apiJson(`/api/irrigation/rules/${togBtn.dataset.irrToggle}/toggle`, { method: "POST" })
          .then(() => {
            showToast("Đã cập nhật trạng thái quy tắc tưới.");
            loadIrrigation();
          })
          .catch((err) => showToast(err.message, "danger"));
        return;
      }

      const delIrrBtn = e.target.closest("button[data-irr-del]");
      if (delIrrBtn) {
        const rid = delIrrBtn.dataset.irrDel;
        const rName = delIrrBtn.dataset.irrName;
        openConfirm(
          "Xóa quy tắc tưới",
          `Bạn có chắc muốn xóa quy tắc "${rName}"?`,
          async () => {
            await apiJson(`/api/irrigation/rules/${rid}`, { method: "DELETE" });
            showToast("Đã xóa quy tắc tưới.");
            loadIrrigation();
          },
          true
        );
        return;
      }

      // Alert row ack
      const ackBtn = e.target.closest("button[data-ack-id]");
      if (ackBtn) {
        apiJson(`/api/alerts/${ackBtn.dataset.ackId}/ack`, { method: "POST" })
          .then(() => {
            loadAlerts();
            refreshSnapshot();
          })
          .catch((err) => showToast(err.message, "danger"));
        return;
      }

      // Zone delete
      const delZoneBtn = e.target.closest("button[data-zone-del]");
      if (delZoneBtn) {
        const zid = delZoneBtn.dataset.zoneDel;
        openConfirm(
          `Xóa vùng trồng ${zid}`,
          `Các Node đang gán trong ${zid} sẽ tự động chuyển về ZONE_A. Tiếp tục?`,
          async () => {
            await apiJson(`/api/zones/${encodeURIComponent(zid)}`, { method: "DELETE" });
            showToast(`Đã xóa vùng ${zid}.`);
            refreshSnapshot();
          },
          true
        );
      }
    });

    // Tab 2 selectors
    $("fusion-select").addEventListener("change", (e) => {
      updatePreferences({ sensor_fusion_mode: e.target.value }, "Đã cập nhật nguồn cảm biến.");
    });
    $("rs485-role-select").addEventListener("change", (e) => {
      updatePreferences({ rs485_2reg_role: e.target.value }, "Đã cập nhật cấu hình cảm biến RS485.");
    });

    // Tab 3 time range & Gemini AI
    document.querySelectorAll("#chart-hours-group .seg-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.hours = Number(btn.dataset.hours || 6);
        document.querySelectorAll("#chart-hours-group .seg-btn").forEach((b) => {
          b.classList.toggle("active", b === btn);
        });
        refreshSnapshot();
      });
    });

    $("ai-crop-select").addEventListener("change", (e) => {
      updatePreferences({ crop_profile: e.target.value }, `Đã đổi cây trồng: ${e.target.value}`);
    });

    document.querySelectorAll(".ai-chip").forEach((chip) => {
      chip.addEventListener("click", () => {
        $("ai-question").value = chip.dataset.q || "";
        $("ai-question").focus();
      });
    });

    $("btn-ai-analyze").addEventListener("click", async () => {
      const btn = $("btn-ai-analyze");
      const out = $("ai-output");
      const badge = $("ai-model-badge");
      btn.disabled = true;
      btn.textContent = "Đang phân tích...";
      badge.className = "pill pill-info";
      badge.textContent = "Đang gọi Gemini...";
      try {
        const data = await apiJson("/api/ai/analyze", {
          method: "POST",
          body: JSON.stringify({
            zone_id: $("nav-zone-select").value,
            crop_profile: $("ai-crop-select").value,
            api_key: $("ai-api-key").value.trim(),
            question: $("ai-question").value.trim(),
          }),
        });
        out.innerHTML = renderSafeMarkdown(data.content || "");
        badge.className = data.ok ? "pill pill-ok" : "pill pill-warn";
        badge.textContent = data.ok ? `Model: ${data.model}` : "Cần kiểm tra API Key";

        const rec = data.recommendations || {};
        state.lastAiRecommendations = rec;
        const bar = $("ai-action-bar");
        const fanBtn = $("btn-ai-apply-fan");
        const pumpBtn = $("btn-ai-apply-pump");
        fanBtn.hidden = !rec.fan;
        pumpBtn.hidden = !rec.pump;
        bar.hidden = !(data.ok && (rec.fan || rec.pump));
      } catch (err) {
        out.innerHTML = `<p style="color:var(--danger);">${esc(err.message)}</p>`;
        badge.className = "pill pill-danger";
        badge.textContent = "Lỗi phân tích";
        $("ai-action-bar").hidden = true;
      } finally {
        btn.disabled = false;
        btn.textContent = "Phân tích với Gemini";
      }
    });

    $("btn-ai-apply-fan").addEventListener("click", () => {
      sendCommand("Master", "setStateFAN", 80, "Quạt 80% theo khuyến nghị Gemini");
    });

    $("btn-ai-apply-pump").addEventListener("click", () => {
      openConfirm(
        "Bật bơm theo khuyến nghị Gemini",
        "Xác nhận bật máy bơm trên Master Node theo tư vấn từ Gemini AI?",
        () => sendCommand("Master", "setStatePUMP", true, "Bật bơm theo khuyến nghị Gemini"),
        false
      );
    });

    // Tab 4 forms & filters
    $("form-irrigation-rule").addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        await apiJson("/api/irrigation/rules", {
          method: "POST",
          body: JSON.stringify({
            name: $("irr-name").value.trim(),
            target_mac: $("irr-target").value,
            moisture_threshold: Number($("irr-threshold").value),
            duration_sec: Number($("irr-duration").value),
            cooldown_min: Number($("irr-cooldown").value),
            schedule_time: $("irr-sched-time").value.trim(),
            auto_mode: $("irr-auto-mode").checked,
            schedule_enabled: $("irr-sched-enabled").checked,
            enabled: true,
          }),
        });
        $("irr-name").value = "";
        showToast("Đã lưu quy tắc tưới tự động.");
        loadIrrigation();
      } catch (err) {
        showToast(err.message, "danger");
      }
    });

    ["al-sev-filter", "al-type-filter", "al-ack-filter"].forEach((id) => {
      $(id).addEventListener("change", loadAlerts);
    });

    $("btn-ack-all").addEventListener("click", () => {
      openConfirm(
        "Xác nhận đã đọc tất cả cảnh báo",
        "Đánh dấu toàn bộ cảnh báo chưa đọc là đã xem?",
        async () => {
          await apiJson("/api/alerts/ack-all", { method: "POST" });
          showToast("Đã xác nhận toàn bộ cảnh báo.");
          loadAlerts();
          refreshSnapshot();
        },
        false
      );
    });

    // Tab 5 forms
    $("form-gateway-config").addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        const res = await apiJson("/api/settings", {
          method: "POST",
          body: JSON.stringify({
            temp_low: Number($("cfg-temp-low").value),
            temp_high: Number($("cfg-temp-high").value),
            humi_low: Number($("cfg-humi-low").value),
            humi_high: Number($("cfg-humi-high").value),
            vpd_low: Number($("cfg-vpd-low").value),
            vpd_high: Number($("cfg-vpd-high").value),
            sample_interval_sec: Number($("cfg-sample-sec").value),
            serial_port: $("cfg-serial-port").value.trim() || "COM3",
            require_hardware: $("cfg-req-hw").checked,
            auto_detect: $("cfg-auto-detect").checked,
            gateway_sync_enabled: $("cfg-gw-sync").checked,
          }),
        });
        showToast(`Đã lưu cấu hình vào ${res.saved_path}`);
        refreshSnapshot();
      } catch (err) {
        showToast(err.message, "danger");
      }
    });

    $("form-preferences").addEventListener("submit", async (e) => {
      e.preventDefault();
      await updatePreferences(
        {
          operator_name: $("pref-operator").value.trim(),
          refresh_sec: Number($("pref-refresh").value),
          demo_mode: $("pref-demo-mode").checked,
        },
        "Đã cập nhật tùy chọn giao diện."
      );
    });

    $("form-zone-upsert").addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        const res = await apiJson("/api/zones", {
          method: "POST",
          body: JSON.stringify({
            zone_id: $("zone-id-in").value.trim(),
            name: $("zone-name-in").value.trim(),
            crop_profile: $("zone-crop-in").value,
            fusion_mode: $("zone-fusion-in").value,
          }),
        });
        showToast(`Đã lưu vùng ${res.zone_id}.`);
        refreshSnapshot();
      } catch (err) {
        showToast(err.message, "danger");
      }
    });
  }

  // ---------------- Init ----------------

  document.addEventListener("DOMContentLoaded", () => {
    bindEvents();
    const initialHash = (window.location.hash || "").replace("#", "");
    setTab(VALID_TABS.includes(initialHash) ? initialHash : "overview", false);
    refreshSnapshot();
  });
})();
