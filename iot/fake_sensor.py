"""
Simulates a low-cost IoT water quality sensor (e.g. ESP32 + turbidity/pH/TDS probes).

Since real hardware isn't available, this script sends realistic fake
readings to the backend every few seconds - exactly the way a real sensor
would via HTTP/MQTT. Swap this script for real ESP32 firmware later;
the backend does not need to change at all.

Run this AFTER starting the FastAPI backend:
    python iot/fake_sensor.py
"""

import os
import requests
import random
import time

API_URL = "http://localhost:8000/water-reading"
DEVICE_KEY = "dev-sensor-key"   # must match DEVICE_KEY in .env (default: dev-sensor-key)
SENSOR_KEY = os.environ.get("SENSOR_KEY", "sensor-demo-key")   # must match SENSOR_KEY of the backend
VILLAGE_IDS = [1, 2, 3]   # make sure these villages exist (see backend /villages)


def generate_reading(village_id, contaminated=False):
    if contaminated:
        # simulate a village with a contaminated water source
        turbidity = round(random.uniform(7, 15), 2)
        ph = round(random.uniform(5.0, 6.2), 2)
        tds = random.randint(600, 1000)
    else:
        turbidity = round(random.uniform(0.5, 4), 2)
        ph = round(random.uniform(6.8, 8.2), 2)
        tds = random.randint(100, 450)

    return {"village_id": village_id, "turbidity": turbidity, "ph": ph, "tds": tds}


if __name__ == "__main__":
    print("Starting fake IoT water sensor... (Ctrl+C to stop)")
    while True:
        for vid in VILLAGE_IDS:
            # village 1 simulates a contaminated source for demo purposes
            reading = generate_reading(vid, contaminated=(vid == 1))
            try:
                resp = requests.post(API_URL, json=reading, headers={"X-Sensor-Key": SENSOR_KEY}, timeout=5)
                print(f"Village {vid} -> {reading} | status: {resp.status_code}")
            except requests.exceptions.ConnectionError:
                print("Backend not reachable. Is FastAPI running on port 8000?")
        time.sleep(6)
