import os
import time
import random
import threading

import base64
from collections import deque

import cv2
import joblib
import numpy as np
import pandas as pd
from flask import Flask, Response, jsonify, request, send_from_directory
from ultralytics import YOLO

from centroid_tracker import CentroidTracker

app = Flask(__name__, static_folder=".")

# ============================================================
# KONFIGURASI KAMERA & MODEL YOLO
# ============================================================
CAMERA_SOURCE        = 0  # Ganti ke "udang.mp4" jika pakai video rekaman
YOLO_MODEL_PATH      = "model/best.pt"
LENGTH_MODEL_PATH    = "model/Newmodel_panjang.pkl"
WEIGHT_MODEL_PATH    = "model/Newmodel_berat.pkl"
CONFIDENCE_THRESHOLD = 0.80

# ============================================================
# STATE DATA 4 NODE SENSOR AIR & KAMERA UDANG
# ============================================================
state_air = {
    "tds": {"value": 0.0, "unit": "ppm",   "last_seen": 0},
    "ph":  {"value": 0.0, "unit": "",      "last_seen": 0},
    "do":  {"value": 0.0, "unit": "mg/L",  "last_seen": 0},
    "ec":  {"value": 0.0, "unit": "mS/cm", "last_seen": 0},
}

state_udang = {
    "camera_online": False,
    "model_name": "YOLOv8",
    "fps": 0.0,
    "detected_count": 0,
    "avg_panjang_cm": 0.0,
    "avg_berat_gram": 0.0,
    "avg_movement_px_per_s": 0.0,
}

latest_jpeg = None
frame_lock = threading.Lock()


# Izinkan akses CORS dari file HTML lokal maupun browser lain tanpa perlu flask_cors
@app.after_request
def add_cors_headers(response):
    response.headers["Access-Control-Allow-Origin"] = "*"
    response.headers["Access-Control-Allow-Headers"] = "Content-Type, Authorization"
    response.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
    return response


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


def camera_worker():
    global latest_jpeg
    yolo_model = YOLO(YOLO_MODEL_PATH)
    model_length = joblib.load(LENGTH_MODEL_PATH)
    model_weight = joblib.load(WEIGHT_MODEL_PATH)

    tracker = CentroidTracker()
    track_history = {}
    track_color = {}
    prev_positions = {}

    cap = cv2.VideoCapture(CAMERA_SOURCE)
    if not cap.isOpened():
        print("⚠️ Kamera tidak tersedia.")
        return

    state_udang["camera_online"] = True
    prev_time = time.time()

    while True:
        ret, frame = cap.read()
        if not ret:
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
                if float(result.boxes.conf[i]) < CONFIDENCE_THRESHOLD:
                    continue
                mask_np = mask.cpu().numpy().astype(np.uint8)
                h_scaled = int(frame.shape[0] * scale)
                w_scaled = int(frame.shape[1] * scale)
                mask_cropped = mask_np[y_offset:y_offset + h_scaled, x_offset:x_offset + w_scaled]
                mask_resized = cv2.resize(mask_cropped, (frame.shape[1], frame.shape[0]), interpolation=cv2.INTER_NEAREST)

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

            closest = min(object_data, key=lambda o: np.linalg.norm(np.array(o["centroid"]) - np.array(centroid)), default=None)
            if closest:
                mov = np.linalg.norm(np.array(prev_positions[object_id]) - np.array(centroid)) if object_id in prev_positions else 0.0
                prev_positions[object_id] = centroid
                frame_objects.append({"panjang": closest["panjang"], "berat": closest["berat"], "speed": mov * fps})

        state_udang["detected_count"] = len(frame_objects)
        if frame_objects:
            state_udang["avg_panjang_cm"] = round(sum(o["panjang"] for o in frame_objects) / len(frame_objects), 2)
            state_udang["avg_berat_gram"] = round(sum(o["berat"] for o in frame_objects) / len(frame_objects), 2)
            state_udang["avg_movement_px_per_s"] = round(sum(o["speed"] for o in frame_objects) / len(frame_objects), 2)

        _, jpeg = cv2.imencode(".jpg", cv2.resize(frame_out, (640, 360)))
        with frame_lock:
            latest_jpeg = jpeg.tobytes()


# ============================================================
# ENDPOINT PENERIMA 4 NODE SENSOR AIR (POST)
# ============================================================
@app.route("/update", methods=["POST"])
def terima_node():
    body = request.get_json(silent=True)
    if body and "sensor" in body and "value" in body:
        nama = str(body["sensor"]).lower().strip()
        if nama in state_air:
            state_air[nama]["value"] = round(float(body["value"]), 2)
            state_air[nama]["last_seen"] = time.time()
            print(f"[{time.strftime('%H:%M:%S')}] 📥 Node {nama.upper()}: {state_air[nama]['value']}")
            return jsonify({"status": "ok"}), 200
    return jsonify({"status": "invalid"}), 400


# ============================================================
# ENDPOINT DATA & VIDEO STREAM UNTUK TAMBAKPINTAR WEB
# ============================================================
@app.route("/video_feed")
@app.route("/stream.mjpg")
def video_feed():
    def generate():
        while True:
            with frame_lock:
                fb = latest_jpeg
            if fb is not None:
                yield (b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + fb + b"\r\n")
            time.sleep(0.05)
    return Response(generate(), mimetype="multipart/x-mixed-replace; boundary=frame")


@app.route("/frame.jpg")
def frame_jpg():
    with frame_lock:
        fb = latest_jpeg
    if fb is None:
        return Response(status=503)
    resp = Response(fb, mimetype="image/jpeg")
    resp.headers["Cache-Control"] = "no-store"
    return resp


@app.route("/telemetry")
def telemetry():
    return jsonify({
        "connected": state_udang["camera_online"],
        "model_name": state_udang["model_name"],
        "camera_busy": False,
        "recording": False,
        "record_elapsed": 0.0,
        "total": state_udang["detected_count"],
        "panjang": state_udang["avg_panjang_cm"],
        "berat": state_udang["avg_berat_gram"],
        "gerak": state_udang["avg_movement_px_per_s"],
        "fps": state_udang["fps"],
        "avg_fps": state_udang["fps"],
        "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
    }), 200


@app.route("/api/status", methods=["GET"])
@app.route("/api/sensors", methods=["GET"])
@app.route("/status", methods=["GET"])
def api_status():
    now = time.time()
    sensors = {
        k: {
            "value": v["value"],
            "unit": v["unit"],
            "online": (now - v["last_seen"]) < 10 if v["last_seen"] > 0 else False,
        }
        for k, v in state_air.items()
    }
    return jsonify({
        "status": "online",
        "yolo_active": state_udang["camera_online"],
        "tds": state_air["tds"]["value"],
        "ph": state_air["ph"]["value"],
        "do": state_air["do"]["value"],
        "ec": state_air["ec"]["value"],
        "sensors": sensors,
        "total_detected": state_udang["detected_count"],
        "avg_length_cm": state_udang["avg_panjang_cm"],
        "avg_weight_g": state_udang["avg_berat_gram"],
        "activity_px_s": state_udang["avg_movement_px_per_s"],
        "fps": state_udang["fps"],
        "udang": state_udang,
    }), 200


# Melayani file frontend tambakPINTAR langsung dari folder ini
@app.route("/")
def serve_dashboard():
    return send_from_directory(".", "tambakpintar_dashboard_2.html")


@app.route("/<path:filename>")
def serve_static_files(filename):
    return send_from_directory(".", filename)


@app.route("/update_udang", methods=["POST"])
def terima_udang():
    global latest_jpeg
    body = request.get_json(silent=True)
    if not body:
        return jsonify({"status": "invalid"}), 400

    state_udang["camera_online"] = True
    state_udang["model_name"] = str(body.get("model_name", state_udang["model_name"]))
    state_udang["fps"] = float(body.get("fps", 0.0))
    state_udang["detected_count"] = int(body.get("total", 0))
    state_udang["avg_panjang_cm"] = float(body.get("panjang", 0.0))
    state_udang["avg_berat_gram"] = float(body.get("berat", 0.0))
    state_udang["avg_movement_px_per_s"] = float(body.get("gerak", 0.0))

    frame_b64 = body.get("frame_b64")
    if frame_b64:
        with frame_lock:
            latest_jpeg = base64.b64decode(frame_b64)

    return jsonify({"status": "ok"}), 200

# ==========================================
# TAMBAKPINTAR - MULTI NODE TELEMETRY
# ==========================================

from flask import request, jsonify
from threading import Lock
import time
import math

node_sensor_data = {}
node_sensor_lock = Lock()


@app.route("/update_sensor", methods=["POST"])
def update_sensor_node():

    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify({
            "status": "error",
            "message": "Invalid JSON"
        }), 400

    node_id = data.get("node_id")

    if node_id != "NODE_02":
        return jsonify({
            "status": "error",
            "message": "Invalid node ID"
        }), 400

    try:

        values = {
            "ph": float(data["ph"]),
            "tds": float(data["tds"]),
            "do": float(data["do"]),
            "ec": float(data["ec"])
        }

        limits = {
            "ph": 14,
            "tds": 40000,
            "do": 20,
            "ec": 60000
        }

        for key, value in values.items():

            if not math.isfinite(value):
                raise ValueError(key)

            if not 0 <= value <= limits[key]:
                raise ValueError(key)

        sensor_data = {
            "node_id": node_id,
            "pond_id": "TAMBAK_02",

            **values,

            "data_mode": "simulated",
            "last_seen": time.time()
        }

    except (KeyError, ValueError, TypeError, OverflowError):

        return jsonify({
            "status": "error",
            "message": "Invalid sensor values"
        }), 400

    with node_sensor_lock:

        node_sensor_data[node_id] = sensor_data

    print(
        f"[{node_id}] "
        f"pH={sensor_data['ph']} | "
        f"TDS={sensor_data['tds']} | "
        f"DO={sensor_data['do']} | "
        f"EC={sensor_data['ec']}"
    )

    return jsonify({
        "status": "success",
        "node_id": node_id
    }), 200


@app.route("/telemetry/<node_id>", methods=["GET"])
def get_node_telemetry(node_id):

    with node_sensor_lock:

        data = node_sensor_data.get(node_id)

        if data is not None:
            data = data.copy()

    if data is None:

        return jsonify({
            "node_id": node_id,
            "online": False,
            "ph": None,
            "tds": None,
            "do": None,
            "ec": None
        })

    age = time.time() - data["last_seen"]

    data["online"] = age < 5

    data["age_seconds"] = round(age, 2)

    return jsonify(data)
    
if __name__ == "__main__":

    app.run(
        host="0.0.0.0",
        port=5050,
        threaded=True,
        debug=False
    )