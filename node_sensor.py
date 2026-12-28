import argparse
import json
import random
import sys
import time
from datetime import datetime

try:
    import requests
except ImportError:
    print("[ERROR] Library 'requests' belum terpasang.")
    print("Jalankan perintah: pip install requests")
    sys.exit(1)

# Konfigurasi rentang realistis parameter kualitas air tambak udang
SENSOR_CONFIG = {
    "tds": {
        "nama": "Total Dissolved Solids (TDS)",
        "satuan": "ppm",
        "awal": 2500.0,
        "min": 2000.0,
        "max": 3500.0,
        "step": 18.0,
    },
    "ph": {
        "nama": "Derajat Keasaman (pH)",
        "satuan": "pH",
        "awal": 7.85,
        "min": 7.40,
        "max": 8.40,
        "step": 0.04,
    },
    "do": {
        "nama": "Dissolved Oxygen (DO)",
        "satuan": "mg/L",
        "awal": 6.20,
        "min": 4.80,
        "max": 7.80,
        "step": 0.08,
    },
    "ec": {
        "nama": "Electrical Conductivity (EC)",
        "satuan": "mS/cm",
        "awal": 32.50,
        "min": 25.00,
        "max": 42.00,
        "step": 0.25,
    },
}


def waktu_sekarang() -> str:
    return datetime.now().strftime("%H:%M:%S")


def cek_koneksi_koordinator(base_url: str) -> bool:
    """Memastikan PC Koordinator dan port 5050 dapat dijangkau."""
    print(f"[{waktu_sekarang()}] Mengecek koneksi ke Koordinator ({base_url})...")
    try:
        res = requests.get(f"{base_url}/api/sensors", timeout=4)
        if res.status_code in (200, 404):
            print(f"[{waktu_sekarang()}] Terhubung ke PC Koordinator.\n")
            return True
    except requests.exceptions.RequestException as err:
        print(f"[{waktu_sekarang()}] Gagal menjangkau Koordinator: {err}")
        print("Pastikan:")
        print("  1. PC Node & PC Koordinator berada di Wi-Fi/LAN yang sama.")
        print("  2. koordinator_bridge.py sudah berjalan di PC Koordinator.")
        print("  3. Windows Firewall di PC Koordinator mengizinkan port 5050.\n")
    return False


def baca_simulasi(sensor_key: str, nilai_sebelumnya: float) -> float:
    """Menghasilkan perubahan nilai sensor yang halus (random walk)."""
    cfg = SENSOR_CONFIG[sensor_key]
    delta = random.uniform(-cfg["step"], cfg["step"])
    nilai_baru = nilai_sebelumnya + delta
    nilai_baru = max(cfg["min"], min(cfg["max"], nilai_baru))
    return round(nilai_baru, 2)


def baca_serial(ser, sensor_key: str) -> float | None:
    """Membaca data angka atau JSON dari mikrokontroler via USB Serial."""
    if ser.in_waiting <= 0:
        return None
    baris = ser.readline().decode("utf-8", errors="ignore").strip()
    if not baris:
        return None

    # Mendukung format JSON: {"value": 7.82} atau {"ph": 7.82}
    if baris.startswith("{"):
        data = json.loads(baris)
        if "value" in data:
            return round(float(data["value"]), 2)
        if sensor_key in data:
            return round(float(data[sensor_key]), 2)
        return None

    # Mendukung format angka polos: 7.82
    return round(float(baris), 2)


def kirim_ke_koordinator(url_update: str, sensor_key: str, nilai: float) -> None:
    """Mengirim payload JSON ke endpoint /update milik koordinator_bridge.py."""
    payload = {
        "sensor": sensor_key,
        "value": nilai,
    }
    satuan = SENSOR_CONFIG[sensor_key]["satuan"]
    try:
        res = requests.post(url_update, json=payload, timeout=3)
        if res.status_code == 200:
            print(
                f"[{waktu_sekarang()}] TERKIRIM | {sensor_key.upper():<3} = "
                f"{nilai:<8} {satuan:<6} -> HTTP 200"
            )
        else:
            print(
                f"[{waktu_sekarang()}] DITOLAK   | {sensor_key.upper():<3} = "
                f"{nilai:<8} -> HTTP {res.status_code}: {res.text}"
            )
    except requests.exceptions.RequestException as err:
        print(f"[{waktu_sekarang()}] ERROR     | Gagal kirim {sensor_key.upper()}: {err}")


def pilih_konfigurasi_interaktif():
    """Menu interaktif jika argumen CLI tidak diisi."""
    print("=== KONFIGURASI PC NODE SENSOR tambakPINTAR ===")
    ip = input("Masukkan IPv4 PC Koordinator (contoh 192.168.1.10): ").strip()
    if not ip:
        ip = "127.0.0.1"

    print("\nPilih peran sensor untuk PC Node ini:")
    print("  1. TDS (Total Dissolved Solids)")
    print("  2. pH  (Derajat Keasaman)")
    print("  3. DO  (Dissolved Oxygen)")
    print("  4. EC  (Electrical Conductivity)")
    print("  5. ALL (Simulasi ke-4 sensor sekaligus dari 1 PC)")
    pilihan = input("Masukkan pilihan [1-5]: ").strip()

    peta_pilihan = {
        "1": "tds",
        "2": "ph",
        "3": "do",
        "4": "ec",
        "5": "all",
    }
    sensor = peta_pilihan.get(pilihan)
    if not sensor:
        print("Pilihan tidak valid.")
        sys.exit(1)

    return ip, sensor


def main():
    parser = argparse.ArgumentParser(description="Client Node Sensor tambakPINTAR")
    parser.add_argument("--ip", type=str, help="IPv4 PC Koordinator (misal: 192.168.1.10)")
    parser.add_argument(
        "--sensor",
        type=str,
        choices=["tds", "ph", "do", "ec", "all"],
        help="Jenis sensor untuk node ini (tds, ph, do, ec, atau all)",
    )
    parser.add_argument(
        "--mode",
        type=str,
        default="simulasi",
        choices=["simulasi", "serial"],
        help="Sumber data: 'simulasi' atau 'serial' (Arduino/ESP32)",
    )
    parser.add_argument(
        "--port",
        type=str,
        default="COM3",
        help="Port serial jika menggunakan --mode serial (misal: COM3 atau /dev/ttyUSB0)",
    )
    parser.add_argument("--baud", type=int, default=9600, help="Baudrate serial (default: 9600)")
    parser.add_argument("--interval", type=float, default=2.0, help="Jeda pengiriman dalam detik")
    args = parser.parse_args()

    if not args.ip or not args.sensor:
        koordinator_ip, target_sensor = pilih_konfigurasi_interaktif()
    else:
        koordinator_ip, target_sensor = args.ip, args.sensor

    base_url = f"http://{koordinator_ip}:5050"
    url_update = f"{base_url}/update"

    cek_koneksi_koordinator(base_url)

    daftar_sensor = ["tds", "ph", "do", "ec"] if target_sensor == "all" else [target_sensor]
    nilai_terakhir = {s: SENSOR_CONFIG[s]["awal"] for s in daftar_sensor}

    ser = None
    if args.mode == "serial":
        if target_sensor == "all":
            print("[ERROR] Mode serial hanya bisa dipakai untuk 1 sensor per port COM.")
            sys.exit(1)
        try:
            import serial  # pyserial

            ser = serial.Serial(args.port, args.baud, timeout=1)
            time.sleep(2)  # Tunggu reset mikrokontroler
            print(f"[{waktu_sekarang()}] Membaca sensor asli dari {args.port} ({args.baud} bps)")
        except Exception as err:
            print(f"[ERROR] Gagal membuka port serial {args.port}: {err}")
            sys.exit(1)

    print(
        f"[{waktu_sekarang()}] Node aktif -> Target: {url_update} | "
        f"Sensor: {', '.join(s.upper() for s in daftar_sensor)} | Mode: {args.mode.upper()}"
    )
    print("Tekan Ctrl+C untuk menghentikan pengiriman.\n")

    try:
        while True:
            for s in daftar_sensor:
                if args.mode == "simulasi":
                    nilai = baca_simulasi(s, nilai_terakhir[s])
                    nilai_terakhir[s] = nilai
                    kirim_ke_koordinator(url_update, s, nilai)
                else:
                    try:
                        nilai = baca_serial(ser, s)
                        if nilai is not None:
                            kirim_ke_koordinator(url_update, s, nilai)
                    except (ValueError, json.JSONDecodeError) as parse_err:
                        print(f"[{waktu_sekarang()}] Data serial tidak valid: {parse_err}")

            time.sleep(args.interval)
    except KeyboardInterrupt:
        print(f"\n[{waktu_sekarang()}] Pengiriman sensor dihentikan.")
    finally:
        if ser and ser.is_open:
            ser.close()


if __name__ == "__main__":
    main()
