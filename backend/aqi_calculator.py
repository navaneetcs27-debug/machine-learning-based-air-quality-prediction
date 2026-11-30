"""
CPCB National Air Quality Index (NAQI) Sub-Index and Category Calculator.

Computes piecewise linear pollutant sub-indices and overall AQI = max(I_1, ..., I_n)
using Central Pollution Control Board (CPCB) breakpoints for PM2.5, PM10, CO,
NOx (evaluated on NO2 breakpoints), and NH3.
"""

from typing import Dict, Any


# Continuous CPCB concentration breakpoints: (c_low, c_high, i_low, i_high)
# Units: PM2.5 (ug/m3), PM10 (ug/m3), CO (mg/m3), NOx (ug/m3), NH3 (ug/m3)
CPCB_BREAKPOINTS = {
    "pm25": [
        (0.0, 30.0, 0.0, 50.0),
        (30.0, 60.0, 51.0, 100.0),
        (60.0, 90.0, 101.0, 200.0),
        (90.0, 120.0, 201.0, 300.0),
        (120.0, 250.0, 301.0, 400.0),
        (250.0, 500.0, 401.0, 500.0),
    ],
    "pm10": [
        (0.0, 50.0, 0.0, 50.0),
        (50.0, 100.0, 51.0, 100.0),
        (100.0, 250.0, 101.0, 200.0),
        (250.0, 350.0, 201.0, 300.0),
        (350.0, 430.0, 301.0, 400.0),
        (430.0, 600.0, 401.0, 500.0),
    ],
    "co": [
        (0.0, 1.0, 0.0, 50.0),
        (1.0, 2.0, 51.0, 100.0),
        (2.0, 10.0, 101.0, 200.0),
        (10.0, 17.0, 201.0, 300.0),
        (17.0, 34.0, 301.0, 400.0),
        (34.0, 50.0, 401.0, 500.0),
    ],
    "nox": [
        (0.0, 40.0, 0.0, 50.0),
        (40.0, 80.0, 51.0, 100.0),
        (80.0, 180.0, 101.0, 200.0),
        (180.0, 280.0, 201.0, 300.0),
        (280.0, 400.0, 301.0, 400.0),
        (400.0, 600.0, 401.0, 500.0),
    ],
    "nh3": [
        (0.0, 200.0, 0.0, 50.0),
        (200.0, 400.0, 51.0, 100.0),
        (400.0, 800.0, 101.0, 200.0),
        (800.0, 1200.0, 201.0, 300.0),
        (1200.0, 1800.0, 301.0, 400.0),
        (1800.0, 2400.0, 401.0, 500.0),
    ],
}


def calculate_sub_index(pollutant: str, concentration: float) -> float:
    """Compute CPCB sub-index using piecewise linear interpolation."""
    key = pollutant.lower().replace(".", "").replace("-", "")
    if key == "no2":
        key = "nox"
    if key not in CPCB_BREAKPOINTS:
        return 0.0

    val = max(0.0, float(concentration))
    table = CPCB_BREAKPOINTS[key]
    if val >= table[-1][1]:
        return 500.0

    for c_low, c_high, i_low, i_high in table:
        if val <= c_high:
            index = ((i_high - i_low) / (c_high - c_low)) * (val - c_low) + i_low
            return round(index, 1)

    return 0.0


def compute_cpcb_aqi(readings: Dict[str, float]) -> Dict[str, Any]:
    """
    Compute sub-indices and overall AQI = max(I_1, ..., I_n) for an observation.
    Note: Low-cost sensor estimates must meet calibration and averaging period checks
    before being treated as official regulatory CPCB values.
    """
    pollutants = ("pm25", "pm10", "co", "nox", "nh3")
    sub_indices = {
        p: calculate_sub_index(p, readings.get(p, 0.0))
        for p in pollutants
    }
    dominant = max(sub_indices, key=sub_indices.get)
    overall = round(sub_indices[dominant], 1)

    label_map = {
        "pm25": "PM2.5",
        "pm10": "PM10",
        "co": "CO",
        "nox": "NOx",
        "nh3": "NH3",
    }

    return {
        "aqi": overall,
        "dominant_pollutant": label_map[dominant],
        "dominant_sub_index": overall,
        "sub_indices": sub_indices,
    }


def get_aqi_category_info(aqi_val: float) -> Dict[str, Any]:
    """Return CPCB AQI band, color, health summary, and alert level."""
    val = round(float(aqi_val))
    if val <= 50:
        return {
            "category": "Good",
            "alert_level": "NORMAL",
            "color": "#15803d",
            "bg_color": "#dcfce7",
            "health_impact": "Minimal impact on public health.",
            "advisory": "Normal outdoor activity is safe for all groups.",
        }
    elif val <= 100:
        return {
            "category": "Satisfactory",
            "alert_level": "NORMAL",
            "color": "#4d7c0f",
            "bg_color": "#ecfccb",
            "health_impact": "Minor breathing discomfort to sensitive individuals.",
            "advisory": "Sensitive groups should monitor prolonged outdoor exertion.",
        }
    elif val <= 200:
        return {
            "category": "Moderate",
            "alert_level": "WATCH",
            "color": "#b45309",
            "bg_color": "#fef3c7",
            "health_impact": "Breathing discomfort to people with asthma, lung, and heart conditions.",
            "advisory": "Limit sustained heavy exertion near busy traffic corridors.",
        }
    elif val <= 300:
        return {
            "category": "Poor",
            "alert_level": "ADVISORY",
            "color": "#c2410c",
            "bg_color": "#ffedd5",
            "health_impact": "Breathing discomfort to most people on prolonged exposure.",
            "advisory": "Reduce outdoor exercise; N95 masks advised during roadside commutes.",
        }
    elif val <= 400:
        return {
            "category": "Very Poor",
            "alert_level": "WARNING",
            "color": "#b91c1c",
            "bg_color": "#fee2e2",
            "health_impact": "Respiratory illness on prolonged exposure; pronounced effect on vulnerable groups.",
            "advisory": "Avoid strenuous outdoor exposure and keep indoor ventilation filtered.",
        }
    else:
        return {
            "category": "Severe",
            "alert_level": "CRITICAL",
            "color": "#881337",
            "bg_color": "#ffe4e6",
            "health_impact": "Affects healthy individuals and seriously impacts those with existing respiratory/cardiac disease.",
            "advisory": "Threshold breach alert: suspend outdoor activity and issue local health warning.",
        }
