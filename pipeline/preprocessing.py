"""
Data Engineering Layer: Ingestion, Validation, Imputation, LOF Outlier Handling,
and Feature Engineering Pipeline.

Implements Section III-C of the research paper:
1. Record validation, node verification, sensor range checks, deduplication.
2. Time-weighted linear interpolation for missing observations (Eq. 4).
3. Local Outlier Factor (LOF) anomaly detection via k-nearest neighbors (Eq. 5-6).
4. Temporal lag features (Eq. 7), 3-hour moving statistics (Eq. 8-9),
   and humidity-particulate interaction feature (Eq. 10).
"""

import csv
import json
import os
import sys
from datetime import datetime
from typing import Dict, Any, List, Tuple

import numpy as np
from scipy.spatial import cKDTree

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from backend.aqi_calculator import compute_cpcb_aqi
from data.iot_nodes import IOT_NODES, SENSOR_OPERATING_RANGES


SENSOR_COLS = ["pm25", "pm10", "co", "nox", "nh3", "temperature", "humidity", "pressure"]
POLLUTANT_COLS = ["pm25", "pm10", "co", "nox", "nh3"]


def validate_record(record: Dict[str, Any]) -> Tuple[bool, str]:
    """Validate a single incoming JSON telemetry packet from an IoT node."""
    node_id = record.get("node_id")
    if not node_id or node_id not in IOT_NODES:
        return False, f"Unknown or missing node_id: {node_id}"

    for col in SENSOR_COLS:
        val = record.get(col)
        if val is None or val == "" or (isinstance(val, float) and np.isnan(val)):
            return False, f"Missing sensor field: {col}"
        try:
            fval = float(val)
        except (TypeError, ValueError):
            return False, f"Non-numeric field {col}: {val}"
        low, high = SENSOR_OPERATING_RANGES[col]
        if fval < low or fval > high:
            return False, f"Out-of-range {col}={fval} (expected [{low}, {high}])"

    return True, "VALID"


def compute_lof_scores(X: np.ndarray, k: int = 20) -> np.ndarray:
    """
    Compute Local Outlier Factor (LOF) scores per Equations (5) and (6):
      LRD_k(p) = ( sum_{o in N_k(p)} reach_dist_k(p, o) / |N_k(p)| )^{-1}
      LOF_k(p) = ( sum_{o in N_k(p)} LRD_k(o) / LRD_k(p) ) / |N_k(p)|
    """
    n = len(X)
    if n <= k + 1:
        return np.ones(n, dtype=float)

    mean = np.mean(X, axis=0)
    std = np.std(X, axis=0)
    std = np.where(std < 1e-8, 1.0, std)
    X_norm = (X - mean) / std

    tree = cKDTree(X_norm)
    dists, indices = tree.query(X_norm, k=k + 1)
    # Exclude self (column 0)
    neighbor_dists = dists[:, 1:]
    neighbor_idx = indices[:, 1:]
    k_dist = neighbor_dists[:, -1]

    # Reachability distance: max(k_distance(o), dist(p, o))
    reach_dist = np.maximum(k_dist[neighbor_idx], neighbor_dists)
    avg_reach = np.mean(reach_dist, axis=1)
    lrd = 1.0 / np.maximum(avg_reach, 1e-8)

    lof_scores = np.mean(lrd[neighbor_idx], axis=1) / lrd
    return lof_scores


def _time_weighted_impute(timestamps_sec: np.ndarray, values: np.ndarray, max_gap_sec: float = 3 * 3600.0) -> np.ndarray:
    """Apply Eq. (4) time-weighted linear interpolation across short gaps."""
    out = values.copy()
    isnan = np.isnan(out)
    if not np.any(isnan):
        return out

    valid_idx = np.where(~isnan)[0]
    if len(valid_idx) < 2:
        return out

    for i in range(len(valid_idx) - 1):
        i1 = valid_idx[i]
        i2 = valid_idx[i + 1]
        if i2 - i1 <= 1:
            continue
        t1, t2 = timestamps_sec[i1], timestamps_sec[i2]
        if (t2 - t1) <= max_gap_sec + 1.0:
            x1, x2 = out[i1], out[i2]
            for j in range(i1 + 1, i2):
                out[j] = x1 + ((timestamps_sec[j] - t1) / (t2 - t1)) * (x2 - x1)
    return out


def _rolling_median(arr: np.ndarray, window: int = 5) -> np.ndarray:
    half = window // 2
    n = len(arr)
    med = np.empty(n, dtype=float)
    for i in range(n):
        lo = max(0, i - half)
        hi = min(n, i + half + 1)
        med[i] = float(np.median(arr[lo:hi]))
    return med


def build_tabular_feature_vector(
    history_rows: List[Dict[str, float]],
    hour: int,
) -> np.ndarray:
    """
    Build the 39-element feature vector matching training order for real-time inference.
    Requires at least 25 consecutive hourly entries ending with the current observation.
    """
    if len(history_rows) < 25:
        raise ValueError("Need at least 25 hourly observations to compute lag-24 features.")

    cur = history_rows[-1]
    l1, l2, l3 = history_rows[-2], history_rows[-3], history_rows[-4]
    l6, l12, l24 = history_rows[-7], history_rows[-13], history_rows[-25]
    w3 = history_rows[-3:]
    w12 = history_rows[-12:]

    pm25_w3 = [r["pm25"] for r in w3]
    pm10_w3 = [r["pm10"] for r in w3]
    aqi_w3 = [r["aqi"] for r in w3]
    aqi_w12 = [r["aqi"] for r in w12]
    pm25_w12 = [r["pm25"] for r in w12]

    vec = [
        cur["pm25"], cur["pm10"], cur["co"], cur["nox"], cur["nh3"],
        cur["temperature"], cur["humidity"], cur["pressure"],
        l1["pm25"], l2["pm25"], l3["pm25"], l6["pm25"], l12["pm25"], l24["pm25"],
        l1["pm10"], l2["pm10"], l3["pm10"], l6["pm10"], l24["pm10"],
        l1["aqi"], l2["aqi"], l3["aqi"], l6["aqi"], l12["aqi"], l24["aqi"],
        l1["co"], l2["co"], l1["nox"], l2["nox"],
        float(np.mean(pm25_w3)), float(np.std(pm25_w3)),
        float(np.mean(pm10_w3)),
        float(np.mean(aqi_w3)), float(np.std(aqi_w3)),
        float(np.mean(pm25_w12)), float(np.mean(aqi_w12)),
        cur["pm25"] * cur["humidity"],
        float(np.sin(2.0 * np.pi * hour / 24.0)),
        float(np.cos(2.0 * np.pi * hour / 24.0)),
    ]
    return np.array(vec, dtype=np.float32)


def run_preprocessing_pipeline(
    raw_csv_path: str,
    processed_npz_path: str,
    report_path: str,
    lof_neighbors: int = 20,
    lof_threshold: float = 1.85,
) -> Dict[str, Any]:
    """Execute the full preprocessing pipeline and export clean arrays for modeling."""
    raw_rows = []
    with open(raw_csv_path, "r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for r in reader:
            raw_rows.append(r)

    raw_count = len(raw_rows)
    invalid_node_count = 0
    out_of_range_count = 0

    grouped: Dict[str, Dict[str, Dict[str, Any]]] = {nid: {} for nid in IOT_NODES.keys()}
    duplicates_removed = 0

    for r in raw_rows:
        nid = r.get("node_id", "")
        if nid not in IOT_NODES:
            invalid_node_count += 1
            continue

        ts_str = r["timestamp"]
        if ts_str in grouped[nid]:
            duplicates_removed += 1
            continue

        parsed = {"timestamp": ts_str, "ts_dt": datetime.strptime(ts_str, "%Y-%m-%d %H:%M:%S")}
        row_had_oor = False
        for col in SENSOR_COLS:
            raw_v = r.get(col, "")
            if raw_v == "" or raw_v is None:
                parsed[col] = np.nan
            else:
                fval = float(raw_v)
                low, high = SENSOR_OPERATING_RANGES[col]
                if fval < low or fval > high:
                    parsed[col] = np.nan
                    row_had_oor = True
                else:
                    parsed[col] = fval
        if row_had_oor:
            out_of_range_count += 1

        grouped[nid][ts_str] = parsed

    missing_cells_before = 0
    missing_rows_count = 0
    total_dedup_rows = 0
    long_gap_dropped = 0
    lof_flagged_total = 0

    sample_node = "NODE_KP3_01"
    sample_trace = {}

    feature_names = [
        "pm25", "pm10", "co", "nox", "nh3", "temperature", "humidity", "pressure",
        "pm25_lag1", "pm25_lag2", "pm25_lag3", "pm25_lag6", "pm25_lag12", "pm25_lag24",
        "pm10_lag1", "pm10_lag2", "pm10_lag3", "pm10_lag6", "pm10_lag24",
        "aqi_lag1", "aqi_lag2", "aqi_lag3", "aqi_lag6", "aqi_lag12", "aqi_lag24",
        "co_lag1", "co_lag2", "nox_lag1", "nox_lag2",
        "pm25_ma3", "pm25_std3", "pm10_ma3", "aqi_ma3", "aqi_std3",
        "pm25_ma12", "aqi_ma12",
        "pm25_humidity_inter", "hour_sin", "hour_cos"
    ]

    all_X_tab = []
    all_X_seq = []
    all_Y_horizons = []
    all_timestamps = []
    all_node_ids = []
    all_current_aqi = []

    seq_len = 24
    clean_hourly_total = 0
    min_ts, max_ts = None, None
    latest_node_histories: Dict[str, List[Dict[str, Any]]] = {}

    for nid, ts_map in grouped.items():
        node_records = sorted(ts_map.values(), key=lambda x: x["ts_dt"])
        total_dedup_rows += len(node_records)

        ts_sec = np.array([r["ts_dt"].timestamp() for r in node_records], dtype=float)
        mat = np.array([[r[c] for c in SENSOR_COLS] for r in node_records], dtype=float)

        missing_cells_before += int(np.isnan(mat).sum())
        missing_rows_count += int(np.isnan(mat).any(axis=1).sum())

        raw_pm25_tail = mat[-96:, 0].copy() if nid == sample_node else None

        # Stage 2: Time-weighted linear interpolation (Eq. 4)
        for j in range(len(SENSOR_COLS)):
            mat[:, j] = _time_weighted_impute(ts_sec, mat[:, j])

        valid_mask = ~np.isnan(mat).any(axis=1)
        long_gap_dropped += int((~valid_mask).sum())
        mat = mat[valid_mask]
        node_records = [r for r, ok in zip(node_records, valid_mask) if ok]
        n_clean = len(node_records)

        # Stage 3: Local Outlier Factor (Eq. 5-6) on pollutant first-differences + isolated jump check
        poll_mat = mat[:, :5].copy()
        diffs = np.vstack([np.zeros((1, 5)), np.diff(poll_mat, axis=0)])
        scores = compute_lof_scores(diffs, k=lof_neighbors)

        rel_jumps = np.zeros_like(poll_mat)
        for c_idx in range(5):
            med = _rolling_median(poll_mat[:, c_idx], window=5)
            rel_jumps[:, c_idx] = np.abs(poll_mat[:, c_idx] - med) / (med + 10.0)

        is_spike = (scores > lof_threshold) & (rel_jumps.max(axis=1) > 0.65)
        n_flagged = int(is_spike.sum())
        lof_flagged_total += n_flagged

        if n_flagged > 0:
            for c_idx in range(5):
                mask = is_spike & (rel_jumps[:, c_idx] > 0.65)
                if np.any(mask):
                    col_vals = poll_mat[:, c_idx].copy()
                    col_vals[mask] = np.nan
                    valid_i = np.where(~np.isnan(col_vals))[0]
                    nan_i = np.where(np.isnan(col_vals))[0]
                    col_vals[nan_i] = np.interp(nan_i, valid_i, col_vals[valid_i])
                    poll_mat[:, c_idx] = col_vals
            mat[:, :5] = poll_mat

        # Recompute CPCB AQI series
        aqi_series = np.zeros(n_clean, dtype=float)
        dom_series = []
        for idx in range(n_clean):
            res = compute_cpcb_aqi({
                "pm25": mat[idx, 0], "pm10": mat[idx, 1],
                "co": mat[idx, 2], "nox": mat[idx, 3], "nh3": mat[idx, 4],
            })
            aqi_series[idx] = res["aqi"]
            dom_series.append(res["dominant_pollutant"])

        clean_hourly_total += n_clean
        node_min = node_records[0]["ts_dt"]
        node_max = node_records[-1]["ts_dt"]
        min_ts = node_min if min_ts is None or node_min < min_ts else min_ts
        max_ts = node_max if max_ts is None or node_max > max_ts else max_ts

        hist_tail = []
        for idx in range(max(0, n_clean - 48), n_clean):
            hist_tail.append({
                "timestamp": node_records[idx]["timestamp"],
                "pm25": round(float(mat[idx, 0]), 2),
                "pm10": round(float(mat[idx, 1]), 2),
                "co": round(float(mat[idx, 2]), 2),
                "nox": round(float(mat[idx, 3]), 2),
                "nh3": round(float(mat[idx, 4]), 2),
                "temperature": round(float(mat[idx, 5]), 2),
                "humidity": round(float(mat[idx, 6]), 2),
                "pressure": round(float(mat[idx, 7]), 2),
                "aqi": round(float(aqi_series[idx]), 1),
                "dominant_pollutant": dom_series[idx],
            })
        latest_node_histories[nid] = hist_tail

        if nid == sample_node and raw_pm25_tail is not None:
            tail_n = min(96, n_clean, len(raw_pm25_tail))
            sample_trace = {
                "timestamps": [node_records[i]["ts_dt"].strftime("%m-%d %H:%M") for i in range(n_clean - tail_n, n_clean)],
                "pm25_raw": [None if np.isnan(v) else round(float(v), 1) for v in raw_pm25_tail[-tail_n:]],
                "pm25_clean": [round(float(v), 1) for v in mat[-tail_n:, 0]],
                "lof_flagged": [int(v) for v in is_spike[-tail_n:]],
                "aqi_clean": [round(float(v), 1) for v in aqi_series[-tail_n:]],
            }

        # Stage 4: Feature Engineering & Sequence Windows
        start_i = seq_len
        end_i = n_clean - 24
        for idx in range(start_i, end_i):
            pm25, pm10, co, nox, nh3, temp, hum, pres = mat[idx]
            pm25_w3 = mat[idx - 2:idx + 1, 0]
            pm10_w3 = mat[idx - 2:idx + 1, 1]
            aqi_w3 = aqi_series[idx - 2:idx + 1]
            pm25_w12 = mat[idx - 11:idx + 1, 0]
            aqi_w12 = aqi_series[idx - 11:idx + 1]
            hour = node_records[idx]["ts_dt"].hour

            tab_vec = [
                pm25, pm10, co, nox, nh3, temp, hum, pres,
                mat[idx - 1, 0], mat[idx - 2, 0], mat[idx - 3, 0], mat[idx - 6, 0], mat[idx - 12, 0], mat[idx - 24, 0],
                mat[idx - 1, 1], mat[idx - 2, 1], mat[idx - 3, 1], mat[idx - 6, 1], mat[idx - 24, 1],
                aqi_series[idx - 1], aqi_series[idx - 2], aqi_series[idx - 3], aqi_series[idx - 6], aqi_series[idx - 12], aqi_series[idx - 24],
                mat[idx - 1, 2], mat[idx - 2, 2], mat[idx - 1, 3], mat[idx - 2, 3],
                float(np.mean(pm25_w3)), float(np.std(pm25_w3)),
                float(np.mean(pm10_w3)),
                float(np.mean(aqi_w3)), float(np.std(aqi_w3)),
                float(np.mean(pm25_w12)), float(np.mean(aqi_w12)),
                pm25 * hum,
                float(np.sin(2.0 * np.pi * hour / 24.0)),
                float(np.cos(2.0 * np.pi * hour / 24.0)),
            ]
            seq_window = mat[idx - seq_len + 1:idx + 1, :].copy()
            targets_24 = aqi_series[idx + 1:idx + 25].copy()

            all_X_tab.append(tab_vec)
            all_X_seq.append(seq_window)
            all_Y_horizons.append(targets_24)
            all_timestamps.append(node_records[idx]["ts_dt"].timestamp())
            all_node_ids.append(nid)
            all_current_aqi.append(aqi_series[idx])

    X_tab = np.array(all_X_tab, dtype=np.float32)
    X_seq = np.array(all_X_seq, dtype=np.float32)
    Y_horizons = np.array(all_Y_horizons, dtype=np.float32)
    ts_arr = np.array(all_timestamps, dtype=np.float64)
    cur_aqi = np.array(all_current_aqi, dtype=np.float32)
    nid_arr = np.array(all_node_ids)

    order = np.argsort(ts_arr, kind="mergesort")
    X_tab = X_tab[order]
    X_seq = X_seq[order]
    Y_horizons = Y_horizons[order]
    ts_arr = ts_arr[order]
    cur_aqi = cur_aqi[order]
    nid_arr = nid_arr[order]

    np.savez_compressed(
        processed_npz_path,
        X_tab=X_tab,
        X_seq=X_seq,
        Y_horizons=Y_horizons,
        timestamps=ts_arr,
        current_aqi=cur_aqi,
        node_ids=nid_arr,
        feature_names=np.array(feature_names),
    )

    missing_rows_pct = round((missing_rows_count / max(1, total_dedup_rows)) * 100.0, 2)
    report = {
        "raw_records": raw_count,
        "invalid_node_rejected": invalid_node_count,
        "out_of_range_repaired": out_of_range_count,
        "duplicates_removed": duplicates_removed,
        "missing_cells_imputed": missing_cells_before,
        "missing_rows_pct": missing_rows_pct,
        "long_gaps_dropped": long_gap_dropped,
        "lof_neighbors": lof_neighbors,
        "lof_threshold": lof_threshold,
        "lof_outliers_flagged": lof_flagged_total,
        "clean_hourly_records": clean_hourly_total,
        "modeled_records": int(len(X_tab)),
        "sequence_length": seq_len,
        "date_range": {
            "start": min_ts.strftime("%Y-%m-%d %H:%M") if min_ts else "",
            "end": max_ts.strftime("%Y-%m-%d %H:%M") if max_ts else "",
        },
        "nodes_count": len(IOT_NODES),
        "feature_names": feature_names,
        "sample_node": sample_node,
        "sample_cleaning_trace": sample_trace,
        "latest_node_histories": latest_node_histories,
    }

    with open(report_path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)

    return report


if __name__ == "__main__":
    base = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    raw_p = os.path.join(base, "data", "raw_sensor_telemetry.csv")
    proc_p = os.path.join(base, "data", "processed_telemetry.npz")
    rep_p = os.path.join(base, "data", "pipeline_report.json")
    summary = run_preprocessing_pipeline(raw_p, proc_p, rep_p)
    compact = {k: v for k, v in summary.items() if k not in ("sample_cleaning_trace", "latest_node_histories")}
    print(json.dumps(compact, indent=2))
