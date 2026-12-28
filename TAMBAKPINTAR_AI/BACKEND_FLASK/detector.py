import base64
import json
import os
import threading
import time
import urllib.request
from collections import deque
from datetime import datetime

import cv2
import joblib
import numpy as np
import pandas as pd
import torch
from ultralytics import YOLO



HAS_CUDA = torch.cuda.is_available()
DEVICE = "cuda" if HAS_CUDA else "cpu"
if not HAS_CUDA:
    torch.set_num_threads(4)

KOORDINATOR_URL = "http://127.0.0.1:5050/update_udang"
SCALE_FACTOR = 1.9
DEFAULT_CONF_THRESHOLD = 0.45

# Sumber default: "udang.mp4" untuk video loop, atau 0 untuk webcam
DEFAULT_REALTIME_SOURCE = "udang.mp4"

# True = munculkan jendela kontrol OpenCV interaktif di layar laptop
SHOW_DESKTOP_WINDOW = True
WINDOW_NAME = "Shrimpie AI Control [L: Lite | M: Model | P: Rec 10s | +/-: Zoom | H: HUD | Q: Hide]"

# Model awal: True = RF-DETR (weight.pt), False = YOLOv8 (best.pt)
DEFAULT_USE_RFDETR = True

RECORD_DURATION_SEC = 10.0
OUTPUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "hasil_test")


def resolve_model_path(rel_path: str) -> str:
    base_dir = os.path.dirname(os.path.abspath(__file__))
    candidates = [
        os.path.join(base_dir, rel_path),
        os.path.join(base_dir, "..", rel_path),
        os.path.join(base_dir, "..", "..", rel_path),
        rel_path,
    ]
    for path in candidates:
        norm = os.path.normpath(path)
        if os.path.exists(norm):
            return norm
    raise FileNotFoundError(f"Model tidak ditemukan: {rel_path}")


def resolve_video_source(source):
    if isinstance(source, int):
        return source
    base_dir = os.path.dirname(os.path.abspath(__file__))
    candidates = [
        source,
        os.path.join(base_dir, source),
        os.path.join(base_dir, "..", source),
        os.path.join(base_dir, "..", "..", source),
    ]
    for path in candidates:
        norm = os.path.normpath(path)
        if os.path.exists(norm):
            return norm
    raise FileNotFoundError(f"File video tidak ditemukan: {source}")


# Load model regresi biometrik
model_length = joblib.load(resolve_model_path("model/Newmodel_panjang.pkl"))
model_weight = joblib.load(resolve_model_path("model/Newmodel_berat.pkl"))

# Load YOLOv8 dan RF-DETR secara lazy/siap pakai agar bisa switch langsung tanpa restart
yolo_model = None
rfdetr_model = None


def get_yolo_model():
    global yolo_model
    if yolo_model is None:
        yolo_path = resolve_model_path("model/best.pt")
        print(f"[INFO] Memuat YOLOv8 dari: {yolo_path}")
        yolo_model = YOLO(yolo_path)
    return yolo_model


def get_rfdetr_model():
    global rfdetr_model
    if rfdetr_model is None:
        from rfdetr import RFDETRSegPreview

        rfdetr_path = resolve_model_path("Model/weight.pt")
        print(f"[INFO] Memuat RF-DETR dari: {rfdetr_path}")
        rfdetr_model = RFDETRSegPreview(pretrain_weights=rfdetr_path)
        try:
            rfdetr_model.optimize_for_inference()
        except Exception:
            pass
    return rfdetr_model


# Preload model default saat startup
if DEFAULT_USE_RFDETR:
    get_rfdetr_model()
else:
    get_yolo_model()


class SimpleCentroidTracker:
    def __init__(self, max_disappeared: int = 15, max_distance: float = 95.0):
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


def push_to_bridge(total: int, panjang: float, berat: float, gerak: float, fps: float, frame=None, model_name: str = "YOLOv8"):
    frame_b64 = None
    if frame is not None:
        h, w = frame.shape[:2]
        if w > 854:
            scale = 854 / w
            frame = cv2.resize(frame, (854, int(h * scale)), interpolation=cv2.INTER_AREA)
        ok, buf = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), 60])
        if ok:
            frame_b64 = base64.b64encode(buf.tobytes()).decode("utf-8")

    payload = {
        "total": int(total),
        "panjang": round(float(panjang), 2),
        "berat": round(float(berat), 2),
        "gerak": round(float(gerak), 2),
        "fps": round(float(fps), 1),
        "model_name": model_name,
        "frame_b64": frame_b64,
    }
    try:
        req = urllib.request.Request(
            KOORDINATOR_URL,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        urllib.request.urlopen(req, timeout=0.35)
    except Exception:
        pass


def letterbox(image: np.ndarray, new_size: int = 416):
    h, w = image.shape[:2]
    scale = min(new_size / w, new_size / h)
    nw, nh = int(w * scale), int(h * scale)
    resized = cv2.resize(image, (nw, nh))
    canvas = np.ones((new_size, new_size, 3), dtype=np.uint8) * 255
    x_off = (new_size - nw) // 2
    y_off = (new_size - nh) // 2
    canvas[y_off:y_off + nh, x_off:x_off + nw] = resized
    return canvas, scale, x_off, y_off


def apply_digital_zoom(frame: np.ndarray, zoom_factor: float) -> np.ndarray:
    if zoom_factor <= 1.0:
        return frame
    h, w = frame.shape[:2]
    nw = int(w / zoom_factor)
    nh = int(h / zoom_factor)
    x1 = (w - nw) // 2
    y1 = (h - nh) // 2
    cropped = frame[y1:y1 + nh, x1:x1 + nw]
    return cv2.resize(cropped, (w, h), interpolation=cv2.INTER_LINEAR)


def apply_sharpen(frame: np.ndarray) -> np.ndarray:
    blurred = cv2.GaussianBlur(frame, (0, 0), sigmaX=2.0)
    return cv2.addWeighted(frame, 1.45, blurred, -0.45, 0)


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


def _extract_full_masks(frame: np.ndarray, use_rfdetr: bool, conf_thresh: float, lite_mode: bool) -> list:
    masks_out = []
    orig_h, orig_w = frame.shape[:2]

    if use_rfdetr:
        model = get_rfdetr_model()
        max_w = 416 if lite_mode else 640
        if orig_w > max_w:
            scale = max_w / orig_w
            small = cv2.resize(frame, (max_w, int(orig_h * scale)), interpolation=cv2.INTER_AREA)
        else:
            small = frame

        rgb = cv2.cvtColor(small, cv2.COLOR_BGR2RGB)
        with torch.inference_mode():
            detections = model.predict(rgb, threshold=conf_thresh)

        if getattr(detections, "mask", None) is not None and len(detections.mask) > 0:
            for m in detections.mask:
                mask_bin = m.astype(np.uint8)
                if mask_bin.shape[:2] != (orig_h, orig_w):
                    mask_bin = cv2.resize(mask_bin, (orig_w, orig_h), interpolation=cv2.INTER_NEAREST)
                masks_out.append(mask_bin)
        return masks_out

    model = get_yolo_model()
    imgsz = 416 if lite_mode else 640
    img_input, scale, x_off, y_off = letterbox(frame, imgsz)
    result = model(img_input, imgsz=imgsz, verbose=False)[0]
    if result.masks is not None:
        h_scaled = int(orig_h * scale)
        w_scaled = int(orig_w * scale)
        for i, mask in enumerate(result.masks.data):
            conf = float(result.boxes.conf[i])
            if conf < conf_thresh:
                continue
            mask_np = mask.cpu().numpy().astype(np.uint8)
            mask_crop = mask_np[y_off:y_off + h_scaled, x_off:x_off + w_scaled]
            mask_res = cv2.resize(mask_crop, (orig_w, orig_h), interpolation=cv2.INTER_NEAREST)
            masks_out.append(mask_res)

    return masks_out


def draw_hud_panel(
    frame, total_udang, avg_panjang, avg_berat, avg_gerak,
    fps, avg_fps, source_label, use_rfdetr, zoom_level,
    sharpen_on, show_full_hud, is_recording, record_elapsed,
    status_banner, conf_thresh, lite_mode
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
    cv2.rectangle(overlay, (12, 70), (395, 252), (15, 23, 42), -1)
    cv2.addWeighted(overlay, 0.80, frame, 0.20, 0, frame)
    cv2.rectangle(frame, (12, 70), (395, 252), (56, 189, 248), 1)

    model_str = "RF-DETR (weight.pt)" if use_rfdetr else "YOLOv8 (best.pt)"
    mode_str = "RINGAN" if lite_mode else "TINGGI"
    lines = [
        (f"Src: {source_label} | {model_str}", (56, 189, 248), 0.44),
        (f"Mode: {mode_str} | Zoom: {zoom_level:.1f}x | Conf: {int(conf_thresh * 100)}%", (148, 163, 184), 0.44),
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
        "[L] Ringan  [M] Model  [P] Rekam 10s  [S] Foto  [+/-] Zoom  [T] Tajam  [O] Overlay  [H] HUD",
        (10, h - 9),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.38,
        (203, 213, 225),
        1,
        cv2.LINE_AA,
    )


class RealtimeStreamWorker:
    def __init__(self):
        self.lock = threading.Lock()
        self.running = False
        self.source = DEFAULT_REALTIME_SOURCE
        self.thread = None

        # State kontrol yang bisa diubah lewat keyboard OpenCV maupun HTTP API /control
        self.controls = {
            "use_rfdetr": DEFAULT_USE_RFDETR,
            "lite_mode": True,
            "zoom_level": 1.0,
            "conf_threshold": DEFAULT_CONF_THRESHOLD,
            "sharpen_on": False,
            "show_overlay": True,
            "show_hud": True,
            "show_window": SHOW_DESKTOP_WINDOW,
            "trigger_record": False,
            "trigger_snapshot": False,
        }
        self.latest_metrics = {
            "total": 0,
            "panjang": 0.0,
            "berat": 0.0,
            "gerak": 0.0,
            "fps": 0.0,
            "avg_fps": 0.0,
            "recording": False,
            "record_elapsed": 0.0,
        }

    def update_controls(self, **kwargs):
        with self.lock:
            for k, v in kwargs.items():
                if k in self.controls and v is not None:
                    self.controls[k] = v
            return dict(self.controls)

    def start(self, source=None):
        if source is not None:
            self.source = source
        if self.running:
            return
        self.running = True
        self.thread = threading.Thread(target=self._run_loop, daemon=True)
        self.thread.start()

    def stop(self):
        self.running = False

    def switch_source(self, new_source):
        self.stop()
        time.sleep(0.25)
        self.start(new_source)

    def _run_loop(self):
        os.makedirs(OUTPUT_DIR, exist_ok=True)
        try:
            resolved_src = resolve_video_source(self.source)
        except FileNotFoundError as err:
            print(f"[ERROR] {err}")
            self.running = False
            return

        cap = cv2.VideoCapture(resolved_src)
        if not cap.isOpened():
            print(f"[ERROR] Gagal membuka sumber real-time: {resolved_src}")
            self.running = False
            return

        source_label = os.path.basename(resolved_src) if isinstance(resolved_src, str) else f"Cam #{resolved_src}"
        print(f"[INFO] Stream & Kontrol Real-Time aktif ({source_label}) -> {KOORDINATOR_URL}")

        tracker = SimpleCentroidTracker()
        track_history = {}
        prev_positions = {}
        fps_history = deque(maxlen=40)

        cached_masks = []
        frame_idx = 0
        smooth_p, smooth_b, smooth_g = 0.0, 0.0, 0.0
        alpha = 0.25
        prev_time = time.time()
        last_push_time = 0.0

        is_recording = False
        record_start_time = 0.0
        video_writer = None
        record_metrics_log = []
        record_video_path = ""
        record_csv_path = ""
        banner_text = "Kontrol Real-Time Siap — Tekan [L] Mode Ringan | [M] Ganti Model"
        banner_until = time.time() + 4.0
        window_created = False

        try:
            while self.running:
                ret, raw_frame = cap.read()
                if not ret or raw_frame is None:
                    if isinstance(resolved_src, str):
                        cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                        prev_positions.clear()
                        cached_masks.clear()
                        prev_time = time.time()
                        continue
                    time.sleep(0.05)
                    continue

                frame_idx += 1
                with self.lock:
                    cfg = dict(self.controls)
                    if self.controls["trigger_record"] and not is_recording:
                        self.controls["trigger_record"] = False
                        cfg["start_rec_now"] = True
                    if self.controls["trigger_snapshot"]:
                        self.controls["trigger_snapshot"] = False
                        cfg["snap_now"] = True

                frame = apply_digital_zoom(raw_frame, cfg["zoom_level"])
                if cfg["sharpen_on"]:
                    frame = apply_sharpen(frame)

                now = time.time()
                dt = max(1e-4, now - prev_time)
                fps = 1.0 / dt
                prev_time = now
                fps_history.append(fps)
                avg_fps = float(np.mean(fps_history))
                if HAS_CUDA:
                    skip_interval = 2 if cfg["lite_mode"] else 1
                elif cfg["use_rfdetr"]:
                    skip_interval = 3 if cfg["lite_mode"] else 2
                else:
                    skip_interval = 2 if cfg["lite_mode"] else 1

               
                if frame_idx % skip_interval == 1 or not cached_masks:
                    cached_masks = _extract_full_masks(
                        frame,
                        use_rfdetr=cfg["use_rfdetr"],
                        conf_thresh=cfg["conf_threshold"],
                        lite_mode=cfg["lite_mode"],
                    )

                frame_out = frame.copy()
                centroids = []
                detections = []

                if cached_masks:
                    combined_mask = np.zeros(frame.shape[:2], dtype=np.uint8)
                    for mask_res in cached_masks:
                        contours, _ = cv2.findContours(mask_res, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
                        if not contours:
                            continue

                        contour = max(contours, key=cv2.contourArea)
                        M = cv2.moments(contour)
                        if M["m00"] <= 0:
                            continue

                        cx = int(M["m10"] / M["m00"])
                        cy = int(M["m01"] / M["m00"])

                        area_px = int(np.sum(mask_res)) * (SCALE_FACTOR ** 2)
                        rect = cv2.minAreaRect(contour)
                        box = np.intp(cv2.boxPoints(rect))
                        panjang_px = max(np.linalg.norm(box[j] - box[(j + 1) % 4]) for j in range(4)) * SCALE_FACTOR

                        panjang_cm = max(0.0, float(model_length.predict(pd.DataFrame([[panjang_px]], columns=["panjang_px"]))[0]))
                        berat_gram = max(0.0, float(model_weight.predict(pd.DataFrame([[area_px]], columns=["area_px"]))[0]))

                        centroids.append((cx, cy))
                        detections.append({"centroid": (cx, cy), "panjang": panjang_cm, "berat": berat_gram})

                        if cfg["show_overlay"]:
                            combined_mask = np.maximum(combined_mask, mask_res)
                            box_color = (0, 255, 180) if cfg["use_rfdetr"] else (255, 220, 0)
                            rx, ry, rw, rh = cv2.boundingRect(contour)
                            cv2.rectangle(frame_out, (rx, ry), (rx + rw, ry + rh), box_color, 2)
                            cv2.putText(
                                frame_out,
                                f"{panjang_cm:.1f} cm | {berat_gram:.1f} g",
                                (rx, max(18, ry - 8)),
                                cv2.FONT_HERSHEY_SIMPLEX,
                                0.5,
                                (255, 255, 255),
                                1,
                                cv2.LINE_AA,
                            )

                    if cfg["show_overlay"] and np.any(combined_mask):
                        colored = np.zeros_like(frame_out)
                        if cfg["use_rfdetr"]:
                            colored[:, :, 1] = combined_mask * 255
                            colored[:, :, 2] = combined_mask * 160
                        else:
                            colored[:, :, 0] = combined_mask * 255
                            colored[:, :, 1] = combined_mask * 220
                        frame_out = cv2.addWeighted(frame_out, 1.0, colored, 0.45, 0)

                tracked_objects = tracker.update(centroids)
                panjang_list, berat_list, speed_list = [], [], []

                for obj_id, centroid in tracked_objects.items():
                    if obj_id not in track_history:
                        track_history[obj_id] = deque(maxlen=35)
                    track_history[obj_id].append(centroid)

                    if cfg["show_overlay"]:
                        pts = list(track_history[obj_id])
                        for j in range(1, len(pts)):
                            cv2.line(frame_out, pts[j - 1], pts[j], (203, 192, 255), 2)
                        cv2.circle(frame_out, centroid, 4, (203, 192, 255), -1)
                        cv2.putText(
                            frame_out,
                            f"ID {obj_id}",
                            (centroid[0] - 12, centroid[1] - 12),
                            cv2.FONT_HERSHEY_SIMPLEX,
                            0.46,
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
                        dist = np.linalg.norm(np.array(prev_positions[obj_id]) - np.array(centroid))
                        speed_px_s = float(dist / dt)
                    prev_positions[obj_id] = centroid
                    speed_list.append(speed_px_s)

                total_udang = len(tracked_objects)
                raw_p = float(np.mean(panjang_list)) if panjang_list else 0.0
                raw_b = float(np.mean(berat_list)) if berat_list else 0.0
                raw_g = float(np.mean(speed_list)) if speed_list else 0.0

                if total_udang > 0:
                    smooth_p = raw_p if smooth_p == 0.0 else (alpha * raw_p + (1 - alpha) * smooth_p)
                    smooth_b = raw_b if smooth_b == 0.0 else (alpha * raw_b + (1 - alpha) * smooth_b)
                    smooth_g = raw_g if smooth_g == 0.0 else (alpha * raw_g + (1 - alpha) * smooth_g)
                else:
                    smooth_p, smooth_b, smooth_g = 0.0, 0.0, 0.0

                # Mulai rekaman 10 detik jika diminta
                if cfg.get("start_rec_now") and not is_recording:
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
                    banner_text = "Merekam video deteksi 10 detik..."
                    banner_until = now + 2.0

                record_elapsed = 0.0
                if is_recording:
                    record_elapsed = now - record_start_time
                    record_metrics_log.append({
                        "total": total_udang,
                        "panjang": smooth_p,
                        "berat": smooth_b,
                        "gerak": smooth_g,
                    })
                    if video_writer is not None:
                        video_writer.write(frame_out)

                    if record_elapsed >= RECORD_DURATION_SEC:
                        is_recording = False
                        if video_writer is not None:
                            video_writer.release()
                            video_writer = None
                        save_recording_summary(record_metrics_log, record_video_path, record_csv_path)
                        banner_text = f"Rekaman 10s selesai: {os.path.basename(record_video_path)}"
                        banner_until = now + 3.5

                if cfg.get("snap_now"):
                    foto_path = os.path.join(OUTPUT_DIR, f"deteksi_{time.strftime('%Y%m%d_%H%M%S')}.jpg")
                    cv2.imwrite(foto_path, frame_out)
                    banner_text = f"Screenshot tersimpan: {os.path.basename(foto_path)}"
                    banner_until = now + 3.0
                    print(f"[SUKSES] Foto tersimpan: {foto_path}")

                with self.lock:
                    self.latest_metrics = {
                        "total": int(total_udang),
                        "panjang": round(smooth_p, 2),
                        "berat": round(smooth_b, 2),
                        "gerak": round(smooth_g, 2),
                        "fps": round(fps, 1),
                        "avg_fps": round(avg_fps, 2),
                        "recording": is_recording,
                        "record_elapsed": round(record_elapsed, 1),
                    }

                ## Kirim ke Koordinator Bridge (:5050)
                if now - last_push_time >= 0.08:
                    last_push_time = now
                    active_model_label = "RF-DETR" if cfg["use_rfdetr"] else "YOLOv8"
                    push_to_bridge(total_udang, smooth_p, smooth_b, smooth_g, fps, frame_out, model_name=active_model_label)

                # Tampilkan Jendela Kontrol Desktop OpenCV jika diaktifkan
                if cfg["show_window"]:
                    window_created = True
                    hud_frame = frame_out.copy()
                    active_banner = banner_text if now < banner_until else ""
                    draw_hud_panel(
                        hud_frame, total_udang, smooth_p, smooth_b, smooth_g,
                        fps, avg_fps, source_label, cfg["use_rfdetr"], cfg["zoom_level"],
                        cfg["sharpen_on"], cfg["show_hud"], is_recording, record_elapsed,
                        active_banner, cfg["conf_threshold"], cfg["lite_mode"],
                    )
                    cv2.imshow(WINDOW_NAME, hud_frame)
                    key = cv2.waitKey(1) & 0xFF

                    if key == ord("q"):
                        self.update_controls(show_window=False)
                        cv2.destroyAllWindows()
                        window_created = False
                    elif key == ord("p") and not is_recording:
                        self.update_controls(trigger_record=True)
                    elif key == ord("s"):
                        self.update_controls(trigger_snapshot=True)
                    elif key in (ord("+"), ord("=")):
                        new_z = min(3.0, round(cfg["zoom_level"] + 0.15, 2))
                        self.update_controls(zoom_level=new_z)
                    elif key in (ord("-"), ord("_")):
                        new_z = max(1.0, round(cfg["zoom_level"] - 0.15, 2))
                        self.update_controls(zoom_level=new_z)
                    elif key in (ord(","), ord("<")):
                        new_c = max(0.20, round(cfg["conf_threshold"] - 0.05, 2))
                        self.update_controls(conf_threshold=new_c)
                        banner_text = f"Ambang deteksi: {int(new_c * 100)}%"
                        banner_until = now + 2.0
                    elif key in (ord("."), ord(">")):
                        new_c = min(0.90, round(cfg["conf_threshold"] + 0.05, 2))
                        self.update_controls(conf_threshold=new_c)
                        banner_text = f"Ambang deteksi: {int(new_c * 100)}%"
                        banner_until = now + 2.0
                    elif key == ord("l"):
                        new_lite = not cfg["lite_mode"]
                        self.update_controls(lite_mode=new_lite)
                        banner_text = "Mode RINGAN aktif" if new_lite else "Mode TINGGI aktif"
                        banner_until = now + 2.5
                    elif key == ord("m"):
                        new_m = not cfg["use_rfdetr"]
                        cached_masks.clear()
                        self.update_controls(use_rfdetr=new_m)
                        banner_text = f"Ganti model: {'RF-DETR (weight.pt)' if new_m else 'YOLOv8 (best.pt)'}"
                        banner_until = now + 2.5
                    elif key == ord("t"):
                        self.update_controls(sharpen_on=not cfg["sharpen_on"])
                    elif key == ord("o"):
                        self.update_controls(show_overlay=not cfg["show_overlay"])
                    elif key == ord("h"):
                        self.update_controls(show_hud=not cfg["show_hud"])
                elif window_created:
                    cv2.destroyAllWindows()
                    window_created = False

        finally:
            if video_writer is not None:
                video_writer.release()
            if cap is not None:
                cap.release()
            if window_created:
                cv2.destroyAllWindows()
            print("[INFO] Stream real-time dihentikan.")


realtime_worker = RealtimeStreamWorker()


def process_frame(frame: np.ndarray, prev_centroids: list, dt: float = 0.05, imgsz: int = 416):
    masks = _extract_full_masks(frame, use_rfdetr=DEFAULT_USE_RFDETR, conf_thresh=DEFAULT_CONF_THRESHOLD, lite_mode=(imgsz <= 416))
    frame_out = frame.copy()
    panjang_list, berat_list, current_centroids = [], [], []

    for mask_res in masks:
        contours, _ = cv2.findContours(mask_res, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        if not contours:
            continue
        contour = max(contours, key=cv2.contourArea)
        M = cv2.moments(contour)
        if M["m00"] <= 0:
            continue
        cx, cy = int(M["m10"] / M["m00"]), int(M["m01"] / M["m00"])
        current_centroids.append((cx, cy))

        area_px = int(np.sum(mask_res)) * (SCALE_FACTOR ** 2)
        rect = cv2.minAreaRect(contour)
        box = np.intp(cv2.boxPoints(rect))
        panjang_px = max(np.linalg.norm(box[j] - box[(j + 1) % 4]) for j in range(4)) * SCALE_FACTOR

        panjang_cm = max(0.0, float(model_length.predict(pd.DataFrame([[panjang_px]], columns=["panjang_px"]))[0]))
        berat_gram = max(0.0, float(model_weight.predict(pd.DataFrame([[area_px]], columns=["area_px"]))[0]))
        panjang_list.append(panjang_cm)
        berat_list.append(berat_gram)

        rx, ry, rw, rh = cv2.boundingRect(contour)
        cv2.rectangle(frame_out, (rx, ry), (rx + rw, ry + rh), (0, 255, 180), 2)
        cv2.putText(frame_out, f"{panjang_cm:.1f} cm | {berat_gram:.1f} g", (rx, max(18, ry - 8)), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1, cv2.LINE_AA)

    speed_list = []
    if prev_centroids and current_centroids and dt > 0:
        for cx, cy in current_centroids:
            min_dist = min(np.linalg.norm(np.array((cx, cy)) - np.array(pc)) for pc in prev_centroids)
            if min_dist < 120:
                speed_list.append(float(min_dist / dt))

    return frame_out, current_centroids, {
        "total": len(current_centroids),
        "panjang": round(float(np.mean(panjang_list)) if panjang_list else 0.0, 2),
        "berat": round(float(np.mean(berat_list)) if berat_list else 0.0, 2),
        "gerak": round(float(np.mean(speed_list)) if speed_list else 0.0, 2),
    }


def detect_file(input_path: str, output_path: str, stream_to_bridge: bool = True) -> dict:
    ext = os.path.splitext(input_path)[1].lower()
    image_exts = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}

    if ext in image_exts:
        frame = cv2.imread(input_path)
        if frame is None:
            raise ValueError("File gambar tidak dapat dibaca.")
        t0 = time.time()
        frame_out, _, metrics = process_frame(frame, [], dt=0.1, imgsz=640)
        fps = 1.0 / max(1e-4, time.time() - t0)
        cv2.imwrite(output_path, frame_out)
        if stream_to_bridge:
            push_to_bridge(metrics["total"], metrics["panjang"], metrics["berat"], metrics["gerak"], fps, frame_out)
        return {
            "total_udang": metrics["total"],
            "rata_panjang": metrics["panjang"],
            "rata_berat": metrics["berat"],
            "keaktifan": metrics["gerak"],
        }

    cap = cv2.VideoCapture(input_path)
    if not cap.isOpened():
        raise ValueError("File video tidak dapat dibuka.")

    vid_fps = cap.get(cv2.CAP_PROP_FPS) or 24.0
    dt = 1.0 / vid_fps
    w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))

    writer = cv2.VideoWriter(output_path, cv2.VideoWriter_fourcc(*"mp4v"), vid_fps, (w, h))
    prev_centroids, history = [], []

    try:
        while True:
            t0 = time.time()
            ret, frame = cap.read()
            if not ret or frame is None:
                break
            frame_out, prev_centroids, metrics = process_frame(frame, prev_centroids, dt=dt, imgsz=640)
            writer.write(frame_out)
            history.append(metrics)
            proc_fps = 1.0 / max(1e-4, time.time() - t0)
            if stream_to_bridge:
                push_to_bridge(metrics["total"], metrics["panjang"], metrics["berat"], metrics["gerak"], proc_fps, frame_out)
    finally:
        cap.release()
        writer.release()

    if not history:
        return {"total_udang": 0, "rata_panjang": 0.0, "rata_berat": 0.0, "keaktifan": 0.0}

    df = pd.DataFrame(history)
    valid = df[df["total"] > 0]
    target = valid if not valid.empty else df
    return {
        "total_udang": int(round(target["total"].mean())),
        "rata_panjang": round(float(target["panjang"].mean()), 2),
        "rata_berat": round(float(target["berat"].mean()), 2),
        "keaktifan": round(float(target["gerak"].mean()), 2),
    }