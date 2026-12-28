import json
import os
import random
import socket
import subprocess
import threading
import time
from collections import deque
from datetime import datetime
from typing import Optional, Tuple

import cv2
import joblib
import numpy as np
import pandas as pd
import serial
import serial.tools.list_ports
from dotenv import load_dotenv
from PIL import Image, ImageDraw, ImageFont
from supabase import create_client
from ultralytics import YOLO

from centroid_tracker import CentroidTracker

# ============================================================
#  pre checks
# ============================================================

status_state = {
    "wifi": False,
    "gps": False,
    "camera": False
}
status_lock = threading.Lock()

gps_data = {
    "latitude": None,
    "longitude": None,
    "fix": False
}
gps_lock = threading.Lock()


def status_monitor(cap):
    while True:
        wifi = check_wifi()
        camera = check_camera(cap)

        with status_lock:
            status_state["wifi"] = wifi
            status_state["camera"] = camera

        time.sleep(3)

def check_wifi():
    try:
        socket.create_connection(("8.8.8.8", 53), timeout=2)
        return True
    except OSError:
        return False


def check_camera(cap):
    return cap.isOpened()

# ============================================================
# GPS READER
# ============================================================

def convert_to_decimal(raw, direction):

    if not raw:
        return None

    # latitude
    if direction in ['N', 'S']:
        degrees = int(raw[:2])
        minutes = float(raw[2:])

    # longitude
    else:
        degrees = int(raw[:3])
        minutes = float(raw[3:])

    decimal = degrees + (minutes / 60)

    if direction in ['S', 'W']:
        decimal *= -1

    return decimal


def gps_reader():

    port = "/dev/ttyACM0"

    try:
        ser = serial.Serial(
            port,
            baudrate=9600,
            timeout=0.5
        )

        print("✅ GPS Connected")

    except Exception as e:
        print("❌ GPS Error:", e)
        with status_lock:
            status_state["gps"] = False
        return

    while True:

        try:
            line = ser.readline().decode(
                'ascii',
                errors='replace'
            )

            # GPGGA
            if line.startswith('$GPGGA'):

                data = line.split(',')

                if len(data) > 5:

                    lat_raw = data[2]
                    lat_dir = data[3]

                    lon_raw = data[4]
                    lon_dir = data[5]

                    latitude = convert_to_decimal(
                        lat_raw,
                        lat_dir
                    )

                    longitude = convert_to_decimal(
                        lon_raw,
                        lon_dir
                    )

                    if latitude is not None and longitude is not None:
                        with gps_lock:
                            gps_data["latitude"] = latitude
                            gps_data["longitude"] = longitude
                            gps_data["fix"] = True
                        save_gps_data(latitude, longitude, fix=True)

                        with status_lock:
                            status_state["gps"] = True

                    else:
                        with gps_lock:
                            gps_data["fix"] = False
                        with status_lock:
                            status_state["gps"] = False
                        save_gps_data(None, None, fix=False)

        except Exception as e:
            print("GPS Read Error:", e)
            with gps_lock:
                gps_data["fix"] = False
            with status_lock:
                status_state["gps"] = False
            save_gps_data(None, None, fix=False)

        time.sleep(0.1)

def save_gps_data(latitude, longitude, fix=True):

    data = {
        "latitude": latitude,
        "longitude": longitude,
        "fix": fix,
    }

    with open("gps_data.json", "w") as f:
        json.dump(data, f)

# ============================================================
#  save to db
# ============================================================

load_dotenv()
SUPABASE_URL = os.getenv("SUPABASE_URL")
SUPABASE_KEY = os.getenv("SUPABASE_KEY")

supabase = create_client(SUPABASE_URL, SUPABASE_KEY)

DEVICE_ID = "1f42a0df-72fb-4c52-88b3-58b92d824fe3"

def get_pond_info():
    """Fetch pond_id and pond_name from devices table based on DEVICE_ID."""
    try:
        response = supabase.table("devices").select("pond_id, ponds(name)").eq("id", DEVICE_ID).single().execute()
        pond_id = response.data["pond_id"]
        pond_name = response.data["ponds"]["name"]
        return pond_id, pond_name
    except Exception as e:
        print(f"❌ Gagal ambil pond info: {e}")
        return None, None

# Cache font di module level
_font_cache = {}

def _get_font(font_path, font_size):
    key = (font_path, font_size)
    if key not in _font_cache:
        try:
            _font_cache[key] = ImageFont.truetype(font_path, font_size)
        except (IOError, OSError):
            _font_cache[key] = ImageFont.load_default()
    return _font_cache[key]

def draw_text_pil(img, text, position, font_path="util/poppins.ttf", font_size=20, color=(0, 0, 0), anchor="la"):
    img_pil = Image.fromarray(cv2.cvtColor(img, cv2.COLOR_BGR2RGB))
    draw = ImageDraw.Draw(img_pil)
    font = _get_font(font_path, font_size)
    draw.text(position, text, font=font, fill=color, anchor=anchor)
    return cv2.cvtColor(np.array(img_pil), cv2.COLOR_RGB2BGR)

# ============================================================
#  KONFIGURASI
# ============================================================

class Config:
    # Path model
    YOLO_MODEL_PATH       = "model/best.pt"
    LENGTH_MODEL_PATH     = "model/Newmodel_panjang.pkl"
    WEIGHT_MODEL_PATH     = "model/Newmodel_berat.pkl"

    # Threshold deteksi
    CONFIDENCE_THRESHOLD  = 0.80

    # Visualisasi mask
    MASK_ALPHA            = 0.8
    MASK_BLUE_CHANNEL     = 255
    MASK_GREEN_CHANNEL    = 150

    # Tracking
    MAX_TRAIL_LENGTH      = 50      # Batas titik jejak per objek

    # Warna
    COLOR_BBOX            = (255, 255, 0)   # Cyan
    COLOR_TEXT            = (0, 0, 0)

    # Kamera
    CAMERA_INDEX          = 0
    WINDOW_TITLE          = "Shrimp Detection"

    # Recording
    RECORD_DURATION = 10  # detik
    OUTPUT_DIR      = "recordings"


# ============================================================
#  LOADER MODEL
# ============================================================

def load_models(config: Config):
    """Memuat semua model yang dibutuhkan."""
    yolo_model     = YOLO(config.YOLO_MODEL_PATH)
    model_length   = joblib.load(config.LENGTH_MODEL_PATH)
    model_weight   = joblib.load(config.WEIGHT_MODEL_PATH)
    return yolo_model, model_length, model_weight


# ============================================================
#  UTILITAS WARNA
# ============================================================

def generate_random_color() -> tuple:
    """Menghasilkan warna BGR acak yang cukup terang."""
    return (
        random.randint(50, 255),
        random.randint(50, 255),
        random.randint(50, 255),
    )


# ============================================================
#  PEMROSESAN MASK & PREDIKSI
# ============================================================

def overlay_mask(frame: np.ndarray, mask_np: np.ndarray, config: Config) -> np.ndarray:
    """Menggabungkan warna mask ke frame."""
    colored_mask = np.zeros_like(frame)
    colored_mask[:, :, 0] = mask_np * config.MASK_BLUE_CHANNEL
    colored_mask[:, :, 1] = mask_np * config.MASK_GREEN_CHANNEL
    return cv2.addWeighted(frame, 1.0, colored_mask, config.MASK_ALPHA, 0)


def compute_measurements(
    contour: np.ndarray,
    mask_np: np.ndarray,
    model_length,
    model_weight,
) -> Tuple[float, float, np.ndarray]:
    """
    Menghitung panjang (cm) dan berat (gram) dari kontur udang.

    Returns:
        panjang_cm  : estimasi panjang dalam cm
        berat_gram  : estimasi berat dalam gram
        box_points  : 4 titik bounding box miring
    """
    scale_factor = 1.9
    area_px   = int(np.sum(mask_np))
    area_px = area_px * (scale_factor ** 2)
    rect      = cv2.minAreaRect(contour)
    box       = np.intp(cv2.boxPoints(rect))

    edge_lengths = [
        np.linalg.norm(box[i] - box[(i + 1) % 4])
        for i in range(4)
    ]
    panjang_px = max(edge_lengths)
    panjang_px = panjang_px * scale_factor

    panjang_cm = float(
        model_length.predict(pd.DataFrame([[panjang_px]], columns=["panjang_px"]))[0]
    )

    berat_gram = float(
        model_weight.predict(pd.DataFrame([[area_px]], columns=["area_px"]))[0]
    )

    return panjang_cm, berat_gram, box


def get_centroid(contour: np.ndarray) -> Optional[Tuple[int, int]]:
    """Menghitung centroid dari kontur. Mengembalikan None jika area = 0."""
    M = cv2.moments(contour)
    if M["m00"] == 0:
        return None
    cx = int(M["m10"] / M["m00"])
    cy = int(M["m01"] / M["m00"])
    return (cx, cy)


# ============================================================
#  VISUALISASI
# ============================================================

def draw_bounding_box(
    frame: np.ndarray,
    box: np.ndarray,
    label: str,
    config: Config,
) -> None:
    """Menggambar bounding box miring dan label teks."""
    cv2.drawContours(frame, [box], 0, config.COLOR_BBOX, 1)
    x, y = box[0]
    cv2.putText(
        frame, label,
        (int(x), int(y) - 10),
        cv2.FONT_HERSHEY_SIMPLEX, 0.3,
        config.COLOR_TEXT, 1,
    )


def draw_tracking(
    frame: np.ndarray,
    object_id: int,
    centroid: tuple,
    color: tuple,
    trail: deque,
) -> None:
    """Menggambar ID, titik centroid, dan garis trajektori."""
    # Label ID
    cv2.putText(
        frame, f"ID {object_id}",
        (centroid[0] - 15, centroid[1] - 15),
        cv2.FONT_HERSHEY_SIMPLEX, 0.3, color, 1,
    )

    # Titik centroid
    cv2.circle(frame, centroid, 5, color, -1)

    # Garis trajektori
    pts = list(trail)
    for j in range(1, len(pts)):
        cv2.line(frame, pts[j - 1], pts[j], color, 2)

def letterbox_image(image, new_size=640):
    h, w = image.shape[:2]

    scale = min(new_size / w, new_size / h)
    new_w, new_h = int(w * scale), int(h * scale)

    resized = cv2.resize(image, (new_w, new_h))

    canvas = np.ones((new_size, new_size, 3), dtype=np.uint8) * 255  # putih

    x_offset = (new_size - new_w) // 2
    y_offset = (new_size - new_h) // 2

    canvas[y_offset:y_offset+new_h, x_offset:x_offset+new_w] = resized

    return canvas, scale, x_offset, y_offset


# ============================================================
#  PIPELINE FRAME
# ============================================================

def process_frame(
    frame: np.ndarray,
    yolo_model,
    model_length,
    model_weight,
    tracker: CentroidTracker,
    track_history: dict,
    track_color: dict,
    prev_positions,
    config: Config,
) -> np.ndarray:

    # ========================
    # 1. LETTERBOX INPUT
    # ========================
    img_input, scale, x_offset, y_offset = letterbox_image(frame, 640)

    results = yolo_model(img_input, imgsz=640, verbose=False)
    result = results[0]

    frame_out = frame.copy()
    centroids = []

    masks = result.masks
    boxes = result.boxes

    object_data = []

    if masks is not None:
        for i, mask in enumerate(masks.data):
            conf = float(boxes.conf[i])
            if conf < config.CONFIDENCE_THRESHOLD:
                continue

            # ========================
            # 2. MASK YOLO (640x640)
            # ========================
            mask_np = mask.cpu().numpy().astype(np.uint8)

            # ========================
            # 3. REMOVE PADDING
            # ========================
            h_scaled = int(frame.shape[0] * scale)
            w_scaled = int(frame.shape[1] * scale)

            mask_cropped = mask_np[
                y_offset:y_offset + h_scaled,
                x_offset:x_offset + w_scaled
            ]

            # ========================
            # 4. RESIZE KE FRAME ASLI
            # ========================
            mask_resized = cv2.resize(
                mask_cropped,
                (frame.shape[1], frame.shape[0]),
                interpolation=cv2.INTER_NEAREST
            )

            # ========================
            # 5. OVERLAY
            # ========================
            frame_out = overlay_mask(frame_out, mask_resized, config)

            # ========================
            # 6. CONTOUR (PAKAI YANG SUDAH RESIZED!)
            # ========================
            contours, _ = cv2.findContours(
                mask_resized,
                cv2.RETR_EXTERNAL,
                cv2.CHAIN_APPROX_SIMPLE
            )

            if not contours:
                continue

            contour = max(contours, key=cv2.contourArea)

            # ========================
            # 7. MEASUREMENT (VALID)
            # ========================
            panjang_cm, berat_gram, box = compute_measurements(
                contour, mask_resized, model_length, model_weight
            )

            label = f"{panjang_cm:.1f} cm | {berat_gram:.1f} g"
            draw_bounding_box(frame_out, box, label, config)

            # ========================
            # 8. CENTROID (VALID)
            # ========================
            centroid = get_centroid(contour)
            if centroid:
                centroids.append(centroid)

                object_data.append({
                    "centroid": centroid,
                    "panjang": panjang_cm,
                    "berat": berat_gram
                })

    # ========================
    # 9. TRACKING
    # ========================
    frame_objects = []

    objects = tracker.update(centroids)

    for object_id, centroid in objects.items():
        if object_id not in track_color:
            track_color[object_id] = generate_random_color()

        if object_id not in track_history:
            track_history[object_id] = deque(maxlen=config.MAX_TRAIL_LENGTH)

        track_history[object_id].append(centroid)

        draw_tracking(
            frame_out,
            object_id,
            centroid,
            track_color[object_id],
            track_history[object_id],
        )
    
        closest = None
        min_dist = 1e9

        for obj in object_data:
            dist = np.linalg.norm(np.array(obj["centroid"]) - np.array(centroid))
            if dist < min_dist:
                min_dist = dist
                closest = obj

        if closest is None:
            continue

        panjang_cm = closest["panjang"]
        berat_gram = closest["berat"]

        # ========================
        # HITUNG PERGERAKAN
        # ========================
        movement = 0
        if object_id in prev_positions:
            prev = prev_positions[object_id]
            movement = np.linalg.norm(np.array(prev) - np.array(centroid))

        panjang_cm = round(panjang_cm, 2)
        berat_gram = round(berat_gram, 2)
        movement = round(movement, 2)

        prev_positions[object_id] = centroid

        frame_objects.append({
            "object_id": object_id,
            "panjang_cm": panjang_cm,
            "berat_gram": berat_gram,
            "movement_px": movement
        })

    frame_display = cv2.resize(frame_out, (640, 360))
    return frame_display, frame_objects


def convert_and_cleanup(input_path, output_path):
    cmd = [
        "ffmpeg",
        "-y",
        "-i", input_path,
        "-vcodec", "libx264",
        "-pix_fmt", "yuv420p",
        "-movflags", "+faststart",
        output_path
    ]

    subprocess.run(cmd)  # otomatis wait

    print(f"✅ Video web siap: {output_path}")

    if os.path.exists(input_path):
        os.remove(input_path)
        print(f"🗑️ File raw dihapus: {input_path}")

# ============================================================
#  GUI OVERLAY
# ============================================================

def render_gui_overlay(imgBg_display, frame_out, state, config):
    """Handle semua rendering teks/status ke GUI background."""

    now = datetime.now()
    date_str = now.strftime("%A, %d %B %Y")
    time_str = now.strftime("%H:%M")

    if state["show_box"]:
        cv2.rectangle(imgBg_display, (760, 450), (960, 515), (255, 255, 255), -1)

    imgBg_display = draw_text_pil(
        imgBg_display, date_str, (857, 180),
        font_size=15, color=(0, 0, 0), anchor="mm"
    )
    imgBg_display = draw_text_pil(
        imgBg_display, time_str, (857, 210),
        font_size=30, color=(0, 0, 0), anchor="mm"
    )

    # Embed frame ke background
    imgBg_display[160:160+360, 51:51+640] = frame_out

    # Hasil global (setelah recording selesai)
    if state["global_result"] is not None:
        display_data = [
            f"{state['global_result']['avg_panjang_cm']} cm",
            f"{state['global_result']['avg_berat_gram']} g",
            f"{state['global_result']['avg_movement_px_per_s']} px/s"
        ]
        start_y = 387
        for i, line in enumerate(display_data):
            imgBg_display = draw_text_pil(
                imgBg_display, line, (855, start_y + (i * 19)),
                font_size=14, color=(0, 0, 0)
            )

    # GPS display
    with gps_lock:
        gps_fix = gps_data["fix"]
        gps_lat = gps_data["latitude"]
        gps_lon = gps_data["longitude"]

    if gps_fix:
        lat_text = f"{gps_lat:.6f}"
        lon_text = f"{gps_lon:.6f}"
    else:
        lat_text = "Lat: No Fix"
        lon_text = "Lon: No Fix"

    # Status indicators
    with status_lock:
        status_list = [
            status_state["wifi"],
            status_state["camera"],
            status_state["gps"],
        ]

    for i, status in enumerate(status_list):
        x_pos = 808 + i * 64
        color = (0, 255, 0) if status else (0, 0, 255)
        cv2.circle(imgBg_display, (x_pos, 274), 6, color, -1)

    # Record status text
    status_color_map = {
        "Belum Dimulai": (255, 0, 0),
        "Sedang Proses": (255, 165, 0),
        "Selesai": (0, 255, 0),
    }
    color = status_color_map.get(state["record_status"], (0, 0, 0))

    imgBg_display = draw_text_pil(
        imgBg_display, state["record_status"], (852, 290),
        font_size=12, color=color
    )

    longlat = f"{lat_text}, {lon_text}"
    imgBg_display = draw_text_pil(
        imgBg_display, longlat, (852, 303),
        font_size=11, color=(0, 0, 0)
    )
    imgBg_display = draw_text_pil(
        imgBg_display, state["pond_name"], (852, 317),
        font_size=12, color=(0, 0, 0)
    )
    imgBg_display = draw_text_pil(
        imgBg_display, "-", (852, 329),
        font_size=12, color=(0, 0, 0)
    )

    # Warning popup
    if time.time() - state["warning_time"] < 2:
        cv2.rectangle(imgBg_display, (290, 300), (710, 340), (255, 255, 255), -1)
        cv2.putText(
            imgBg_display, state["warning_text"], (300, 325),
            cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 255), 1, cv2.LINE_AA
        )

    return imgBg_display


# ============================================================
#  HANDLE RECORDING COMPLETE
# ============================================================

def handle_recording_complete(raw_filepath, csv_data, avg_fps, state):
    """Process recording selesai: simpan CSV, summary, dan global average."""

    state["record_status"] = "Selesai"
    state["show_box"] = False
    state["recording"] = False

    # 1. Tutup video writer
    state["video_writer"].release()
    state["video_writer"] = None

    # 2. Convert ke web format (background thread)
    final_output = raw_filepath.replace(".mp4", "_web1.mp4")
    threading.Thread(
        target=convert_and_cleanup,
        args=(raw_filepath, final_output),
        daemon=True
    ).start()

    # 3. Simpan CSV data mentah
    csv_filename = raw_filepath.replace(".mp4", "_data.csv")
    df = pd.DataFrame(csv_data)
    df.to_csv(csv_filename, index=False)
    print(f"📊 CSV tersimpan: {csv_filename}")

    # 4. Rekap per object_id
    summary = []
    grouped = df.groupby("object_id")

    for object_id, group in grouped:
        panjang_avg = group["panjang_cm"].mean()
        berat_avg = group["berat_gram"].mean()
        movement_total = group["movement_px"].sum()
        jumlah_frame = len(group)

        if avg_fps > 0 and jumlah_frame > 0:
            movement_speed = movement_total / (jumlah_frame / avg_fps)
        else:
            movement_speed = 0.0

        summary.append({
            "object_id": object_id,
            "jumlah_frame": jumlah_frame,
            "panjang_avg_cm": round(panjang_avg, 2),
            "berat_avg_gram": round(berat_avg, 2),
            "movement_px_per_s": round(movement_speed, 2)
        })

    df_summary = pd.DataFrame(summary)
    summary_filename = raw_filepath.replace(".mp4", "_summary.csv")
    df_summary.to_csv(summary_filename, index=False)
    print(f"📊 CSV SUMMARY tersimpan: {summary_filename}")

    # 5. Global average
    if not df_summary.empty:
        global_avg = {
            "avg_panjang_cm": round(df_summary["panjang_avg_cm"].mean(), 2),
            "avg_berat_gram": round(df_summary["berat_avg_gram"].mean(), 2),
            "avg_movement_px_per_s": round(df_summary["movement_px_per_s"].mean(), 2)
        }
        state["global_result"] = global_avg

        with gps_lock:
            if gps_data["fix"]:
                location = f"{gps_data['longitude']}, {gps_data['latitude']}"
            else:
                location = None

        pond_metrics_data = {
            "pond_id": state["pond_id"],
            "avg_body_length_cm": global_avg["avg_panjang_cm"],
            "avg_body_weight_g": global_avg["avg_berat_gram"],
            "activity_level_pct": global_avg["avg_movement_px_per_s"],
            "recorded_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "location": location
        }

        df_global = pd.DataFrame([pond_metrics_data])
        global_filename = raw_filepath.replace(".mp4", "_global.csv")
        df_global.to_csv(global_filename, index=False)
        print(f"📊 CSV GLOBAL (pond_metrics) tersimpan: {global_filename}")

        # Video CSV
        file_url = f"{SUPABASE_URL}/storage/v1/object/public/videos/{final_output}"
        video_data = {
            "pond_id": state["pond_id"],
            "pond_name": state["pond_name"],
            "file_url": file_url,
            "recorded_at": time.strftime("%Y-%m-%d %H:%M:%S")
        }

        df_video = pd.DataFrame([video_data])
        video_csv_filename = raw_filepath.replace(".mp4", "_video.csv")
        df_video.to_csv(video_csv_filename, index=False)
        print(f"🎬 CSV VIDEO tersimpan: {video_csv_filename}")


# ============================================================
#  HANDLE KEY INPUT
# ============================================================

def handle_key_input(key, state, tracker, track_history, track_color, config):
    """
    Handle keyboard input.

    Returns:
        'quit'     - keluar dari loop
        'continue' - skip sisa iterasi
        None       - lanjut normal
    """
    current_minute = time.strftime("%Y%m%d-%H%M")

    # P = Start recording
    if key == ord("p") and not state["recording"]:
        if state["last_record_minute"] == current_minute:
            print("⚠️ Sudah ada recording di menit ini!")
            state["warning_text"] = "Sudah ada recording di menit ini! Coba lagi nanti."
            state["warning_time"] = time.time()
            return "continue"

        state["last_record_minute"] = current_minute
        print("⏺️ Recording started...")

        state["record_status"] = "Sedang Proses"
        state["show_box"] = True
        state["global_result"] = None
        state["recording"] = True
        state["record_start_time"] = time.time()

        # Reset data
        state["csv_data"] = []
        state["frame_id"] = 0
        state["prev_positions"] = {}
        state["fps_list"] = []
        track_history.clear()
        track_color.clear()
        tracker.__init__()

        filename = time.strftime("%d%m%Y-%H%M") + ".mp4"
        state["raw_filepath"] = os.path.join(config.OUTPUT_DIR, filename)

        avg_fps = (sum(state["fps_list"]) / len(state["fps_list"])
                   if state["fps_list"] else 0)

        state["video_writer"] = cv2.VideoWriter(
            state["raw_filepath"],
            cv2.VideoWriter_fourcc(*"mp4v"),
            avg_fps if avg_fps > 0 else 3.3,
            (640, 360)
        )

    # R = Reset
    elif key == ord("r"):
        print("🔄 Reset data!")
        state["record_status"] = "Belum Dimulai"
        state["show_box"] = True
        state["global_result"] = None

        state["csv_data"] = []
        state["frame_id"] = 0
        state["prev_positions"] = {}
        state["fps_list"] = []
        track_history.clear()
        track_color.clear()
        tracker.__init__()

    # S = Upload data ke database (up.py)
    elif key == ord("s"):
        import sys
        state["warning_text"] = "Menjalankan uploader di background..."
        state["warning_time"] = time.time()

        def run_uploader():
            print("🚀 Menjalankan upload data ke database...")
            try:
                python_exe = sys.executable or "python3"
                subprocess.run([python_exe, "up.py", "--no-check-sync"], check=True)
                print("✅ Selesai menjalankan uploader.")
            except Exception as e:
                print(f"❌ Gagal menjalankan uploader: {e}")

        threading.Thread(target=run_uploader, daemon=True).start()

    # Q = Quit
    elif key == ord("q"):
        return "quit"

    return None


# ============================================================
#  LOOP UTAMA
# ============================================================

def run(config: Config = None) -> None:
    """Entry point utama aplikasi deteksi udang."""
    if config is None:
        config = Config()

    # Muat GUI background
    imgBg = cv2.imread("util/GUI-shrimpie.png")
    if imgBg is None:
        raise FileNotFoundError("❌ GUI background tidak ditemukan: util/GUI-shrimpie.png")

    # Muat semua model
    yolo_model, model_length, model_weight = load_models(config)
    tracker = CentroidTracker()
    track_history = {}
    track_color = {}

    # Buka kamera
    cap = cv2.VideoCapture(config.CAMERA_INDEX)
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
    if not cap.isOpened():
        raise RuntimeError(f"❌ Kamera index {config.CAMERA_INDEX} tidak bisa dibuka!")

    print(f"🔥 Kamera aktif... tekan 'q' untuk keluar.")
    width = cap.get(cv2.CAP_PROP_FRAME_WIDTH)
    height = cap.get(cv2.CAP_PROP_FRAME_HEIGHT)
    print(f"Resolusi kamera: {int(width)} x {int(height)}")

    threading.Thread(target=status_monitor, args=(cap,), daemon=True).start()
    threading.Thread(target=gps_reader, daemon=True).start()

    os.makedirs(config.OUTPUT_DIR, exist_ok=True)

    cv2.namedWindow(config.WINDOW_TITLE, cv2.WND_PROP_FULLSCREEN)
    cv2.setWindowProperty(
        config.WINDOW_TITLE,
        cv2.WND_PROP_FULLSCREEN,
        cv2.WINDOW_FULLSCREEN
    )

    # Fetch pond info once at startup
    pond_id, pond_name = get_pond_info()
    if pond_name is None:
        pond_name = "Kolam tidak diketahui"

    # Mutable state dict — shared across helpers
    state = {
        "recording": False,
        "record_start_time": None,
        "video_writer": None,
        "csv_data": [],
        "frame_id": 0,
        "prev_positions": {},
        "fps_list": [],
        "global_result": None,
        "record_status": "Belum Dimulai",
        "show_box": True,
        "last_record_minute": None,
        "warning_text": "",
        "warning_time": 0,
        "raw_filepath": None,
        "pond_id": pond_id,
        "pond_name": pond_name,
    }

    prev_time = time.time()

    try:
        while True:
            ret, frame = cap.read()
            if not ret:
                print("⚠️  Gagal membaca frame kamera!")
                break

            # FPS calculation
            now = time.time()
            fps = 1.0 / (now - prev_time) if now != prev_time else 0.0
            prev_time = now

            # Process frame (deteksi + tracking)
            frame_out, frame_objects = process_frame(
                frame,
                yolo_model, model_length, model_weight,
                tracker, track_history, track_color,
                state["prev_positions"],
                config,
            )

            # FPS overlay on frame
            avg_fps = (sum(state["fps_list"]) / len(state["fps_list"])
                       if state["fps_list"] else 0)
            cv2.putText(frame_out, f"FPS: {fps:.1f}", (7, 14),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.4, config.COLOR_TEXT, 1)
            cv2.putText(frame_out, f"AVG FPS: {avg_fps:.2f}", (7, 28),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.4, config.COLOR_TEXT, 1)

            # Accumulate data saat recording
            if state["recording"]:
                state["fps_list"].append(fps)
                for obj in frame_objects:
                    state["csv_data"].append({
                        "frame": state["frame_id"],
                        **obj
                    })
                state["frame_id"] += 1

            # Render GUI
            imgBg_display = imgBg.copy()
            imgBg_display = render_gui_overlay(
                imgBg_display, frame_out, state, config
            )
            cv2.imshow(config.WINDOW_TITLE, imgBg_display)

            # Recording auto-stop
            if state["recording"]:
                state["video_writer"].write(frame_out)
                elapsed = time.time() - state["record_start_time"]

                if elapsed >= config.RECORD_DURATION:
                    print("✅ Recording selesai!")
                    avg_fps = (sum(state["fps_list"]) / len(state["fps_list"])
                               if state["fps_list"] else 0)
                    handle_recording_complete(
                        state["raw_filepath"],
                        state["csv_data"],
                        avg_fps,
                        state,
                    )

            # Key input
            key = cv2.waitKey(1) & 0xFF
            result = handle_key_input(
                key, state, tracker, track_history, track_color, config
            )
            if result == "quit":
                break
            elif result == "continue":
                continue

    finally:
        cap.release()
        cv2.destroyAllWindows()
        print("✅ Kamera dilepas, program selesai.")


# ============================================================
#  ENTRY POINT
# ============================================================


if __name__ == "__main__":
    run()
