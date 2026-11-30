/* Hyperlocal Air Quality Monitoring & Prediction Frontend Logic */

const PARAM_KEYS = ["pm25", "pm10", "co", "nox", "nh3", "temperature", "humidity", "pressure"];

const APP = {
  nodes: {},
  selectedNodeId: "NODE_KP3_01",
  selectedModel: "xgboost",
  overlayAll: true,
  evalMeta: null,
  pipelineSummary: null,
  debounceTimer: null,
  autoStreamTimer: null,
};

function getCpcbBand(aqi) {
  const v = Math.round(aqi);
  if (v <= 50) return { label: "Good", color: "#15803d" };
  if (v <= 100) return { label: "Satisfactory", color: "#4d7c0f" };
  if (v <= 200) return { label: "Moderate", color: "#b45309" };
  if (v <= 300) return { label: "Poor", color: "#c2410c" };
  if (v <= 400) return { label: "Very Poor", color: "#b91c1c" };
  return { label: "Severe", color: "#881337" };
}

document.addEventListener("DOMContentLoaded", async () => {
  initClock();
  initTabs();
  initInputSync();
  initControls();

  await checkHealth();
  await loadNodes();
  await runForecast(false);
  await Promise.all([
    loadPipelineSummary(),
    loadModelEvaluation(),
    loadHardwareAndLogs(),
  ]);
});

function initClock() {
  const el = document.getElementById("clockText");
  const tick = () => {
    el.textContent = new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" }) + " IST";
  };
  tick();
  setInterval(tick, 1000);
}

function initTabs() {
  const tabs = document.querySelectorAll(".nav-tab");
  tabs.forEach(btn => {
    btn.addEventListener("click", () => {
      tabs.forEach(b => b.classList.remove("active"));
      document.querySelectorAll(".tab-panel").forEach(p => p.classList.remove("active"));
      btn.classList.add("active");
      const target = document.getElementById("tab-" + btn.dataset.tab);
      if (target) target.classList.add("active");
    });
  });
}

function initInputSync() {
  PARAM_KEYS.forEach(k => {
    const sl = document.getElementById("sl_" + k);
    const num = document.getElementById("in_" + k);
    if (!sl || !num) return;

    sl.addEventListener("input", () => {
      num.value = sl.value;
      scheduleForecast();
    });
    num.addEventListener("input", () => {
      sl.value = num.value;
      scheduleForecast();
    });
  });
}

function initControls() {
  document.getElementById("forecastModelSelect").addEventListener("change", (e) => {
    APP.selectedModel = e.target.value;
    runForecast(true);
  });

  document.getElementById("compareAllToggle").addEventListener("change", (e) => {
    APP.overlayAll = e.target.checked;
    runForecast(true);
  });

  document.getElementById("runForecastBtn").addEventListener("click", () => runForecast(true));

  document.getElementById("resetNodeBtn").addEventListener("click", () => {
    const node = APP.nodes[APP.selectedNodeId];
    if (node) {
      applyNodeReadings(node.latest);
      runForecast(false);
    }
  });

  document.getElementById("traceHorizonSelect").addEventListener("change", (e) => {
    if (APP.evalMeta) renderActualPredChart(APP.evalMeta.test_trace, e.target.value);
  });

  document.getElementById("residualModelSelect").addEventListener("change", (e) => {
    if (APP.evalMeta) updateResidualView(e.target.value);
  });

  document.getElementById("sendNormalPacketBtn").addEventListener("click", () => sendSimulatedPacket("normal"));
  document.getElementById("sendSpikePacketBtn").addEventListener("click", () => sendSimulatedPacket("spike"));
  document.getElementById("sendBadPacketBtn").addEventListener("click", () => sendSimulatedPacket("bad"));
  document.getElementById("toggleAutoStreamBtn").addEventListener("click", toggleAutoStream);
}

function toggleAutoStream() {
  const btn = document.getElementById("toggleAutoStreamBtn");
  if (APP.autoStreamTimer) {
    clearInterval(APP.autoStreamTimer);
    APP.autoStreamTimer = null;
    btn.textContent = "Start Auto-Stream (3s)";
    btn.classList.remove("btn-primary");
  } else {
    sendSimulatedPacket("normal");
    APP.autoStreamTimer = setInterval(() => sendSimulatedPacket("normal"), 3000);
    btn.textContent = "Stop Auto-Stream";
    btn.classList.add("btn-primary");
  }
}

function scheduleForecast() {
  clearTimeout(APP.debounceTimer);
  APP.debounceTimer = setTimeout(() => runForecast(true), 140);
}

async function checkHealth() {
  const dot = document.getElementById("healthDot");
  const txt = document.getElementById("healthText");
  try {
    const res = await fetch("/api/health");
    const data = await res.json();
    if (data.models_ready) {
      dot.style.background = "#22c55e";
      txt.textContent = `Models Active (${data.nodes_active} Nodes)`;
    } else {
      dot.style.background = "#f59e0b";
      txt.textContent = "Backend Running (Models Loading)";
    }
  } catch {
    dot.style.background = "#ef4444";
    txt.textContent = "Backend Unreachable";
  }
}

async function loadNodes() {
  const res = await fetch("/api/nodes");
  APP.nodes = await res.json();
  renderNodeStrip();
  populateTelemetryNodeSelect();

  const active = APP.nodes[APP.selectedNodeId];
  if (active) {
    applyNodeReadings(active.latest);
  }
}

function renderNodeStrip() {
  const strip = document.getElementById("nodeStrip");
  strip.innerHTML = "";

  Object.values(APP.nodes).forEach(node => {
    const band = getCpcbBand(node.latest.aqi);
    const btn = document.createElement("button");
    btn.className = "node-card" + (node.node_id === APP.selectedNodeId ? " active" : "");
    btn.innerHTML = `
      <div class="node-card-top">
        <span class="node-id">${node.node_id}</span>
        <span class="node-aqi-pill" style="background:${band.color};">AQI ${Math.round(node.latest.aqi)}</span>
      </div>
      <div class="node-name">${node.name}</div>
      <div class="node-env">${node.environment}</div>
    `;
    btn.addEventListener("click", () => {
      APP.selectedNodeId = node.node_id;
      renderNodeStrip();
      applyNodeReadings(node.latest);
      runForecast(false);
    });
    strip.appendChild(btn);
  });
}

function applyNodeReadings(obs) {
  PARAM_KEYS.forEach(k => {
    const val = obs[k];
    const sl = document.getElementById("sl_" + k);
    const num = document.getElementById("in_" + k);
    if (sl && num && val !== undefined) {
      sl.value = val;
      num.value = val;
    }
  });
  const node = APP.nodes[APP.selectedNodeId];
  if (node) {
    document.getElementById("selectedNodeMeta").textContent = `${node.name} (${node.region})`;
  }
}

function readCurrentInputs() {
  const out = {};
  PARAM_KEYS.forEach(k => {
    out[k] = parseFloat(document.getElementById("in_" + k).value) || 0;
  });
  return out;
}

async function runForecast(useOverride) {
  const payload = {
    node_id: APP.selectedNodeId,
    model_name: APP.selectedModel,
    override_current: useOverride ? readCurrentInputs() : null,
  };

  const res = await fetch("/api/forecast", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) return;
  const data = await res.json();

  // KPIs
  const curAqi = data.current.cpcb.aqi;
  const curCat = data.current.category_info;
  document.getElementById("kpiCurrentAqi").textContent = curAqi;
  document.getElementById("kpiCurrentAqi").style.color = curCat.color;
  document.getElementById("kpiCurrentCat").textContent = `${curCat.category} (${curCat.alert_level})`;

  document.getElementById("kpiDominant").textContent = data.current.cpcb.dominant_pollutant;
  document.getElementById("kpiObsTime").textContent = "Obs: " + data.current.timestamp;

  document.getElementById("kpiPeakAqi").textContent = data.peak_forecast.aqi;
  document.getElementById("kpiPeakAqi").style.color = data.peak_forecast.color;
  document.getElementById("kpiPeakHorizon").textContent = `${data.peak_forecast.category} at +${data.peak_forecast.horizon_hour}h`;

  const lat = data.forecast.latency_ms[data.model_selected];
  document.getElementById("kpiLatency").textContent = lat + " ms";
  document.getElementById("kpiLatencyNote").textContent = data.model_selected.replace("_", " ").toUpperCase();

  // Alerts
  const alertEl = document.getElementById("alertBanner");
  if (data.alerts && data.alerts.length > 0) {
    const a = data.alerts[0];
    alertEl.className = "alert-banner visible alert-" + a.severity;
    document.getElementById("alertText").textContent = `[${a.severity}] ${a.message}`;
    document.getElementById("alertNodeTag").textContent = data.node_id;
  } else {
    alertEl.className = "alert-banner";
  }

  // Horizon Chips (+1h, +3h, +6h, +12h, +24h)
  const strip = document.getElementById("horizonStrip");
  strip.innerHTML = "";
  const series = data.forecast.predictions[data.model_selected];
  [1, 3, 6, 12, 24].forEach(h => {
    const val = series[h - 1];
    const band = getCpcbBand(val);
    const card = document.createElement("div");
    card.className = "horizon-card";
    card.innerHTML = `
      <div class="horizon-time">+${h}h (${data.forecast.horizon_labels[h - 1]})</div>
      <div class="horizon-aqi" style="color:${band.color};">${val}</div>
      <div class="horizon-cat" style="color:${band.color};">${band.label}</div>
    `;
    strip.appendChild(card);
  });

  // Sub-indices
  const subGrid = document.getElementById("subindexGrid");
  subGrid.innerHTML = "";
  const labels = { pm25: "PM2.5", pm10: "PM10", co: "CO", nox: "NOx", nh3: "NH3" };
  Object.entries(data.current.cpcb.sub_indices).forEach(([k, val]) => {
    const pct = Math.min(100, Math.round((val / 500) * 100));
    const band = getCpcbBand(val);
    const div = document.createElement("div");
    div.className = "sub-item";
    div.innerHTML = `
      <div class="sub-top"><span>${labels[k] || k} Sub-Index</span><span style="font-family:var(--mono);">${val}</span></div>
      <div class="bar-track"><div class="bar-fill" style="width:${pct}%; background:${band.color};"></div></div>
    `;
    subGrid.appendChild(div);
  });

  document.getElementById("advisoryText").textContent = `${curCat.health_impact} ${curCat.advisory}`;
  document.getElementById("forecastSubtitle").textContent = `${data.node_name} | Past 24h observed vs. Next 24h predicted`;

  renderForecastChart(data.history_24h, data.forecast, data.model_selected, APP.overlayAll);
}

async function loadPipelineSummary() {
  const res = await fetch("/api/pipeline/summary");
  if (!res.ok) return;
  const rep = await res.json();
  APP.pipelineSummary = rep;

  const kpis = [
    { label: "Raw Telemetry Rows", val: rep.raw_records.toLocaleString(), note: `${rep.nodes_count} IoT nodes` },
    { label: "Duplicates / OOR", val: `${rep.duplicates_removed} / ${rep.out_of_range_repaired}`, note: "Stage 1 validation" },
    { label: "Imputed Cells", val: rep.missing_cells_imputed, note: `${rep.missing_rows_pct}% rows repaired` },
    { label: "LOF Outliers Flagged", val: rep.lof_outliers_flagged, note: `k=${rep.lof_neighbors}, th=${rep.lof_threshold}` },
    { label: "Modeled Windows", val: rep.modeled_records.toLocaleString(), note: `${rep.feature_names.length} engineered features` },
  ];

  const kpiWrap = document.getElementById("pipelineKpis");
  kpiWrap.innerHTML = kpis.map(k => `
    <div class="kpi-box">
      <div class="kpi-label">${k.label}</div>
      <div class="kpi-val" style="font-size:19px;">${k.val}</div>
      <div class="kpi-note">${k.note}</div>
    </div>
  `).join("");

  const stageRows = [
    ["1. Ingestion & Validation", "Schema, Node ID, Range Bounds, Dedup", `${rep.duplicates_removed} duplicates removed, ${rep.out_of_range_repaired} out-of-range repaired`],
    ["2. Missing Imputation", "Time-weighted linear interpolation (Eq. 4)", `${rep.missing_cells_imputed} missing cells filled (<= 3h gap limit)`],
    ["3. Outlier Screening", `Local Outlier Factor (k=${rep.lof_neighbors}, Eq. 5-6)`, `${rep.lof_outliers_flagged} electrical spikes smoothed; genuine smog peaks retained`],
    ["4. Feature Engineering", "Lags (1-6h), 3h MA/Std, PM2.5 x Humidity", `${rep.feature_names.length} tabular features + ${rep.sequence_length}h LSTM sequence`],
    ["5. Feature Scaling", "StandardScaler fit on train split only", "Zero future data leakage across Val/Test evaluation"],
  ];
  document.getElementById("pipelineStageTable").innerHTML = stageRows.map(r => `
    <tr><td><strong>${r[0]}</strong></td><td>${r[1]}</td><td>${r[2]}</td></tr>
  `).join("");

  renderPipelineCleaningChart(rep.sample_cleaning_trace);
}

async function loadModelEvaluation() {
  const res = await fetch("/api/models/evaluation");
  if (!res.ok) return;
  const meta = await res.json();
  APP.evalMeta = meta;

  document.getElementById("splitSummarySub").textContent =
    `${meta.split.method} | Train: ${meta.split.train_samples} | Val: ${meta.split.val_samples} | Test: ${meta.split.test_samples}`;

  // Overall Table
  const order = ["xgboost", "random_forest", "lstm"];
  document.getElementById("overallBenchTable").innerHTML = order.map(k => {
    const m = meta.overall_metrics[k];
    return `
      <tr>
        <td><strong>${m.name}</strong></td>
        <td class="mono">${m.rmse.toFixed(2)}</td>
        <td class="mono">${m.mae.toFixed(2)}</td>
        <td class="mono">${m.r2.toFixed(4)}</td>
        <td class="mono">${m.inference_ms.toFixed(4)}</td>
      </tr>
    `;
  }).join("");

  // Horizon Table
  const horizons = ["1h", "3h", "6h", "12h", "24h"];
  document.getElementById("horizonBenchTable").innerHTML = horizons.map(h => {
    const row = meta.horizon_metrics[h];
    const fmt = (m) => `${m.rmse.toFixed(2)} / ${m.r2.toFixed(3)}`;
    return `
      <tr>
        <td class="mono"><strong>+${h}</strong></td>
        <td class="mono">${fmt(row.random_forest)}</td>
        <td class="mono">${fmt(row.xgboost)}</td>
        <td class="mono">${fmt(row.lstm)}</td>
      </tr>
    `;
  }).join("");

  renderHorizonErrorChart(meta.horizon_metrics);
  renderFeatureImportanceChart(meta.feature_importance_xgb);
  renderActualPredChart(meta.test_trace, "1h");
  updateResidualView("xgboost");

  // Reproducibility Table (Table II)
  const rfH = meta.models.random_forest.hyperparameters;
  const xgbH = meta.models.xgboost.hyperparameters;
  const lstmH = meta.models.lstm.hyperparameters;
  const reproRows = [
    ["Dataset Split", `${meta.split.method} (Seed = ${meta.split.random_seed})`],
    ["Random Forest", `trees=${rfH.n_estimators}, max_depth=${rfH.max_depth}, subsample=${rfH.subsample}, colsample_bynode=${rfH.colsample_bynode}`],
    ["XGBoost", `estimators=${xgbH.n_estimators}, lr=${xgbH.learning_rate}, max_depth=${xgbH.max_depth}, reg_lambda=${xgbH.reg_lambda}`],
    ["LSTM Network", `seq_len=${lstmH.sequence_length}, hidden=${lstmH.hidden_units}, layers=${lstmH.num_layers}, batch=${lstmH.batch_size}, epochs=${lstmH.epochs_run}, ${lstmH.optimizer}`],
  ];
  document.getElementById("reproTableBody").innerHTML = reproRows.map(r => `
    <tr><td><strong>${r[0]}</strong></td><td class="mono">${r[1]}</td></tr>
  `).join("");
}

function updateResidualView(modelKey) {
  if (!APP.evalMeta) return;
  const stats = APP.evalMeta.residuals[modelKey]["1h"];
  document.getElementById("residualStatsSub").textContent =
    `Mean: ${stats.mean} | Std: ${stats.std} | Skew: ${stats.skewness} | 95th %ile |e|: ${stats.p95_abs_error} AQI`;
  renderResidualChart(stats);
}

function populateTelemetryNodeSelect() {
  const sel = document.getElementById("simNodeSelect");
  sel.innerHTML = "";
  Object.values(APP.nodes).forEach(n => {
    const opt = document.createElement("option");
    opt.value = n.node_id;
    opt.textContent = `${n.node_id} (${n.name})`;
    sel.appendChild(opt);
  });
}

async function loadHardwareAndLogs() {
  const [specRes, logRes] = await Promise.all([
    fetch("/api/hardware/spec"),
    fetch("/api/telemetry/logs"),
  ]);
  if (specRes.ok) {
    const spec = await specRes.json();
    const rowsHtml = spec.bom.map(item => `
      <tr>
        <td><strong>${item.component}</strong></td>
        <td>${item.function}</td>
        <td class="mono">${item.interface}</td>
        <td class="mono">${item.cost_inr}</td>
      </tr>
    `).join("") + `
      <tr style="background:#f8fafc;">
        <td colspan="3"><strong>Total Per-Node Hardware Cost</strong></td>
        <td class="mono"><strong>INR ${spec.total_cost_inr}</strong></td>
      </tr>
    `;
    document.getElementById("hardwareBomBody").innerHTML = rowsHtml;
  }
  if (logRes.ok) {
    const data = await logRes.json();
    renderTelemetryLogs(data.logs);
  }
}

function renderTelemetryLogs(logs) {
  const tbody = document.getElementById("telemetryLogBody");
  tbody.innerHTML = logs.map(l => `
    <tr>
      <td class="mono">${l.timestamp}</td>
      <td class="mono">${l.node_id}</td>
      <td class="mono">${l.pm25 ?? "null"}</td>
      <td class="mono">${l.pm10 ?? "null"}</td>
      <td class="mono">${l.co ?? "null"}</td>
      <td class="mono">${l.nox ?? "null"}</td>
      <td class="mono">${l.nh3 ?? "null"}</td>
      <td class="mono">${l.temperature ?? "--"}C / ${l.humidity ?? "--"}%</td>
      <td class="mono">${l.aqi !== null ? l.aqi : "--"}</td>
      <td><span class="badge badge-${l.status}">${l.status}</span></td>
      <td>${l.note}</td>
    </tr>
  `).join("");
}

async function sendSimulatedPacket(mode) {
  const nid = document.getElementById("simNodeSelect").value || "NODE_KP3_01";
  const base = APP.nodes[nid]?.latest || APP.nodes["NODE_KP3_01"].latest;
  const jitter = (v, pct) => Math.round(v * (1 + (Math.random() * 2 - 1) * pct) * 100) / 100;

  let packet = {
    node_id: nid,
    pm25: jitter(base.pm25, 0.04),
    pm10: jitter(base.pm10, 0.04),
    co: jitter(base.co, 0.05),
    nox: jitter(base.nox, 0.05),
    nh3: jitter(base.nh3, 0.05),
    temperature: jitter(base.temperature, 0.02),
    humidity: Math.min(98, jitter(base.humidity, 0.02)),
    pressure: jitter(base.pressure, 0.002),
  };

  if (mode === "spike") {
    packet.pm25 = Math.min(490, Math.round(base.pm25 * 3.4));
  } else if (mode === "bad") {
    packet.pm25 = -18.5;
    packet.humidity = 132.0;
  }

  document.getElementById("telemetryPayloadPreview").textContent = JSON.stringify(packet, null, 2);

  const res = await fetch("/api/telemetry", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(packet),
  });
  const out = await res.json();

  const statusBox = document.getElementById("telemetryApiResult");
  statusBox.innerHTML = `<span class="badge badge-${out.status}">${out.status}</span> &nbsp; ${out.note || out.reason}`;

  const logRes = await fetch("/api/telemetry/logs");
  if (logRes.ok) {
    const logData = await logRes.json();
    renderTelemetryLogs(logData.logs);
  }
  await loadNodes();
  if (nid === APP.selectedNodeId) {
    runForecast(false);
  }
}
