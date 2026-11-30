/* Chart.js Rendering Helpers */

const CHARTS = {};

if (window.Chart) {
  Chart.defaults.font.family = "'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif";
  Chart.defaults.color = "#475569";
  Chart.defaults.plugins.legend.labels.boxWidth = 12;
  Chart.defaults.plugins.legend.labels.font = { size: 11.5 };
}

function _mountChart(id, config) {
  const el = document.getElementById(id);
  if (!el || !window.Chart) return;
  if (CHARTS[id]) {
    CHARTS[id].destroy();
  }
  CHARTS[id] = new Chart(el, config);
}

function renderForecastChart(history24h, forecastData, selectedModel, overlayAll) {
  const histLabels = history24h.map(r => r.timestamp.slice(11, 16));
  const fcLabels = forecastData.horizon_labels.map(t => "+" + t);
  const labels = [...histLabels, ...fcLabels];

  const nHist = history24h.length;
  const padNulls = Array(nHist - 1).fill(null);
  const lastObs = history24h[nHist - 1].aqi;

  const observedSeries = [...history24h.map(r => r.aqi), ...Array(24).fill(null)];
  const makeFcSeries = (arr) => [...padNulls, lastObs, ...arr];

  const datasets = [
    {
      label: "Observed AQI (Past 24h)",
      data: observedSeries,
      borderColor: "#18263a",
      backgroundColor: "rgba(24, 38, 58, 0.08)",
      borderWidth: 2.2,
      pointRadius: 2,
      tension: 0.25,
      fill: true,
    }
  ];

  const modelMeta = {
    xgboost: { label: "XGBoost Forecast", color: "#1d4ed8", dash: [] },
    random_forest: { label: "Random Forest Forecast", color: "#0f766e", dash: [5, 3] },
    lstm: { label: "LSTM Forecast", color: "#b45309", dash: [2, 2] },
  };

  const keys = overlayAll ? ["xgboost", "random_forest", "lstm"] : [selectedModel];
  keys.forEach(k => {
    const m = modelMeta[k];
    if (!m) return;
    datasets.push({
      label: m.label,
      data: makeFcSeries(forecastData.predictions[k]),
      borderColor: m.color,
      borderWidth: k === selectedModel ? 2.4 : 1.7,
      borderDash: k === selectedModel ? [] : m.dash,
      pointRadius: k === selectedModel ? 2.5 : 1.5,
      tension: 0.25,
      fill: false,
    });
  });

  _mountChart("forecastChart", {
    type: "line",
    data: { labels, datasets },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      interaction: { mode: "index", intersect: false },
      scales: {
        x: { grid: { color: "#eef2f6" }, ticks: { maxTicksLimit: 14, font: { size: 11 } } },
        y: {
          min: 0,
          suggestedMax: 350,
          grid: { color: "#eef2f6" },
          title: { display: true, text: "CPCB AQI", font: { size: 11, weight: "600" } }
        }
      }
    }
  });
}

function renderPipelineCleaningChart(trace) {
  if (!trace || !trace.timestamps) return;
  const spikePoints = trace.pm25_raw.map((v, idx) => (trace.lof_flagged[idx] === 1 ? v : null));

  _mountChart("pipelineCleaningChart", {
    type: "line",
    data: {
      labels: trace.timestamps,
      datasets: [
        {
          label: "Raw Sensor PM2.5 (ug/m3)",
          data: trace.pm25_raw,
          borderColor: "#94a3b8",
          borderWidth: 1.5,
          borderDash: [4, 3],
          pointRadius: 1.5,
          spanGaps: false,
          tension: 0.15,
        },
        {
          label: "Cleaned PM2.5 (Imputed + LOF Filtered)",
          data: trace.pm25_clean,
          borderColor: "#1d4ed8",
          borderWidth: 2.2,
          pointRadius: 1.5,
          tension: 0.2,
        },
        {
          label: "LOF Flagged Spike",
          data: spikePoints,
          borderColor: "#dc2626",
          backgroundColor: "#dc2626",
          pointRadius: 5,
          showLine: false,
        }
      ]
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      interaction: { mode: "index", intersect: false },
      scales: {
        x: { grid: { color: "#f1f5f9" }, ticks: { maxTicksLimit: 12, font: { size: 11 } } },
        y: {
          beginAtZero: true,
          grid: { color: "#f1f5f9" },
          title: { display: true, text: "PM2.5 (ug/m3)", font: { size: 11, weight: "600" } }
        }
      }
    }
  });
}

function renderHorizonErrorChart(horizonMetrics) {
  const horizons = ["1h", "3h", "6h", "12h", "24h"];
  const getSeries = (modelKey) => horizons.map(h => horizonMetrics[h][modelKey].rmse);

  _mountChart("horizonErrorChart", {
    type: "line",
    data: {
      labels: horizons,
      datasets: [
        { label: "XGBoost RMSE", data: getSeries("xgboost"), borderColor: "#1d4ed8", borderWidth: 2.2, tension: 0.2 },
        { label: "Random Forest RMSE", data: getSeries("random_forest"), borderColor: "#0f766e", borderWidth: 2.2, tension: 0.2 },
        { label: "LSTM RMSE", data: getSeries("lstm"), borderColor: "#b45309", borderWidth: 2.2, tension: 0.2 },
      ]
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      scales: {
        x: { grid: { color: "#f1f5f9" } },
        y: {
          beginAtZero: true,
          grid: { color: "#f1f5f9" },
          title: { display: true, text: "Test RMSE (AQI)", font: { size: 11, weight: "600" } }
        }
      }
    }
  });
}

function renderFeatureImportanceChart(items) {
  const labels = items.map(d => d.feature);
  const values = items.map(d => d.importance);

  _mountChart("featureImpChart", {
    type: "bar",
    data: {
      labels,
      datasets: [{
        label: "Importance (%)",
        data: values,
        backgroundColor: "#2563eb",
        borderRadius: 3,
      }]
    },
    options: {
      indexAxis: "y",
      responsive: true,
      maintainAspectRatio: false,
      plugins: { legend: { display: false } },
      scales: {
        x: { beginAtZero: true, grid: { color: "#f1f5f9" }, title: { display: true, text: "Contribution (%)", font: { size: 11 } } },
        y: { grid: { display: false }, ticks: { font: { family: "'Consolas', monospace", size: 11 } } }
      }
    }
  });
}

function renderActualPredChart(trace, horizonKey) {
  const suffix = horizonKey === "6h" ? "_6h" : "_1h";
  _mountChart("actualPredChart", {
    type: "line",
    data: {
      labels: trace.timestamps,
      datasets: [
        { label: "Actual AQI", data: trace["actual" + suffix], borderColor: "#18263a", borderWidth: 2.2, pointRadius: 1.5, tension: 0.2 },
        { label: "XGBoost", data: trace["xgb" + suffix], borderColor: "#1d4ed8", borderWidth: 1.8, pointRadius: 0, tension: 0.2 },
        { label: "Random Forest", data: trace["rf" + suffix], borderColor: "#0f766e", borderWidth: 1.6, borderDash: [4, 3], pointRadius: 0, tension: 0.2 },
        { label: "LSTM", data: trace["lstm" + suffix], borderColor: "#b45309", borderWidth: 1.6, borderDash: [2, 2], pointRadius: 0, tension: 0.2 },
      ]
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      interaction: { mode: "index", intersect: false },
      scales: {
        x: { grid: { color: "#f1f5f9" }, ticks: { maxTicksLimit: 10, font: { size: 10.5 } } },
        y: { beginAtZero: true, grid: { color: "#f1f5f9" }, title: { display: true, text: "AQI", font: { size: 11 } } }
      }
    }
  });
}

function renderResidualChart(residualStats) {
  _mountChart("residualChart", {
    type: "bar",
    data: {
      labels: residualStats.histogram_labels,
      datasets: [{
        label: "Test Observations",
        data: residualStats.histogram_counts,
        backgroundColor: "#334155",
        borderRadius: 2,
      }]
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: { legend: { display: false } },
      scales: {
        x: { grid: { display: false }, ticks: { maxRotation: 35, font: { size: 10 } } },
        y: { beginAtZero: true, grid: { color: "#f1f5f9" }, title: { display: true, text: "Frequency", font: { size: 11 } } }
      }
    }
  });
}
