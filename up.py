#!/usr/bin/env python3
"""
Shrimp Data Uploader
====================
Upload semua file dari folder recordings ke Supabase.
- _web1.mp4   → Supabase Storage bucket `videos`
- _global.csv → tabel `pond_metrics` di Supabase Database
- _video.csv  → tabel `videos` di Supabase Database
- Setelah upload sukses → file dihapus

Cara pakai:
  python up.py                      # upload semua
  python up.py --dry-run            # simulasi tanpa upload/hapus
  python up.py --no-check-sync      # skip cek Syncthing API

Konfigurasi via environment variable atau file .env:
  SUPABASE_URL=https://xxxx.supabase.co
  SUPABASE_SERVICE_KEY=eyJ...
  SYNCTHING_API_KEY=xxxx          (opsional)
  SYNCTHING_FOLDER_ID=xxxx        (opsional)
  SYNC_FOLDER=/path/to/sync/folder
"""

import os
import csv
import sys
import time
import logging
import argparse
from pathlib import Path

import requests
from dotenv import load_dotenv
from datetime import datetime
from typing import Optional, List, Dict


# ── Load .env ──────────────────────────────────────────────────────────────────
load_dotenv()

SUPABASE_URL        = os.getenv("SUPABASE_URL", "").rstrip("/")
SUPABASE_SERVICE_KEY= os.getenv("SUPABASE_KEY", "")
SYNCTHING_API_KEY   = os.getenv("SYNCTHING_API_KEY", "")
SYNCTHING_FOLDER_ID = os.getenv("SYNCTHING_FOLDER_ID", "")
SYNCTHING_HOST      = os.getenv("SYNCTHING_HOST", "http://localhost:8384")
SYNC_FOLDER         = Path(os.getenv("SYNC_FOLDER", "./recordings"))
STORAGE_BUCKET      = "videos"
DEVICE_ID           = os.getenv("DEVICE_ID", "1f42a0df-72fb-4c52-88b3-58b92d824fe3")

MAX_RETRIES = 3
RETRY_DELAY = 5  # detik

# HTTP Session global untuk mengoptimalkan koneksi HTTP Keep-Alive
http_session = requests.Session()

# ── Logger ─────────────────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler("upload.log", encoding="utf-8"),
    ]
)
log = logging.getLogger(__name__)


# ══════════════════════════════════════════════════════════════════════════════
# HELPERS
# ══════════════════════════════════════════════════════════════════════════════

_pond_info_cache: Optional[Dict[str, str]] = None

def get_pond_info() -> Dict[str, str]:
    """Ambil pond_id dan pond_name dari Supabase berdasarkan DEVICE_ID, cache hasilnya."""
    global _pond_info_cache
    if _pond_info_cache is not None:
        return _pond_info_cache

    url = f"{SUPABASE_URL}/rest/v1/devices?id=eq.{DEVICE_ID}&select=pond_id,ponds(name)"
    headers = supabase_headers()
    try:
        resp = http_session.get(url, headers=headers, timeout=10)
        if resp.status_code == 200:
            data = resp.json()
            pond_id = ""
            pond_name = ""
            if data:
                pond_id = data[0].get("pond_id", "")
                ponds_data = data[0].get("ponds", {})
                pond_name = ponds_data.get("name", "") if isinstance(ponds_data, dict) else ""
            _pond_info_cache = {"pond_id": pond_id, "pond_name": pond_name}
            log.info(f"Pond info dari device: {_pond_info_cache}")
            return _pond_info_cache
    except Exception as e:
        log.warning(f"Gagal ambil pond info dari Supabase: {e}")
    return {"pond_id": "", "pond_name": ""}


def ts_to_datetime(ts: str) -> str:
    """
    Konversi timestamp prefix ke ISO datetime string.
    Contoh: '04052026-2212' → '2026-05-04 22:12:00'
    Format: DDMMYYYY-HHMM
    """
    try:
        dt = datetime.strptime(ts, "%d%m%Y-%H%M")
        return dt.strftime("%Y-%m-%d %H:%M:%S")
    except ValueError:
        log.warning(f"Gagal parse timestamp: {ts}")
        return ""


def safe_float(val, default: float = 0.0) -> float:
    """Konversi string/apapun ke float secara aman. Mengembalikan default jika kosong/gagal."""
    if val is None:
        return default
    val_str = str(val).strip()
    if not val_str or val_str.lower() in ("none", "null", "nan"):
        return default
    try:
        return float(val_str)
    except ValueError:
        return default


def generate_video_csv(ts: str, video_path: Path, metrics_id: Optional[str] = None) -> Optional[Path]:
    """
    Buat _video.csv dari data yang tersedia.
    Kolom: pond_id, pond_name, file_url, recorded_at, metrics_id
    """
    info = get_pond_info()
    pond_id = info.get("pond_id", "")
    pond_name = info.get("pond_name", "")
    video_filename = video_path.name  # e.g. 04052026-2212_web1.mp4
    file_url = f"{SUPABASE_URL}/storage/v1/object/public/{STORAGE_BUCKET}/{video_filename}"
    recorded_at = ts_to_datetime(ts)

    csv_path = video_path.parent / f"{ts}_video.csv"

    try:
        with open(csv_path, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=["pond_id", "pond_name", "file_url", "recorded_at", "metrics_id"])
            writer.writeheader()
            writer.writerow({
                "pond_id": pond_id,
                "pond_name": pond_name,
                "file_url": file_url,
                "recorded_at": recorded_at,
                "metrics_id": metrics_id or "",
            })
        log.info(f"  ✅ Auto-generated: {csv_path.name}")
        return csv_path
    except Exception as e:
        log.error(f"  Gagal buat _video.csv: {e}")
        return None

def supabase_headers(content_type: str = "application/json") -> dict:
    return {
        "apikey": SUPABASE_SERVICE_KEY,
        "Authorization": f"Bearer {SUPABASE_SERVICE_KEY}",
        "Content-Type": content_type,
    }


def check_syncthing_complete() -> bool:
    """Kembalikan True jika folder sudah 100% tersinkronasi."""
    if not SYNCTHING_API_KEY or not SYNCTHING_FOLDER_ID:
        log.warning("Syncthing API key / folder ID tidak dikonfigurasi, skip cek sync.")
        return True

    url = f"{SYNCTHING_HOST}/rest/db/completion"
    params = {"folder": SYNCTHING_FOLDER_ID}
    headers = {"X-API-Key": SYNCTHING_API_KEY}

    try:
        resp = http_session.get(url, params=params, headers=headers, timeout=5)
        resp.raise_for_status()
        data = resp.json()
        pct = data.get("completion", 0)
        log.info(f"Syncthing completion: {pct:.1f}%")
        return pct >= 100.0
    except Exception as e:
        log.warning(f"Gagal cek Syncthing: {e}")
        return True   # lanjut saja jika tidak bisa dicek


# ══════════════════════════════════════════════════════════════════════════════
# UPLOAD FUNCTIONS
# ══════════════════════════════════════════════════════════════════════════════

def upload_video_to_storage(video_path: Path, dry_run: bool = False) -> bool:
    """Upload file _web1.mp4 ke Supabase Storage bucket videos."""
    storage_path = video_path.name  # e.g. 04052026-2212_web1.mp4

    log.info(f"  Upload video → storage/{STORAGE_BUCKET}/{storage_path}")
    if dry_run:
        log.info("  [DRY-RUN] Skip upload ke Storage.")
        return True

    url = f"{SUPABASE_URL}/storage/v1/object/{STORAGE_BUCKET}/{storage_path}"
    headers = {
        **supabase_headers("video/mp4"),
        "x-upsert": "true",
    }

    for attempt in range(1, MAX_RETRIES + 1):
        try:
            with open(video_path, "rb") as f:
                resp = http_session.post(url, data=f, headers=headers, timeout=120)

            if resp.status_code in (200, 201):
                log.info(f"  ✅ Video berhasil diupload ke Storage.")
                return True
            else:
                log.warning(f"  Attempt {attempt}: Storage error {resp.status_code} – {resp.text}")
        except requests.RequestException as e:
            log.warning(f"  Attempt {attempt}: request error – {e}")

        if attempt < MAX_RETRIES:
            time.sleep(RETRY_DELAY)

    log.error(f"  ❌ Gagal upload video setelah {MAX_RETRIES} percobaan.")
    return False


def upload_global_csv_to_pond_metrics(csv_path: Path, dry_run: bool = False) -> Optional[str]:
    """Baca _global.csv dan INSERT ke tabel pond_metrics. Mengembalikan ID baris yang di-insert."""
    try:
        with open(csv_path, newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            rows = list(reader)
    except Exception as e:
        log.error(f"Gagal baca CSV {csv_path.name}: {e}")
        return None

    if not rows:
        log.warning(f"CSV kosong: {csv_path.name}")
        return ""

    row = rows[0]

    # Ambil pond_id: dari CSV atau fallback ke device lookup
    info = get_pond_info()
    pond_id = row.get("pond_id", "")
    if not pond_id:
        pond_id = info.get("pond_id", "")

    # Ambil recorded_at: dari CSV atau fallback ke timestamp di nama file
    recorded_at = row.get("recorded_at", "")
    if not recorded_at:
        ts = get_timestamp_prefix(csv_path.name)
        if ts:
            recorded_at = ts_to_datetime(ts)

    # Cek apakah metrics untuk pond_id dan recorded_at ini sudah ada di DB untuk menghindari duplikasi
    if not dry_run and pond_id and recorded_at:
        check_url = f"{SUPABASE_URL}/rest/v1/pond_metrics?pond_id=eq.{pond_id}&recorded_at=eq.{recorded_at}&select=id"
        headers = supabase_headers()
        try:
            resp = http_session.get(check_url, headers=headers, timeout=10)
            if resp.status_code == 200:
                data = resp.json()
                if data and isinstance(data, list) and len(data) > 0:
                    existing_id = data[0].get("id")
                    log.info(f"  ℹ️  Data pond_metrics sudah ada. Menggunakan metrics_id: {existing_id}")
                    return existing_id
        except Exception as e:
            log.warning(f"  Gagal mengecek duplikasi di pond_metrics: {e}")

    # Support format lama (avg_panjang_cm) dan baru (avg_body_length_cm)
    avg_length = safe_float(row.get("avg_body_length_cm") or row.get("avg_panjang_cm"))
    avg_weight = safe_float(row.get("avg_body_weight_g") or row.get("avg_berat_gram"))
    activity   = safe_float(row.get("activity_level_pct") or row.get("avg_movement_px_per_s"))

    # Payload sesuai kolom tabel pond_metrics
    payload = {
        "pond_id":              pond_id,
        "avg_body_length_cm":   avg_length,
        "avg_body_weight_g":    avg_weight,
        "activity_level_pct":   activity,
        "recorded_at":          recorded_at if recorded_at else None,
        "location":             row.get("location", None),
    }

    log.info(f"  pond_metrics payload: {payload}")
    if dry_run:
        log.info("  [DRY-RUN] Skip INSERT ke pond_metrics.")
        return "dry-run-metrics-id"

    url = f"{SUPABASE_URL}/rest/v1/pond_metrics"
    headers = {**supabase_headers(), "Prefer": "return=representation"}

    for attempt in range(1, MAX_RETRIES + 1):
        try:
            resp = http_session.post(url, json=payload, headers=headers, timeout=15)
            if resp.status_code in (200, 201):
                log.info(f"  ✅ Data berhasil disimpan ke pond_metrics.")
                try:
                    data = resp.json()
                    if data and isinstance(data, list):
                        inserted_id = data[0].get("id")
                        log.info(f"  Generated metrics_id: {inserted_id}")
                        return inserted_id
                except Exception as je:
                    log.warning(f"  Gagal parse response JSON: {je}")
                return ""
            else:
                log.warning(f"  Attempt {attempt}: DB error {resp.status_code} – {resp.text}")
        except requests.RequestException as e:
            log.warning(f"  Attempt {attempt}: request error – {e}")

        if attempt < MAX_RETRIES:
            time.sleep(RETRY_DELAY)

    log.error(f"  ❌ Gagal INSERT ke pond_metrics setelah {MAX_RETRIES} percobaan.")
    return None


def upload_video_csv_to_videos(csv_path: Path, dry_run: bool = False, metrics_id: Optional[str] = None) -> bool:
    """Baca _video.csv dan INSERT ke tabel videos."""
    try:
        with open(csv_path, newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            rows = list(reader)
    except Exception as e:
        log.error(f"Gagal baca CSV {csv_path.name}: {e}")
        return False

    if not rows:
        log.warning(f"CSV kosong: {csv_path.name}")
        return True

    row = rows[0]

    # Ambil pond info untuk pond_name / pond_id fallback
    info = get_pond_info()
    pond_id = row.get("pond_id", "") or info.get("pond_id", "")
    pond_name = row.get("pond_name", "") or info.get("pond_name", "")

    # Ambil recorded_at: dari CSV atau fallback ke timestamp di nama file
    recorded_at = row.get("recorded_at", "")
    if not recorded_at:
        ts = get_timestamp_prefix(csv_path.name)
        if ts:
            recorded_at = ts_to_datetime(ts)

    # Ambil metrics_id
    m_id = row.get("metrics_id", "") or metrics_id or ""
    file_url = row.get("file_url", "")

    # Cek apakah video dengan file_url ini sudah ada di DB untuk menghindari duplikasi
    if not dry_run and file_url:
        check_url = f"{SUPABASE_URL}/rest/v1/videos?file_url=eq.{file_url}&select=id"
        headers = supabase_headers()
        try:
            resp = http_session.get(check_url, headers=headers, timeout=10)
            if resp.status_code == 200:
                data = resp.json()
                if data and isinstance(data, list) and len(data) > 0:
                    log.info(f"  ℹ️  Video sudah terdaftar di database (file_url: {file_url}). Skip INSERT.")
                    return True
        except Exception as e:
            log.warning(f"  Gagal mengecek duplikasi di videos: {e}")

    # Payload sesuai kolom tabel videos
    payload = {
        "pond_id":      pond_id,
        "pond_name":    pond_name,
        "file_url":     file_url,
        "recorded_at":  recorded_at if recorded_at else None,
        "metrics_id":   m_id if m_id else None,
    }

    # Tulis balik ke CSV agar isi file lokal terupdate
    if not dry_run:
        try:
            with open(csv_path, "w", newline="", encoding="utf-8") as f:
                writer = csv.DictWriter(f, fieldnames=["pond_id", "pond_name", "file_url", "recorded_at", "metrics_id"])
                writer.writeheader()
                writer.writerow({
                    "pond_id": pond_id,
                    "pond_name": pond_name,
                    "file_url": payload["file_url"],
                    "recorded_at": payload["recorded_at"] if payload["recorded_at"] else "",
                    "metrics_id": m_id,
                })
        except Exception as e:
            log.warning(f"Gagal update file CSV lokal {csv_path.name}: {e}")

    log.info(f"  videos payload: {payload}")
    if dry_run:
        log.info("  [DRY-RUN] Skip INSERT ke videos.")
        return True

    url = f"{SUPABASE_URL}/rest/v1/videos"
    headers = {**supabase_headers(), "Prefer": "return=minimal"}

    for attempt in range(1, MAX_RETRIES + 1):
        try:
            resp = http_session.post(url, json=payload, headers=headers, timeout=15)
            if resp.status_code in (200, 201):
                log.info(f"  ✅ Data berhasil disimpan ke videos.")
                return True
            else:
                log.warning(f"  Attempt {attempt}: DB error {resp.status_code} – {resp.text}")
        except requests.RequestException as e:
            log.warning(f"  Attempt {attempt}: request error – {e}")

        if attempt < MAX_RETRIES:
            time.sleep(RETRY_DELAY)

    log.error(f"  ❌ Gagal INSERT ke videos setelah {MAX_RETRIES} percobaan.")
    return False


# ══════════════════════════════════════════════════════════════════════════════
# MAIN LOGIC
# ══════════════════════════════════════════════════════════════════════════════

def get_timestamp_prefix(filename: str) -> Optional[str]:
    """
    Ambil timestamp prefix dari nama file.
    Contoh: '04052026-2212_web1.mp4' → '04052026-2212'
    """
    stem = Path(filename).stem
    parts = stem.split("_", 1)
    if len(parts) < 2:
        return None
    return parts[0]


def get_file_groups(folder: Path) -> List[dict]:
    """
    Temukan semua grup file berdasarkan timestamp prefix.
    Setiap grup bisa terdiri dari:
      - _web1.mp4   (video)
      - _global.csv (data pond_metrics)
      - _video.csv  (data videos)
    """
    groups: Dict[str, dict] = {}

    for f in folder.iterdir():
        # Abaikan file non-regular dan file tersembunyi / temporary Syncthing
        if not f.is_file() or f.name.startswith("."):
            continue

        ts = get_timestamp_prefix(f.name)
        if ts is None:
            continue

        if ts not in groups:
            groups[ts] = {"ts": ts, "video": None, "global_csv": None, "video_csv": None}

        if f.name.endswith("_web1.mp4"):
            groups[ts]["video"] = f
        elif f.name.endswith("_global.csv"):
            groups[ts]["global_csv"] = f
        elif f.name.endswith("_video.csv"):
            groups[ts]["video_csv"] = f

    # Hanya return grup yang punya minimal 1 file uploadable
    result = []
    for ts in sorted(groups):
        g = groups[ts]
        if g["video"] or g["global_csv"] or g["video_csv"]:
            result.append(g)

    return result


def process_group(group: dict, dry_run: bool) -> bool:
    """
    Proses satu grup file (1 timestamp).
    Upload urutan: video → pond_metrics → videos
    Kembalikan True jika semua berhasil.
    """
    ts       = group["ts"]
    video    = group["video"]
    glob_csv = group["global_csv"]
    vid_csv  = group["video_csv"]

    log.info(f"▶ Memproses timestamp: {ts}")

    video_ok    = True
    metrics_ok  = True
    videos_ok   = True
    metrics_id  = None

    # 1. Upload video ke Storage
    if video:
        video_ok = upload_video_to_storage(video, dry_run)
    else:
        log.warning(f"  Tidak ada _web1.mp4 untuk {ts}, skip Storage upload.")

    # 2. Insert _global.csv ke pond_metrics
    if glob_csv:
        metrics_id = upload_global_csv_to_pond_metrics(glob_csv, dry_run)
        metrics_ok = metrics_id is not None
    else:
        log.warning(f"  Tidak ada _global.csv untuk {ts}, skip pond_metrics insert.")

    # 3. Insert _video.csv ke videos (auto-generate jika tidak ada tapi video ada)
    if not vid_csv and video:
        log.info(f"  _video.csv tidak ada, auto-generate dari data video...")
        vid_csv = generate_video_csv(ts, video, metrics_id)

    if vid_csv:
        videos_ok = upload_video_csv_to_videos(vid_csv, dry_run, metrics_id)
    else:
        log.warning(f"  Tidak ada _video.csv untuk {ts} dan tidak bisa di-generate, skip videos insert.")

    # Path file pendukung tambahan yang akan dihapus jika sukses
    data_csv = SYNC_FOLDER / f"{ts}_data.csv"
    sum_csv  = SYNC_FOLDER / f"{ts}_summary.csv"

    all_ok = video_ok and metrics_ok and videos_ok

    if all_ok:
        if not dry_run:
            for f in [video, glob_csv, vid_csv, data_csv, sum_csv]:
                if f and f.exists():
                    f.unlink()
                    log.info(f"  🗑️  Dihapus: {f.name}")
        else:
            log.info("  [DRY-RUN] File tidak dihapus.")
        return True
    else:
        log.warning(f"  ⚠️  Ada kegagalan, file TIDAK dihapus (akan dicoba lagi nanti).")
        return False


def main():
    parser = argparse.ArgumentParser(description="Upload shrimp data ke Supabase")
    parser.add_argument("--dry-run", action="store_true", help="Simulasi tanpa upload/hapus")
    parser.add_argument("--no-check-sync", action="store_true", help="Skip cek Syncthing API")
    args = parser.parse_args()

    # Validasi konfigurasi
    if not SUPABASE_URL or not SUPABASE_SERVICE_KEY:
        log.error("SUPABASE_URL dan SUPABASE_SERVICE_KEY wajib diisi di .env")
        sys.exit(1)

    if not SYNC_FOLDER.exists():
        log.error(f"Folder tidak ditemukan: {SYNC_FOLDER}")
        sys.exit(1)

    log.info("═" * 60)
    log.info("Shrimp Data Uploader")
    log.info(f"Folder  : {SYNC_FOLDER.resolve()}")
    log.info(f"Dry-run : {args.dry_run}")
    log.info("═" * 60)

    # Cek Syncthing
    if not args.no_check_sync:
        if not check_syncthing_complete():
            log.error("Syncthing belum selesai sync! Batalkan upload.")
            log.error("Gunakan --no-check-sync untuk memaksa upload.")
            sys.exit(1)

    # Temukan semua grup file
    groups = get_file_groups(SYNC_FOLDER)
    if not groups:
        log.info("Tidak ada file untuk diupload.")
        return

    log.info(f"Ditemukan {len(groups)} grup file.")

    success = 0
    failed  = 0

    for group in groups:
        ok = process_group(group, args.dry_run)
        if ok:
            success += 1
        else:
            failed += 1

    log.info("═" * 60)
    log.info(f"Selesai. Berhasil: {success} | Gagal: {failed}")
    if failed > 0:
        log.warning("File yang gagal masih ada di folder dan akan dicoba lagi saat upload berikutnya.")
    log.info("═" * 60)


if __name__ == "__main__":
    main()