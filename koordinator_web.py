import os
import time
import random
import threading
from collections import deque

import cv2
import joblib
import numpy as np
import pandas as pd
from flask import Flask, Response, jsonify, render_template_string, request
from ultralytics import YOLO

from centroid_tracker import CentroidTracker

app = Flask(__name__)

# ============================================================
# KONFIGURASI KAMERA & MODEL UDANG (DARI main-all.py)
# ============================================================
CAMERA_SOURCE        = 0  # Ganti jadi "nama_video.mp4" jika pakai rekaman video
YOLO_MODEL_PATH      = "model/best.pt"
LENGTH_MODEL_PATH    = "model/Newmodel_panjang.pkl"
WEIGHT_MODEL_PATH    = "model/Newmodel_berat.pkl"
CONFIDENCE_THRESHOLD = 0.80
RECORD_DURATION      = 10  # detik sampling seperti tombol 'P'
OUTPUT_DIR           = "recordings"

# ============================================================
# STATE DATA BERSAMA (4 NODE AIR + KAMERA UDANG)
# ============================================================
state_air = {
    "tds": {"value": 0.0, "unit": "ppm",   "last_seen": 0},
    "ph":  {"value": 0.0, "unit": "",      "last_seen": 0},
    "do":  {"value": 0.0, "unit": "mg/L",  "last_seen": 0},
    "ec":  {"value": 0.0, "unit": "ms/cm", "last_seen": 0},
}

state_udang = {
    "camera_online": False,
    "fps": 0.0,
    "detected_count": 0,
    "live_panjang_cm": 0.0,
    "live_berat_gram": 0.0,
    "recording": False,
    "record_progress": 0,
    "record_status": "Siap Sampling",
    "avg_panjang_cm": 0.0,
    "avg_berat_gram": 0.0,
    "avg_movement_px_per_s": 0.0,
    "csv_data": [],
    "fps_list": [],
    "record_start": 0.0,
}

latest_jpeg = None
frame_lock = threading.Lock()


# ============================================================
# PIPELINE DETEKSI UDANG (ADAPTASI main-all.py)
# ============================================================
def letterbox_image(image, new_size=640):
    h, w = image.shape[:2]
    scale = min(new_size / w, new_size / h)
    new_w, new_h = int(w * scale), int(h * scale)
    resized = cv2.resize(image, (new_w, new_h))
    canvas = np.ones((new_size, new_size, 3), dtype=np.uint8) * 255
    x_offset = (new_size - new_w) // 2
    y_offset = (new_size - new_h) // 2
    canvas[y_offset:y_offset + new_h, x_offset:x_offset + new_w] = resized
    return canvas, scale, x_offset, y_offset


def compute_measurements(contour, mask_np, model_length, model_weight):
    scale_factor = 1.9
    area_px = int(np.sum(mask_np)) * (scale_factor ** 2)
    rect = cv2.minAreaRect(contour)
    box = np.intp(cv2.boxPoints(rect))

    edge_lengths = [np.linalg.norm(box[i] - box[(i + 1) % 4]) for i in range(4)]
    panjang_px = max(edge_lengths) * scale_factor

    panjang_cm = float(model_length.predict(pd.DataFrame([[panjang_px]], columns=["panjang_px"]))[0])
    berat_gram = float(model_weight.predict(pd.DataFrame([[area_px]], columns=["area_px"]))[0])
    return panjang_cm, berat_gram, box


def create_placeholder_frame(pesan="Kamera Tidak Terdeteksi"):
    img = np.zeros((360, 640, 3), dtype=np.uint8)
    img[:] = (30, 41, 59)
    cv2.putText(img, pesan, (120, 175), cv2.FONT_HERSHEY_SIMPLEX, 0.75, (148, 163, 184), 2)
    cv2.putText(img, "Cek webcam atau ubah CAMERA_SOURCE ke file .mp4", (95, 210),
                cv2.FONT_HERSHEY_SIMPLEX, 0.5, (100, 116, 139), 1)
    _, jpeg = cv2.imencode(".jpg", img)
    return jpeg.tobytes()


def camera_worker():
    global latest_jpeg

    print("⏳ Memuat model YOLO & regresi udang...")
    yolo_model = YOLO(YOLO_MODEL_PATH)
    model_length = joblib.load(LENGTH_MODEL_PATH)
    model_weight = joblib.load(WEIGHT_MODEL_PATH)

    tracker = CentroidTracker()
    track_history = {}
    track_color = {}
    prev_positions = {}

    cap = cv2.VideoCapture(CAMERA_SOURCE)
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)

    if not cap.isOpened():
        print("⚠️ Kamera tidak ditemukan, menampilkan frame placeholder di web.")
        with frame_lock:
            latest_jpeg = create_placeholder_frame("Kamera / Video Tidak Tersedia")
        return

    state_udang["camera_online"] = True
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    prev_time = time.time()
    frame_id = 0

    while True:
        ret, frame = cap.read()
        if not ret:
            # Jika sumbernya file video dan habis, ulang dari awal
            if isinstance(CAMERA_SOURCE, str):
                cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                continue
            time.sleep(0.1)
            continue

        now = time.time()
        fps = 1.0 / (now - prev_time) if now != prev_time else 0.0
        prev_time = now
        state_udang["fps"] = round(fps, 1)

        img_input, scale, x_offset, y_offset = letterbox_image(frame, 640)
        results = yolo_model(img_input, imgsz=640, verbose=False)
        result = results[0]

        frame_out = frame.copy()
        centroids = []
        object_data = []

        if result.masks is not None:
            for i, mask in enumerate(result.masks.data):
                conf = float(result.boxes.conf[i])
                if conf < CONFIDENCE_THRESHOLD:
                    continue

                mask_np = mask.cpu().numpy().astype(np.uint8)
                h_scaled = int(frame.shape[0] * scale)
                w_scaled = int(frame.shape[1] * scale)
                mask_cropped = mask_np[y_offset:y_offset + h_scaled, x_offset:x_offset + w_scaled]
                mask_resized = cv2.resize(mask_cropped, (frame.shape[1], frame.shape[0]), interpolation=cv2.INTER_NEAREST)

                # Overlay mask warna cyan-hijau
                colored_mask = np.zeros_like(frame_out)
                colored_mask[:, :, 0] = mask_resized * 255
                colored_mask[:, :, 1] = mask_resized * 150
                frame_out = cv2.addWeighted(frame_out, 1.0, colored_mask, 0.5, 0)

                contours, _ = cv2.findContours(mask_resized, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
                if not contours:
                    continue

                contour = max(contours, key=cv2.contourArea)
                panjang_cm, berat_gram, box = compute_measurements(contour, mask_resized, model_length, model_weight)

                cv2.drawContours(frame_out, [box], 0, (255, 255, 0), 2)
                x, y = box[0]
                cv2.putText(frame_out, f"{panjang_cm:.1f} cm | {berat_gram:.1f} g",
                            (int(x), max(15, int(y) - 8)), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (255, 255, 255), 1)

                M = cv2.moments(contour)
                if M["m00"] != 0:
                    centroid = (int(M["m10"] / M["m00"]), int(M["m01"] / M["m00"]))
                    centroids.append(centroid)
                    object_data.append({"centroid": centroid, "panjang": panjang_cm, "berat": berat_gram})

        objects = tracker.update(centroids)
        frame_objects = []

        for object_id, centroid in objects.items():
            if object_id not in track_color:
                track_color[object_id] = (random.randint(80, 255), random.randint(80, 255), random.randint(80, 255))
            if object_id not in track_history:
                track_history[object_id] = deque(maxlen=50)

            track_history[object_id].append(centroid)
            pts = list(track_history[object_id])
            for j in range(1, len(pts)):
                cv2.line(frame_out, pts[j - 1], pts[j], track_color[object_id], 2)
            cv2.circle(frame_out, centroid, 4, track_color[object_id], -1)

            closest = min(object_data, key=lambda o: np.linalg.norm(np.array(o["centroid"]) - np.array(centroid)), default=None)
            if closest:
                movement = np.linalg.norm(np.array(prev_positions[object_id]) - np.array(centroid)) if object_id in prev_positions else 0.0
                prev_positions[object_id] = centroid
                frame_objects.append({
                    "object_id": object_id,
                    "panjang_cm": round(closest["panjang"], 2),
                    "berat_gram": round(closest["berat"], 2),
                    "movement_px": round(movement, 2),
                })

        state_udang["detected_count"] = len(frame_objects)
        if frame_objects:
            state_udang["live_panjang_cm"] = round(sum(o["panjang_cm"] for o in frame_objects) / len(frame_objects), 2)
            state_udang["live_berat_gram"] = round(sum(o["berat_gram"] for o in frame_objects) / len(frame_objects), 2)

        # Logika Sampling 10 Detik (seperti tombol P di main-all.py)
        if state_udang["recording"]:
            state_udang["fps_list"].append(fps)
            for obj in frame_objects:
                state_udang["csv_data"].append({"frame": frame_id, **obj})
            frame_id += 1

            elapsed = time.time() - state_udang["record_start"]
            state_udang["record_progress"] = min(100, int((elapsed / RECORD_DURATION) * 100))

            if elapsed >= RECORD_DURATION:
                state_udang["recording"] = False
                state_udang["record_status"] = "Sampling Selesai"
                df = pd.DataFrame(state_udang["csv_data"])
                if not df.empty:
                    avg_fps = sum(state_udang["fps_list"]) / max(1, len(state_udang["fps_list"]))
                    summary = []
                    for oid, grp in df.groupby("object_id"):
                        spd = grp["movement_px"].sum() / (len(grp) / avg_fps) if avg_fps > 0 else 0.0
                        summary.append({
                            "panjang": grp["panjang_cm"].mean(),
                            "berat": grp["berat_gram"].mean(),
                            "speed": spd,
                        })
                    df_sum = pd.DataFrame(summary)
                    state_udang["avg_panjang_cm"] = round(df_sum["panjang"].mean(), 2)
                    state_udang["avg_berat_gram"] = round(df_sum["berat"].mean(), 2)
                    state_udang["avg_movement_px_per_s"] = round(df_sum["speed"].mean(), 2)

                    ts = time.strftime("%d%m%Y-%H%M")
                    df.to_csv(os.path.join(OUTPUT_DIR, f"{ts}_data.csv"), index=False)

        cv2.putText(frame_out, f"FPS: {fps:.1f} | Udang: {len(frame_objects)}", (10, 24),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 170), 2)

        frame_display = cv2.resize(frame_out, (640, 360))
        _, jpeg = cv2.imencode(".jpg", frame_display)
        with frame_lock:
            latest_jpeg = jpeg.tobytes()


# ============================================================
# EVALUASI GABUNGAN & ENDPOINT API
# ============================================================
def evaluasi_tambak():
    tds = state_air["tds"]["value"]
    ph  = state_air["ph"]["value"]
    do  = state_air["do"]["value"]
    ec  = state_air["ec"]["value"]

    if all(s["last_seen"] == 0 for s in state_air.values()):
        return "Menunggu Data dari 4 Node Sensor Air...", "neutral"
    if (do > 0 and do < 3.0) or (ph > 0 and (ph < 6.5 or ph > 9.0)) or tds > 3500 or ec > 6.0:
        return "BAHAYA — Kualitas Air Kritis (Risiko Udang Stres)", "danger"
    if (7.5 <= ph <= 8.5) and (do >= 4.0) and (1000 <= tds <= 2500) and (1.5 <= ec <= 4.0):
        return "OPTIMAL — Kualitas Air & Lingkungan Ideal untuk Udang", "optimal"
    return "WASPADA — Sebagian Parameter Air di Luar Rentang Ideal", "warning"


@app.route("/update", methods=["POST"])
def terima_node():
    body = request.get_json()
    if body and "sensor" in body and "value" in body:
        nama = str(body["sensor"]).lower().strip()
        if nama in state_air:
            state_air[nama]["value"] = round(float(body["value"]), 2)
            state_air[nama]["last_seen"] = time.time()
            print(f"[{time.strftime('%H:%M:%S')}] 📥 {nama.upper()}: {state_air[nama]['value']} {state_air[nama]['unit']}")
            return jsonify({"status": "ok"}), 200
    return jsonify({"status": "invalid"}), 400


@app.route("/api/record", methods=["POST"])
def mulai_sampling():
    if not state_udang["recording"]:
        state_udang["recording"] = True
        state_udang["record_start"] = time.time()
        state_udang["record_progress"] = 0
        state_udang["record_status"] = "Sedang Sampling (10d)..."
        state_udang["csv_data"] = []
        state_udang["fps_list"] = []
    return jsonify({"status": "started"}), 200


@app.route("/api/status", methods=["GET"])
def api_status():
    now = time.time()
    status_text, status_level = evaluasi_tambak()
    sensors = {}
    for k, v in state_air.items():
        sensors[k] = {
            "value": v["value"],
            "unit": v["unit"],
            "online": (now - v["last_seen"]) < 10 if v["last_seen"] > 0 else False,
        }
    return jsonify({
        "sensors": sensors,
        "estimasi": status_text,
        "level": status_level,
        "udang": {
            "camera_online": state_udang["camera_online"],
            "fps": state_udang["fps"],
            "detected_count": state_udang["detected_count"],
            "live_panjang_cm": state_udang["live_panjang_cm"],
            "live_berat_gram": state_udang["live_berat_gram"],
            "recording": state_udang["recording"],
            "record_progress": state_udang["record_progress"],
            "record_status": state_udang["record_status"],
            "avg_panjang_cm": state_udang["avg_panjang_cm"],
            "avg_berat_gram": state_udang["avg_berat_gram"],
            "avg_movement_px_per_s": state_udang["avg_movement_px_per_s"],
        },
        "server_time": time.strftime("%H:%M:%S"),
    }), 200


@app.route("/video_feed")
def video_feed():
    def generate():
        while True:
            with frame_lock:
                frame_bytes = latest_jpeg
            if frame_bytes is not None:
                yield (b"--frame\r\n"
                       b"Content-Type: image/jpeg\r\n\r\n" + frame_bytes + b"\r\n")
            time.sleep(0.05)

    return Response(generate(), mimetype="multipart/x-mixed-replace; boundary=frame")


# ============================================================
# WEB DASHBOARD GABUNGAN (KAMERA UDANG + 4 SENSOR AIR)
# ============================================================
HTML_DASHBOARD = """
<!DOCTYPE html>
<html lang="id">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>Shrimpie IoT & Vision Dashboard</title>
  <style>
    body { font-family: 'Segoe UI', sans-serif; background: #0f172a; color: #f8fafc; margin: 0; padding: 20px; }
    .container { max-width: 1180px; margin: auto; }
    .header { display: flex; justify-content: space-between; align-items: center; margin-bottom: 16px; }
    h1 { margin: 0; color: #38bdf8; font-size: 24px; }
    .sub { color: #94a3b8; font-size: 13px; margin-top: 4px; }
    .banner { padding: 14px 20px; border-radius: 10px; font-weight: bold; font-size: 16px; margin-bottom: 20px; background: #1e293b; border-left: 6px solid #64748b; }
    .banner.optimal { border-color: #22c55e; color: #4ade80; }
    .banner.warning { border-color: #eab308; color: #facc15; }
    .banner.danger  { border-color: #ef4444; color: #f87171; }
    .main-layout { display: grid; grid-template-columns: 1.4fr 1fr; gap: 20px; }
    @media (max-width: 900px) { .main-layout { grid-template-columns: 1fr; } }
    .panel { background: #1e293b; padding: 18px; border-radius: 14px; box-shadow: 0 4px 12px rgba(0,0,0,0.3); }
    .panel-title { font-size: 16px; font-weight: bold; color: #e2e8f0; margin-bottom: 14px; display: flex; justify-content: space-between; align-items: center; }
    .video-box { width: 100%; border-radius: 10px; overflow: hidden; background: #020617; border: 1px solid #334155; }
    .video-box img { width: 100%; display: block; }
    .shrimp-stats { display: grid; grid-template-columns: repeat(3, 1fr); gap: 10px; margin-top: 14px; }
    .stat-mini { background: #0f172a; padding: 12px; border-radius: 10px; text-align: center; }
    .stat-mini .lbl { font-size: 12px; color: #94a3b8; }
    .stat-mini .num { font-size: 20px; font-weight: bold; color: #38bdf8; margin-top: 4px; }
    .btn { background: #0284c7; color: white; border: none; padding: 8px 14px; border-radius: 8px; font-weight: 600; cursor: pointer; font-size: 13px; }
    .btn:hover { background: #0369a1; }
    .btn:disabled { background: #475569; cursor: not-allowed; }
    .sensor-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }
    .sensor-card { background: #0f172a; padding: 16px; border-radius: 12px; border: 1px solid #334155; }
    .card-top { display: flex; justify-content: space-between; align-items: center; margin-bottom: 8px; }
    .s-name { font-size: 13px; font-weight: 600; color: #94a3b8; }
    .badge { font-size: 11px; padding: 2px 8px; border-radius: 99px; background: #334155; color: #cbd5e1; }
    .badge.on { background: #14532d; color: #4ade80; }
    .s-val { font-size: 28px; font-weight: bold; color: #ffffff; }
    .s-unit { font-size: 13px; color: #38bdf8; margin-left: 4px; }
  </style>
</head>
<body>
  <div class="container">
    <div class="header">
      <div>
        <h1>Shrimpie AI & Water Quality Dashboard</h1>
        <div class="sub">Integrasi Computer Vision Udang + 4 Node Sensor Air Nirkabel • Server: <span id="clock">-</span></div>
      </div>
    </div>

    <div id="status-banner" class="banner">Menunggu koneksi dari 4 Node Sensor...</div>

    <div class="main-layout">
      <!-- PANEL KIRI: KAMERA DETEKSI UDANG -->
      <div class="panel">
        <div class="panel-title">
          <span>🎥 Live Deteksi Udang (<span id="rec-status">Siap Sampling</span>)</span>
          <button id="btn-record" class="btn" onclick="mulaiSampling()">⏺ Sampling 10 Detik</button>
        </div>
        <div class="video-box">
          <img src="/video_feed" alt="Live Shrimp Detection">
        </div>
        <div class="shrimp-stats">
          <div class="stat-mini">
            <div class="lbl">Rata-rata Panjang</div>
            <div class="num"><span id="u-panjang">0.0</span> cm</div>
          </div>
          <div class="stat-mini">
            <div class="lbl">Rata-rata Berat</div>
            <div class="num"><span id="u-berat">0.0</span> g</div>
          </div>
          <div class="stat-mini">
            <div class="lbl">Kecepatan Gerak</div>
            <div class="num"><span id="u-gerak">0.0</span> px/s</div>
          </div>
        </div>
      </div>

      <!-- PANEL KANAN: 4 NODE SENSOR AIR -->
      <div class="panel">
        <div class="panel-title">
          <span>💧 Parameter Kualitas Air (4 Laptop Node)</span>
        </div>
        <div class="sensor-grid">
          <div class="sensor-card">
            <div class="card-top"><span class="s-name">NODE 1 • TDS</span><span id="badge-tds" class="badge">Offline</span></div>
            <div><span id="val-tds" class="s-val">0.0</span><span class="s-unit">ppm</span></div>
          </div>
          <div class="sensor-card">
            <div class="card-top"><span class="s-name">NODE 2 • pH</span><span id="badge-ph" class="badge">Offline</span></div>
            <div><span id="val-ph" class="s-val">0.00</span><span class="s-unit">pH</span></div>
          </div>
          <div class="sensor-card">
            <div class="card-top"><span class="s-name">NODE 3 • DO</span><span id="badge-do" class="badge">Offline</span></div>
            <div><span id="val-do" class="s-val">0.00</span><span class="s-unit">mg/L</span></div>
          </div>
          <div class="sensor-card">
            <div class="card-top"><span class="s-name">NODE 4 • EC</span><span id="badge-ec" class="badge">Offline</span></div>
            <div><span id="val-ec" class="s-val">0.00</span><span class="s-unit">ms/cm</span></div>
          </div>
        </div>
      </div>
    </div>
  </div>

  <script>
    async function mulaiSampling() {
      await fetch('/api/record', { method: 'POST' });
    }

    async function refreshData() {
      try {
        const res = await fetch('/api/status');
        const data = await res.json();
        document.getElementById('clock').innerText = data.server_time;

        const banner = document.getElementById('status-banner');
        banner.innerText = 'Status Tambak: ' + data.estimasi;
        banner.className = 'banner ' + data.level;

        // Update 4 sensor air
        for (const key of ['tds', 'ph', 'do', 'ec']) {
          const s = data.sensors[key];
          document.getElementById('val-' + key).innerText = s.value;
          const badge = document.getElementById('badge-' + key);
          badge.innerText = s.online ? 'Online' : 'Offline';
          badge.className = s.online ? 'badge on' : 'badge';
        }

        // Update data udang
        const u = data.udang;
        document.getElementById('rec-status').innerText = u.recording
          ? `Sampling ${u.record_progress}%`
          : `${u.record_status} (${u.detected_count} terdeteksi)`;
        document.getElementById('btn-record').disabled = u.recording;

        // Tampilkan hasil sampling jika sudah ada, atau nilai live saat terdeteksi
        const pVal = u.avg_panjang_cm > 0 ? u.avg_panjang_cm : u.live_panjang_cm;
        const bVal = u.avg_berat_gram > 0 ? u.avg_berat_gram : u.live_berat_gram;
        document.getElementById('u-panjang').innerText = pVal;
        document.getElementById('u-berat').innerText = bVal;
        document.getElementById('u-gerak').innerText = u.avg_movement_px_per_s;
      } catch (e) { console.error(e); }
    }
    setInterval(refreshData, 1000);
    refreshData();
  </script>
</body>
</html>
"""


@app.route("/")
def index():
    return render_template_string(HTML_DASHBOARD)


if __name__ == "__main__":
    with frame_lock:
        latest_jpeg = create_placeholder_frame("Memuat Kamera & Model YOLO...")
    threading.Thread(target=camera_worker, daemon=True).start()
    print("🚀 Shrimpie Web Dashboard (Kamera + 4 Node Air) aktif di http://localhost:5000")
    app.run(host="0.0.0.0", port=5000, debug=False, threaded=True)