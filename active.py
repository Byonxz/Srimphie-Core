import time
from datetime import datetime, timezone
from supabase import create_client
from dotenv import load_dotenv
import os
import json

load_dotenv()
SUPABASE_URL = os.getenv("SUPABASE_URL")
SUPABASE_KEY = os.getenv("SUPABASE_KEY")

supabase = create_client(SUPABASE_URL, SUPABASE_KEY)

DEVICE_NAME = "Shrimpie 1"  # ✅ Sesuaikan dengan nama di tabel

def update_status():
    try:
        latitude, longitude, fix = get_gps_from_file()

        if not fix or latitude is None or longitude is None:
            current_location = None
            print("⚠️ GPS belum fix")
        else:
            current_location = f"{longitude}, {latitude}"  # ✅ lat, lon
            print(f"📍 GPS: {current_location}")

        now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S+00:00")  # ✅ UTC

        supabase.table("devices") \
            .update({
                "location": current_location,
                "last_update_at": now_utc
            }) \
            .eq("name", DEVICE_NAME) \
            .execute()

        print(f"[{time.ctime()}] Heartbeat sent for {DEVICE_NAME}")

    except Exception as e:
        print(f"Error: {e}")

def get_gps_from_file():
    try:
        with open("gps_data.json", "r") as f:
            data = json.load(f)
            latitude = data.get("latitude")
            longitude = data.get("longitude")
            fix = data.get("fix", False)
            return latitude, longitude, fix
    except Exception as e:
        print(f"⚠️ Gagal baca GPS file: {e}")  # ✅ Log error
        return None, None, False

if __name__ == "__main__":
    print(f"Starting heartbeat service for {DEVICE_NAME}...")
    while True:
        update_status()
        time.sleep(30)