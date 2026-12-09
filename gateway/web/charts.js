/**
 * Smart Greenhouse — Offline-Safe Swiss Precision Canvas Charts
 * Zero external CDN dependencies; supports HiDPI, ResizeObserver, and hover crosshairs.
 */
(function (global) {
  "use strict";

  const FONT_MONO = "'Fira Code', 'Cascadia Mono', 'Consolas', monospace";
  const FONT_SANS = "'Fira Sans', 'Segoe UI', system-ui, sans-serif";

  const PALETTE = {
    grid: "#E2E6E3",
    axisText: "#64748B",
    temp: "#15803D",
    humi: "#0369A1",
    vpd: "#15803D",
    forecast: "#B45309",
    bandFill: "rgba(220, 252, 231, 0.55)",
    bandStroke: "#86EFAC",
    crosshair: "#94A3B8",
    surface: "#FFFFFF",
    textPrimary: "#0F172A",
  };

  function setupCanvas(canvas) {
    const rect = canvas.getBoundingClientRect();
    const cssWidth = Math.max(240, Math.floor(rect.width || canvas.clientWidth || 560));
    const cssHeight = Math.max(180, Math.floor(rect.height || canvas.clientHeight || 260));
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const targetW = Math.floor(cssWidth * dpr);
    const targetH = Math.floor(cssHeight * dpr);
    if (canvas.width !== targetW || canvas.height !== targetH) {
      canvas.width = targetW;
      canvas.height = targetH;
    }
    const ctx = canvas.getContext("2d");
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    return { ctx, width: cssWidth, height: cssHeight };
  }

  function drawEmptyState(ctx, width, height, message) {
    ctx.clearRect(0, 0, width, height);
    ctx.fillStyle = PALETTE.axisText;
    ctx.font = `500 13px ${FONT_SANS}`;
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillText(message || "Chưa có dữ liệu cảm biến trong khung giờ đã chọn", width / 2, height / 2);
  }

  function niceBounds(values, padRatio, minFloor, maxCeil) {
    const valid = values.filter((v) => typeof v === "number" && !Number.isNaN(v));
    if (!valid.length) return [0, 1];
    let lo = Math.min(...valid);
    let hi = Math.max(...valid);
    if (Math.abs(hi - lo) < 1e-4) {
      lo -= 1;
      hi += 1;
    }
    const span = hi - lo;
    lo = lo - span * padRatio;
    hi = hi + span * padRatio;
    if (typeof minFloor === "number") lo = Math.max(minFloor, lo);
    if (typeof maxCeil === "number") hi = Math.min(maxCeil, hi);
    if (hi <= lo) hi = lo + 1;
    return [lo, hi];
  }

  function formatShortTime(tsMs, fallback) {
    if (!tsMs) return fallback || "";
    const d = new Date(tsMs);
    const hh = String(d.getHours()).padStart(2, "0");
    const mm = String(d.getMinutes()).padStart(2, "0");
    return `${hh}:${mm}`;
  }

  function drawLinePath(ctx, points, color, lineWidth, dashed) {
    if (points.length < 2) return;
    ctx.save();
    ctx.strokeStyle = color;
    ctx.lineWidth = lineWidth;
    ctx.lineJoin = "round";
    ctx.lineCap = "round";
    if (dashed) ctx.setLineDash([5, 4]);
    ctx.beginPath();
    ctx.moveTo(points[0].x, points[0].y);
    for (let i = 1; i < points.length; i++) {
      ctx.lineTo(points[i].x, points[i].y);
    }
    ctx.stroke();
    ctx.restore();
  }

  function drawDot(ctx, x, y, radius, fillColor, strokeColor) {
    ctx.save();
    ctx.beginPath();
    ctx.arc(x, y, radius, 0, Math.PI * 2);
    ctx.fillStyle = fillColor;
    ctx.fill();
    if (strokeColor) {
      ctx.lineWidth = 1.5;
      ctx.strokeStyle = strokeColor;
      ctx.stroke();
    }
    ctx.restore();
  }

  function bindHoverState(canvas, stateKey, onDraw) {
    if (canvas._ghBoundHover === stateKey) return;
    canvas._ghBoundHover = stateKey;

    canvas.addEventListener("mousemove", (evt) => {
      const rect = canvas.getBoundingClientRect();
      canvas._ghHoverX = evt.clientX - rect.left;
      onDraw();
    });
    canvas.addEventListener("mouseleave", () => {
      canvas._ghHoverX = null;
      if (canvas._ghTooltipEl) {
        canvas._ghTooltipEl.hidden = true;
      }
      onDraw();
    });

    if (typeof ResizeObserver !== "undefined" && !canvas._ghResizeObs) {
      canvas._ghResizeObs = new ResizeObserver(() => {
        if (canvas.offsetParent !== null) {
          onDraw();
        }
      });
      canvas._ghResizeObs.observe(canvas);
    }
  }

  function positionTooltip(tooltipEl, canvas, hoverX, html) {
    if (!tooltipEl) return;
    tooltipEl.innerHTML = html;
    tooltipEl.hidden = false;
    const cw = canvas.clientWidth || 500;
    const tw = tooltipEl.offsetWidth || 180;
    let left = hoverX + 12;
    if (left + tw > cw - 8) {
      left = Math.max(8, hoverX - tw - 12);
    }
    tooltipEl.style.left = `${left}px`;
    tooltipEl.style.top = "10px";
  }

  function createXLayout(n, padLeft, plotW, hasForecast) {
    const forecastGap = hasForecast ? Math.max(48, Math.round(plotW * 0.09)) : 0;
    const dataPlotW = Math.max(40, plotW - forecastGap);
    const xForIndex = (i) =>
      n <= 1 ? padLeft + dataPlotW / 2 : padLeft + (i / (n - 1)) * dataPlotW;
    const forecastX = padLeft + plotW;
    return { xForIndex, forecastX };
  }

  function drawTimeXAxis(ctx, valid, xForIndex, forecastX, hasForecast, labelY) {
    const n = valid.length;
    const labelCount = Math.min(5, n);
    ctx.fillStyle = PALETTE.axisText;
    ctx.textAlign = "center";
    ctx.textBaseline = "top";
    for (let i = 0; i < labelCount; i++) {
      const idx = labelCount === 1 ? 0 : Math.round((i / (labelCount - 1)) * (n - 1));
      const x = xForIndex(idx);
      if (hasForecast && Math.abs(x - forecastX) < 42) continue;
      ctx.fillText(formatShortTime(valid[idx].ts_ms, valid[idx].time_label), x, labelY);
    }
    if (hasForecast) {
      ctx.fillStyle = PALETTE.forecast;
      ctx.fillText("+60p", forecastX, labelY);
    }
  }

  function renderClimateChart(canvas, tooltipEl, series, thresholds) {
    if (!canvas) return;
    canvas._ghTooltipEl = tooltipEl;
    canvas._ghDrawFn = () => renderClimateChart(canvas, tooltipEl, series, thresholds);
    bindHoverState(canvas, "climate", () => canvas._ghDrawFn());

    const { ctx, width, height } = setupCanvas(canvas);
    const valid = (series || []).filter(
      (pt) => typeof pt.temperature === "number" && typeof pt.humidity === "number"
    );
    if (!valid.length) {
      drawEmptyState(ctx, width, height, "Chưa có dữ liệu nhiệt độ & độ ẩm trong khung giờ đã chọn");
      if (tooltipEl) tooltipEl.hidden = true;
      return;
    }

    const pad = { top: 18, right: 54, bottom: 28, left: 48 };
    const plotW = Math.max(60, width - pad.left - pad.right);
    const plotH = Math.max(60, height - pad.top - pad.bottom);

    const hasForecast =
      valid.length > 0 && typeof valid[valid.length - 1].predicted_temp_60m === "number";
    const tempVals = valid.map((p) => p.temperature);
    if (hasForecast) tempVals.push(valid[valid.length - 1].predicted_temp_60m);
    const humiVals = valid.map((p) => p.humidity);

    const [tMin, tMax] = niceBounds(tempVals, 0.18, 0, 55);
    const [hMin, hMax] = niceBounds(humiVals, 0.16, 0, 100);

    const n = valid.length;
    const { xForIndex, forecastX } = createXLayout(n, pad.left, plotW, hasForecast);
    const yForTemp = (v) => pad.top + (1 - (v - tMin) / (tMax - tMin)) * plotH;
    const yForHumi = (v) => pad.top + (1 - (v - hMin) / (hMax - hMin)) * plotH;

    ctx.clearRect(0, 0, width, height);

    // Horizontal hairline grid & dual Y-axes
    const ticks = 4;
    ctx.font = `400 11px ${FONT_MONO}`;
    for (let i = 0; i <= ticks; i++) {
      const ratio = i / ticks;
      const y = pad.top + ratio * plotH;
      ctx.strokeStyle = PALETTE.grid;
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.moveTo(pad.left, y);
      ctx.lineTo(pad.left + plotW, y);
      ctx.stroke();

      const tVal = tMax - ratio * (tMax - tMin);
      ctx.fillStyle = PALETTE.temp;
      ctx.textAlign = "right";
      ctx.textBaseline = "middle";
      ctx.fillText(`${tVal.toFixed(1)}°`, pad.left - 6, y);

      const hVal = hMax - ratio * (hMax - hMin);
      ctx.fillStyle = PALETTE.humi;
      ctx.textAlign = "left";
      ctx.fillText(`${hVal.toFixed(0)}%`, pad.left + plotW + 6, y);
    }

    drawTimeXAxis(ctx, valid, xForIndex, forecastX, hasForecast, pad.top + plotH + 8);

    const tempPts = valid.map((p, i) => ({ x: xForIndex(i), y: yForTemp(p.temperature) }));
    const humiPts = valid.map((p, i) => ({ x: xForIndex(i), y: yForHumi(p.humidity) }));

    drawLinePath(ctx, humiPts, PALETTE.humi, 1.75, false);
    drawLinePath(ctx, tempPts, PALETTE.temp, 2.2, false);

    if (tempPts.length === 1) {
      drawDot(ctx, tempPts[0].x, tempPts[0].y, 3.5, PALETTE.temp, "#FFFFFF");
      drawDot(ctx, humiPts[0].x, humiPts[0].y, 3.5, PALETTE.humi, "#FFFFFF");
    }

    // 60m temperature forecast extension
    if (hasForecast && tempPts.length >= 1) {
      const lastReal = tempPts[tempPts.length - 1];
      const predT = valid[valid.length - 1].predicted_temp_60m;
      const predPt = { x: forecastX, y: yForTemp(predT) };
      drawLinePath(ctx, [lastReal, predPt], PALETTE.forecast, 2, true);
      drawDot(ctx, predPt.x, predPt.y, 4, PALETTE.forecast, "#FFFFFF");
    }

    // Hover crosshair + tooltip
    const hoverX = canvas._ghHoverX;
    if (typeof hoverX === "number" && hoverX >= pad.left && hoverX <= pad.left + plotW) {
      let closestIdx = 0;
      let bestDist = Infinity;
      for (let i = 0; i < tempPts.length; i++) {
        const d = Math.abs(tempPts[i].x - hoverX);
        if (d < bestDist) {
          bestDist = d;
          closestIdx = i;
        }
      }
      const pt = valid[closestIdx];
      const cx = tempPts[closestIdx].x;
      ctx.save();
      ctx.strokeStyle = PALETTE.crosshair;
      ctx.lineWidth = 1;
      ctx.setLineDash([3, 3]);
      ctx.beginPath();
      ctx.moveTo(cx, pad.top);
      ctx.lineTo(cx, pad.top + plotH);
      ctx.stroke();
      ctx.restore();

      drawDot(ctx, cx, tempPts[closestIdx].y, 4.5, PALETTE.temp, "#FFFFFF");
      drawDot(ctx, cx, humiPts[closestIdx].y, 4.5, PALETTE.humi, "#FFFFFF");

      const predStr =
        typeof pt.predicted_temp_60m === "number"
          ? `<div>Dự báo +60p: <strong style="color:#B45309">${pt.predicted_temp_60m.toFixed(1)} °C</strong></div>`
          : "";
      positionTooltip(
        tooltipEl,
        canvas,
        cx,
        `<div class="tt-time">${pt.time_label || formatShortTime(pt.ts_ms)}</div>` +
          `<div>Nhiệt độ: <strong style="color:#15803D">${pt.temperature.toFixed(1)} °C</strong></div>` +
          `<div>Độ ẩm: <strong style="color:#0369A1">${pt.humidity.toFixed(1)} %</strong></div>` +
          predStr
      );
    }
  }

  function renderVpdChart(canvas, tooltipEl, series, thresholds) {
    if (!canvas) return;
    canvas._ghTooltipEl = tooltipEl;
    canvas._ghDrawFn = () => renderVpdChart(canvas, tooltipEl, series, thresholds);
    bindHoverState(canvas, "vpd", () => canvas._ghDrawFn());

    const { ctx, width, height } = setupCanvas(canvas);
    const valid = (series || []).filter((pt) => typeof pt.vpd === "number");
    if (!valid.length) {
      drawEmptyState(ctx, width, height, "Chưa có dữ liệu VPD trong khung giờ đã chọn");
      if (tooltipEl) tooltipEl.hidden = true;
      return;
    }

    const vpdLow = thresholds && typeof thresholds.vpd_low === "number" ? thresholds.vpd_low : 0.45;
    const vpdHigh = thresholds && typeof thresholds.vpd_high === "number" ? thresholds.vpd_high : 1.8;

    const pad = { top: 18, right: 24, bottom: 28, left: 52 };
    const plotW = Math.max(60, width - pad.left - pad.right);
    const plotH = Math.max(60, height - pad.top - pad.bottom);

    const hasForecast =
      valid.length > 0 && typeof valid[valid.length - 1].predicted_vpd_60m === "number";
    const vpdVals = valid.map((p) => p.vpd).concat([vpdLow, vpdHigh]);
    if (hasForecast) vpdVals.push(valid[valid.length - 1].predicted_vpd_60m);

    const [yMin, yMax] = niceBounds(vpdVals, 0.16, 0, 4.5);
    const n = valid.length;
    const { xForIndex, forecastX } = createXLayout(n, pad.left, plotW, hasForecast);
    const yForVpd = (v) => pad.top + (1 - (v - yMin) / (yMax - yMin)) * plotH;

    ctx.clearRect(0, 0, width, height);

    // Optimal VPD Band
    const yBandTop = Math.max(pad.top, yForVpd(vpdHigh));
    const yBandBot = Math.min(pad.top + plotH, yForVpd(vpdLow));
    if (yBandBot > yBandTop) {
      ctx.fillStyle = PALETTE.bandFill;
      ctx.fillRect(pad.left, yBandTop, plotW, yBandBot - yBandTop);
      ctx.save();
      ctx.strokeStyle = PALETTE.bandStroke;
      ctx.lineWidth = 1;
      ctx.setLineDash([4, 3]);
      ctx.beginPath();
      ctx.moveTo(pad.left, yBandTop);
      ctx.lineTo(pad.left + plotW, yBandTop);
      ctx.moveTo(pad.left, yBandBot);
      ctx.lineTo(pad.left + plotW, yBandBot);
      ctx.stroke();
      ctx.restore();
    }

    // Horizontal grid & Y-axis
    const ticks = 4;
    ctx.font = `400 11px ${FONT_MONO}`;
    for (let i = 0; i <= ticks; i++) {
      const ratio = i / ticks;
      const y = pad.top + ratio * plotH;
      ctx.strokeStyle = PALETTE.grid;
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.moveTo(pad.left, y);
      ctx.lineTo(pad.left + plotW, y);
      ctx.stroke();

      const vVal = yMax - ratio * (yMax - yMin);
      ctx.fillStyle = PALETTE.axisText;
      ctx.textAlign = "right";
      ctx.textBaseline = "middle";
      ctx.fillText(`${vVal.toFixed(2)}`, pad.left - 6, y);
    }

    drawTimeXAxis(ctx, valid, xForIndex, forecastX, hasForecast, pad.top + plotH + 8);

    const vpdPts = valid.map((p, i) => ({ x: xForIndex(i), y: yForVpd(p.vpd) }));
    drawLinePath(ctx, vpdPts, PALETTE.vpd, 2.2, false);
    if (vpdPts.length === 1) {
      drawDot(ctx, vpdPts[0].x, vpdPts[0].y, 3.5, PALETTE.vpd, "#FFFFFF");
    }

    if (hasForecast && vpdPts.length >= 1) {
      const lastReal = vpdPts[vpdPts.length - 1];
      const predV = valid[valid.length - 1].predicted_vpd_60m;
      const predPt = { x: forecastX, y: yForVpd(predV) };
      drawLinePath(ctx, [lastReal, predPt], PALETTE.forecast, 2, true);
      drawDot(ctx, predPt.x, predPt.y, 4, PALETTE.forecast, "#FFFFFF");
    }

    const hoverX = canvas._ghHoverX;
    if (typeof hoverX === "number" && hoverX >= pad.left && hoverX <= pad.left + plotW) {
      let closestIdx = 0;
      let bestDist = Infinity;
      for (let i = 0; i < vpdPts.length; i++) {
        const d = Math.abs(vpdPts[i].x - hoverX);
        if (d < bestDist) {
          bestDist = d;
          closestIdx = i;
        }
      }
      const pt = valid[closestIdx];
      const cx = vpdPts[closestIdx].x;
      ctx.save();
      ctx.strokeStyle = PALETTE.crosshair;
      ctx.lineWidth = 1;
      ctx.setLineDash([3, 3]);
      ctx.beginPath();
      ctx.moveTo(cx, pad.top);
      ctx.lineTo(cx, pad.top + plotH);
      ctx.stroke();
      ctx.restore();

      drawDot(ctx, cx, vpdPts[closestIdx].y, 4.5, PALETTE.vpd, "#FFFFFF");
      const predStr =
        typeof pt.predicted_vpd_60m === "number"
          ? `<div>Dự báo +60p: <strong style="color:#B45309">${pt.predicted_vpd_60m.toFixed(2)} kPa</strong></div>`
          : "";
      positionTooltip(
        tooltipEl,
        canvas,
        cx,
        `<div class="tt-time">${pt.time_label || formatShortTime(pt.ts_ms)}</div>` +
          `<div>Chỉ số VPD: <strong style="color:#15803D">${pt.vpd.toFixed(2)} kPa</strong></div>` +
          `<div>Vùng tối ưu: <span>${vpdLow.toFixed(2)}–${vpdHigh.toFixed(2)} kPa</span></div>` +
          predStr
      );
    }
  }

  function redrawAllCharts() {
    document.querySelectorAll("canvas[data-gh-chart]").forEach((canvas) => {
      if (typeof canvas._ghDrawFn === "function" && canvas.offsetParent !== null) {
        canvas._ghDrawFn();
      }
    });
  }

  global.GreenhouseCharts = {
    renderClimateChart,
    renderVpdChart,
    redrawAllCharts,
  };
})(window);
