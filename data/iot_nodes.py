"""
Hyperlocal IoT Sensor Node Registry & Hardware Specification.

Defines the distributed sensor array nodes deployed across Greater Noida / Delhi NCR
and the exact hardware Bill of Materials (BOM) from Table I of the project paper.
"""

HARDWARE_BOM = [
    {"component": "ESP32 / NodeMCU", "function": "Microcontroller and Wi-Fi telemetry", "interface": "UART / ADC / I2C / Wi-Fi", "cost_inr": 450},
    {"component": "MQ-135", "function": "Gas sensing (NH3, NOx, benzene/smoke proxy)", "interface": "Analog ADC (GPIO 34)", "cost_inr": 250},
    {"component": "MQ-7", "function": "Carbon Monoxide (CO) sensing", "interface": "Analog ADC (GPIO 35)", "cost_inr": 220},
    {"component": "PMS5003 / SDS011", "function": "PM2.5 and PM10 laser particulate sensing", "interface": "UART Serial2 (GPIO 16/17)", "cost_inr": 1800},
    {"component": "DHT22", "function": "Ambient temperature and relative humidity", "interface": "1-Wire Digital (GPIO 4)", "cost_inr": 350},
    {"component": "BMP180 / BMP280", "function": "Atmospheric barometric pressure", "interface": "I2C Bus (0x76, GPIO 21/22)", "cost_inr": 150},
    {"component": "16x2 LCD (I2C)", "function": "Local on-node sensor and AQI readout", "interface": "I2C Bus (0x27, GPIO 21/22)", "cost_inr": 300},
    {"component": "Auxiliary Components", "function": "Perfboard/PCB, jumper wiring, enclosure, 5V supply", "interface": "Power & mechanical", "cost_inr": 850},
]

HARDWARE_TOTAL_INR = sum(item["cost_inr"] for item in HARDWARE_BOM)

SENSOR_OPERATING_RANGES = {
    "pm25": (0.0, 500.0),
    "pm10": (0.0, 600.0),
    "co": (0.0, 50.0),
    "nox": (0.0, 600.0),
    "nh3": (0.0, 1200.0),
    "temperature": (-10.0, 55.0),
    "humidity": (5.0, 100.0),
    "pressure": (900.0, 1100.0),
}

IOT_NODES = {
    "NODE_KP3_01": {
        "node_id": "NODE_KP3_01",
        "name": "Knowledge Park III (IILM Campus)",
        "region": "Greater Noida, UP",
        "environment": "Institutional / Semi-Urban",
        "coordinates": {"lat": 28.4622, "lon": 77.4906},
        "sampling_interval_sec": 3600,
        "sensors": "ESP32 + PMS5003 + MQ-135 + MQ-7 + DHT22 + BMP280 (Simulated)",
        "calibration_note": "Virtual sensor node modeled on institutional semi-urban Greater Noida ambient profiles.",
        "baseline_profile": {
            "pm25": 112.0, "pm10": 208.0, "co": 2.4, "nox": 64.0, "nh3": 38.0,
            "temperature": 19.8, "humidity": 68.0, "pressure": 1012.4
        }
    },
    "NODE_PC_02": {
        "node_id": "NODE_PC_02",
        "name": "Pari Chowk Arterial Junction",
        "region": "Greater Noida, UP",
        "environment": "High-Density Traffic Corridor",
        "coordinates": {"lat": 28.4651, "lon": 77.5105},
        "sampling_interval_sec": 3600,
        "sensors": "ESP32 + PMS5003 + MQ-135 + MQ-7 + DHT22 + BMP280 (Simulated)",
        "calibration_note": "Virtual roadside traffic profile with elevated peak-hour NOx and CO ratios.",
        "baseline_profile": {
            "pm25": 148.0, "pm10": 274.0, "co": 4.1, "nox": 96.0, "nh3": 45.0,
            "temperature": 20.6, "humidity": 64.0, "pressure": 1012.1
        }
    },
    "NODE_SJ_03": {
        "node_id": "NODE_SJ_03",
        "name": "Surajpur Site-B Industrial Belt",
        "region": "Greater Noida, UP",
        "environment": "Industrial & Construction",
        "coordinates": {"lat": 28.5140, "lon": 77.4840},
        "sampling_interval_sec": 3600,
        "sensors": "ESP32 + SDS011 + MQ-135 + MQ-7 + DHT22 + BMP280 (Simulated)",
        "calibration_note": "Virtual industrial perimeter profile with higher coarse dust (PM10) and NH3 baseline.",
        "baseline_profile": {
            "pm25": 168.0, "pm10": 332.0, "co": 3.6, "nox": 88.0, "nh3": 92.0,
            "temperature": 21.2, "humidity": 61.0, "pressure": 1011.8
        }
    },
    "NODE_A1_04": {
        "node_id": "NODE_A1_04",
        "name": "Alpha-1 Residential Sector",
        "region": "Greater Noida, UP",
        "environment": "Urban Residential",
        "coordinates": {"lat": 28.4765, "lon": 77.5082},
        "sampling_interval_sec": 3600,
        "sensors": "ESP32 + PMS5003 + MQ-135 + MQ-7 + DHT22 + BMP280 (Simulated)",
        "calibration_note": "Virtual residential sector profile with lower daytime vehicular emissions.",
        "baseline_profile": {
            "pm25": 84.0, "pm10": 156.0, "co": 1.6, "nox": 46.0, "nh3": 29.0,
            "temperature": 19.2, "humidity": 71.0, "pressure": 1012.6
        }
    },
    "NODE_AV_05": {
        "node_id": "NODE_AV_05",
        "name": "Anand Vihar Boundary Corridor",
        "region": "East Delhi NCR",
        "environment": "Severe Urban Hotspot (ISBT + Freight)",
        "coordinates": {"lat": 28.6469, "lon": 77.3160},
        "sampling_interval_sec": 3600,
        "sensors": "ESP32 + PMS5003 + MQ-135 + MQ-7 + DHT22 + BMP280 (Simulated)",
        "calibration_note": "Virtual high-pollution boundary profile modeled on East Delhi arterial conditions.",
        "baseline_profile": {
            "pm25": 218.0, "pm10": 388.0, "co": 5.2, "nox": 114.0, "nh3": 68.0,
            "temperature": 18.9, "humidity": 76.0, "pressure": 1013.0
        }
    },
}
