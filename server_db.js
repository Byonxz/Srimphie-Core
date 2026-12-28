const http = require("http");
const fs = require("fs");
const path = require("path");

const PORT = 3001;
const DB_FILE = path.join(__dirname, "database_udang.json");
const DB_TMP_FILE = path.join(__dirname, "database_udang.json.tmp");

const SAVE_INTERVAL_MS = 60 * 1000;
const MAX_RECORDS = 500;

const STANDARDS = {
  ph:  { min: 7.5,   max: 8.5,   label: "pH" },
  do:  { min: 4.5,   max: 12.0,  label: "DO" },
    ec:  { min: 25.0,  max: 42.0,  label: "EC" },
    tds: { min: 15000, max: 32000, label: "TDS" }
};

let lastSensorSaveTime = 0;
let latestLiveSensors = { tds: null, ph: null, do: null, ec: null, updated_at: null };

function initDatabaseFile() {
  if (!fs.existsSync(DB_FILE)) {
    const initialData = {
      database_name: "tambakPINTAR_shrimpie_db",
      created_at: new Date().toISOString(),
      records: [],
      sensor_logs: []
    };
    fs.writeFileSync(DB_FILE, JSON.stringify(initialData, null, 2), "utf-8");
  }
}

function readDatabase() {
  try {
    initDatabaseFile();
    const raw = fs.readFileSync(DB_FILE, "utf-8");
    const parsed = JSON.parse(raw);
    return {
      database_name: parsed.database_name || "tambakPINTAR_shrimpie_db",
      created_at: parsed.created_at || new Date().toISOString(),
      records: Array.isArray(parsed.records) ? parsed.records : [],
      sensor_logs: Array.isArray(parsed.sensor_logs) ? parsed.sensor_logs : []
    };
  } catch (err) {
    return {
      database_name: "tambakPINTAR_shrimpie_db",
      created_at: new Date().toISOString(),
      records: [],
      sensor_logs: []
    };
  }
}

function writeDatabase(dbObj) {
  dbObj.updated_at = new Date().toISOString();
  if (dbObj.records.length > MAX_RECORDS) dbObj.records = dbObj.records.slice(0, MAX_RECORDS);
  if (dbObj.sensor_logs.length > MAX_RECORDS) dbObj.sensor_logs = dbObj.sensor_logs.slice(0, MAX_RECORDS);
  fs.writeFileSync(DB_TMP_FILE, JSON.stringify(dbObj, null, 2), "utf-8");
  fs.renameSync(DB_TMP_FILE, DB_FILE);
}

function evaluateSensors(payload) {
  const readings = {};
  const alerts = [];

  if (payload.parameter && payload.value !== undefined) {
    const key = String(payload.parameter).toLowerCase();
    readings[key] = Number(payload.value);
  } else {
    for (const key of Object.keys(STANDARDS)) {
      if (payload[key] !== undefined && payload[key] !== null) {
        readings[key] = Number(payload[key]);
      }
    }
  }

  for (const [key, val] of Object.entries(readings)) {
    if (Number.isNaN(val)) continue;
    latestLiveSensors[key] = val;
    latestLiveSensors.updated_at = new Date().toISOString();

    const rule = STANDARDS[key];
    if (rule && (val < rule.min || val > rule.max)) {
      const arah = val < rule.min ? "terlalu rendah" : "terlalu tinggi";
      alerts.push(`${rule.label} ${arah} (${val})`);
    }
  }

  return { readings, alerts, isAnomaly: alerts.length > 0 };
}

function setCorsHeaders(res) {
  res.setHeader("Access-Control-Allow-Origin", "*");
  res.setHeader("Access-Control-Allow-Methods", "GET, POST, DELETE, OPTIONS");
  res.setHeader("Access-Control-Allow-Headers", "Content-Type");
}

function sendJson(res, statusCode, data) {
  setCorsHeaders(res);
  res.writeHead(statusCode, { "Content-Type": "application/json; charset=utf-8" });
  res.end(JSON.stringify(data));
}

function readBody(req, callback) {
  let body = "";
  req.on("data", chunk => {
    body += chunk.toString("utf-8");
    if (body.length > 1e6) req.destroy();
  });
    req.on("end", () => {
      try {
        callback(null, JSON.parse(body || "{}"));
      } catch (err) {
        callback(err, null);
      }
    });
}

const server = http.createServer((req, res) => {
  const parsedUrl = new URL(req.url, `http://${req.headers.host || "127.0.0.1"}`);
  const pathname = parsedUrl.pathname;

  if (req.method === "OPTIONS") {
    setCorsHeaders(res);
    res.writeHead(204);
    res.end();
    return;
  }

  if (req.method === "GET" && pathname === "/api/health") {
    const db = readDatabase();
    sendJson(res, 200, {
      status: "online",
      server_file: "node_server.js",
      file: path.basename(DB_FILE),
             total_cv_records: db.records.length,
             total_sensor_logs: db.sensor_logs.length,
             live_sensors: latestLiveSensors
    });
    return;
  }

  if (req.method === "GET" && pathname === "/api/detections") {
    const db = readDatabase();
    const sorted = [...db.records].sort((a, b) => Number(b.id) - Number(a.id));
    sendJson(res, 200, { total: sorted.length, records: sorted });
    return;
  }

  if (req.method === "POST" && pathname === "/api/detections") {
    readBody(req, (err, payload) => {
      if (err) return sendJson(res, 400, { error: "Format JSON tidak valid", detail: err.message });

      const db = readDatabase();
      const speedVal = Number(payload.speed ?? payload.gerak ?? 0);
      const newRecord = {
        id: payload.id || Date.now(),
             time: payload.time || new Date().toLocaleString("id-ID"),
             dateFull: payload.dateFull || new Date().toDateString(),
             clock: payload.clock || new Date().toTimeString().slice(0, 5),
             pondId: payload.pondId || "tambak-a",
             pondName: payload.pondName || "Unit Shrimpie CV",
             count: Number(payload.count ?? payload.total ?? 0),
             length: Number(payload.length ?? payload.panjang ?? 0),
             weight: Number(payload.weight ?? payload.berat ?? 0),
             speed: speedVal,
             status: payload.status || (speedVal < 2.0 ? "Aktivitas Lemah" : "Aktivitas Normal"),
             source: payload.source || "Kamera Shrimpie CV",
             saved_at_iso: new Date().toISOString()
      };

      const idx = db.records.findIndex(r => String(r.id) === String(newRecord.id));
      if (idx >= 0) {
        db.records[idx] = { ...db.records[idx], ...newRecord };
      } else {
        db.records.unshift(newRecord);
      }
      writeDatabase(db);

      console.log(
        `[CV SAVED] ${newRecord.time} | Total: ${newRecord.count} ekor | ` +
        `Panjang: ${newRecord.length} cm | Berat: ${newRecord.weight} g | Gerak: ${newRecord.speed} px/s`
      );

      sendJson(res, 201, {
        message: "Hasil deteksi berhasil disimpan",
        record: newRecord,
        total_records: db.records.length
      });
    });
    return;
  }

  if (req.method === "GET" && pathname === "/api/sensors") {
    const db = readDatabase();
    sendJson(res, 200, {
      live: latestLiveSensors,
      total: db.sensor_logs.length,
      records: db.sensor_logs
    });
    return;
  }

  if (req.method === "POST" && pathname === "/api/sensors") {
    readBody(req, (err, payload) => {
      if (err) return sendJson(res, 400, { error: "Format JSON tidak valid", detail: err.message });

      const { readings, alerts, isAnomaly } = evaluateSensors(payload);
      if (Object.keys(readings).length === 0) {
        return sendJson(res, 400, { error: "Data sensor kosong / tidak dikenali" });
      }

      const now = Date.now();
      const dueForRoutineSave = (now - lastSensorSaveTime) >= SAVE_INTERVAL_MS;

      if (!isAnomaly && !dueForRoutineSave) {
        return sendJson(res, 200, {
          saved_to_disk: false,
          reason: "Buffer RAM aktif (menunggu interval 60 detik / kondisi normal)",
                        live: latestLiveSensors
        });
      }

      lastSensorSaveTime = now;
      const db = readDatabase();
      const entry = {
        id: now,
        time: new Date().toLocaleString("id-ID"),
             saved_at_iso: new Date().toISOString(),
             pondId: payload.pondId || "tambak-a",
             trigger: isAnomaly ? "ANOMALY" : "ROUTINE_60S",
             status: isAnomaly ? "Peringatan" : "Normal",
             alerts: alerts,
             data: readings
      };

      db.sensor_logs.unshift(entry);
      writeDatabase(db);

      if (isAnomaly) {
        console.log(`[SENSOR ANOMALY SAVED] ${entry.time} | ${alerts.join(", ")}`);
      } else {
        console.log(`[SENSOR ROUTINE SAVED] ${entry.time} | ${JSON.stringify(readings)}`);
      }

      sendJson(res, 201, {
        saved_to_disk: true,
        record: entry,
        total_sensor_logs: db.sensor_logs.length
      });
    });
    return;
  }

  if (req.method === "DELETE" && pathname.startsWith("/api/detections/")) {
    const targetId = decodeURIComponent(pathname.replace("/api/detections/", "")).trim();
    const db = readDatabase();
    const beforeLen = db.records.length;
    db.records = db.records.filter(r => String(r.id) !== targetId);
    writeDatabase(db);
    sendJson(res, 200, { deleted: beforeLen - db.records.length, total_records: db.records.length });
    return;
  }

  if (req.method === "DELETE" && pathname === "/api/detections") {
    const db = readDatabase();
    db.records = [];
    writeDatabase(db);
    sendJson(res, 200, { message: "Riwayat deteksi CV dikosongkan", total_records: 0 });
    return;
  }

  if (req.method === "DELETE" && pathname === "/api/sensors") {
    const db = readDatabase();
    db.sensor_logs = [];
    writeDatabase(db);
    sendJson(res, 200, { message: "Riwayat sensor air dikosongkan", total_sensor_logs: 0 });
    return;
  }

  sendJson(res, 404, { error: "Endpoint tidak ditemukan" });
});

initDatabaseFile();
server.listen(PORT, "0.0.0.0", () => {
  console.log("=================================================================");
  console.log(`[SUKSES] node_server.js aktif di http://0.0.0.0:${PORT}`);
  console.log(`[STORAGE] Interval rutin: ${SAVE_INTERVAL_MS / 1000}s | Anomali: Langsung | Max: ${MAX_RECORDS} log`);
  console.log(`[FILE DB] ${DB_FILE}`);
  console.log("=================================================================");
});
