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

try:   # read DEVICE_KEY from the project's .env file (same file the backend reads)
    from dotenv import load_dotenv
    load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".env"))
except ImportError:
    pass

API_BASE = "http://localhost:8000"
API_URL = API_BASE + "/water-reading"
DEVICE_KEY = os.environ.get("DEVICE_KEY", "dev-sensor-key")   # must match DEVICE_KEY in .env
FALLBACK_VILLAGE_IDS = [1, 2, 3]   # used only if the village list cannot be fetched


def get_village_ids():
    """The sensor reports for the first three villages that exist in the database."""
    try:
        ids = [v["id"] for v in requests.get(API_BASE + "/villages", timeout=5).json()]
        return ids[:3] or FALLBACK_VILLAGE_IDS
    except Exception:
        return FALLBACK_VILLAGE_IDS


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
    village_ids = get_village_ids()
    print("Reporting for village ids:", village_ids)
    while True:
        for vid in village_ids:
            # the first village simulates a contaminated source
            reading = generate_reading(vid, contaminated=(vid == village_ids[0]))
            try:
                resp = requests.post(API_URL, json=reading, headers={"X-Device-Key": DEVICE_KEY}, timeout=5)
                print(f"Village {vid} -> {reading} | status: {resp.status_code}")
                if resp.status_code == 401:
                    print("  The key was refused: DEVICE_KEY here and in the backend's .env must be the same.")
            except requests.exceptions.ConnectionError:
                print("Backend not reachable. Is FastAPI running on port 8000?")
        time.sleep(6)