"""
Generate multi-node hourly IoT sensor telemetry dataset for Greater Noida / Delhi NCR.

Simulates 100 days (2,400 hours) across 5 sensor nodes (12,000 base records) with:
- Diurnal traffic cycles, nocturnal thermal inversions, and seasonal transition
- Synoptic weather dynamics (temperature, humidity, atmospheric pressure)
- Realistic low-cost IoT transmission artifacts: missing fields, duplicate rows,
  out-of-range corrupted packets, and transient electrical sensor spikes (LOF targets).
"""

import csv
import os
import sys
from datetime import datetime, timedelta
import numpy as np

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from backend.aqi_calculator import compute_cpcb_aqi
from data.iot_nodes import IOT_NODES


NODE_SCALE = {
    "NODE_KP3_01": {"pm_mul": 1.00, "co_mul": 1.00, "nox_mul": 1.00, "nh3_mul": 1.00},
    "NODE_PC_02":  {"pm_mul": 1.28, "co_mul": 1.55, "nox_mul": 1.48, "nh3_mul": 1.15},
    "NODE_SJ_03":  {"pm_mul": 1.46, "co_mul": 1.32, "nox_mul": 1.30, "nh3_mul": 2.25},
    "NODE_A1_04":  {"pm_mul": 0.76, "co_mul": 0.70, "nox_mul": 0.74, "nh3_mul": 0.78},
    "NODE_AV_05":  {"pm_mul": 1.82, "co_mul": 1.95, "nox_mul": 1.72, "nh3_mul": 1.68},
}

FIELDNAMES = [
    "timestamp", "node_id", "pm25", "pm10", "co", "nox", "nh3",
    "temperature", "humidity", "pressure", "true_aqi", "dominant_pollutant", "injected_artifact"
]


def generate_raw_telemetry(hours: int = 2400, seed: int = 42):
    rng = np.random.default_rng(seed)
    end_dt = datetime(2026, 11, 28, 23, 0, 0)
    start_dt = end_dt - timedelta(hours=hours - 1)
    timestamps = [start_dt + timedelta(hours=i) for i in range(hours)]

    t_idx = np.arange(hours, dtype=float)
    # Multi-month synoptic cycles + post-monsoon smog episodes distributed across train/val/test
    seasonal_pollution = (
        0.95
        + 0.28 * np.sin(2.0 * np.pi * t_idx / 720.0)
        + 0.18 * np.cos(2.0 * np.pi * t_idx / 360.0)
    )
    seasonal_temp_base = 25.0 - 5.5 * np.cos(2.0 * np.pi * t_idx / 1440.0)
    seasonal_hum_base = 66.0 + 10.0 * np.sin(2.0 * np.pi * t_idx / 1440.0)

    synoptic_wave = np.zeros(hours)
    pressure_wave = np.zeros(hours)
    for i in range(1, hours):
        synoptic_wave[i] = 0.975 * synoptic_wave[i - 1] + rng.normal(0.0, 0.12)
        pressure_wave[i] = 0.975 * pressure_wave[i - 1] + rng.normal(0.0, 0.35)

    episode_signal = np.zeros(hours)
    for _ in range(18):
        start = int(rng.integers(60, hours - 60))
        dur = int(rng.integers(24, 60))
        amp = rng.uniform(-0.32, 0.52)
        episode_signal[start:start + dur] += amp * np.hanning(dur)

    rows = []
    for node_id in IOT_NODES.keys():
        scale = NODE_SCALE[node_id]
        local_ar = np.zeros(hours)
        for i in range(1, hours):
            local_ar[i] = 0.88 * local_ar[i - 1] + rng.normal(0.0, 0.14)

        for i, ts in enumerate(timestamps):
            hour = ts.hour
            dow = ts.weekday()
            weekend_factor = 0.88 if dow >= 5 else 1.0

            temp_diurnal = 5.2 * np.sin(2 * np.pi * (hour - 9) / 24.0)
            temp = float(np.clip(seasonal_temp_base[i] + temp_diurnal + rng.normal(0, 0.6) - 0.3 * synoptic_wave[i], 6.0, 44.0))

            hum_diurnal = -16.0 * np.sin(2 * np.pi * (hour - 9) / 24.0)
            humidity = float(np.clip(seasonal_hum_base[i] + hum_diurnal + rng.normal(0, 2.2), 20.0, 97.0))

            pressure = float(np.clip(1010.5 + 3.5 * (i / hours) + pressure_wave[i] + 0.8 * np.cos(2 * np.pi * hour / 12.0), 996.0, 1024.0))

            morning_rush = np.exp(-0.5 * ((hour - 8.5) / 1.8) ** 2)
            evening_inversion = np.exp(-0.5 * ((hour - 21.0) / 2.6) ** 2)
            afternoon_mixing = -0.32 * np.exp(-0.5 * ((hour - 14.5) / 2.2) ** 2)
            diurnal_factor = 0.82 + 0.36 * morning_rush + 0.48 * evening_inversion + afternoon_mixing

            met_trap = 1.0 + 0.004 * (humidity - 60.0) + 0.015 * (pressure - 1010.0)
            regime = max(0.28, (seasonal_pollution[i] + 0.25 * synoptic_wave[i] + episode_signal[i] + local_ar[i]) * met_trap)

            pm25 = float(np.clip(78.0 * scale["pm_mul"] * regime * diurnal_factor * weekend_factor + rng.normal(0, 4.5), 8.0, 460.0))
            pm10_ratio = rng.uniform(1.58, 1.98)
            pm10 = float(np.clip(pm25 * pm10_ratio + rng.normal(0, 8.0), 14.0, 580.0))

            traffic_diurnal = 0.72 + 0.55 * morning_rush + 0.52 * evening_inversion + 0.2 * afternoon_mixing
            co = float(np.clip(1.85 * scale["co_mul"] * regime * traffic_diurnal * weekend_factor + rng.normal(0, 0.18), 0.25, 16.0))
            nox = float(np.clip(52.0 * scale["nox_mul"] * regime * traffic_diurnal * weekend_factor + rng.normal(0, 3.8), 6.0, 320.0))
            nh3 = float(np.clip(34.0 * scale["nh3_mul"] * (0.85 + 0.35 * regime) + rng.normal(0, 2.5), 5.0, 450.0))

            aqi_info = compute_cpcb_aqi({
                "pm25": pm25, "pm10": pm10, "co": co, "nox": nox, "nh3": nh3
            })

            rows.append({
                "timestamp": ts.strftime("%Y-%m-%d %H:%M:%S"),
                "node_id": node_id,
                "pm25": round(pm25, 2),
                "pm10": round(pm10, 2),
                "co": round(co, 2),
                "nox": round(nox, 2),
                "nh3": round(nh3, 2),
                "temperature": round(temp, 2),
                "humidity": round(humidity, 2),
                "pressure": round(pressure, 2),
                "true_aqi": aqi_info["aqi"],
                "dominant_pollutant": aqi_info["dominant_pollutant"],
                "injected_artifact": "clean",
            })

    n = len(rows)
    sensor_cols = ["pm25", "pm10", "co", "nox", "nh3", "temperature", "humidity", "pressure"]

    # 1. Missing readings (~3.0%)
    miss_idx = rng.choice(n, size=int(n * 0.03), replace=False)
    for idx in miss_idx:
        col = str(rng.choice(sensor_cols))
        rows[idx][col] = ""
        rows[idx]["injected_artifact"] = "missing"

    # 2. Electrical sensor spikes (~1.3%)
    clean_indices = np.array([i for i, r in enumerate(rows) if r["injected_artifact"] == "clean"])
    spike_idx = rng.choice(clean_indices, size=int(n * 0.013), replace=False)
    for idx in spike_idx:
        col = str(rng.choice(["pm25", "pm10", "co", "nox", "nh3"]))
        val = float(rows[idx][col])
        if col == "pm25":
            rows[idx][col] = round(min(495.0, val * float(rng.uniform(2.6, 3.8))), 2)
        elif col == "pm10":
            rows[idx][col] = round(min(595.0, val * float(rng.uniform(2.3, 3.4))), 2)
        elif col == "co":
            rows[idx][col] = round(min(45.0, val * float(rng.uniform(3.0, 5.0))), 2)
        elif col == "nox":
            rows[idx][col] = round(min(560.0, val * float(rng.uniform(2.5, 4.0))), 2)
        else:
            rows[idx][col] = round(min(1100.0, val * float(rng.uniform(3.0, 4.8))), 2)
        rows[idx]["injected_artifact"] = "spike"

    # 3. Out-of-range corrupted packets (~0.3%)
    clean_indices = np.array([i for i, r in enumerate(rows) if r["injected_artifact"] == "clean"])
    bad_idx = rng.choice(clean_indices, size=int(n * 0.003), replace=False)
    for idx in bad_idx:
        choice = int(rng.integers(0, 3))
        if choice == 0:
            rows[idx]["pm25"] = -12.5
        elif choice == 1:
            rows[idx]["humidity"] = 134.0
        else:
            rows[idx]["pressure"] = 410.0
        rows[idx]["injected_artifact"] = "out_of_range"

    # 4. Duplicate packets (~0.4%)
    dup_idx = rng.choice(n, size=int(n * 0.004), replace=False)
    for idx in dup_idx:
        dup = dict(rows[idx])
        dup["injected_artifact"] = "duplicate"
        rows.append(dup)

    return rows


def save_csv(rows, path):
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDNAMES)
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    out_dir = os.path.dirname(os.path.abspath(__file__))
    raw_path = os.path.join(out_dir, "raw_sensor_telemetry.csv")
    rows = generate_raw_telemetry()
    save_csv(rows, raw_path)
    counts = {}
    for r in rows:
        k = r["injected_artifact"]
        counts[k] = counts.get(k, 0) + 1
    print(f"Generated raw telemetry: {len(rows)} rows -> {raw_path}")
    print(counts)
