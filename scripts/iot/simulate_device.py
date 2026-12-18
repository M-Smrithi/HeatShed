"""Send readings from a TEST device so you can try the IoT pipeline without hardware.

The device must be created in HeatShed with "Test device" ticked. HeatShed then labels every
reading "TEST DEVICE (not a real measurement)", so these values can never pass as measured data.

    HEATSHED_URL=http://127.0.0.1:8000 DEVICE_ID=SIM-B12 DEVICE_KEY=hsk_... python scripts/iot/simulate_device.py [minutes] [--hot]
"""
import math
import os
import random
import sys
import time
from datetime import datetime, timezone

import httpx

url = os.environ.get("HEATSHED_URL", "http://127.0.0.1:8000").rstrip("/") + "/api/iot/readings"
dev, key = os.environ["DEVICE_ID"], os.environ["DEVICE_KEY"]
minutes = int(sys.argv[1]) if len(sys.argv) > 1 and sys.argv[1].isdigit() else 10
hot = "--hot" in sys.argv
with httpx.Client(timeout=10) as c:
    for i in range(minutes * 4):
        base = (36 if hot else 31) + 2 * math.sin(i / 20)
        body = {"device_id": dev, "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"), "seq": i,
                "t_in": round(base + random.uniform(-0.2, 0.2), 2), "rh_in": round(65 + random.uniform(-2, 2), 1),
                "t_globe": round(base + (5 if hot else 2.5), 2), "battery_v": 4.0, "rssi": -60, "firmware": "simulator"}
        r = c.post(url, json=body, headers={"X-Device-Key": key})
        print(r.status_code, r.json())
        time.sleep(15)
