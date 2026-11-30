"""
Predictive Modeling Layer: Training & Comparative Evaluation Pipeline.

Trains Random Forest (XGBRFRegressor), XGBoost (XGBRegressor), and PyTorch LSTM
on chronologically split sensor telemetry (70% Train / 15% Validation / 15% Test)
to forecast AQI across horizons k = 1..24 hours.
"""

import json
import os
import sys
import time
from datetime import datetime
from typing import Dict, Any

import joblib
import numpy as np
import torch
import torch.nn as nn
from torch.utils.data import TensorDataset, DataLoader
from xgboost import XGBRegressor, XGBRFRegressor

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from models.lstm_arch import LSTMForecaster
from models.wrappers import SimpleScaler, MultiHorizonWrapper


EVAL_HORIZONS = [1, 3, 6, 12, 24]
RANDOM_SEED = 42


def _compute_metrics(y_true: np.ndarray, y_pred: np.ndarray) -> Dict[str, float]:
    err = y_true - y_pred
    rmse = float(np.sqrt(np.mean(err ** 2)))
    mae = float(np.mean(np.abs(err)))
    ss_res = float(np.sum(err ** 2))
    ss_tot = float(np.sum((y_true - np.mean(y_true)) ** 2))
    r2 = 1.0 - (ss_res / ss_tot) if ss_tot > 1e-12 else 0.0
    return {
        "rmse": round(rmse, 2),
        "mae": round(mae, 2),
        "r2": round(r2, 4),
    }


def _residual_stats(residuals: np.ndarray) -> Dict[str, Any]:
    mean_e = float(np.mean(residuals))
    std_e = float(np.std(residuals))
    skew_e = float(np.mean(((residuals - mean_e) / (std_e + 1e-8)) ** 3))
    p95_abs = float(np.percentile(np.abs(residuals), 95))

    bins = [-120, -60, -40, -25, -15, -5, 5, 15, 25, 40, 60, 120]
    counts, edges = np.histogram(residuals, bins=bins)
    labels = [f"{edges[i]} to {edges[i+1]}" for i in range(len(counts))]

    return {
        "mean": round(mean_e, 2),
        "std": round(std_e, 2),
        "skewness": round(skew_e, 3),
        "p95_abs_error": round(p95_abs, 2),
        "histogram_labels": labels,
        "histogram_counts": [int(c) for c in counts],
    }


def train_lstm(
    X_seq_train: np.ndarray,
    Y_train: np.ndarray,
    X_seq_val: np.ndarray,
    Y_val: np.ndarray,
    epochs: int = 30,
    batch_size: int = 256,
    lr: float = 1.5e-3,
):
    torch.set_num_threads(4)
    torch.manual_seed(RANDOM_SEED)
    np.random.seed(RANDOM_SEED)

    n_tr, seq_len, n_feat = X_seq_train.shape
    seq_scaler = SimpleScaler()
    X_tr_scaled = seq_scaler.fit_transform(X_seq_train.reshape(-1, n_feat)).reshape(n_tr, seq_len, n_feat)
    X_val_scaled = seq_scaler.transform(X_seq_val.reshape(-1, n_feat)).reshape(len(X_seq_val), seq_len, n_feat)

    y_tr_scaled = Y_train / 500.0
    y_val_scaled = Y_val / 500.0

    train_loader = DataLoader(
        TensorDataset(torch.tensor(X_tr_scaled, dtype=torch.float32), torch.tensor(y_tr_scaled, dtype=torch.float32)),
        batch_size=batch_size,
        shuffle=True,
    )

    model = LSTMForecaster(input_size=n_feat, hidden_size=64, num_layers=2, output_horizons=24, dropout=0.2)
    optimizer = torch.optim.Adam(model.parameters(), lr=lr, weight_decay=1e-5)
    criterion = nn.MSELoss()

    best_val_loss = float("inf")
    best_state = None
    patience = 6
    patience_ctr = 0

    X_val_t = torch.tensor(X_val_scaled, dtype=torch.float32)
    Y_val_t = torch.tensor(y_val_scaled, dtype=torch.float32)

    epochs_run = 0
    for epoch in range(1, epochs + 1):
        model.train()
        for xb, yb in train_loader:
            optimizer.zero_grad()
            pred = model(xb)
            loss = criterion(pred, yb)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            optimizer.step()

        model.eval()
        with torch.no_grad():
            val_pred = model(X_val_t)
            val_loss = float(criterion(val_pred, Y_val_t).item())

        epochs_run = epoch
        if val_loss < best_val_loss - 1e-6:
            best_val_loss = val_loss
            best_state = {k: v.clone() for k, v in model.state_dict().items()}
            patience_ctr = 0
        else:
            patience_ctr += 1
            if patience_ctr >= patience:
                break

    if best_state is not None:
        model.load_state_dict(best_state)

    return model, seq_scaler, epochs_run


def run_training():
    base_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    models_dir = os.path.join(base_dir, "models")
    npz_path = os.path.join(base_dir, "data", "processed_telemetry.npz")

    if not os.path.exists(npz_path):
        raise FileNotFoundError(f"Processed dataset missing: {npz_path}")

    data = np.load(npz_path, allow_pickle=False)
    X_tab = data["X_tab"]
    X_seq = data["X_seq"]
    Y = data["Y_horizons"]
    timestamps = data["timestamps"]
    node_ids = data["node_ids"]
    feature_names = [str(f) for f in data["feature_names"]]

    n = len(X_tab)
    n_train = int(n * 0.70)
    n_val = int(n * 0.15)

    X_tab_tr, X_tab_val, X_tab_te = X_tab[:n_train], X_tab[n_train:n_train + n_val], X_tab[n_train + n_val:]
    X_seq_tr, X_seq_val, X_seq_te = X_seq[:n_train], X_seq[n_train:n_train + n_val], X_seq[n_train + n_val:]
    Y_tr, Y_val, Y_te = Y[:n_train], Y[n_train:n_train + n_val], Y[n_train + n_val:]
    ts_te = timestamps[n_train + n_val:]
    nid_te = node_ids[n_train + n_val:]

    print(f"Chronological Split -> Train: {len(X_tab_tr)} | Val: {len(X_tab_val)} | Test: {len(X_tab_te)}")

    tab_scaler = SimpleScaler().fit(X_tab_tr)
    joblib.dump(tab_scaler, os.path.join(models_dir, "tabular_scaler.joblib"))

    # 1. Random Forest Regressor (XGBRFRegressor: bootstrap random forest ensemble)
    print("\nTraining Random Forest Regressor (24 horizons)...", flush=True)
    rf_params = {
        "n_estimators": 60,
        "max_depth": 9,
        "subsample": 0.8,
        "colsample_bynode": 0.65,
        "reg_lambda": 1e-4,
        "random_state": RANDOM_SEED,
        "n_jobs": 4,
    }
    rf_model = MultiHorizonWrapper(XGBRFRegressor, rf_params)
    t0 = time.perf_counter()
    rf_model.fit(X_tab_tr, Y_tr)
    rf_train_sec = round(time.perf_counter() - t0, 2)

    t0 = time.perf_counter()
    rf_pred_te = np.clip(rf_model.predict(X_tab_te), 0.0, 500.0)
    rf_latency_ms = round(((time.perf_counter() - t0) / len(X_tab_te)) * 1000.0, 4)
    joblib.dump(rf_model, os.path.join(models_dir, "random_forest.joblib"))
    print(f"Random Forest done in {rf_train_sec}s (latency: {rf_latency_ms} ms/sample)", flush=True)

    # 2. XGBoost Regressor
    print("\nTraining XGBoost Regressor (24 horizons)...", flush=True)
    xgb_params = {
        "n_estimators": 80,
        "learning_rate": 0.07,
        "max_depth": 5,
        "subsample": 0.85,
        "colsample_bytree": 0.85,
        "reg_lambda": 1.5,
        "random_state": RANDOM_SEED,
        "n_jobs": 4,
    }
    xgb_model = MultiHorizonWrapper(XGBRegressor, xgb_params)
    t0 = time.perf_counter()
    xgb_model.fit(X_tab_tr, Y_tr)
    xgb_train_sec = round(time.perf_counter() - t0, 2)

    t0 = time.perf_counter()
    xgb_pred_te = np.clip(xgb_model.predict(X_tab_te), 0.0, 500.0)
    xgb_latency_ms = round(((time.perf_counter() - t0) / len(X_tab_te)) * 1000.0, 4)
    joblib.dump(xgb_model, os.path.join(models_dir, "xgboost_model.joblib"))
    print(f"XGBoost done in {xgb_train_sec}s (latency: {xgb_latency_ms} ms/sample)", flush=True)

    # 3. PyTorch LSTM
    print("\nTraining PyTorch LSTM...", flush=True)
    t0 = time.perf_counter()
    lstm_model, seq_scaler, epochs_run = train_lstm(X_seq_tr, Y_tr, X_seq_val, Y_val, epochs=25, batch_size=256, lr=2e-3)
    lstm_train_sec = round(time.perf_counter() - t0, 2)

    X_seq_te_scaled = seq_scaler.transform(X_seq_te.reshape(-1, X_seq_te.shape[2])).reshape(X_seq_te.shape)
    X_seq_te_t = torch.tensor(X_seq_te_scaled, dtype=torch.float32)

    lstm_model.eval()
    t0 = time.perf_counter()
    with torch.no_grad():
        lstm_pred_te = np.clip(lstm_model(X_seq_te_t).numpy() * 500.0, 0.0, 500.0)
    lstm_latency_ms = round(((time.perf_counter() - t0) / len(X_seq_te)) * 1000.0, 4)

    torch.save(lstm_model.state_dict(), os.path.join(models_dir, "lstm_model.pt"))
    joblib.dump(seq_scaler, os.path.join(models_dir, "lstm_scaler.joblib"))
    print(f"LSTM done in {lstm_train_sec}s ({epochs_run} epochs, latency: {lstm_latency_ms} ms/sample)")

    preds_map = {
        "random_forest": rf_pred_te,
        "xgboost": xgb_pred_te,
        "lstm": lstm_pred_te,
    }
    meta_models = {
        "random_forest": {
            "name": "Random Forest Regressor",
            "train_time_sec": rf_train_sec,
            "inference_ms": rf_latency_ms,
            "hyperparameters": {k: v for k, v in rf_params.items() if k != "n_jobs"},
        },
        "xgboost": {
            "name": "XGBoost Regressor",
            "train_time_sec": xgb_train_sec,
            "inference_ms": xgb_latency_ms,
            "hyperparameters": {k: v for k, v in xgb_params.items() if k != "n_jobs"},
        },
        "lstm": {
            "name": "LSTM Network",
            "train_time_sec": lstm_train_sec,
            "inference_ms": lstm_latency_ms,
            "hyperparameters": {
                "sequence_length": int(X_seq.shape[1]),
                "hidden_units": 64,
                "num_layers": 2,
                "dropout": 0.2,
                "batch_size": 256,
                "epochs_run": epochs_run,
                "optimizer": "Adam (lr=0.002)",
                "loss_function": "MSELoss",
            },
        },
    }

    overall_metrics = {}
    horizon_metrics = {f"{h}h": {} for h in EVAL_HORIZONS}

    for key, pred_arr in preds_map.items():
        overall_metrics[key] = _compute_metrics(Y_te.reshape(-1), pred_arr.reshape(-1))
        overall_metrics[key]["inference_ms"] = meta_models[key]["inference_ms"]
        overall_metrics[key]["train_time_sec"] = meta_models[key]["train_time_sec"]
        overall_metrics[key]["name"] = meta_models[key]["name"]

        for h in EVAL_HORIZONS:
            col_idx = h - 1
            horizon_metrics[f"{h}h"][key] = _compute_metrics(Y_te[:, col_idx], pred_arr[:, col_idx])

    rf_imp = np.mean([est.feature_importances_ for est in rf_model.estimators_], axis=0)
    xgb_imp = np.mean([est.feature_importances_ for est in xgb_model.estimators_], axis=0)
    rf_imp_list = [
        {"feature": f, "importance": round(float(v) * 100.0, 2)}
        for f, v in sorted(zip(feature_names, rf_imp), key=lambda x: x[1], reverse=True)[:12]
    ]
    xgb_imp_list = [
        {"feature": f, "importance": round(float(v) * 100.0, 2)}
        for f, v in sorted(zip(feature_names, xgb_imp), key=lambda x: x[1], reverse=True)[:12]
    ]

    kp3_mask = nid_te == "NODE_KP3_01"
    kp3_idx = np.where(kp3_mask)[0][-72:]
    test_trace = {
        "node_id": "NODE_KP3_01",
        "timestamps": [datetime.fromtimestamp(ts_te[i]).strftime("%m-%d %H:%M") for i in kp3_idx],
        "actual_1h": [round(float(Y_te[i, 0]), 1) for i in kp3_idx],
        "rf_1h": [round(float(rf_pred_te[i, 0]), 1) for i in kp3_idx],
        "xgb_1h": [round(float(xgb_pred_te[i, 0]), 1) for i in kp3_idx],
        "lstm_1h": [round(float(lstm_pred_te[i, 0]), 1) for i in kp3_idx],
        "actual_6h": [round(float(Y_te[i, 5]), 1) for i in kp3_idx],
        "rf_6h": [round(float(rf_pred_te[i, 5]), 1) for i in kp3_idx],
        "xgb_6h": [round(float(xgb_pred_te[i, 5]), 1) for i in kp3_idx],
        "lstm_6h": [round(float(lstm_pred_te[i, 5]), 1) for i in kp3_idx],
    }

    residuals = {
        key: {
            "1h": _residual_stats(Y_te[:, 0] - pred_arr[:, 0]),
            "6h": _residual_stats(Y_te[:, 5] - pred_arr[:, 5]),
        }
        for key, pred_arr in preds_map.items()
    }

    metadata = {
        "split": {
            "method": "Chronological (Train 70% / Validation 15% / Test 15%)",
            "train_samples": int(len(X_tab_tr)),
            "val_samples": int(len(X_tab_val)),
            "test_samples": int(len(X_tab_te)),
            "random_seed": RANDOM_SEED,
        },
        "feature_names": feature_names,
        "models": meta_models,
        "overall_metrics": overall_metrics,
        "horizon_metrics": horizon_metrics,
        "feature_importance_rf": rf_imp_list,
        "feature_importance_xgb": xgb_imp_list,
        "test_trace": test_trace,
        "residuals": residuals,
    }

    meta_path = os.path.join(models_dir, "model_metadata.json")
    with open(meta_path, "w", encoding="utf-8") as f:
        json.dump(metadata, f, indent=2)

    print("\n=== Overall 1-24h Test Performance ===")
    for k, m in overall_metrics.items():
        print(f"  {m['name']:24s} | RMSE: {m['rmse']:6.2f} | MAE: {m['mae']:6.2f} | R2: {m['r2']:.4f} | Latency: {m['inference_ms']:.4f} ms")

    print("\n=== Horizon-wise Test Metrics (RMSE / R2) ===")
    for h_lbl, h_dict in horizon_metrics.items():
        row_str = f"  {h_lbl:4s} -> " + " | ".join(
            f"{k}: {v['rmse']:.2f} (R2={v['r2']:.3f})" for k, v in h_dict.items()
        )
        print(row_str)

    return metadata


if __name__ == "__main__":
    run_training()
