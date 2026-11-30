# Hyperlocal Air Quality Prediction System Using Low-Cost IoT Sensor Arrays

Final-year B.Tech Computer Science and Engineering project, IILM University, Greater Noida.

## System Overview

The system integrates low-cost multi-sensor IoT node telemetry with an automated preprocessing pipeline and machine learning models to forecast CPCB Air Quality Index (AQI) values 1 to 24 hours ahead.

1. **Data Acquisition Layer (`firmware/esp32_aqi_node.ino`, `data/iot_nodes.py`)**:
   - ESP32 microcontroller reading `PM2.5` & `PM10` (PMS5003/SDS011), `CO` (MQ-7), `NOx` & `NH3` (MQ-135), `Temperature` & `Humidity` (DHT22), and `Pressure` (BMP280) with a 16x2 I2C LCD display.
   - Total per-node hardware cost: INR 4,370.
   - Transmits JSON telemetry over Wi-Fi to `POST /api/telemetry`.

2. **Data Engineering Layer (`pipeline/preprocessing.py`)**:
   - Schema validation, node ID verification, operating range checks, and duplicate filtering.
   - Time-weighted linear interpolation for short missing observation gaps.
   - Local Outlier Factor (LOF, k=20) screening with isolated-jump guard to suppress transient sensor glitches while preserving real pollution episodes.
   - Feature engineering: temporal lags (t-1, t-2, t-3, t-6), 3-hour moving mean and rolling standard deviation, humidity-particulate interaction (`PM2.5 * Humidity`), and cyclical hour encoding.

3. **Predictive Modeling Layer (`models/train_models.py`, `models/lstm_arch.py`)**:
   - Chronological 70% Train / 15% Validation / 15% Test split to prevent future data leakage.
   - Comparative evaluation across **Random Forest**, **XGBoost**, and **PyTorch LSTM** over horizons k = 1..24 hours using RMSE, MAE, R2, residual analysis, and per-sample inference latency.

4. **Application Layer (`backend/app.py`, `frontend/`)**:
   - FastAPI backend serving live forecasting, CPCB sub-index calculation (`backend/aqi_calculator.py`), threshold alerts, pipeline inspection, model evaluation analytics, and live telemetry ingestion testing.

## Project Structure

```
.
├── backend/
│   ├── app.py                  # FastAPI server and REST endpoints
│   └── aqi_calculator.py       # CPCB NAQI breakpoints and sub-index engine
├── data/
│   ├── iot_nodes.py            # Hyperlocal IoT node registry & Table I hardware BOM
│   └── generate_sensor_data.py # Hourly multi-node telemetry generator with sensor artifacts
├── firmware/
│   └── esp32_aqi_node.ino      # Arduino/ESP32 sensor node firmware
├── frontend/
│   ├── index.html              # Multi-tab monitoring and evaluation dashboard
│   ├── css/style.css           # Clean engineering stylesheet
│   └── js/
│       ├── app.js              # Dashboard state and API bindings
│       └── charts.js           # Chart.js visualizations
├── models/
│   ├── lstm_arch.py            # PyTorch 2-layer LSTM architecture
│   ├── wrappers.py             # Scaler and multi-horizon regression wrappers
│   └── train_models.py         # Chronological training and evaluation script
├── pipeline/
│   └── preprocessing.py        # Validation, interpolation, LOF, feature engineering
├── requirements.txt
├── run_server.py
└── start.bat
```

## Running the Project

1. Generate dataset, run preprocessing, and train models (already pre-generated):
   ```powershell
   .\.venv\Scripts\python.exe data/generate_sensor_data.py
   .\.venv\Scripts\python.exe pipeline/preprocessing.py
   .\.venv\Scripts\python.exe models/train_models.py
   ```

2. Launch the web dashboard and REST API:
   ```powershell
   .\.venv\Scripts\python.exe run_server.py
   ```
   Or double-click `start.bat`.

3. Open `http://localhost:8000` in a browser (Swagger API docs at `http://localhost:8000/docs`).
