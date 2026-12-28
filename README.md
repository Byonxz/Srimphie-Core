# Shrimpie-Core

**AI-powered shrimp monitoring and IoT-enabled aquaculture dashboard.**

Shrimpie-Core is a computer vision and IoT project designed to help monitor shrimp activity, estimated body measurements, and water-quality readings. It combines YOLO-based instance segmentation, object tracking, regression models, and an interactive dashboard called **tambakPINTAR**.

The project includes a local demonstration using recorded video, a camera-based monitoring pipeline, and optional cloud data synchronization.

![Python](https://img.shields.io/badge/Python-3776AB?style=flat-square&logo=python&logoColor=white)
![OpenCV](https://img.shields.io/badge/OpenCV-5C3EE8?style=flat-square&logo=opencv&logoColor=white)
![YOLO](https://img.shields.io/badge/YOLO-Segmentation-6236FF?style=flat-square)
![Flask](https://img.shields.io/badge/Flask-000000?style=flat-square&logo=flask&logoColor=white)
![Node.js](https://img.shields.io/badge/Node.js-339933?style=flat-square&logo=nodedotjs&logoColor=white)
![Supabase](https://img.shields.io/badge/Supabase-3FCF8E?style=flat-square&logo=supabase&logoColor=white)

## Overview

Monitoring shrimp in an aquaculture pond can involve manual sampling and observation. Shrimpie-Core explores how computer vision and connected sensors can support this process by combining visual measurements and environmental telemetry in a single interface.

The system accepts video from a camera or recorded footage, identifies visible shrimp, estimates length and weight, and tracks movement between frames. Sensor nodes can send water-quality measurements to the same dashboard for monitoring alongside the visual data.

## Key features

| Feature | Description |
| --- | --- |
| Shrimp segmentation | Detects and outlines visible shrimp using a trained YOLO segmentation model. |
| Object tracking | Uses centroid tracking to associate detections across video frames. |
| Biometric estimation | Estimates body length (cm) and weight (g) with trained linear regression models. |
| Activity monitoring | Estimates movement speed in image coordinates (px/s) and reports visible shrimp counts. |
| Water-quality telemetry | Receives pH, dissolved oxygen (DO), total dissolved solids (TDS), and electrical conductivity (EC) readings from external nodes. |
| Live dashboard | Displays camera frames, telemetry, historical charts, pond locations, and monitoring information. |
| Sampling and recording | Supports recording detection video, exporting CSV measurements, and capturing still images. |
| Local storage | Persists detection records through a Node.js HTTP service and a JSON datastore. |
| Optional cloud integration | Provides device status, GPS integration, and tools for uploading recordings and metrics to Supabase. |

## Detection preview

![Example shrimp detection output](hasil_test/deteksi_20261209_162829.jpg)

*Example output included in the repository. This image illustrates the detection interface, not an independently validated accuracy result.*

## System architecture

```mermaid
flowchart LR
    A["Camera / Recorded Video"] --> B["YOLO Segmentation"]
    B --> C["Tracking & Biometric Estimation"]
    C --> D["Flask Coordinator Bridge"]
    E["IoT Sensor Nodes: pH, DO, TDS, EC"] --> D
    D --> F["tambakPINTAR Dashboard"]
    F <--> G["Node.js Local API"]
    G <--> H[("JSON Records")]
    C -. "Sampling outputs in device mode" .-> I["Video & CSV Files"]
    I -. "Optional uploader" .-> J[("Supabase")]
```

The local dashboard demonstration uses a separate Python vision process and Flask coordinator. The standalone device application and Supabase uploader provide an additional workflow; cloud integration is not required to run the local demo.

## Technology stack

| Layer | Technologies |
| --- | --- |
| Computer vision | Python, Ultralytics YOLO, OpenCV |
| Machine learning | scikit-learn, NumPy, pandas, joblib |
| Tracking | Centroid tracking, SciPy |
| Python backend | Flask, Python HTTP server |
| Local data service | Node.js, native HTTP and filesystem modules, JSON |
| Web interface | HTML, CSS, JavaScript, Leaflet |
| Device integration | PySerial, GPS, external IoT sensor nodes |
| Cloud integration | Supabase Database and Storage, Syncthing (optional) |
| Media processing | FFmpeg (standalone device workflow) |

## Repository structure

```text
shrimpie-core/
├── main-all.py                     # Standalone device monitoring application
├── centroid_tracker.py             # Centroid-based object tracker
├── koordinator_bridge_2.py         # Coordinator for external vision and IoT telemetry
├── koordinator_bridge.py           # Alternative bridge with internal camera worker
├── koordinator_web.py              # Alternative self-contained Flask dashboard
├── test_kamera_udang_2_4.py          # Video/camera demo and telemetry producer
├── test_kamera_udang_2.py            # Earlier camera test and bridge
├── test_kamera_udang.py              # Camera testing utility
├── tambakpintar_dashboard_2.html     # Dashboard served by the coordinator
├── tambakpintar_dashboard.html       # Earlier dashboard version
├── script.js                       # Dashboard state, charts and API integration
├── style.css                       # Dashboard styling
├── server_db.js                    # Local detection-record API
├── database_udang.json              # Local JSON datastore
├── active.py                       # Supabase device-status updater
├── up.py                           # Recording and metrics uploader
├── model/
│   ├── best.pt                     # YOLO segmentation weights
│   ├── Newmodel_panjang.pkl         # Length regression model
│   ├── Newmodel_berat.pkl           # Weight regression model
│   └── train/
│       ├── dataset_supervised.csv   # Regression training dataset
│       └── train-regresi.py         # Regression training script
├── hasil_test/                     # Example test outputs
├── recordings/                     # Standalone recording outputs
├── util/                           # GUI assets and font
├── sample.mp4                      # Sample footage
├── sample2.mp4                     # Default demo footage
└── test.mp4                        # Additional test footage
```

## Getting started

### 1. Prerequisites

- Git and Python (Python 3.10–3.12 is a suggested starting range; exact tested versions are not documented).
- Node.js for persistent local detection history.
- A computer with a graphical desktop for the OpenCV camera window.
- A webcam is optional for the video-based demo.
- FFmpeg, GPS hardware, and Supabase credentials are only needed for the relevant standalone device features.

Run the commands from the root of the cloned or extracted project directory.

### 2. Create a virtual environment

**Windows (PowerShell)**

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

**Linux / macOS**

```bash
python3 -m venv .venv
source .venv/bin/activate
```

Install the dependencies inferred from the source imports:

```bash
python -m pip install --upgrade pip
python -m pip install ultralytics opencv-python numpy pandas scipy scikit-learn joblib flask requests python-dotenv pyserial pillow supabase
```

No pinned dependency manifest is included in the current project snapshot. If loading the serialized regression models produces a compatibility warning, use the training environment's scikit-learn version or regenerate the models from the included dataset after backing them up.

If model files are tracked with Git LFS in your repository, run `git lfs pull` after cloning.

### 3. Run the local dashboard demo

Start each service in a separate terminal, using the same project root. Activate the Python virtual environment in the Python terminals.

**Terminal 1 — local record database**

```bash
node server_db.js
```

The database API listens at `http://127.0.0.1:3001`. It uses Node.js built-in modules, so no npm dependency installation is required for this service.

**Terminal 2 — Flask coordinator**

```bash
python koordinator_bridge_2.py
```

The coordinator serves the dashboard and receives sensor readings and processed video frames on port `5050`.

**Terminal 3 — computer vision demo**

```bash
python test_kamera_udang_2_4.py
```

By default, this script processes the included `sample2.mp4`, sends telemetry to the coordinator and exposes its own local bridge on port `5051`.

**Terminal 4 — optional sensor simulation**

Only if physical sensor nodes are not connected, use the example request in the [IoT sensor integration](#iot-sensor-integration) section to test data ingestion.

### 4. Open the dashboard

Open **http://127.0.0.1:5050** in your browser.

If needed, use the dashboard's bridge configuration and set the URL to `http://127.0.0.1:5050`. The local data API should remain available at port `3001` for persistence.

The foreground vision process must be running for live detection and streaming. The default coordinator does not launch its own camera worker.

### 5. Switch to a live camera

In `test_kamera_udang_2_4.py`, change:

```python
CAMERA_SOURCE = "sample2.mp4"
```

to:

```python
CAMERA_SOURCE = 0
```

Use `1` or another supported camera index if necessary. Close any other program using the camera before restarting the vision process.

For a lightweight setup, use the default lightweight mode to reduce processing overhead. Detection speed depends on available hardware and video resolution.

## Camera demo controls

These shortcuts apply to `test_kamera_udang_2_4.py` when its OpenCV window is focused.

| Key | Action |
| --- | --- |
| `P` | Start a 10-second detection recording. |
| `S` | Save a detection screenshot. |
| `+` / `-` | Increase / decrease digital zoom. |
| `,` / `.` | Decrease / increase confidence threshold. |
| `L` | Toggle lightweight and higher-resolution modes. |
| `T` | Toggle sharpening. |
| `O` | Toggle overlay in the bridge output. |
| `H` | Toggle the full HUD. |
| `A` | Toggle camera autofocus lock (camera mode only). |
| `C` | Switch between camera indices 0 and 1 (camera mode only). |
| `Q` | Exit. |

Demo screenshots and recording outputs are saved under `hasil_test/`.

## IoT sensor integration

External sensor nodes can transmit JSON readings to the coordinator. The supported sensor identifiers are:

| Sensor key | Parameter | Unit |
| --- | --- | --- |
| `ph` | Acidity / alkalinity | pH |
| `do` | Dissolved oxygen | mg/L |
| `tds` | Total dissolved solids | ppm |
| `ec` | Electrical conductivity | mS/cm |

Example local test using PowerShell:

```powershell
Invoke-RestMethod -Uri "http://127.0.0.1:5050/update" -Method Post -ContentType "application/json" -Body '{"sensor":"ph","value":7.5}'
```

Example using curl on Linux/macOS:

```bash
curl -X POST http://127.0.0.1:5050/update \
  -H "Content-Type: application/json" \
  -d '{"sensor":"ph","value":7.5}'
```

The value above is synthetic test data, not an actual sensor reading or a recommended pond-management target. The coordinator marks sensor nodes offline when they have not reported within 10 seconds. For hardware use, configure nodes on a trusted local network with the coordinator's LAN address and port. Sensor firmware is not included in this repository snapshot.

## API reference

### Flask coordinator — port 5050

| Method | Endpoint | Purpose |
| --- | --- | --- |
| GET | `/` | Serve the tambakPINTAR dashboard. |
| POST | `/update` | Accept a water-quality sensor reading. |
| POST | `/update_udang` | Receive shrimp detection metrics and an optional base64 JPEG frame. |
| GET | `/telemetry` | Return shrimp telemetry in JSON. |
| GET | `/api/status` | Return camera, shrimp, and sensor status. |
| GET | `/api/sensors` | Return combined sensor and monitoring data. |
| GET | `/video_feed` | Stream processed frames as MJPEG. |
| GET | `/frame.jpg` | Return the latest available frame. |

### Node.js local API — port 3001

| Method | Endpoint | Purpose |
| --- | --- | --- |
| GET | `/api/health` | Check the local database API. |
| GET | `/api/detections` | List stored detection records. |
| POST | `/api/detections` | Save or update a detection record. |
| DELETE | `/api/detections/:id` | Delete a detection record. |
| DELETE | `/api/detections` | Delete all detection records. |

## Machine learning pipeline

1. Preprocess video frames and run YOLO instance segmentation.
2. Extract individual shrimp masks, contours and geometric features.
3. Associate centroids across frames to estimate motion.
4. Predict shrimp length and weight using the included regression models.
5. Aggregate measurements for visualization and export.

### Model files

| Artifact | Role |
| --- | --- |
| `model/best.pt` | Shrimp instance segmentation. |
| `model/Newmodel_panjang.pkl` | Maps pixel length to estimated physical length. |
| `model/Newmodel_berat.pkl` | Maps pixel area to estimated weight. |

The regression training script is available under `model/train/`. To retrain and inspect the results:

```bash
cd model/train
python train-regresi.py
```

This script resolves its dataset relative to the current directory and writes new artifacts into a nested `model/` directory. Back up the existing runtime artifacts before manually copying the new files to the project's root-level `model/` directory.

The reported mean absolute error (MAE) is computed on the same data used for fitting, not a held-out test set. Independent validation and camera calibration are needed before relying on these estimates for operational decisions.

## Optional standalone device and cloud workflow

The standalone monitoring application, `main-all.py`, combines a live camera interface with local recording, GPS handling, and Supabase device-to-pond lookup. It is a separate run mode from the dashboard demo.

Create a private `.env` file in the project root:

```dotenv
SUPABASE_URL=https://YOUR_PROJECT.supabase.co
SUPABASE_KEY=YOUR_PRIVATE_BACKEND_KEY
DEVICE_ID=YOUR_DEVICE_UUID

SYNC_FOLDER=./recordings
SYNCTHING_HOST=http://localhost:8384
SYNCTHING_API_KEY=
SYNCTHING_FOLDER_ID=
```

The uploader reads `DEVICE_ID` from the environment, but the current standalone application has a device ID defined in source and the status updater has a device name defined in source. Update those values to match your own Supabase configuration. The uploader's required credential variable is `SUPABASE_KEY`.

Create or configure the corresponding Supabase resources before using the cloud workflow: the `devices`, `ponds`, `pond_metrics` and `videos` tables, their relationships and appropriate access policies, and the `videos` Storage bucket. Database migration SQL is not included.

After configuration, install FFmpeg and verify it is on the system PATH. The GPS reader currently targets a Linux serial device (`/dev/ttyACM0`); change the port for your hardware and operating system.

```bash
python main-all.py
```

The application uses `P` to record a sample, `R` to reset detection state, `S` to invoke the uploader, and `Q` to exit.

To run the device status updater separately:

```bash
python active.py
```

To preview uploader behavior before transmitting or deleting recordings:

```bash
python up.py --dry-run --no-check-sync
```

When Syncthing is configured, the normal command is `python up.py`. Use `--no-check-sync` only when intentionally operating without its synchronization check.

> **Data-loss warning:** The uploader attempts to delete local video and related CSV files following a successful upload. Keep backups, verify the uploaded records, and use the dry-run workflow before starting a real upload. The dry-run path may still prepare local metadata files.

## Security and deployment notes

This repository is a development prototype, not a hardened public service.

- Run the demo only on a trusted local machine or network. The servers currently bind to all interfaces, the coordinator allows broad CORS access and its static-file route can expose project files. Restrict access and serve only intended public assets before deployment.
- Dashboard local authentication and the placeholder Google client ID are not a production authentication system. Implement server-side authentication and authorization before exposing records or device-control endpoints.
- Do not commit `.env`, private service keys, actual pond coordinates, sensitive recordings, logs, or real customer/device data. Review the existing JSON datastore and included sample footage before publishing.
- Use only model and joblib files from trusted sources. Serialized model artifacts can execute code when loaded.
- Monitor camera and sensor freshness; missing or stale data should not be interpreted as a confirmed zero reading.

## Limitations

- Visible shrimp counts are not necessarily total pond population estimates.
- Movement speed is measured in pixels per second, not a calibrated physical speed.
- Biometric estimates can be affected by camera geometry, zoom, underwater visibility, perspective, occlusion and dataset quality.
- Model accuracy, long-term field reliability and production deployment have not been independently established in this repository.
- Hardware calibration, sensor firmware, pinned dependencies and cloud database migrations require separate documentation or implementation.

## Future development

- [ ] Add a pinned dependency manifest and reproducible setup.
- [ ] Evaluate segmentation and regression on independent test data.
- [ ] Improve camera calibration and tracking under occlusion.
- [ ] Add sensor validation, freshness handling and fault monitoring.
- [ ] Establish server-side authentication and secure API access.
- [ ] Add automated tests and documented Supabase migrations.

## Contributing

Contributions, bug reports and improvement ideas are welcome through repository issues and pull requests. Please describe the test environment, reproduction steps and expected behavior when reporting a problem.

## License

No license file was included in the current source snapshot. Add an appropriate license once the project owner has decided how the source code, models, datasets and media may be used or redistributed.

---

**Shrimpie-Core / tambakPINTAR** — Computer vision and connected monitoring for data-informed aquaculture.
