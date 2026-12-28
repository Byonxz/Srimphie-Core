import os
import cv2

# Kurangi noise log FFmpeg / OpenCV di terminal
os.environ["OPENCV_LOG_LEVEL"] = "ERROR"


def scan_dshow_ids(max_index: int = 5):
    print("=== Scan Camera ID (CAP_DSHOW) ===")
    for idx in range(max_index):
        cap = cv2.VideoCapture(idx, cv2.CAP_DSHOW)
        if cap.isOpened():
            ret, frame = cap.read()
            if ret and frame is not None:
                h, w, _ = frame.shape
                print(f"ID {idx} -> AKTIF (resolusi {w}x{h})")
            else:
                print(f"ID {idx} -> TERBUKA tapi belum ada frame (cek Start Virtual Camera)")
        cap.release()


if __name__ == "__main__":
    scan_dshow_ids(5)