"""
FastAPI Backend for Hyperlocal Air Quality Monitoring and 1-24 Hour Prediction.

Exposes endpoints for:
- IoT node registry and recent hourly telemetry histories
- Live JSON telemetry ingestion with Stage 1 validation and LOF spike screening
- Multi-model 1-24 hour AQI forecasting (Random Forest, XGBoost, PyTorch LSTM)
- Preprocessing pipeline diagnostics and comparative model evaluation metadata
"""

import json
import os
import time
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

import joblib
import numpy as np
import torch
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from backend.aqi_calculator import compute_cpcb_aqi, get_aqi_category_info
from data.iot_nodes import HARDWARE_BOM, HARDWARE_TOTAL_INR, IOT_NODES, SENSOR_OPERATING_RANGES
from models.lstm_arch import LSTMForecaster
from models.wrappers import MultiHorizonWrapper, SimpleScaler  # noqa: F401 (needed for joblib unpickling)
from pipeline.preprocessing import (
    POLLUTANT_COLS,
    build_tabular_feature_vector,
    compute_lof_scores,
    validate_record,
)

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MODELS_DIR = os.path.join(BASE_DIR, "models")
DATA_DIR = os.path.join(BASE_DIR, "data")
FRONTEND_DIR = os.path.join(BASE_DIR, "frontend")

app = FastAPI(
    title="Hyperlocal Air Quality Prediction System",
    description="IoT Sensor Array Telemetry Pipeline and 1-24h AQI Forecasting API (RF, XGBoost, LSTM)",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

STATE: Dict[str, Any] = {
    "rf": None,
    "xgb": None,
    "lstm": None,
    "lstm_scaler": None,
    "metadata": None,
    "pipeline_report": None,
    "node_buffers": {},
    "telemetry_log": [],
}


def load_artifacts():
    if STATE["rf"] is None:
        rf_path = os.path.join(MODELS_DIR, "random_forest.joblib")
        xgb_path = os.path.join(MODELS_DIR, "xgboost_model.joblib")
        lstm_path = os.path.join(MODELS_DIR, "lstm_model.pt")
        lstm_scaler_path = os.path.join(MODELS_DIR, "lstm_scaler.joblib")
        meta_path = os.path.join(MODELS_DIR, "model_metadata.json")
        rep_path = os.path.join(DATA_DIR, "pipeline_report.json")

        if os.path.exists(rf_path):
            STATE["rf"] = joblib.load(rf_path)
        if os.path.exists(xgb_path):
            STATE["xgb"] = joblib.load(xgb_path)
        if os.path.exists(lstm_scaler_path):
            STATE["lstm_scaler"] = joblib.load(lstm_scaler_path)
        if os.path.exists(lstm_path):
            model = LSTMForecaster(input_size=8, hidden_size=64, num_layers=2, output_horizons=24, dropout=0.2)
            model.load_state_dict(torch.load(lstm_path, map_location="cpu", weights_only=True))
            model.eval()
            STATE["lstm"] = model
        if os.path.exists(meta_path):
            with open(meta_path, "r", encoding="utf-8") as f:
                STATE["metadata"] = json.load(f)
        if os.path.exists(rep_path):
            with open(rep_path, "r", encoding="utf-8") as f:
                rep = json.load(f)
                STATE["pipeline_report"] = rep
                if not STATE["node_buffers"]:
                    histories = rep.get("latest_node_histories", {})
                    for nid, rows in histories.items():
                        STATE["node_buffers"][nid] = list(rows)
                    _seed_initial_telemetry_log()


def _seed_initial_telemetry_log():
    if STATE["telemetry_log"]:
        return
    entries = []
    for nid, rows in STATE["node_buffers"].items():
        if rows:
            last = rows[-1]
            entries.append({
                "timestamp": last["timestamp"],
                "node_id": nid,
                "pm25": last["pm25"],
                "pm10": last["pm10"],
                "co": last["co"],
                "nox": last["nox"],
                "nh3": last["nh3"],
                "temperature": last["temperature"],
                "humidity": last["humidity"],
                "pressure": last["pressure"],
                "aqi": last["aqi"],
                "status": "VALID",
                "note": "Routine hourly sensor frame",
            })
    STATE["telemetry_log"] = sorted(entries, key=lambda x: x["timestamp"], reverse=True)


class TelemetryPacket(BaseModel):
    node_id: str
    pm25: Optional[float] = None
    pm10: Optional[float] = None
    co: Optional[float] = None
    nox: Optional[float] = None
    nh3: Optional[float] = None
    temperature: Optional[float] = None
    humidity: Optional[float] = None
    pressure: Optional[float] = None
    timestamp: Optional[str] = None


class SensorOverride(BaseModel):
    pm25: float = Field(..., ge=0.0, le=500.0)
    pm10: float = Field(..., ge=0.0, le=600.0)
    co: float = Field(..., ge=0.0, le=50.0)
    nox: float = Field(..., ge=0.0, le=600.0)
    nh3: float = Field(..., ge=0.0, le=1200.0)
    temperature: float = Field(..., ge=-10.0, le=55.0)
    humidity: float = Field(..., ge=5.0, le=100.0)
    pressure: float = Field(..., ge=900.0, le=1100.0)


class ForecastRequest(BaseModel):
    node_id: str = "NODE_KP3_01"
    model_name: str = "xgboost"
    override_current: Optional[SensorOverride] = None


def _run_all_models(history_rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    load_artifacts()
    if STATE["rf"] is None or STATE["xgb"] is None or STATE["lstm"] is None:
        raise HTTPException(status_code=503, detail="Trained models are not loaded.")

    last_ts = datetime.strptime(history_rows[-1]["timestamp"], "%Y-%m-%d %H:%M:%S")
    tab_vec = build_tabular_feature_vector(history_rows, hour=last_ts.hour).reshape(1, -1)

    seq_rows = history_rows[-24:]
    seq_mat = np.array(
        [[r["pm25"], r["pm10"], r["co"], r["nox"], r["nh3"], r["temperature"], r["humidity"], r["pressure"]] for r in seq_rows],
        dtype=np.float32,
    )
    n_feat = seq_mat.shape[1]
    seq_scaled = STATE["lstm_scaler"].transform(seq_mat).reshape(1, len(seq_rows), n_feat)

    t0 = time.perf_counter()
    rf_pred = np.clip(STATE["rf"].predict(tab_vec)[0], 0.0, 500.0)
    rf_ms = round((time.perf_counter() - t0) * 1000.0, 2)

    t0 = time.perf_counter()
    xgb_pred = np.clip(STATE["xgb"].predict(tab_vec)[0], 0.0, 500.0)
    xgb_ms = round((time.perf_counter() - t0) * 1000.0, 2)

    t0 = time.perf_counter()
    with torch.no_grad():
        lstm_raw = STATE["lstm"](torch.tensor(seq_scaled, dtype=torch.float32)).numpy()[0] * 500.0
    lstm_pred = np.clip(lstm_raw, 0.0, 500.0)
    lstm_ms = round((time.perf_counter() - t0) * 1000.0, 2)

    horizon_labels = [(last_ts + timedelta(hours=h)).strftime("%H:%M") for h in range(1, 25)]

    return {
        "horizon_hours": list(range(1, 25)),
        "horizon_labels": horizon_labels,
        "predictions": {
            "random_forest": [round(float(v), 1) for v in rf_pred],
            "xgboost": [round(float(v), 1) for v in xgb_pred],
            "lstm": [round(float(v), 1) for v in lstm_pred],
        },
        "latency_ms": {
            "random_forest": rf_ms,
            "xgboost": xgb_ms,
            "lstm": lstm_ms,
        },
    }


@app.on_event("startup")
def startup_event():
    load_artifacts()


@app.get("/api/health")
def health():
    load_artifacts()
    return {
        "status": "ok",
        "models_ready": all(STATE[k] is not None for k in ("rf", "xgb", "lstm")),
        "nodes_active": len(STATE["node_buffers"]),
    }


@app.get("/api/nodes")
def get_nodes():
    load_artifacts()
    result = {}
    for nid, info in IOT_NODES.items():
        buf = STATE["node_buffers"].get(nid, [])
        latest = buf[-1] if buf else dict(info["baseline_profile"], timestamp="N/A", aqi=0.0, dominant_pollutant="PM2.5")
        cat = get_aqi_category_info(latest["aqi"])
        result[nid] = {
            **info,
            "latest": latest,
            "category_info": cat,
            "history_24h": buf[-24:],
        }
    return result


@app.post("/api/forecast")
def forecast_aqi(req: ForecastRequest):
    load_artifacts()
    if req.node_id not in STATE["node_buffers"]:
        raise HTTPException(status_code=404, detail=f"Unknown node_id: {req.node_id}")

    buf = [dict(row) for row in STATE["node_buffers"][req.node_id]]
    if req.override_current is not None:
        ov = req.override_current.model_dump()
        cpcb = compute_cpcb_aqi(ov)
        last_ts = datetime.strptime(buf[-1]["timestamp"], "%Y-%m-%d %H:%M:%S")
        updated_cur = {
            **ov,
            "timestamp": last_ts.strftime("%Y-%m-%d %H:%M:%S"),
            "aqi": cpcb["aqi"],
            "dominant_pollutant": cpcb["dominant_pollutant"],
        }
        buf[-1] = updated_cur

    current_obs = buf[-1]
    cpcb_now = compute_cpcb_aqi(current_obs)
    cat_now = get_aqi_category_info(cpcb_now["aqi"])
    fc = _run_all_models(buf)

    chosen = req.model_name if req.model_name in fc["predictions"] else "xgboost"
    chosen_series = fc["predictions"][chosen]
    peak_aqi = max(chosen_series)
    peak_hour = chosen_series.index(peak_aqi) + 1
    peak_cat = get_aqi_category_info(peak_aqi)

    alerts = []
    if peak_aqi >= 401:
        alerts.append({
            "severity": "CRITICAL",
            "message": f"Predicted AQI reaches {peak_aqi} (Severe) at +{peak_hour}h. Threshold breach alert triggered.",
        })
    elif peak_aqi >= 301:
        alerts.append({
            "severity": "WARNING",
            "message": f"Predicted AQI reaches {peak_aqi} (Very Poor) at +{peak_hour}h. Sensitive exposure warning.",
        })
    elif peak_aqi >= 201:
        alerts.append({
            "severity": "ADVISORY",
            "message": f"Predicted AQI reaches {peak_aqi} (Poor) at +{peak_hour}h. Limit prolonged outdoor exertion.",
        })

    return {
        "node_id": req.node_id,
        "node_name": IOT_NODES[req.node_id]["name"],
        "model_selected": chosen,
        "current": {
            **current_obs,
            "cpcb": cpcb_now,
            "category_info": cat_now,
        },
        "history_24h": buf[-24:],
        "forecast": fc,
        "peak_forecast": {
            "aqi": peak_aqi,
            "horizon_hour": peak_hour,
            "category": peak_cat["category"],
            "color": peak_cat["color"],
        },
        "alerts": alerts,
    }


@app.post("/api/telemetry")
def ingest_telemetry(packet: TelemetryPacket):
    """
    Stage 1 & Stage 3 live ingestion endpoint for ESP32 sensor nodes.
    Validates JSON fields, checks physical operating bounds, runs LOF spike screening
    against the node's recent buffer, and updates the live forecast.
    """
    load_artifacts()
    raw = packet.model_dump()
    ts_str = raw.get("timestamp") or datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    raw["timestamp"] = ts_str

    ok, msg = validate_record(raw)
    if not ok:
        log_entry = {
            "timestamp": ts_str,
            "node_id": raw.get("node_id") or "UNKNOWN",
            "pm25": raw.get("pm25"),
            "pm10": raw.get("pm10"),
            "co": raw.get("co"),
            "nox": raw.get("nox"),
            "nh3": raw.get("nh3"),
            "temperature": raw.get("temperature"),
            "humidity": raw.get("humidity"),
            "pressure": raw.get("pressure"),
            "aqi": None,
            "status": "REJECTED",
            "note": msg,
        }
        STATE["telemetry_log"].insert(0, log_entry)
        STATE["telemetry_log"] = STATE["telemetry_log"][:60]
        return {"accepted": False, "status": "REJECTED", "reason": msg, "log_entry": log_entry}

    nid = raw["node_id"]
    buf = STATE["node_buffers"][nid]

    # Check LOF against node's recent 36-hour differences
    recent_poll = np.array([[r[c] for c in POLLUTANT_COLS] for r in buf[-36:]], dtype=float)
    cand_poll = np.array([[float(raw[c]) for c in POLLUTANT_COLS]], dtype=float)
    combined = np.vstack([recent_poll, cand_poll])
    diffs = np.vstack([np.zeros((1, 5)), np.diff(combined, axis=0)])
    scores = compute_lof_scores(diffs, k=min(15, len(diffs) - 2))
    cand_lof = float(scores[-1])

    recent_med = np.median(recent_poll[-5:], axis=0)
    rel_jump = float(np.max(np.abs(cand_poll[0] - recent_med) / (recent_med + 10.0)))

    status = "VALID"
    note = "Passed schema validation and LOF density check"
    clean_vals = {c: float(raw[c]) for c in ("pm25", "pm10", "co", "nox", "nh3", "temperature", "humidity", "pressure")}

    if cand_lof > 1.85 and rel_jump > 0.65:
        status = "LOF_FLAGGED"
        note = f"LOF anomaly (score={cand_lof:.2f}); smoothed spike to local baseline"
        for idx, col in enumerate(POLLUTANT_COLS):
            if abs(clean_vals[col] - recent_med[idx]) / (recent_med[idx] + 10.0) > 0.65:
                clean_vals[col] = round(float(recent_med[idx]), 2)

    cpcb = compute_cpcb_aqi(clean_vals)
    new_row = {
        "timestamp": ts_str,
        **clean_vals,
        "aqi": cpcb["aqi"],
        "dominant_pollutant": cpcb["dominant_pollutant"],
    }
    buf.append(new_row)
    if len(buf) > 72:
        del buf[0]

    log_entry = {
        "timestamp": ts_str,
        "node_id": nid,
        **{k: round(float(raw[k]), 2) for k in ("pm25", "pm10", "co", "nox", "nh3", "temperature", "humidity", "pressure")},
        "aqi": cpcb["aqi"],
        "status": status,
        "note": note,
    }
    STATE["telemetry_log"].insert(0, log_entry)
    STATE["telemetry_log"] = STATE["telemetry_log"][:60]

    return {
        "accepted": True,
        "status": status,
        "lof_score": round(cand_lof, 3),
        "note": note,
        "clean_observation": new_row,
        "log_entry": log_entry,
    }


@app.get("/api/telemetry/logs")
def get_telemetry_logs():
    load_artifacts()
    return {"logs": STATE["telemetry_log"]}


@app.get("/api/pipeline/summary")
def get_pipeline_summary():
    load_artifacts()
    rep = STATE["pipeline_report"]
    if not rep:
        raise HTTPException(status_code=503, detail="Pipeline report not available.")
    return {k: v for k, v in rep.items() if k != "latest_node_histories"}


@app.get("/api/models/evaluation")
def get_models_evaluation():
    load_artifacts()
    meta = STATE["metadata"]
    if not meta:
        raise HTTPException(status_code=503, detail="Model evaluation metadata not available.")
    return meta


@app.get("/api/hardware/spec")
def get_hardware_spec():
    return {
        "bom": HARDWARE_BOM,
        "total_cost_inr": HARDWARE_TOTAL_INR,
        "operating_ranges": SENSOR_OPERATING_RANGES,
        "nodes": list(IOT_NODES.values()),
    }


if os.path.exists(FRONTEND_DIR):
    app.mount("/", StaticFiles(directory=FRONTEND_DIR, html=True), name="frontend")
