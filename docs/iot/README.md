# HeatShed sensors (Milestone 7)

## Flow
1. **Create the device.** In Admin → Devices, add a device and copy its key; it is shown once and HeatShed stores only its SHA-256.
2. **Send readings.** The device posts JSON to `POST /api/iot/readings` with the header `X-Device-Key: <key>`:
   ```json
   {"device_id": "ESP32-B12-01", "ts": "2026-12-15T09:30:00Z", "t_in": 33.4, "rh_in": 68, "t_globe": 36.1, "t_roof": 52.0, "battery_v": 3.9, "rssi": -61}
   ```
   - `ts` must have a time zone; leave it out to use the server time.
   - Up to 500 readings can go to `/api/iot/readings/batch`.
3. **Read the reply.** HeatShed answers with `level` (0–3), `led` and `buzzer`, so the device can warn people locally.

## Checks
- **Rejected:**
  - Wrong key.
  - Disabled device.
  - Timestamp without a time zone, more than 5 minutes in the future, or older than 7 days.
  - Values outside plausible ranges.
  - No sensor values.
  - More than one reading every 10 s.
- **Flagged but accepted:**
  - Air temperature unchanged for 10 readings (stuck sensor).
  - A jump of more than 5 °C within 5 minutes.
  - Globe more than 3 °C colder than air.
  - Battery below 3.4 V or Wi-Fi weaker than −80 dBm (shown in device health).
- **Duplicates:** the same device and timestamp is acknowledged as a duplicate and not stored twice.
- **Health states:** online (seen within 3 × the expected interval), late (within 1 h), offline, never reported, disabled.

## Labels
- **"MEASURED (sensor)"** is used for real devices.
- **"TEST DEVICE (not a real measurement)"** is used for devices created with *Test device* ticked, for example the simulator. A test device can never produce "measured" data.
- **WBGT from sensors** is calculated: 0.7 × natural wet bulb (Stull, plus a globe correction) + 0.3 × globe. It is not a certified WBGT meter, and without a globe sensor no WBGT is calculated.
- **Time base:** sensor data uses real time. The demo estate runs on a simulated plant clock, so sensors are shown in their own view and do not drive the simulated alert engine. Two consecutive readings at Elevated or worse send an in-app notification, at most every 30 minutes per device.

## Files in `scripts/iot/`
- `heatshed_esp32.ino`:
  - ESP32 + SHT31 (air and humidity) + DS18B20 in a black globe (+ optional roof probe), with an LED and buzzer driven by the server's reply. Wi-Fi details and the key go in the sketch on your bench only; never commit them.
  - A painted ping-pong ball is fine for a demo but reads differently from a standard 150 mm globe.
- `mqtt_bridge.py`:
  - Optional. Subscribes to `heatshed/<id>/readings`, forwards to HTTP and publishes the level back on `heatshed/<id>/level`.
  - Keys come from the `HEATSHED_DEVICE_KEYS` environment variable.
- `simulate_device.py`:
  - Sends test readings from a test device (`--hot` for a hot run), to demo the pipeline without hardware.
