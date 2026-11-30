/*
 * Hyperlocal Air Quality Monitoring Node Firmware (ESP32)
 * Hardware: ESP32 DevKit v1, PMS5003 (UART2), MQ-135, MQ-7, DHT22, BMP280, 16x2 I2C LCD
 * Transmits JSON telemetry matching Eq. (1)-(3) to the FastAPI ingestion endpoint.
 */

#include <WiFi.h>
#include <HTTPClient.h>
#include <Wire.h>
#include <LiquidCrystal_I2C.h>
#include <DHT.h>
#include <Adafruit_BMP280.h>

// Network and Backend Configuration
const char* WIFI_SSID = "YOUR_WIFI_SSID";
const char* WIFI_PASS = "YOUR_WIFI_PASSWORD";
const char* API_URL   = "http://192.168.1.100:8000/api/telemetry";
const char* NODE_ID   = "NODE_KP3_01";

// Pin Definitions
#define PMS_RX_PIN  16
#define PMS_TX_PIN  17
#define DHT_PIN     4
#define DHT_TYPE    DHT22
#define MQ135_PIN   34
#define MQ7_PIN     35

// Peripherals
DHT dht(DHT_PIN, DHT_TYPE);
Adafruit_BMP280 bmp;
LiquidCrystal_I2C lcd(0x27, 16, 2);
HardwareSerial pmsSerial(2);

unsigned long lastSendMs = 0;
const unsigned long SAMPLE_INTERVAL_MS = 60000; // 1 min demo interval (3600s in deployment)

struct PMSData {
  uint16_t pm25_env;
  uint16_t pm100_env;
  bool valid;
};

PMSData readPMS5003() {
  PMSData res = {0, 0, false};
  if (pmsSerial.available() < 32) return res;

  while (pmsSerial.available() >= 32) {
    if (pmsSerial.read() == 0x42 && pmsSerial.peek() == 0x4D) {
      uint8_t buf[31];
      pmsSerial.readBytes(buf, 31);
      uint16_t sum = 0x42;
      for (int i = 0; i < 29; i++) sum += buf[i];
      uint16_t chk = ((uint16_t)buf[29] << 8) | buf[30];
      if (sum == chk) {
        res.pm25_env  = ((uint16_t)buf[11] << 8) | buf[12];
        res.pm100_env = ((uint16_t)buf[13] << 8) | buf[14];
        res.valid = true;
      }
      break;
    }
  }
  return res;
}

// Empirical calibration curves mapped from ADC counts against reference station
float calibrateMQ135_NOx(int adcRaw) {
  float v = (adcRaw / 4095.0f) * 3.3f;
  return max(5.0f, 18.0f * exp(0.85f * v));
}

float calibrateMQ135_NH3(int adcRaw) {
  float v = (adcRaw / 4095.0f) * 3.3f;
  return max(5.0f, 12.0f * exp(0.95f * v));
}

float calibrateMQ7_CO(int adcRaw) {
  float v = (adcRaw / 4095.0f) * 3.3f;
  return max(0.2f, 0.45f * exp(0.78f * v));
}

void setup() {
  Serial.begin(115200);
  pmsSerial.begin(9600, SERIAL_8N1, PMS_RX_PIN, PMS_TX_PIN);
  dht.begin();
  Wire.begin(21, 22);

  lcd.init();
  lcd.backlight();
  lcd.setCursor(0, 0);
  lcd.print("AQI IoT Node");
  lcd.setCursor(0, 1);
  lcd.print(NODE_ID);

  if (!bmp.begin(0x76)) {
    Serial.println("Warning: BMP280 not detected on 0x76");
  }

  WiFi.begin(WIFI_SSID, WIFI_PASS);
  while (WiFi.status() != WL_CONNECTED) {
    delay(500);
    Serial.print(".");
  }
  Serial.println("\nWiFi Connected: " + WiFi.localIP().toString());
}

void loop() {
  if (millis() - lastSendMs < SAMPLE_INTERVAL_MS) {
    delay(250);
    return;
  }
  lastSendMs = millis();

  PMSData pms = readPMS5003();
  float temp = dht.readTemperature();
  float hum  = dht.readHumidity();
  float pres = bmp.readPressure() / 100.0f; // Pa -> hPa

  int mq135Raw = analogRead(MQ135_PIN);
  int mq7Raw   = analogRead(MQ7_PIN);

  float pm25 = pms.valid ? (float)pms.pm25_env : NAN;
  float pm10 = pms.valid ? (float)pms.pm100_env : NAN;
  float co   = calibrateMQ7_CO(mq7Raw);
  float nox  = calibrateMQ135_NOx(mq135Raw);
  float nh3  = calibrateMQ135_NH3(mq135Raw);

  lcd.clear();
  lcd.setCursor(0, 0);
  lcd.print("PM2.5:");
  lcd.print(isnan(pm25) ? -1 : (int)pm25);
  lcd.print(" T:");
  lcd.print(isnan(temp) ? 0 : (int)temp);
  lcd.print("C");
  lcd.setCursor(0, 1);
  lcd.print("CO:");
  lcd.print(co, 1);
  lcd.print(" H:");
  lcd.print(isnan(hum) ? 0 : (int)hum);
  lcd.print("%");

  if (WiFi.status() == WL_CONNECTED && !isnan(pm25) && !isnan(temp) && !isnan(hum)) {
    HTTPClient http;
    http.begin(API_URL);
    http.addHeader("Content-Type", "application/json");

    String payload = "{";
    payload += "\"node_id\":\"" + String(NODE_ID) + "\",";
    payload += "\"pm25\":" + String(pm25, 2) + ",";
    payload += "\"pm10\":" + String(pm10, 2) + ",";
    payload += "\"co\":" + String(co, 2) + ",";
    payload += "\"nox\":" + String(nox, 2) + ",";
    payload += "\"nh3\":" + String(nh3, 2) + ",";
    payload += "\"temperature\":" + String(temp, 2) + ",";
    payload += "\"humidity\":" + String(hum, 2) + ",";
    payload += "\"pressure\":" + String(pres, 2);
    payload += "}";

    int code = http.POST(payload);
    Serial.printf("POST /api/telemetry -> HTTP %d\n", code);
    http.end();
  }
}
