import os
import time
from flask import Flask, jsonify, request, send_from_directory
from werkzeug.utils import secure_filename

from detector import detect_file, realtime_worker

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
UPLOAD_FOLDER = os.path.join(BASE_DIR, "uploads")
os.makedirs(UPLOAD_FOLDER, exist_ok=True)

app = Flask(__name__)
app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER


@app.after_request
def add_cors_headers(response):
    response.headers["Access-Control-Allow-Origin"] = "*"
    response.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
    response.headers["Access-Control-Allow-Headers"] = "Content-Type"
    return response


@app.route("/", methods=["GET"])
@app.route("/health", methods=["GET"])
def health():
    with realtime_worker.lock:
        metrics = dict(realtime_worker.latest_metrics)
        controls = dict(realtime_worker.controls)
    return jsonify({
        "status": "online",
        "service": "BACKEND_FLASK",
        "realtime_running": realtime_worker.running,
        "realtime_source": realtime_worker.source,
        "controls": controls,
        "metrics": metrics,
    }), 200


@app.route("/control", methods=["POST", "GET"])
def control():
    data = request.get_json(silent=True) or dict(request.args)
    updates = {}

    if "source" in data:
        src = int(data["source"]) if str(data["source"]).isdigit() else data["source"]
        realtime_worker.switch_source(src)

    for bool_key in ("use_rfdetr", "lite_mode", "sharpen_on", "show_overlay", "show_hud", "show_window", "trigger_record", "trigger_snapshot"):
        if bool_key in data:
            val = data[bool_key]
            updates[bool_key] = val if isinstance(val, bool) else str(val).lower() in ("1", "true", "yes", "on")

    if "zoom_level" in data:
        updates["zoom_level"] = max(1.0, min(3.0, float(data["zoom_level"])))
    if "conf_threshold" in data:
        updates["conf_threshold"] = max(0.20, min(0.90, float(data["conf_threshold"])))

    cfg = realtime_worker.update_controls(**updates)
    return jsonify({"status": "ok", "source": realtime_worker.source, "controls": cfg}), 200



@app.route("/panel", methods=["GET"])
def control_panel_page():
    return """<!doctype html>
<html lang="id">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>tambakPINTAR AI - Control Center</title>

<style>

:root {
    --bg: #0f172a;
    --card: #1e293b;
    --border: #334155;
    --blue: #38bdf8;
    --green: #10b981;
    --red: #ef4444;
    --muted: #94a3b8;
    --text: #f8fafc;
}

* {
    box-sizing: border-box;
}

body {
    margin: 0;
    padding: 24px;
    background: var(--bg);
    color: var(--text);
    font-family: system-ui, sans-serif;
}

.container {
    max-width: 1200px;
    margin: auto;
}

.header {
    display: flex;
    justify-content: space-between;
    align-items: center;
    flex-wrap: wrap;
    gap: 15px;
    margin-bottom: 25px;
}

.logo {
    font-size: 28px;
    font-weight: 800;
    color: var(--blue);
}

.subtitle {
    font-size: 13px;
    color: var(--muted);
    margin-top: 5px;
}

.version {
    background: #164e63;
    color: var(--blue);
    border-radius: 8px;
    padding: 8px 14px;
    font-size: 12px;
}

.card {
    background: var(--card);
    border: 1px solid var(--border);
    border-radius: 14px;
    padding: 20px;
    margin-bottom: 18px;
}

h2 {
    margin: 0 0 18px;
    font-size: 18px;
    color: var(--blue);
}

h3 {
    font-size: 14px;
    color: var(--muted);
    margin: 20px 0 12px;
}

.grid {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 12px;
}

.grid4 {
    display: grid;
    grid-template-columns: repeat(4, minmax(0, 1fr));
    gap: 12px;
}

.metric {
    padding: 16px;
    background: var(--bg);
    border: 1px solid var(--border);
    border-radius: 10px;
}

.metric-label {
    color: var(--muted);
    font-size: 12px;
    margin-bottom: 8px;
}

.metric-value {
    font-size: 25px;
    font-weight: 700;
    font-variant-numeric: tabular-nums;
}

.metric-unit {
    font-size: 11px;
    color: var(--muted);
    margin-top: 5px;
}

.status {
    font-size: 12px;
    font-weight: 700;
    display: inline-block;
    padding: 5px 10px;
    border-radius: 6px;
    background: #334155;
    color: var(--muted);
}

.online {
    color: #34d399;
    background: rgba(16,185,129,.15);
}

.offline {
    color: #f87171;
    background: rgba(239,68,68,.15);
}

button {
    width: 100%;
    min-height: 45px;
    padding: 12px;
    background: var(--bg);
    border: 1px solid #475569;
    border-radius: 8px;
    color: var(--text);
    cursor: pointer;
    font-weight: 600;
    transition: .2s;
}

button:hover {
    border-color: var(--blue);
    background: #334155;
}

button.active {
    background: #164e63;
    border-color: var(--blue);
    color: var(--blue);
}

button.danger {
    background: #881337;
    border-color: #fb7185;
}

button:disabled {
    opacity: .45;
    cursor: not-allowed;
}

.bar {
    height: 7px;
    background: #334155;
    border-radius: 10px;
    overflow: hidden;
    margin-top: 12px;
}

.fill {
    height: 100%;
    width: 0%;
    border-radius: 10px;
    transition: width .25s;
}

.row {
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 10px;
    margin: 12px 0;
    flex-wrap: wrap;
}

.control-row {
    background: var(--bg);
    padding: 14px;
    border-radius: 8px;
    margin-top: 12px;
}

input[type="range"] {
    width: 100%;
    accent-color: var(--blue);
}

input[type="checkbox"] {
    accent-color: var(--blue);
    width: 18px;
    height: 18px;
}

input[type="number"] {
    background: var(--bg);
    color: white;
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 12px;
    width: 100%;
}

.adc {
    color: var(--muted);
    font-family: monospace;
    font-size: 12px;
    margin-top: 10px;
}

.log {
    background: #020617;
    padding: 15px;
    border-radius: 8px;
    font-family: monospace;
    font-size: 12px;
    height: 180px;
    overflow-y: auto;
    line-height: 1.8;
    white-space: pre-wrap;
    overflow-wrap: anywhere;
}

.note {
    color: var(--muted);
    font-size: 12px;
    line-height: 1.7;
}

.camera-placeholder {
    background: var(--bg);
    border: 1px dashed #475569;
    padding: 25px;
    border-radius: 10px;
    text-align: center;
    margin-top: 12px;
    color: var(--muted);
}

@media(max-width: 700px) {
    body {
        padding: 12px;
    }

    .grid4 {
        grid-template-columns: repeat(2, minmax(0, 1fr));
    }

    .metric-value {
        font-size: 20px;
    }
}

</style>
</head>

<body>

<div class="container">

<!-- ===================================== -->
<!-- HEADER -->
<!-- ===================================== -->

<div class="header">
    <div>
        <div class="logo">tambakPINTAR AI</div>
        <div class="subtitle">
            Shrimpie Core | AI & IoT Remote Control Center
        </div>
    </div>

    <div class="version">
        SYSTEM V2.5
    </div>
</div>

<!-- ===================================== -->
<!-- SYSTEM STATUS -->
<!-- ===================================== -->

<div class="card">

    <h2>01. System Status</h2>

    <div class="grid4">

        <div class="metric">
            <div class="metric-label">FLASK AI :5005</div>
            <span id="aiStatus" class="status">Standby</span>
        </div>

        <div class="metric">
            <div class="metric-label">KOORDINATOR :5050</div>
            <span id="bridgeStatus" class="status">Standby</span>
        </div>

        <div class="metric">
            <div class="metric-label">NODE 01</div>
            <span id="node1Status" class="status">Standby</span>
        </div>

        <div class="metric">
            <div class="metric-label">NODE 02 ESP32</div>
            <span id="node2Status" class="status">Standby</span>
        </div>

    </div>

</div>

<!-- ===================================== -->
<!-- ESP32 LIVE MONITORING -->
<!-- ===================================== -->

<div class="card">

    <h2>02. ESP32 IoT Monitoring</h2>

    <div class="row">
        <strong>NODE_02 | Tambak 2</strong>
        <span id="espStatus" class="status">Standby</span>
    </div>

    <p class="note">
        ESP32 DevKit V1 | 4 Potensiometer B10K |
        Simulated Water Quality
    </p>

    <div class="grid4">

        <!-- PH -->

        <div class="metric">

            <div class="metric-label">pH | GPIO 34</div>

            <div id="phValue"
                 class="metric-value"
                 style="color:#38bdf8">--</div>

            <div class="metric-unit">pH Level</div>

            <div class="bar">
                <div id="phBar"
                     class="fill"
                     style="background:#38bdf8"></div>
            </div>

            <div id="phADC" class="adc">ADC: --</div>

        </div>

        <!-- TDS -->

        <div class="metric">

            <div class="metric-label">TDS | GPIO 35</div>

            <div id="tdsValue"
                 class="metric-value"
                 style="color:#f59e0b">--</div>

            <div class="metric-unit">ppm</div>

            <div class="bar">
                <div id="tdsBar"
                     class="fill"
                     style="background:#f59e0b"></div>
            </div>

            <div id="tdsADC" class="adc">ADC: --</div>

        </div>

        <!-- DO -->

        <div class="metric">

            <div class="metric-label">DO | GPIO 32</div>

            <div id="doValue"
                 class="metric-value"
                 style="color:#10b981">--</div>

            <div class="metric-unit">mg/L</div>

            <div class="bar">
                <div id="doBar"
                     class="fill"
                     style="background:#10b981"></div>
            </div>

            <div id="doADC" class="adc">ADC: --</div>

        </div>

        <!-- EC -->

        <div class="metric">

            <div class="metric-label">EC | GPIO 33</div>

            <div id="ecValue"
                 class="metric-value"
                 style="color:#c084fc">--</div>

            <div class="metric-unit">uS/cm</div>

            <div class="bar">
                <div id="ecBar"
                     class="fill"
                     style="background:#c084fc"></div>
            </div>

            <div id="ecADC" class="adc">ADC: --</div>

        </div>

    </div>

    <div class="row">
        <span class="note">Last Update</span>
        <span id="espLastSeen">--</span>
    </div>

    <div class="row">
        <span class="note">ESP32 Uptime</span>
        <span id="espUptime">--</span>
    </div>

    <div class="row">
        <span class="note">Data Mode</span>
        <span id="espMode">--</span>
    </div>

    <div class="row">
        <span class="note">Telemetry Endpoint</span>
        <span class="adc">/telemetry/NODE_02</span>
    </div>

</div>

<!-- ===================================== -->
<!-- AI METRICS -->
<!-- ===================================== -->

<div class="card">

    <h2>03. AI Real-Time Metrics</h2>

    <div class="grid4">

        <div class="metric">
            <div class="metric-label">Active Model</div>
            <div id="aiModel" class="metric-value">--</div>
        </div>

        <div class="metric">
            <div class="metric-label">FPS</div>
            <div id="aiFPS" class="metric-value">--</div>
        </div>

        <div class="metric">
            <div class="metric-label">Average FPS</div>
            <div id="aiAvgFPS" class="metric-value">--</div>
        </div>

        <div class="metric">
            <div class="metric-label">Total Udang</div>
            <div id="aiTotal" class="metric-value">--</div>
        </div>

        <div class="metric">
            <div class="metric-label">Rata-rata Panjang</div>
            <div id="aiLength" class="metric-value">--</div>
            <div class="metric-unit">cm</div>
        </div>

        <div class="metric">
            <div class="metric-label">Rata-rata Berat</div>
            <div id="aiWeight" class="metric-value">--</div>
            <div class="metric-unit">gram</div>
        </div>

        <div class="metric">
            <div class="metric-label">Keaktifan</div>
            <div id="aiMovement" class="metric-value">--</div>
            <div class="metric-unit">px/s</div>
        </div>

        <div class="metric">
            <div class="metric-label">Recording</div>
            <div id="aiRecording" class="metric-value">--</div>
        </div>

    </div>

</div>

<!-- ===================================== -->
<!-- CAMERA SOURCE -->
<!-- ===================================== -->

<div class="card">

    <h2>04. Camera Source</h2>

    <div class="row">
        <span class="note">Sumber kamera terpilih</span>
        <strong id="currentSource">--</strong>
    </div>

    <div class="grid">

        <button id="btnVideo"
                onclick="sendCtrl({source:'udang.mp4'})">
            Video udang.mp4
        </button>

        <button id="btnCam0"
                onclick="sendCtrl({source:0})">
            Webcam Laptop (0)
        </button>

        <button id="btnCam1"
                onclick="sendCtrl({source:1})">
            USB Camera (6)
        </button>

        <button disabled>
            ESP32 JPEG Gateway
        </button>

    </div>

    <h3>Custom Camera Index</h3>

    <div class="grid">

        <input id="cameraIndex"
               type="number"
               min="0"
               max="10"
               step="1"
               value="0">

        <button onclick="switchCustomCamera()">
            Apply Camera
        </button>

    </div>

    <div class="camera-placeholder">
        <strong>ESP32 JPEG FRAME GATEWAY</strong>
        <p class="note">
            HP → ESP32 → Flask AI → Dashboard
        </p>
        <span class="status">
            PENDING INTEGRATION
        </span>
    </div>

</div>

<!-- ===================================== -->
<!-- AI MODEL -->
<!-- ===================================== -->

<div class="card">

    <h2>05. AI Model Configuration</h2>

    <h3>Model Selection</h3>

    <div class="grid">

        <button id="btnYolo"
                onclick="sendCtrl({use_rfdetr:false})">
            YOLOv8
        </button>

        <button id="btnRF"
                onclick="sendCtrl({use_rfdetr:true})">
            RF-DETR
        </button>

    </div>

    <h3>Performance Mode</h3>

    <div class="grid">

        <button id="btnLite"
                onclick="sendCtrl({lite_mode:true})">
            LITE MODE
        </button>

        <button id="btnHigh"
                onclick="sendCtrl({lite_mode:false})">
            HIGH MODE
        </button>

    </div>

    <div class="control-row">

        <div class="row">
            <span>Digital Zoom</span>
            <strong id="zoomLabel">1.0x</strong>
        </div>

        <input type="range"
               id="zoomSlider"
               min="1"
               max="3"
               step="0.1"
               value="1"
               oninput="updateZoomLabel(this.value)"
               onchange="sendCtrl({
                   zoom_level:Number(this.value)
               })">

    </div>

    <div class="control-row">

        <div class="row">
            <span>Confidence Threshold</span>
            <strong id="confLabel">45%</strong>
        </div>

        <input type="range"
               id="confSlider"
               min="0.2"
               max="0.9"
               step="0.05"
               value="0.45"
               oninput="updateConfLabel(this.value)"
               onchange="sendCtrl({
                   conf_threshold:Number(this.value)
               })">

    </div>

    <div class="control-row">

        <label class="row">
            Segmentation Overlay
            <input type="checkbox"
                   id="overlayCheck"
                   onchange="sendCtrl({
                       show_overlay:this.checked
                   })">
        </label>

        <label class="row">
            Image Sharpening
            <input type="checkbox"
                   id="sharpenCheck"
                   onchange="sendCtrl({
                       sharpen_on:this.checked
                   })">
        </label>

        <label class="row">
            HUD Information
            <input type="checkbox"
                   id="hudCheck"
                   onchange="sendCtrl({
                       show_hud:this.checked
                   })">
        </label>

        <label class="row">
            OpenCV Desktop Window
            <input type="checkbox"
                   id="windowCheck"
                   onchange="sendCtrl({
                       show_window:this.checked
                   })">
        </label>

    </div>

</div>

<!-- ===================================== -->
<!-- RECORDING -->
<!-- ===================================== -->

<div class="card">

    <h2>06. Recording & Documentation</h2>

    <div class="grid">

        <button id="recordButton"
                class="danger"
                onclick="sendCtrl({
                    trigger_record:true
                })">
            Record Video 10s + CSV
        </button>

        <button onclick="sendCtrl({
                    trigger_snapshot:true
                })">
            Screenshot Detection
        </button>

    </div>

    <p class="note">
        File hasil dokumentasi disimpan pada folder
        BACKEND_FLASK/hasil_test.
    </p>

</div>

<!-- ===================================== -->
<!-- SYSTEM LOG -->
<!-- ===================================== -->

<div class="card">

    <h2>07. System Log</h2>

    <div id="systemLog" class="log"></div>

    <div style="margin-top:12px">
        <button onclick="clearLog()">
            Clear Log
        </button>
    </div>

</div>

<p class="note" style="text-align:center">
    tambakPINTAR AI V2.5 |
    Shrimpie Core |
    Local Development System
</p>

</div>

<script>

// =====================================
// CONFIGURATION
// =====================================

const BRIDGE_URL =
    window.location.protocol +
    "//" +
    window.location.hostname +
    ":5050";

const $ = id => document.getElementById(id);

let previousESPStatus = null;
let previousAIStatus = null;
let previousBridgeStatus = null;

let controlBusy = false;
let aiRunning = false;
let isRecording = false;

const logs = [];

// =====================================
// SYSTEM LOG
// =====================================

function addLog(message) {

    const time =
        new Date().toLocaleTimeString("id-ID");

    logs.push("[" + time + "] " + message);

    if (logs.length > 100) {
        logs.shift();
    }

    const box = $("systemLog");

    box.textContent = logs.join(String.fromCharCode(10));

    box.scrollTop = box.scrollHeight;
}

function clearLog() {

    logs.length = 0;

    $("systemLog").textContent = "";
}

// =====================================
// HTTP REQUEST
// =====================================

async function getJSON(url, options = {}) {

    const controller = new AbortController();

    const timer = setTimeout(
        () => controller.abort(),
        4000
    );

    try {

        const response = await fetch(url, {
            ...options,
            cache: "no-store",
            signal: controller.signal
        });

        if (!response.ok) {

            throw new Error(
                "HTTP " + response.status
            );
        }

        return await response.json();

    } finally {

        clearTimeout(timer);
    }
}

// =====================================
// STATUS HELPERS
// =====================================

function setStatus(id, online, label) {

    const element = $(id);

    element.textContent =
        label || (online ? "ONLINE" : "OFFLINE");

    element.className =
        "status " + (online ? "online" : "offline");
}

function setActive(id, active) {

    $(id).classList.toggle("active", Boolean(active));
}

function updateZoomLabel(value) {

    $("zoomLabel").textContent =
        Number(value).toFixed(1) + "x";
}

function updateConfLabel(value) {

    $("confLabel").textContent =
        Math.round(Number(value) * 100) + "%";
}

function formatNumber(value, decimals = 0) {

    if (!Number.isFinite(value)) {
        return "--";
    }

    return value.toFixed(decimals);
}

function formatUptime(ms) {

    if (!Number.isFinite(ms)) {
        return "--";
    }

    const seconds = Math.floor(ms / 1000);

    const hours = Math.floor(seconds / 3600);

    const minutes =
        Math.floor((seconds % 3600) / 60);

    const remaining = seconds % 60;

    return hours + "h " +
           minutes + "m " +
           remaining + "s";
}

// =====================================
// ESP32 SENSOR DISPLAY
// =====================================

const sensorConfig = {

    ph:  {max:14, decimals:2},
    tds: {max:40000, decimals:0},
    do:  {max:20, decimals:2},
    ec:  {max:60000, decimals:0}
};

function updateSensor(key, value, adc) {

    const config = sensorConfig[key];

    $(key + "Value").textContent =
        formatNumber(value, config.decimals);

    $(key + "ADC").textContent =
        "ADC: " + formatNumber(adc);

    const percent = Number.isFinite(value)
        ? Math.max(
            0,
            Math.min(100, value / config.max * 100)
          )
        : 0;

    $(key + "Bar").style.width = percent + "%";
}

function clearESP() {

    Object.keys(sensorConfig).forEach(key => {

        updateSensor(key, null, null);
    });

    $("espLastSeen").textContent = "--";
    $("espUptime").textContent = "--";
    $("espMode").textContent = "--";
}

// =====================================
// ESP32 NODE 02
// =====================================

async function refreshESP() {

    let online = false;

    try {

        const data = await getJSON(
            BRIDGE_URL + "/telemetry/NODE_02"
        );

        setStatus("bridgeStatus", true);

        if (previousBridgeStatus !== true) {
            addLog("Koordinator connected");
            previousBridgeStatus = true;
        }

        online =
            data.node_id === "NODE_02" &&
            data.online === true;

        if (online) {

            Object.keys(sensorConfig).forEach(key => {

                updateSensor(
                    key,
                    data[key],
                    data["adc_" + key]
                );
            });

            $("espLastSeen").textContent =
                Number.isFinite(data.last_seen)
                    ? new Date(
                        data.last_seen * 1000
                      ).toLocaleTimeString("id-ID")
                    : "--";

            $("espUptime").textContent =
                formatUptime(data.uptime_ms);

            $("espMode").textContent =
                data.data_mode || "--";

        } else {

            clearESP();
        }

    } catch (error) {

        setStatus(
            "bridgeStatus",
            false,
            "UNREACHABLE"
        );

        clearESP();

        if (previousBridgeStatus !== false) {

            addLog(
                "Koordinator error: " + error.message
            );

            previousBridgeStatus = false;
        }
    }

    setStatus("espStatus", online);
    setStatus("node2Status", online);

    if (previousESPStatus !== online) {

        addLog(
            "NODE_02 ESP32 " +
            (online ? "ONLINE" : "OFFLINE")
        );

        previousESPStatus = online;
    }
}

// =====================================
// NODE 01 MONITORING
// =====================================

async function refreshNode1() {

    try {

        const data = await getJSON(
            BRIDGE_URL + "/api/sensors"
        );

        const sensors = data.sensors || {};

        const count = Object.values(sensors)
            .filter(sensor =>
                sensor && sensor.online === true
            ).length;

        setStatus(
            "node1Status",
            count > 0,
            count > 0
                ? count + " SENSOR ONLINE"
                : "OFFLINE"
        );

    } catch (error) {

        setStatus("node1Status", false);
    }
}

// =====================================
// AI HEALTH
// =====================================

async function refreshAI() {

    try {

        const data = await getJSON("/health");

        const metrics = data.metrics || {};
        const controls = data.controls || {};

        aiRunning = data.realtime_running === true;

        isRecording = metrics.recording === true;

        setStatus(
            "aiStatus",
            true,
            aiRunning ? "RUNNING" : "IDLE"
        );

        if (previousAIStatus !== true) {

            addLog("Flask AI connected");

            previousAIStatus = true;
        }

        $("aiModel").textContent =
            controls.use_rfdetr
                ? "RF-DETR"
                : "YOLOv8";

        $("aiFPS").textContent =
            aiRunning
                ? formatNumber(metrics.fps, 1)
                : "--";

        $("aiAvgFPS").textContent =
            aiRunning
                ? formatNumber(metrics.avg_fps, 1)
                : "--";

        $("aiTotal").textContent =
            aiRunning
                ? formatNumber(metrics.total)
                : "--";

        $("aiLength").textContent =
            aiRunning
                ? formatNumber(metrics.panjang, 2)
                : "--";

        $("aiWeight").textContent =
            aiRunning
                ? formatNumber(metrics.berat, 2)
                : "--";

        $("aiMovement").textContent =
            aiRunning
                ? formatNumber(metrics.gerak, 2)
                : "--";

        $("aiRecording").textContent =
            isRecording
                ? "REC " +
                  formatNumber(metrics.record_elapsed, 1) +
                  "s"
                : "READY";

        $("recordButton").disabled =
            !aiRunning ||
            isRecording ||
            controlBusy;

        $("currentSource").textContent =
            String(data.realtime_source ?? "--");

        setActive("btnYolo", !controls.use_rfdetr);
        setActive("btnRF", controls.use_rfdetr);

        setActive("btnLite", controls.lite_mode);
        setActive("btnHigh", !controls.lite_mode);

        setActive(
            "btnVideo",
            data.realtime_source === "udang.mp4"
        );

        setActive(
            "btnCam0",
            data.realtime_source === 0
        );

        setActive(
            "btnCam1",
            data.realtime_source === 1
        );

        if (!controlBusy) {

            $("overlayCheck").checked =
                Boolean(controls.show_overlay);

            $("sharpenCheck").checked =
                Boolean(controls.sharpen_on);

            $("hudCheck").checked =
                Boolean(controls.show_hud);

            $("windowCheck").checked =
                Boolean(controls.show_window);

            if (
                document.activeElement !== $("zoomSlider")
            ) {

                $("zoomSlider").value =
                    controls.zoom_level ?? 1;

                updateZoomLabel(
                    $("zoomSlider").value
                );
            }

            if (
                document.activeElement !== $("confSlider")
            ) {

                $("confSlider").value =
                    controls.conf_threshold ?? 0.45;

                updateConfLabel(
                    $("confSlider").value
                );
            }
        }

    } catch (error) {

        aiRunning = false;

        setStatus("aiStatus", false);

        [
            "aiModel",
            "aiFPS",
            "aiAvgFPS",
            "aiTotal",
            "aiLength",
            "aiWeight",
            "aiMovement",
            "aiRecording",
            "currentSource"
        ].forEach(id => {

            $(id).textContent = "--";
        });

        $("recordButton").disabled = true;

        if (previousAIStatus !== false) {

            addLog("AI error: " + error.message);

            previousAIStatus = false;
        }
    }
}

// =====================================
// SEND AI CONTROL
// =====================================

async function sendCtrl(payload) {

    if (controlBusy) return;

    if (
        (payload.trigger_record ||
         payload.trigger_snapshot) &&
        !aiRunning
    ) {

        addLog("AI worker belum berjalan");

        return;
    }

    if (payload.trigger_record && isRecording) {

        addLog("Recording masih berlangsung");

        return;
    }

    controlBusy = true;

    try {

        const data = await getJSON("/control", {

            method: "POST",

            headers: {
                "Content-Type": "application/json"
            },

            body: JSON.stringify(payload)
        });

        if (data.status !== "ok") {

            throw new Error("Control rejected");
        }

        addLog(
            "Control accepted: " +
            JSON.stringify(payload)
        );

    } catch (error) {

        addLog(
            "Control failed: " + error.message
        );

    } finally {

        controlBusy = false;

        await refreshAI();
    }
}

// =====================================
// CUSTOM CAMERA
// =====================================

function switchCustomCamera() {

    const index = Number($("cameraIndex").value);

    if (
        !Number.isInteger(index) ||
        index < 0 ||
        index > 10
    ) {

        addLog("Camera index invalid");

        return;
    }

    sendCtrl({source:index});
}

// =====================================
// MAIN POLLING
// =====================================

async function refreshAll() {

    await Promise.allSettled([

        refreshAI(),

        refreshESP(),

        refreshNode1()
    ]);

    setTimeout(refreshAll, 1000);
}

// =====================================
// INITIALIZATION
// =====================================

addLog("tambakPINTAR Control Center V2.5");

addLog("Bridge: " + BRIDGE_URL);

addLog("Starting AI & IoT monitoring");

refreshAll();

</script>

</body>
</html>"""



@app.route("/uploads/<path:filename>", methods=["GET"])
def serve_upload(filename):
    return send_from_directory(app.config["UPLOAD_FOLDER"], filename)


@app.route("/detect", methods=["POST", "OPTIONS"])
def detect():
    if request.method == "OPTIONS":
        return "", 204

    if "file" not in request.files:
        return jsonify({"status": "error", "message": "Field 'file' tidak ditemukan"}), 400

    file = request.files["file"]
    if not file or file.filename == "":
        return jsonify({"status": "error", "message": "Nama file kosong"}), 400

    was_running = realtime_worker.running
    if was_running:
        realtime_worker.stop()

    safe_name = secure_filename(file.filename)
    stamp = time.strftime("%Y%m%d_%H%M%S")
    input_filename = f"in_{stamp}_{safe_name}"
    input_path = os.path.join(app.config["UPLOAD_FOLDER"], input_filename)
    file.save(input_path)

    ext = os.path.splitext(safe_name)[1].lower()
    out_ext = ext if ext in {".jpg", ".jpeg", ".png", ".bmp", ".webp"} else ".mp4"
    output_filename = f"out_{stamp}_{os.path.splitext(safe_name)[0]}{out_ext}"
    output_path = os.path.join(app.config["UPLOAD_FOLDER"], output_filename)

    try:
        summary = detect_file(input_path, output_path, stream_to_bridge=True)
    except Exception as e:
        if was_running:
            realtime_worker.start()
        return jsonify({"status": "error", "message": str(e)}), 500

    if was_running:
        realtime_worker.start()

    return jsonify({
        "status": "success",
        "output_url": f"http://127.0.0.1:5005/uploads/{output_filename}",
        **summary,
    }), 200


if __name__ == "__main__":
    realtime_worker.start()
    print("🚀 BACKEND_FLASK aktif:")
    print("   - Dashboard Utama : http://127.0.0.1:5050")
    print("   - Tab Remote Panel: http://127.0.0.1:5005/panel")
    app.run(host="0.0.0.0", port=5005, debug=False, threaded=True)