/*
  HeatShed ESP32 indoor heat sensor
  ---------------------------------
  Hardware (about Rs 1,500):
    - ESP32 DevKit
    - SHT31 (I2C) for air temperature + humidity      -> SDA 21, SCL 22
    - DS18B20 inside a 150 mm matt-black globe (a painted ping-pong ball works for a demo,
      but a small ball responds faster and reads lower than a standard 150 mm globe)  -> GPIO 4 (4.7k pull-up)
    - optional second DS18B20 under the roof sheet (roof temperature)                 -> same bus
    - buzzer on GPIO 25, RGB LED (common cathode) on GPIO 26/27/14

  It posts JSON every 60 s to POST {HEATSHED_URL}/api/iot/readings with header X-Device-Key.
  The response says the heat level; the LED shows it and the buzzer sounds at level 3.
  The WBGT that HeatShed calculates from these sensors is NOT a certified WBGT instrument.

  Libraries: Adafruit SHT31, OneWire, DallasTemperature, ArduinoJson (v7). Board: esp32 by Espressif.
*/
#include <WiFi.h>
#include <HTTPClient.h>
#include <WiFiClientSecure.h>
#include <Wire.h>
#include <Adafruit_SHT31.h>
#include <OneWire.h>
#include <DallasTemperature.h>
#include <ArduinoJson.h>
#include <time.h>

// ---- fill these in (never commit real values) ----
const char* WIFI_SSID     = "YOUR_WIFI";
const char* WIFI_PASSWORD = "YOUR_WIFI_PASSWORD";
const char* HEATSHED_URL  = "http://192.168.1.10:8000";   // your laptop's IP while testing
const char* DEVICE_ID     = "ESP32-B12-01";               // as created in HeatShed Admin → Devices
const char* DEVICE_KEY    = "hsk_...";                     // shown once when the device was created
const char* FIRMWARE      = "heatshed-esp32 1.0";
const uint32_t INTERVAL_MS = 60000;

const int PIN_ONEWIRE = 4, PIN_BUZZER = 25, PIN_R = 26, PIN_G = 27, PIN_B = 14;
Adafruit_SHT31 sht = Adafruit_SHT31();
OneWire oneWire(PIN_ONEWIRE);
DallasTemperature ds(&oneWire);
uint32_t seq = 0;

void led(int r, int g, int b) { analogWrite(PIN_R, r); analogWrite(PIN_G, g); analogWrite(PIN_B, b); }

void setup() {
  Serial.begin(115200);
  pinMode(PIN_BUZZER, OUTPUT);
  sht.begin(0x44);
  ds.begin();
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
  while (WiFi.status() != WL_CONNECTED) { delay(500); Serial.print("."); }
  configTime(0, 0, "pool.ntp.org");               // real UTC timestamps; HeatShed rejects clocks in the future
  led(0, 0, 60);
}

String isoNow() {
  struct tm t; if (!getLocalTime(&t, 2000)) return "";
  char buf[32]; strftime(buf, sizeof(buf), "%Y-%m-%dT%H:%M:%SZ", &t); return String(buf);
}

void loop() {
  float t = sht.readTemperature(), rh = sht.readHumidity();
  ds.requestTemperatures();
  float globe = ds.getTempCByIndex(0), roof = ds.getDeviceCount() > 1 ? ds.getTempCByIndex(1) : NAN;

  JsonDocument doc;
  doc["device_id"] = DEVICE_ID; doc["seq"] = ++seq; doc["firmware"] = FIRMWARE;
  String ts = isoNow(); if (ts.length()) doc["ts"] = ts;           // omitted -> server time is used
  if (!isnan(t)) doc["t_in"] = t;
  if (!isnan(rh)) doc["rh_in"] = rh;
  if (globe > -100) doc["t_globe"] = globe;                         // -127 = sensor missing
  if (!isnan(roof) && roof > -100) doc["t_roof"] = roof;
  doc["rssi"] = WiFi.RSSI();
  doc["battery_v"] = analogReadMilliVolts(35) * 2 / 1000.0;         // if a battery divider is on GPIO35
  String body; serializeJson(doc, body);

  HTTPClient http;
  http.begin(String(HEATSHED_URL) + "/api/iot/readings");
  http.addHeader("Content-Type", "application/json");
  http.addHeader("X-Device-Key", DEVICE_KEY);
  int code = http.POST(body);
  if (code == 200) {
    JsonDocument res; deserializeJson(res, http.getString());
    int level = res["level"] | 0;
    if (level == 0) led(0, 80, 0); else if (level == 1) led(80, 60, 0); else if (level == 2) led(100, 30, 0); else led(120, 0, 0);
    digitalWrite(PIN_BUZZER, res["buzzer"] | false ? HIGH : LOW);
  } else {
    Serial.printf("HTTP %d: %s\n", code, http.getString().c_str());
    led(0, 0, 80);                                                   // blue = cannot report
  }
  http.end();
  delay(INTERVAL_MS);
}
