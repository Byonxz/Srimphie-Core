# ==============================================================================
# FILE: test_kamera_udang.py (VERSI TERBARU)
# FUNGSI:
#   1. Deteksi & segmentasi udang real-time (YOLOv8) menggunakan kamera laptop.
#   2. Estimasi panjang (cm), berat (gram), dan kecepatan gerak / keaktifan (px/s)
#      dengan filter penstabil angka (EMA smoothing) agar pembacaan tidak melompat.
#   3. Terhubung otomatis ke dashboard web (tambakpintar_dashboard.html) melalui
#      server lokal http://127.0.0.1:5050 (/telemetry, /frame.jpg, /stream.mjpg).
#   4. Mendukung rekam video 10 detik + simpan ringkasan CSV & tangkapan layar.
# ==============================================================================

import json
import os
import threading
import time
from collections import deque
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import base64
import urllib.request
import cv2
import joblib
import numpy as np
import pandas as pd
from ultralytics import YOLO

try:
    import torch
except ImportError:
    torch = None

YOLO_MODEL_PATH = "model/best.pt"
LENGTH_MODEL_PATH = "model/Newmodel_panjang.pkl"
WEIGHT_MODEL_PATH = "model/Newmodel_berat.pkl"

CONFIDENCE_THRESHOLD = 0.45
SCALE_FACTOR = 1.9
CAMERA_INDEX = 0
BRIDGE_PORT = 5051
RECORD_DURATION_SEC = 10.0
OUTPUT_DIR = "hasil_test"

LIGHTWEIGHT_MODE_DEFAULT = True
CAM_WIDTH_LITE = 640
CAM_HEIGHT_LITE = 480
YOLO_IMGSZ_LITE = 416
YOLO_IMGSZ_HIGH = 640
AI_SKIP_LITE = 2

WINDOW_NAME = (
    "Shrimpie Camera [P: Rekam 10s | L: Mode Ringan | +/-: Zoom | A: Fokus | H: HUD | Q: Keluar]"
)

bridge_lock = threading.Lock()
bridge_state = {
    "connected": True,
    "camera_busy": False,
    "show_overlay": True,
    "trigger_record": False,
    "recording": False,
    "record_elapsed": 0.0,
    "total": 0,
    "panjang": 0.0,
    "berat": 0.0,
    "gerak": 0.0,
    "fps": 0.0,
    "avg_fps": 0.0,
    "timestamp": "",
    "jpeg_bytes": None,
}


class WebBridgeHandler(BaseHTTPRequestHandler):
    def _set_cors_headers(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")

    def do_OPTIONS(self):
        self.send_response(204)
        self._set_cors_headers()
        self.end_headers()

    def do_GET(self):
        path = self.path.split("?")[0]

        if path == "/toggle_overlay":
            enabled = "enabled=1" in self.path
            with bridge_lock:
                bridge_state["show_overlay"] = enabled
            self.send_response(200)
            self._set_cors_headers()
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({"show_overlay": enabled}).encode("utf-8"))
            return

        if path == "/record":
            with bridge_lock:
                bridge_state["trigger_record"] = True
            self.send_response(200)
            self._set_cors_headers()
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({"status": "recording_requested"}).encode("utf-8"))
            return

        if path == "/telemetry":
            with bridge_lock:
                payload = {
                    "connected": True,
                    "camera_busy": bridge_state["camera_busy"],
                    "recording": bridge_state["recording"],
                    "record_elapsed": bridge_state["record_elapsed"],
                    "total": bridge_state["total"],
                    "panjang": bridge_state["panjang"],
                    "berat": bridge_state["berat"],
                    "gerak": bridge_state["gerak"],
                    "fps": bridge_state["fps"],
                    "avg_fps": bridge_state["avg_fps"],
                    "timestamp": bridge_state["timestamp"],
                }
            body = json.dumps(payload).encode("utf-8")
            self.send_response(200)
            self._set_cors_headers()
            self.send_header("Content-Type", "application/json")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        elif path == "/frame.jpg":
            with bridge_lock:
                jpg = bridge_state["jpeg_bytes"]
            if jpg:
                self.send_response(200)
                self._set_cors_headers()
                self.send_header("Content-Type", "image/jpeg")
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(jpg)
            else:
                self.send_response(503)
                self._set_cors_headers()
                self.end_headers()

        elif path == "/stream.mjpg":
            self.send_response(200)
            self._set_cors_headers()
            self.send_header("Age", "0")
            self.send_header("Cache-Control", "no-cache, private")
            self.send_header("Pragma", "no-cache")
            self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=FRAME")
            self.end_headers()
            try:
                while True:
                    with bridge_lock:
                        jpg = bridge_state["jpeg_bytes"]
                    if jpg:
                        self.wfile.write(b"--FRAME\r\n")
                        self.send_header("Content-Type", "image/jpeg")
                        self.send_header("Content-Length", str(len(jpg)))
                        self.end_headers()
                        self.wfile.write(jpg)
                        self.wfile.write(b"\r\n")
                    time.sleep(0.05)
            except Exception:
                pass
        else:
            self.send_response(404)
            self._set_cors_headers()
            self.end_headers()

    def log_message(self, format, *args):
        return


def start_web_bridge_server():
    try:
        server = ThreadingHTTPServer(("0.0.0.0", BRIDGE_PORT), WebBridgeHandler)
        print(f"[INFO] Jembatan Web Dashboard aktif di http://127.0.0.1:{BRIDGE_PORT}/telemetry")
        server.serve_forever()
    except OSError as err:
        print(f"[PERINGATAN] Port {BRIDGE_PORT} sudah digunakan ({err}). Mode kamera lokal tetap berjalan.")


class SimpleCentroidTracker:
    def __init__(self, max_disappeared: int = 15, max_distance: float = 90.0):
        self.next_object_id = 0
        self.objects = {}
        self.disappeared = {}
        self.max_disappeared = max_disappeared
        self.max_distance = max_distance

    def register(self, centroid):
        self.objects[self.next_object_id] = centroid
        self.disappeared[self.next_object_id] = 0
        self.next_object_id += 1

    def deregister(self, object_id):
        del self.objects[object_id]
        del self.disappeared[object_id]

    def update(self, input_centroids):
        if len(input_centroids) == 0:
            for object_id in list(self.disappeared.keys()):
                self.disappeared[object_id] += 1
                if self.disappeared[object_id] > self.max_disappeared:
                    self.deregister(object_id)
            return self.objects

        if len(self.objects) == 0:
            for centroid in input_centroids:
                self.register(centroid)
            return self.objects

        object_ids = list(self.objects.keys())
        object_centroids = list(self.objects.values())

        dist_matrix = np.zeros((len(object_centroids), len(input_centroids)), dtype=np.float32)
        for i, oc in enumerate(object_centroids):
            for j, ic in enumerate(input_centroids):
                dist_matrix[i, j] = np.linalg.norm(np.array(oc) - np.array(ic))

        rows = dist_matrix.min(axis=1).argsort()
        cols = dist_matrix.argmin(axis=1)[rows]

        used_rows = set()
        used_cols = set()

        for row, col in zip(rows, cols):
            if row in used_rows or col in used_cols:
                continue
            if dist_matrix[row, col] > self.max_distance:
                continue

            object_id = object_ids[row]
            self.objects[object_id] = input_centroids[col]
            self.disappeared[object_id] = 0
            used_rows.add(row)
            used_cols.add(col)

        unused_rows = set(range(dist_matrix.shape[0])).difference(used_rows)
        unused_cols = set(range(dist_matrix.shape[1])).difference(used_cols)

        for row in unused_rows:
            object_id = object_ids[row]
            self.disappeared[object_id] += 1
            if self.disappeared[object_id] > self.max_disappeared:
                self.deregister(object_id)

        for col in unused_cols:
            self.register(input_centroids[col])

        return self.objects


def resolve_model_paths():
    base_candidates = [".", ".."]
    resolved = {}
    targets = {
        "yolo": YOLO_MODEL_PATH,
        "length": LENGTH_MODEL_PATH,
        "weight": WEIGHT_MODEL_PATH,
    }

    for key, rel_path in targets.items():
        found = None
        for base in base_candidates:
            candidate = os.path.normpath(os.path.join(base, rel_path))
            if os.path.exists(candidate):
                found = candidate
                break
        if found is None:
            raise FileNotFoundError(
                f"File model '{rel_path}' tidak ditemukan! "
                "Pastikan folder 'model/' berisi best.pt, Newmodel_panjang.pkl, dan Newmodel_berat.pkl."
            )
        resolved[key] = found

    return resolved


def open_camera_stream(cam_index: int):
    backends = [cv2.CAP_DSHOW, cv2.CAP_MSMF, cv2.CAP_ANY] if os.name == "nt" else [cv2.CAP_ANY]
    for backend in backends:
        cap = cv2.VideoCapture(cam_index, backend)
        if cap is not None and cap.isOpened():
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, CAM_WIDTH_LITE)
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, CAM_HEIGHT_LITE)
            cap.set(cv2.CAP_PROP_FPS, 24)
            cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
            ret, _ = cap.read()
            if ret:
                return cap
            cap.release()
    return cv2.VideoCapture(cam_index)


def letterbox_image(image: np.ndarray, new_size: int = 640):
    h, w = image.shape[:2]
    scale = min(new_size / w, new_size / h)
    new_w, new_h = int(w * scale), int(h * scale)
    resized = cv2.resize(image, (new_w, new_h))

    canvas = np.ones((new_size, new_size, 3), dtype=np.uint8) * 255
    x_offset = (new_size - new_w) // 2
    y_offset = (new_size - new_h) // 2
    canvas[y_offset:y_offset + new_h, x_offset:x_offset + new_w] = resized
    return canvas, scale, x_offset, y_offset


def compute_shrimp_biometrics(contour: np.ndarray, mask_np: np.ndarray, model_length, model_weight):
    area_px = int(np.sum(mask_np)) * (SCALE_FACTOR ** 2)
    rect = cv2.minAreaRect(contour)
    box = np.intp(cv2.boxPoints(rect))

    edge_lengths = [
        np.linalg.norm(box[i] - box[(i + 1) % 4])
        for i in range(4)
    ]
    panjang_px = max(edge_lengths) * SCALE_FACTOR

    panjang_cm = float(
        model_length.predict(pd.DataFrame([[panjang_px]], columns=["panjang_px"]))[0]
    )
    berat_gram = float(
        model_weight.predict(pd.DataFrame([[area_px]], columns=["area_px"]))[0]
    )
    return max(0.0, panjang_cm), max(0.0, berat_gram), box


def apply_digital_zoom(frame: np.ndarray, zoom_factor: float) -> np.ndarray:
    if zoom_factor <= 1.0:
        return frame
    h, w = frame.shape[:2]
    new_w = int(w / zoom_factor)
    new_h = int(h / zoom_factor)
    x1 = (w - new_w) // 2
    y1 = (h - new_h) // 2
    cropped = frame[y1:y1 + new_h, x1:x1 + new_w]
    return cv2.resize(cropped, (w, h), interpolation=cv2.INTER_LINEAR)


def apply_sharpen(frame: np.ndarray) -> np.ndarray:
    blurred = cv2.GaussianBlur(frame, (0, 0), sigmaX=2.0)
    return cv2.addWeighted(frame, 1.45, blurred, -0.45, 0)


def configure_camera_focus(cap, lock_focus: bool = False, manual_focus_val=None):
    try:
        cap.set(cv2.CAP_PROP_AUTOFOCUS, 0 if lock_focus else 1)
        if lock_focus and manual_focus_val is not None:
            cap.set(cv2.CAP_PROP_FOCUS, manual_focus_val)
    except Exception:
        pass


def save_recording_summary(rec_records: list, video_path: str, csv_path: str):
    if rec_records:
        df = pd.DataFrame(rec_records)
        summary = {
            "recorded_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "video_file": os.path.basename(video_path),
            "avg_total_udang": round(float(df["total"].mean()), 1),
            "avg_panjang_cm": round(float(df["panjang"].mean()), 2),
            "avg_berat_gram": round(float(df["berat"].mean()), 2),
            "avg_gerak_px_s": round(float(df["gerak"].mean()), 2),
            "total_frames": len(df),
        }
    else:
        summary = {
            "recorded_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "video_file": os.path.basename(video_path),
            "avg_total_udang": 0,
            "avg_panjang_cm": 0.0,
            "avg_berat_gram": 0.0,
            "avg_gerak_px_s": 0.0,
            "total_frames": 0,
        }
    pd.DataFrame([summary]).to_csv(csv_path, index=False)
    print(f"[SUKSES] Video tersimpan: {video_path}")
    print(f"[SUKSES] Ringkasan CSV tersimpan: {csv_path}")


def draw_hud_panel(
    frame, total_udang, avg_panjang, avg_berat, avg_gerak,
    fps, avg_fps, cam_idx, zoom_level, focus_locked,
    manual_focus_val, sharpen_on, show_full_hud,
    is_recording, record_elapsed, status_banner, conf_thresh=0.45,
    lite_mode=True
):
    h, w = frame.shape[:2]

    cv2.putText(frame, f"FPS: {fps:.1f}", (14, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (0, 0, 0), 3, cv2.LINE_AA)
    cv2.putText(frame, f"FPS: {fps:.1f}", (14, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (255, 255, 255), 1, cv2.LINE_AA)

    cv2.putText(frame, f"AVG FPS: {avg_fps:.2f}", (14, 54), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (0, 0, 0), 3, cv2.LINE_AA)
    cv2.putText(frame, f"AVG FPS: {avg_fps:.2f}", (14, 54), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (255, 255, 255), 1, cv2.LINE_AA)

    if is_recording:
        cv2.rectangle(frame, (w - 235, 14), (w - 14, 50), (24, 24, 27), -1)
        cv2.rectangle(frame, (w - 235, 14), (w - 14, 50), (63, 63, 244), 2)
        cv2.circle(frame, (w - 215, 32), 7, (0, 0, 255), -1)
        cv2.putText(
            frame,
            f"REC {record_elapsed:.1f}s / {RECORD_DURATION_SEC:.0f}s",
            (w - 198, 37),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.55,
            (255, 255, 255),
            2,
            cv2.LINE_AA,
        )

    if status_banner:
        cv2.rectangle(frame, (14, h - 62), (w - 14, h - 32), (6, 78, 59), -1)
        cv2.putText(frame, status_banner, (24, h - 42), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (167, 243, 208), 1, cv2.LINE_AA)

    if not show_full_hud:
        return

    overlay = frame.copy()
    cv2.rectangle(overlay, (12, 70), (365, 250), (15, 23, 42), -1)
    cv2.addWeighted(overlay, 0.80, frame, 0.20, 0, frame)
    cv2.rectangle(frame, (12, 70), (365, 250), (56, 189, 248), 1)

    focus_str = f"KUNCI ({manual_focus_val})" if focus_locked else "AUTO"
    mode_str = "RINGAN" if lite_mode else "TINGGI"
    lines = [
        (f"Cam #{cam_idx} | Mode: {mode_str} | Fokus: {focus_str}", (56, 189, 248), 0.44),
        (f"Zoom: {zoom_level:.1f}x | Conf AI: {int(conf_thresh * 100)}% | Web: :5050", (148, 163, 184), 0.44),
        (f"Total Udang   : {total_udang} ekor", (255, 255, 255), 0.55),
        (f"Rata Panjang  : {avg_panjang:.2f} cm", (110, 231, 183), 0.55),
        (f"Rata Berat    : {avg_berat:.2f} gram", (253, 224, 71), 0.55),
        (f"Keaktifan     : {avg_gerak:.2f} px/s", (244, 114, 182), 0.55),
    ]

    for idx, (text, color, scale) in enumerate(lines):
        y_pos = 95 + (idx * 26)
        cv2.putText(frame, text, (22, y_pos), cv2.FONT_HERSHEY_SIMPLEX, scale, color, 2, cv2.LINE_AA)

    cv2.rectangle(frame, (0, h - 28), (w, h), (15, 23, 42), -1)
    cv2.putText(
        frame,
        "[L] Mode Ringan  [P] Rekam 10s  [S] Foto  [+/-] Zoom  [A] Fokus  [T] Tajam  [H] HUD  [Q] Keluar",
        (12, h - 9),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.39,
        (203, 213, 225),
        1,
        cv2.LINE_AA,
    )


def push_to_koordinator_worker():
    url = "http://127.0.0.1:5050/update_udang"
    while True:
        time.sleep(0.15)
        with bridge_lock:
            jpg = bridge_state["jpeg_bytes"]
            payload = {
                "total": bridge_state["total"],
                "panjang": bridge_state["panjang"],
                "berat": bridge_state["berat"],
                "gerak": bridge_state["gerak"],
                "fps": bridge_state["fps"],
                "frame_b64": base64.b64encode(jpg).decode("utf-8") if jpg else None,
            }
        try:
            req = urllib.request.Request(
                url,
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            urllib.request.urlopen(req, timeout=0.5)
        except Exception:
            pass


def main():
    if torch is not None:
        try:
            torch.set_num_threads(2)
        except Exception:
            pass

    model_paths = resolve_model_paths()

    os.makedirs(OUTPUT_DIR, exist_ok=True)
    threading.Thread(target=start_web_bridge_server, daemon=True).start()
    threading.Thread(target=start_web_bridge_server, daemon=True).start()
    threading.Thread(target=push_to_koordinator_worker, daemon=True).start()

    print("[INFO] Memuat model YOLOv8 & model regresi panjang/berat udang...")
    yolo_model = YOLO(model_paths["yolo"])
    model_length = joblib.load(model_paths["length"])
    model_weight = joblib.load(model_paths["weight"])
    print("[SUKSES] Seluruh model AI berhasil dimuat!")

    cam_index = CAMERA_INDEX
    cap = None
    for attempt in range(8):
        cap = open_camera_stream(cam_index)
        if cap is not None and cap.isOpened():
            with bridge_lock:
                bridge_state["camera_busy"] = False
            break
        with bridge_lock:
            bridge_state["camera_busy"] = True
        print(
            f"[MENUNGGU KAMERA {attempt + 1}/8] Webcam sedang dipakai browser/aplikasi lain. "
            "Melepas kunci kamera..."
        )
        time.sleep(1.0)

    if not cap or not cap.isOpened():
        raise RuntimeError(
            f"Kamera laptop index {cam_index} masih terkunci oleh aplikasi lain! "
            "Matikan tombol 'Kamera Laptop: LIVE' di browser atau tutup Zoom/Meet, lalu jalankan ulang."
        )

    configure_camera_focus(cap, lock_focus=False)

    tracker = SimpleCentroidTracker()
    track_history = {}
    track_colors = {}
    prev_positions = {}
    fps_history = deque(maxlen=40)

    smooth_panjang = None
    smooth_berat = None
    smooth_gerak = None
    ema_alpha = 0.25

    lite_mode = LIGHTWEIGHT_MODE_DEFAULT
    conf_threshold = CONFIDENCE_THRESHOLD
    zoom_level = 1.0
    focus_locked = False
    manual_focus_val = 45
    sharpen_on = False
    show_full_hud = True

    frame_counter = 0
    cached_masks = []
    cached_confs = []
    cached_scale = 1.0
    cached_x_offset = 0
    cached_y_offset = 0
    last_jpeg_encode_time = 0.0

    is_recording = False
    record_start_time = 0.0
    video_writer = None
    record_metrics_log = []
    record_video_path = ""
    record_csv_path = ""
    banner_text = "Mode RINGAN aktif (640x480 | AI 416px) — Tekan [L] untuk ganti mode"
    banner_until = time.time() + 4.0

    prev_time = time.time()
    print("[INFO] Kamera aktif dalam Mode RINGAN! Buka tambakpintar_dashboard.html untuk melihat live stream.")

    try:
        while True:
            ret, raw_frame = cap.read()
            if not ret or raw_frame is None:
                print("[PERINGATAN] Gagal membaca frame dari kamera, mencoba ulang...")
                time.sleep(0.05)
                continue

            frame_counter += 1
            frame = apply_digital_zoom(raw_frame, zoom_level)
            if sharpen_on:
                frame = apply_sharpen(frame)

            now = time.time()
            dt = max(1e-4, now - prev_time)
            fps = 1.0 / dt
            prev_time = now
            fps_history.append(fps)
            avg_fps = float(np.mean(fps_history))

            ai_imgsz = YOLO_IMGSZ_LITE if lite_mode else YOLO_IMGSZ_HIGH
            run_ai_this_frame = (not lite_mode) or (frame_counter % AI_SKIP_LITE == 1)

            if run_ai_this_frame:
                img_input, scale, x_offset, y_offset = letterbox_image(frame, ai_imgsz)
                result = yolo_model(img_input, imgsz=ai_imgsz, verbose=False)[0]
                cached_scale = scale
                cached_x_offset = x_offset
                cached_y_offset = y_offset
                cached_masks = []
                cached_confs = []
                if result.masks is not None:
                    for i, mask in enumerate(result.masks.data):
                        cached_masks.append(mask.cpu().numpy().astype(np.uint8))
                        cached_confs.append(float(result.boxes.conf[i]))

            frame_out = frame.copy()
            centroids = []
            detections = []

            with bridge_lock:
                overlay_enabled = bridge_state["show_overlay"]
                if bridge_state["trigger_record"] and not is_recording:
                    bridge_state["trigger_record"] = False
                    is_recording = True
                    record_start_time = now
                    record_metrics_log = []
                    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                    record_video_path = os.path.join(OUTPUT_DIR, f"rekaman_anco_{stamp}.mp4")
                    record_csv_path = os.path.join(OUTPUT_DIR, f"rekaman_anco_{stamp}.csv")
                    fh, fw = frame_out.shape[:2]
                    video_writer = cv2.VideoWriter(
                        record_video_path,
                        cv2.VideoWriter_fourcc(*"mp4v"),
                        max(10.0, min(30.0, avg_fps)),
                        (fw, fh),
                    )

            if cached_masks:
                for mask_np, conf in zip(cached_masks, cached_confs):
                    if conf < conf_threshold:
                        continue

                    h_scaled = int(frame.shape[0] * cached_scale)
                    w_scaled = int(frame.shape[1] * cached_scale)

                    mask_cropped = mask_np[cached_y_offset:cached_y_offset + h_scaled, cached_x_offset:cached_x_offset + w_scaled]
                    mask_resized = cv2.resize(
                        mask_cropped,
                        (frame.shape[1], frame.shape[0]),
                        interpolation=cv2.INTER_NEAREST,
                    )

                    contours, _ = cv2.findContours(mask_resized, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
                    if not contours:
                        continue

                    contour = max(contours, key=cv2.contourArea)
                    M = cv2.moments(contour)
                    if M["m00"] <= 0:
                        continue

                    cx = int(M["m10"] / M["m00"])
                    cy = int(M["m01"] / M["m00"])

                    panjang_cm, berat_gram, _ = compute_shrimp_biometrics(
                        contour, mask_resized, model_length, model_weight
                    )

                    if overlay_enabled:
                        colored_mask = np.zeros_like(frame_out)
                        colored_mask[:, :, 0] = mask_resized * 255
                        colored_mask[:, :, 1] = mask_resized * 220
                        frame_out = cv2.addWeighted(frame_out, 1.0, colored_mask, 0.55, 0)

                        rx, ry, rw, rh = cv2.boundingRect(contour)
                        cv2.rectangle(frame_out, (rx, ry), (rx + rw, ry + rh), (255, 220, 0), 2)
                        label_txt = f"{panjang_cm:.1f} cm | {berat_gram:.1f} g"
                        cv2.putText(
                            frame_out,
                            label_txt,
                            (rx, max(18, ry - 8)),
                            cv2.FONT_HERSHEY_SIMPLEX,
                            0.50,
                            (255, 255, 255),
                            1,
                            cv2.LINE_AA,
                        )

                    centroids.append((cx, cy))
                    detections.append({
                        "centroid": (cx, cy),
                        "panjang": panjang_cm,
                        "berat": berat_gram,
                    })

            tracked_objects = tracker.update(centroids)
            panjang_list = []
            berat_list = []
            speed_list = []

            for obj_id, centroid in tracked_objects.items():
                if obj_id not in track_colors:
                    track_colors[obj_id] = (203, 192, 255)
                if obj_id not in track_history:
                    track_history[obj_id] = deque(maxlen=40)

                track_history[obj_id].append(centroid)
                color = track_colors[obj_id]

                if overlay_enabled:
                    pts = list(track_history[obj_id])
                    for j in range(1, len(pts)):
                        cv2.line(frame_out, pts[j - 1], pts[j], color, 2)
                    cv2.circle(frame_out, centroid, 5, color, -1)
                    cv2.putText(
                        frame_out,
                        f"ID {obj_id}",
                        (centroid[0] - 12, centroid[1] - 12),
                        cv2.FONT_HERSHEY_SIMPLEX,
                        0.48,
                        (255, 255, 255),
                        1,
                        cv2.LINE_AA,
                    )

                if detections:
                    nearest = min(
                        detections,
                        key=lambda d: np.linalg.norm(np.array(d["centroid"]) - np.array(centroid)),
                    )
                    panjang_list.append(nearest["panjang"])
                    berat_list.append(nearest["berat"])

                speed_px_s = 0.0
                if obj_id in prev_positions:
                    pixel_dist = np.linalg.norm(np.array(prev_positions[obj_id]) - np.array(centroid))
                    speed_px_s = float(pixel_dist / dt)
                prev_positions[obj_id] = centroid
                speed_list.append(speed_px_s)

            total_udang = len(tracked_objects)
            raw_panjang = float(np.mean(panjang_list)) if panjang_list else 0.0
            raw_berat = float(np.mean(berat_list)) if berat_list else 0.0
            raw_gerak = float(np.mean(speed_list)) if speed_list else 0.0

            if total_udang > 0:
                smooth_panjang = raw_panjang if smooth_panjang is None else (ema_alpha * raw_panjang + (1 - ema_alpha) * smooth_panjang)
                smooth_berat = raw_berat if smooth_berat is None else (ema_alpha * raw_berat + (1 - ema_alpha) * smooth_berat)
                smooth_gerak = raw_gerak if smooth_gerak is None else (ema_alpha * raw_gerak + (1 - ema_alpha) * smooth_gerak)
            else:
                if smooth_panjang is None:
                    smooth_panjang = 0.0
                if smooth_berat is None:
                    smooth_berat = 0.0
                if smooth_gerak is None:
                    smooth_gerak = 0.0

            record_elapsed = 0.0
            if is_recording:
                record_elapsed = now - record_start_time
                record_metrics_log.append({
                    "total": total_udang,
                    "panjang": smooth_panjang,
                    "berat": smooth_berat,
                    "gerak": smooth_gerak,
                })
                if video_writer is not None:
                    video_writer.write(frame_out)

                if record_elapsed >= RECORD_DURATION_SEC:
                    is_recording = False
                    if video_writer is not None:
                        video_writer.release()
                        video_writer = None
                    save_recording_summary(
                        record_metrics_log, record_video_path, record_csv_path
                    )
                    banner_text = f"Rekaman 10s selesai: {os.path.basename(record_video_path)}"
                    banner_until = now + 3.5

            if now - last_jpeg_encode_time >= 0.10:
                last_jpeg_encode_time = now
                ok_jpg, jpg_buf = cv2.imencode(".jpg", frame_out, [int(cv2.IMWRITE_JPEG_QUALITY), 65])
                with bridge_lock:
                    bridge_state["recording"] = is_recording
                    bridge_state["record_elapsed"] = round(record_elapsed, 1)
                    bridge_state["total"] = int(total_udang)
                    bridge_state["panjang"] = round(smooth_panjang, 2)
                    bridge_state["berat"] = round(smooth_berat, 2)
                    bridge_state["gerak"] = round(smooth_gerak, 2)
                    bridge_state["fps"] = round(fps, 1)
                    bridge_state["avg_fps"] = round(avg_fps, 2)
                    bridge_state["timestamp"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                    if ok_jpg:
                        bridge_state["jpeg_bytes"] = jpg_buf.tobytes()
            else:
                with bridge_lock:
                    bridge_state["recording"] = is_recording
                    bridge_state["record_elapsed"] = round(record_elapsed, 1)
                    bridge_state["total"] = int(total_udang)
                    bridge_state["panjang"] = round(smooth_panjang, 2)
                    bridge_state["berat"] = round(smooth_berat, 2)
                    bridge_state["gerak"] = round(smooth_gerak, 2)
                    bridge_state["fps"] = round(fps, 1)
                    bridge_state["avg_fps"] = round(avg_fps, 2)
                    bridge_state["timestamp"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

            active_banner = banner_text if now < banner_until else ""
            draw_hud_panel(
                frame_out, total_udang, smooth_panjang, smooth_berat, smooth_gerak,
                fps, avg_fps, cam_index, zoom_level, focus_locked,
                manual_focus_val, sharpen_on, show_full_hud,
                is_recording, record_elapsed, active_banner, conf_threshold,
                lite_mode,
            )

            cv2.imshow(WINDOW_NAME, frame_out)

            key = cv2.waitKey(1) & 0xFF
            if key == ord("q"):
                break
            elif key == ord("p") and not is_recording:
                is_recording = True
                record_start_time = now
                record_metrics_log = []
                stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                record_video_path = os.path.join(OUTPUT_DIR, f"rekaman_anco_{stamp}.mp4")
                record_csv_path = os.path.join(OUTPUT_DIR, f"rekaman_anco_{stamp}.csv")
                fh, fw = frame_out.shape[:2]
                video_writer = cv2.VideoWriter(
                    record_video_path,
                    cv2.VideoWriter_fourcc(*"mp4v"),
                    max(10.0, min(30.0, avg_fps)),
                    (fw, fh),
                )
                print("[INFO] Mulai merekam video deteksi 10 detik...")
            elif key in (ord("+"), ord("=")):
                zoom_level = min(3.0, round(zoom_level + 0.15, 2))
            elif key in (ord("-"), ord("_")):
                zoom_level = max(1.0, round(zoom_level - 0.15, 2))
            elif key in (ord(","), ord("<")):
                conf_threshold = max(0.20, round(conf_threshold - 0.05, 2))
                banner_text = f"Sensitivitas AI diturunkan: ambang deteksi {int(conf_threshold * 100)}%"
                banner_until = now + 2.0
            elif key in (ord("."), ord(">")):
                conf_threshold = min(0.90, round(conf_threshold + 0.05, 2))
                banner_text = f"Sensitivitas AI dinaikkan: ambang deteksi {int(conf_threshold * 100)}%"
                banner_until = now + 2.0
            elif key == ord("a"):
                focus_locked = not focus_locked
                configure_camera_focus(cap, lock_focus=focus_locked, manual_focus_val=manual_focus_val)
            elif key == ord("1"):
                focus_locked = True
                manual_focus_val = 45
                configure_camera_focus(cap, lock_focus=True, manual_focus_val=manual_focus_val)
            elif key == ord("2"):
                focus_locked = True
                manual_focus_val = 110
                configure_camera_focus(cap, lock_focus=True, manual_focus_val=manual_focus_val)
            elif key == ord("["):
                focus_locked = True
                manual_focus_val = max(0, manual_focus_val - 5)
                configure_camera_focus(cap, lock_focus=True, manual_focus_val=manual_focus_val)
            elif key == ord("]"):
                focus_locked = True
                manual_focus_val = min(255, manual_focus_val + 5)
                configure_camera_focus(cap, lock_focus=True, manual_focus_val=manual_focus_val)
            elif key == ord("t"):
                sharpen_on = not sharpen_on
            elif key == ord("l"):
                lite_mode = not lite_mode
                sharpen_on = not lite_mode
                banner_text = (
                    "Mode RINGAN aktif (Hemat CPU & RAM)"
                    if lite_mode
                    else "Mode TINGGI aktif (Resolusi AI 640px)"
                )
                banner_until = now + 2.5
            elif key == ord("o"):
                with bridge_lock:
                    bridge_state["show_overlay"] = not bridge_state["show_overlay"]
            elif key == ord("h"):
                show_full_hud = not show_full_hud
            elif key == ord("c") and not is_recording:
                cap.release()
                cam_index = 1 if cam_index == 0 else 0
                cap = open_camera_stream(cam_index)
                if not cap or not cap.isOpened():
                    print(f"[PERINGATAN] Kamera index {cam_index} tidak tersedia, kembali ke Cam 0.")
                    cam_index = 0
                    cap = open_camera_stream(cam_index)
                configure_camera_focus(cap, lock_focus=focus_locked, manual_focus_val=manual_focus_val)
            elif key == ord("s"):
                foto_path = os.path.join(OUTPUT_DIR, f"deteksi_{time.strftime('%Y%m%d_%H%M%S')}.jpg")
                cv2.imwrite(foto_path, frame_out)
                banner_text = f"Screenshot tersimpan: {os.path.basename(foto_path)}"
                banner_until = now + 3.0
                print(f"[SUKSES] Foto hasil deteksi tersimpan di: {foto_path}")

    finally:
        if video_writer is not None:
            video_writer.release()
        if cap is not None:
            cap.release()
        cv2.destroyAllWindows()
        print("[INFO] Program kamera selesai.")


if __name__ == "__main__":
    main()