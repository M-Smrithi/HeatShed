"""MQTT → HeatShed bridge (optional). Devices publish JSON to  heatshed/<DEVICE_ID>/readings
and this script forwards each message to the HTTP ingestion endpoint with that device's key.

    pip install paho-mqtt==2.1.0 httpx
    HEATSHED_URL=http://127.0.0.1:8000 MQTT_HOST=localhost \\
    HEATSHED_DEVICE_KEYS='{"ESP32-B12-01": "hsk_..."}' python scripts/iot/mqtt_bridge.py

Keys come from an environment variable, never from this file. The heat level returned by HeatShed
is published back to heatshed/<DEVICE_ID>/level so the device can drive its LED and buzzer.
"""
import json
import os

import httpx
import paho.mqtt.client as mqtt

URL = os.environ.get("HEATSHED_URL", "http://127.0.0.1:8000").rstrip("/") + "/api/iot/readings"
KEYS = json.loads(os.environ.get("HEATSHED_DEVICE_KEYS", "{}"))
http = httpx.Client(timeout=10)


def on_connect(c, userdata, flags, rc, props=None):
    print("connected", rc)
    c.subscribe("heatshed/+/readings", qos=1)


def on_message(c, userdata, msg):
    device = msg.topic.split("/")[1]
    key = KEYS.get(device)
    if not key:
        print(f"no key configured for {device}; message dropped")
        return
    try:
        body = json.loads(msg.payload)
    except ValueError:
        print(f"{device}: payload is not JSON")
        return
    body["device_id"] = device
    r = http.post(URL, json=body, headers={"X-Device-Key": key})
    print(device, r.status_code, r.text[:160])
    if r.status_code == 200:
        c.publish(f"heatshed/{device}/level", json.dumps({k: r.json().get(k) for k in ("level", "led", "buzzer")}), qos=1)


client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
client.on_connect, client.on_message = on_connect, on_message
if os.environ.get("MQTT_USER"):
    client.username_pw_set(os.environ["MQTT_USER"], os.environ.get("MQTT_PASSWORD"))
client.connect(os.environ.get("MQTT_HOST", "localhost"), int(os.environ.get("MQTT_PORT", "1883")))
client.loop_forever()
