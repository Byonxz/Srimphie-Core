/* =====================================================================
   tambakPINTAR — IoT & Shrimpie CV v2.4 (Full Script + server_db.js Sync)
===================================================================== */

const AUTH_STORAGE_KEY = "tambakpintar_auth_user";
const USERS_STORAGE_KEY = "tambakpintar_registered_users";
const CONFIG_STORAGE_KEY = "tambakpintar_config";
const PONDS_STORAGE_KEY = "tambakpintar_custom_ponds";
const HISTORY_STORAGE_KEY = "tambakpintar_history_records";
const DB_SERVER_URL = "http://127.0.0.1:3001";
const GOOGLE_CLIENT_ID = "ISI_DENGAN_GOOGLE_CLIENT_ID_KAMU.apps.googleusercontent.com";

const DEFAULT_CONFIG = {
  bridgeUrl: "http://127.0.0.1:5050",
  deviceId: "1f42a0df-72fb-4c52-88b3-58b92d824fe3",
  deviceName: "Shrimpie 1",
  supabaseUrl: "",
  supabaseKey: "",
  theme: "dark",
  lang: "id",
};

const I18N_DICT = {
  id: {
    heroBadge: "Smart Aquaculture • Shrimpie CV & IoT",
    heroDesc:
      "Kami merancang sistem pemantauan anco cerdas berbasis visi komputer YOLOv8, telemetri IoT, dan rekomendasi budidaya untuk tambak udang modern — hari ini dan untuk panen berkelanjutan.",
    heroCta: "Mulai Pantau Kolam",
    navHome: "Beranda",
    navWebgis: "WebGIS",
    navAi: "Rekomendasi AI",
    navHistory: "Riwayat",
    navSettings: "Pengaturan",
    searchPlaceholder: "Cari...",
    bannerSub: "Pemantauan & Analisis Budidaya Udang Vaname Berbasis Visi Komputer & IoT",
    tabActivity: "Aktivitas & Kamera Anco",
    tabRec: "Rekomendasi Penanganan",
    tabAnalysis: "Analisis Pertumbuhan",
    tabMap: "Peta & Lokasi Tambak",
  },
  en: {
    heroBadge: "Smart Aquaculture • Shrimpie CV & IoT",
    heroDesc:
      "We build intelligent lift-net monitoring powered by YOLOv8 computer vision, IoT telemetry, and cultivation insights for modern shrimp farms — today and for sustainable harvests.",
    heroCta: "Start Monitoring",
    navHome: "Home",
    navWebgis: "WebGIS",
    navAi: "AI Advisor",
    navHistory: "History",
    navSettings: "Settings",
    searchPlaceholder: "Search...",
    bannerSub: "Vannamei Shrimp Aquaculture Monitoring & Analysis Powered by Computer Vision & IoT",
    tabActivity: "Activity & Lift-Net Cam",
    tabRec: "Handling Recommendations",
    tabAnalysis: "Growth Analysis",
    tabMap: "Pond Map & Location",
  },
};

const APP_STATE = {
  config: { ...DEFAULT_CONFIG },
  activeView: "beranda",
  activeSubtab: "aktivitas",
  refreshSecondsLeft: 5,
  camActive: false,
  camStream: null,
  yoloConnected: false,
  aiDetectOn: true,
  selectedPond: "",
  mapInstance: null,
  mapLayerGroup: null,
  normalTileLayer: null,
  satelliteTileLayer: null,
  selectedWebgisItem: null,
  historyFilter: "",
};

// Dimulai kosong agar lokasi & hasil ditambahkan sendiri oleh pengguna
const POND_PROFILES = {};
let HISTORY_RECORDS = [];
const expandedDailyDates = new Set();

let lastNonZeroLiveSnapshot = null;
let autoSavedOnDisconnect = false;
let isCheckingBridge = false;
const LIVE_SESSION_SERIES = {
  panjang: [],
  berat: [],
  gerak: [],
};
const MAX_LIVE_SESSION_POINTS = 30;

/* =====================================================================
   UTILITY, ANIMATION & STORAGE
===================================================================== */
let toastTimeout = null;

function triggerEnterAnimation(el, className) {
  if (!el) return;
  el.classList.remove(className);
  void el.offsetWidth;
  el.classList.add(className);
}

function showToast(message) {
  const toast = document.getElementById("appToast");
  if (!toast) return;
  toast.textContent = message;
  toast.classList.remove("hidden");
  triggerEnterAnimation(toast, "tp-tab-enter");
  clearTimeout(toastTimeout);
  toastTimeout = setTimeout(() => {
    toast.classList.add("hidden");
  }, 3000);
}

function escapeHtml(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function getInitials(name = "TP") {
  const parts = String(name).trim().split(/\s+/).filter(Boolean);
  if (parts.length === 0) return "TP";
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
  return (parts[0][0] + parts[parts.length - 1][0]).toUpperCase();
}

function parseRecordDateObj(waktuStr = "") {
  const parts = String(waktuStr).trim().split(" ")[0];
  if (/^\d{2}\/\d{2}\/\d{4}$/.test(parts)) {
    const [d, m, y] = parts.split("/").map(Number);
    return new Date(y, m - 1, d);
  }
  const iso = new Date(parts);
  return Number.isNaN(iso.getTime()) ? new Date() : iso;
}

function toIsoDateInput(dateObj) {
  const pad = (n) => String(n).padStart(2, "0");
  return `${dateObj.getFullYear()}-${pad(dateObj.getMonth() + 1)}-${pad(dateObj.getDate())}`;
}

function formatShortDayMonth(dateObj) {
  const months = ["Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des"];
  const dd = String(dateObj.getDate()).padStart(2, "0");
  return `${dd} ${months[dateObj.getMonth()] || ""}`;
}

function saveHistoryStorage() {
  try {
    localStorage.setItem(HISTORY_STORAGE_KEY, JSON.stringify(HISTORY_RECORDS));
  } catch {
    // Abaikan jika storage penuh
  }
}

function loadHistoryStorage() {
  try {
    const raw = localStorage.getItem(HISTORY_STORAGE_KEY);
    if (raw) {
      const parsed = JSON.parse(raw);
      if (Array.isArray(parsed)) {
        HISTORY_RECORDS = parsed;
        return;
      }
    }
  } catch {
    // Tetap kosong jika rusak
  }
  HISTORY_RECORDS = [];
}

function saveCustomPondsStorage() {
  try {
    localStorage.setItem(PONDS_STORAGE_KEY, JSON.stringify(POND_PROFILES));
  } catch {
    // Abaikan jika storage penuh
  }
}

function loadCustomPondsStorage() {
  Object.keys(POND_PROFILES).forEach((k) => delete POND_PROFILES[k]);
  try {
    const raw = localStorage.getItem(PONDS_STORAGE_KEY);
    if (!raw) return;
    const saved = JSON.parse(raw);
    if (saved && typeof saved === "object") {
      Object.entries(saved).forEach(([name, p]) => {
        POND_PROFILES[name] = { ...p };
      });
    }
  } catch {
    // Tetap kosong jika rusak
  }
}

function loadConfig() {
  try {
    const raw = localStorage.getItem(CONFIG_STORAGE_KEY);
    if (raw) {
      APP_STATE.config = { ...DEFAULT_CONFIG, ...JSON.parse(raw) };
    }
  } catch {
    APP_STATE.config = { ...DEFAULT_CONFIG };
  }
  applyTheme(APP_STATE.config.theme);
  applyLang(APP_STATE.config.lang);
  populateSettingsForm();
}

function saveConfig() {
  localStorage.setItem(CONFIG_STORAGE_KEY, JSON.stringify(APP_STATE.config));
}

/* =====================================================================
   KONFIRMASI HAPUS 2 KALI & SINKRONISASI server_db.js
===================================================================== */
function confirmDoubleDelete(summaryLabel) {
  const firstConfirm = window.confirm(
    `Konfirmasi (1/2): Yakin ingin menghapus ${summaryLabel}?`
  );
  if (!firstConfirm) return false;

  const secondConfirm = window.confirm(
    `Konfirmasi terakhir (2/2): Data "${summaryLabel}" akan dihapus permanen. Lanjutkan hapus?`
  );
  return secondConfirm;
}

function extractPondFromPondName(pondNameStr = "") {
  const match = String(pondNameStr).match(/\(([^)]+)\)/);
  if (match && match[1]) return match[1].trim();
  const keys = Object.keys(POND_PROFILES);
  const found = keys.find((k) => String(pondNameStr).toLowerCase().includes(k.toLowerCase()));
  return found || APP_STATE.selectedPond || "";
}

async function fetchHistoryFromDbServer() {
  try {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 900);
    const res = await fetch(`${DB_SERVER_URL}/api/detections`, {
      signal: controller.signal,
    });
    clearTimeout(timer);
    if (!res.ok) return;

    const json = await res.json();
    const dbList = Array.isArray(json.records) ? json.records : Array.isArray(json) ? json : [];
    if (dbList.length === 0) return;

    const mapped = dbList.map((item) => {
      const unitStr = item.pondName || item.unit || APP_STATE.config.deviceName;
      return {
        id: item.id ?? Date.now(),
        pond: item.pond || extractPondFromPondName(unitStr),
        unit: unitStr,
        waktu: item.time || item.waktu || "-",
        panjang: Number(item.length ?? item.panjang ?? 0).toFixed(2),
        berat: Number(item.weight ?? item.berat ?? 0).toFixed(2),
        gerak: Number(item.speed ?? item.gerak ?? 0).toFixed(2),
        gps: item.gps || "-",
        video: item.video || "shrimpie_db.mp4",
      };
    });

    const existingIds = new Set(HISTORY_RECORDS.map((r) => String(r.id)));
    const freshOnes = mapped.filter((m) => !existingIds.has(String(m.id)));
    if (freshOnes.length > 0) {
      HISTORY_RECORDS = [...freshOnes, ...HISTORY_RECORDS];
      saveHistoryStorage();
      renderHistoryTable();
      renderSparklines();
      renderAnalysisTabAll();
    }
  } catch {
    // Tetap pakai penyimpanan lokal jika server_db.js belum dijalankan
  }
}

async function saveHistoryRecordToDb(record, totalCount = 1) {
  saveHistoryStorage();
  const now = new Date();
  const pondKey = record.pond || extractPondFromPondName(record.unit);
  const pondSlug = pondKey ? pondKey.toLowerCase().replace(/[^a-z0-9]+/g, "-") : "tambak";

  try {
    const res = await fetch(`${DB_SERVER_URL}/api/detections`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        id: record.id,
        time: record.waktu,
        dateFull: now.toDateString(),
        clock: now.toTimeString().slice(0, 5),
        pondId: pondSlug,
        pondName: record.unit,
        count: totalCount,
        length: parseFloat(record.panjang) || 0,
        weight: parseFloat(record.berat) || 0,
        speed: parseFloat(record.gerak) || 0,
        source: "Dashboard tambakPINTAR",
      }),
    });
    if (res.ok) {
      const data = await res.json();
      if (data?.record?.id) {
        record.id = data.record.id;
        saveHistoryStorage();
      }
      return true;
    }
  } catch {
    // Tersimpan di localStorage bila server_db.js belum menyala
  }
  return false;
}

async function deleteHistoryRecordFromDb(record) {
  if (record?.id === undefined || record?.id === null) return;
  try {
    await fetch(`${DB_SERVER_URL}/api/detections/${encodeURIComponent(String(record.id))}`, {
      method: "DELETE",
    });
  } catch {
    // Abaikan jika server_db.js belum menyala
  }
}

/* =====================================================================
   DATA TERFILTER PER LOKASI / KOLAM TERPILIH
===================================================================== */
function getRecordsForSelectedPond() {
  const pond = APP_STATE.selectedPond;
  if (!pond) return [];
  return HISTORY_RECORDS.filter((r) => {
    const unitLower = String(r.unit || "").toLowerCase();
    const pondNameLower = String(pond).toLowerCase();
    return r.pond === pond || unitLower.includes(`(${pondNameLower})`) || unitLower === pondNameLower;
  });
}

function getSeriesForSelectedPond(metricKey) {
  if (Array.isArray(LIVE_SESSION_SERIES[metricKey]) && LIVE_SESSION_SERIES[metricKey].length > 0) {
    return LIVE_SESSION_SERIES[metricKey];
  }

  const pond = APP_STATE.selectedPond;
  if (!pond || !POND_PROFILES[pond]) return [];

  const recs = [...getRecordsForSelectedPond()].reverse();
  if (recs.length > 0) {
    return recs.map((r) => ({
      date: r.waktu || "-",
      value: parseFloat(r[metricKey]) || 0,
    }));
  }

  const profile = POND_PROFILES[pond];
  const initialVal = Number(profile[metricKey]) || 0;
  return [
    {
      date: profile.tanggal || "-",
      value: initialVal,
    },
  ];
}

/* =====================================================================
   SCROLL & SECTION NAVIGATION
===================================================================== */
function scrollToTopHero() {
  document.getElementById("loginGate")?.classList.add("hidden");
  window.scrollTo({ top: 0, behavior: "smooth" });
}

function scrollToDashboardView(targetView = "beranda") {
  document.getElementById("loginGate")?.classList.add("hidden");
  switchView(targetView);
  const shell = document.getElementById("appShell");
  if (shell) {
    shell.scrollIntoView({ behavior: "smooth", block: "start" });
  }
}

function openLoginGate(mode = "login") {
  document.getElementById("loginGate")?.classList.remove("hidden");
  setAuthMode(mode);
}

function closeLoginGate() {
  document.getElementById("loginGate")?.classList.add("hidden");
}

function updateFloatingScrollBtn() {
  const btn = document.getElementById("btnFloatingScrollTop");
  if (!btn) return;
  btn.classList.toggle("hidden", window.scrollY < 320);
}

/* =====================================================================
   QUICK SEARCH / COMMAND PALETTE
===================================================================== */
function getQuickSearchItems() {
  return [
    { label: "Beranda & Kamera Anco", type: "Menu", action: () => scrollToDashboardView("beranda") },
    { label: "WebGIS Peta Tambak", type: "Menu", action: () => scrollToDashboardView("webgis") },
    { label: "Rekomendasi AI Advisor", type: "Menu", action: () => scrollToDashboardView("ai") },
    { label: "Riwayat Deteksi & CRUD", type: "Menu", action: () => scrollToDashboardView("riwayat") },
    { label: "Pengaturan & Tambah Lokasi Kolam", type: "Menu", action: () => scrollToDashboardView("pengaturan") },
    {
      label: "Subtab: Analisis Pertumbuhan",
      type: "Tab",
      action: () => {
        scrollToDashboardView("beranda");
        switchSubtab("analisis");
      },
    },
    {
      label: "Subtab: Rekomendasi Penanganan",
      type: "Tab",
      action: () => {
        scrollToDashboardView("beranda");
        switchSubtab("rekomendasi");
      },
    },
    ...Object.keys(POND_PROFILES).map((pond) => ({
      label: `Pilih Lokasi/Kolam: ${pond}`,
      type: "Lokasi",
      action: () => {
        syncPondContext(pond);
        rebuildPondDropdowns();
        renderSparklines();
        renderAnalysisTabAll();
        scrollToDashboardView("beranda");
      },
    })),
  ];
}

function renderQuickSearchResults(query = "") {
  const list = document.getElementById("quickSearchResults");
  if (!list) return;
  const q = query.trim().toLowerCase();
  const items = getQuickSearchItems();
  const filtered = q
    ? items.filter((item) => item.label.toLowerCase().includes(q) || item.type.toLowerCase().includes(q))
    : items;

  list.innerHTML = "";
  if (filtered.length === 0) {
    list.innerHTML = `<li style="padding:12px;text-align:center;color:var(--text-muted);font-size:0.82rem;">Tidak ada hasil untuk "${escapeHtml(query)}"</li>`;
    return;
  }

  filtered.forEach((item) => {
    const li = document.createElement("li");
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "search-result-btn";
    btn.innerHTML = `<span>${escapeHtml(item.label)}</span><span class="search-result-type">${escapeHtml(item.type)}</span>`;
    btn.addEventListener("click", () => {
      closeSearchModal();
      item.action();
    });
    li.appendChild(btn);
    list.appendChild(li);
  });
}

function openSearchModal() {
  const modal = document.getElementById("searchModal");
  const input = document.getElementById("quickSearchInput");
  if (!modal) return;
  modal.classList.remove("hidden");
  renderQuickSearchResults("");
  if (input) {
    input.value = "";
    setTimeout(() => input.focus(), 30);
  }
}

function closeSearchModal() {
  document.getElementById("searchModal")?.classList.add("hidden");
}

/* =====================================================================
   AUTH (EMAIL/PASSWORD, REGISTRASI & GOOGLE SIGN-IN)
===================================================================== */
function showAuthFeedback(message, type = "error") {
  const el = document.getElementById("authFeedback");
  if (!el) return;
  el.textContent = message;
  el.classList.remove("hidden", "error", "success");
  el.classList.add(type);
}

function clearAuthFeedback() {
  const el = document.getElementById("authFeedback");
  if (!el) return;
  el.textContent = "";
  el.classList.add("hidden");
  el.classList.remove("error", "success");
}

function setAuthMode(mode) {
  const isLogin = mode === "login";
  document.getElementById("tabAuthLogin")?.classList.toggle("active", isLogin);
  document.getElementById("tabAuthRegister")?.classList.toggle("active", !isLogin);
  document.getElementById("localLoginForm")?.classList.toggle("hidden", !isLogin);
  document.getElementById("localRegisterForm")?.classList.toggle("hidden", isLogin);
  clearAuthFeedback();
}

async function hashPassword(password) {
  const data = new TextEncoder().encode(password);
  const hashBuffer = await crypto.subtle.digest("SHA-256", data);
  return Array.from(new Uint8Array(hashBuffer))
    .map((b) => b.toString(16).padStart(2, "0"))
    .join("");
}

function getRegisteredUsers() {
  try {
    const raw = localStorage.getItem(USERS_STORAGE_KEY);
    return raw ? JSON.parse(raw) : [];
  } catch {
    return [];
  }
}

function saveRegisteredUsers(users) {
  localStorage.setItem(USERS_STORAGE_KEY, JSON.stringify(users));
}

function applyLoggedInUser(user) {
  const headerName = document.getElementById("headerUserName");
  const headerEmail = document.getElementById("headerUserEmail");
  const headerAvatar = document.getElementById("headerUserAvatar");
  const headerChip = document.getElementById("headerUserChip");
  const heroGreeting = document.getElementById("heroGreeting");
  const btnLogout = document.getElementById("btnLogout");

  if (headerName) headerName.textContent = user.name;
  if (headerEmail) headerEmail.textContent = user.email;
  if (headerAvatar) {
    if (user.picture) {
      headerAvatar.innerHTML = `<img src="${escapeHtml(user.picture)}" alt="${escapeHtml(user.name)}" style="width:100%;height:100%;border-radius:999px;object-fit:cover;" />`;
    } else {
      headerAvatar.textContent = getInitials(user.name);
    }
  }
  if (headerChip) headerChip.title = `${user.name} • ${user.email}`;
  if (heroGreeting) heroGreeting.textContent = `Selamat Datang, ${user.name}`;
  if (btnLogout) btnLogout.textContent = "Keluar";

  if (APP_STATE.activeView === "webgis" && APP_STATE.mapInstance) {
    setTimeout(() => APP_STATE.mapInstance.invalidateSize(), 120);
  }
}

function saveSession(user) {
  localStorage.setItem(AUTH_STORAGE_KEY, JSON.stringify(user));
  applyLoggedInUser(user);
  closeLoginGate();
  scrollToDashboardView("beranda");
  showToast(`Masuk sebagai ${user.name}`);
}

function restoreSession() {
  const raw = localStorage.getItem(AUTH_STORAGE_KEY);
  if (!raw) return;
  try {
    const user = JSON.parse(raw);
    if (user && user.email) {
      applyLoggedInUser(user);
    }
  } catch {
    localStorage.removeItem(AUTH_STORAGE_KEY);
  }
}

function handleAuthButtonClick() {
  const raw = localStorage.getItem(AUTH_STORAGE_KEY);
  if (!raw) {
    openLoginGate("login");
    return;
  }
  stopWebcam();
  localStorage.removeItem(AUTH_STORAGE_KEY);
  if (window.google?.accounts?.id) {
    google.accounts.id.disableAutoSelect();
  }
  const headerName = document.getElementById("headerUserName");
  const headerEmail = document.getElementById("headerUserEmail");
  const headerAvatar = document.getElementById("headerUserAvatar");
  const heroGreeting = document.getElementById("heroGreeting");
  const btnLogout = document.getElementById("btnLogout");

  if (headerName) headerName.textContent = "Pengguna";
  if (headerEmail) headerEmail.textContent = "Mode Publik";
  if (headerAvatar) headerAvatar.textContent = "TP";
  if (heroGreeting) heroGreeting.textContent = "Selamat Datang, Pengguna";
  if (btnLogout) btnLogout.textContent = "Masuk";

  showToast("Anda telah keluar dari sesi");
}

async function handleRegisterSubmit(event) {
  event.preventDefault();
  clearAuthFeedback();

  const name = document.getElementById("regName").value.trim();
  const email = document.getElementById("regEmail").value.trim().toLowerCase();
  const password = document.getElementById("regPassword").value;

  if (!name || !email || password.length < 6) {
    showAuthFeedback("Lengkapi nama, email valid, dan password minimal 6 karakter.", "error");
    return;
  }

  const users = getRegisteredUsers();
  if (users.some((u) => u.email === email)) {
    showAuthFeedback("Email sudah terdaftar. Silakan pindah ke tab Masuk.", "error");
    return;
  }

  const passwordHash = await hashPassword(password);
  const newAccount = {
    name,
    email,
    passwordHash,
    provider: "local",
    createdAt: new Date().toISOString(),
  };

  users.push(newAccount);
  saveRegisteredUsers(users);
  event.target.reset();

  saveSession({
    name: newAccount.name,
    email: newAccount.email,
    provider: "local",
  });
}

async function handleLoginSubmit(event) {
  event.preventDefault();
  clearAuthFeedback();

  const email = document.getElementById("loginEmail").value.trim().toLowerCase();
  const password = document.getElementById("loginPassword").value;
  const users = getRegisteredUsers();

  if (users.length === 0) {
    showAuthFeedback("Belum ada akun terdaftar di perangkat ini. Silakan klik Daftar Akun.", "error");
    return;
  }

  const found = users.find((u) => u.email === email);
  if (!found) {
    showAuthFeedback("Email belum terdaftar. Silakan buat akun di tab Daftar Akun.", "error");
    return;
  }

  const passwordHash = await hashPassword(password);
  if (found.passwordHash !== passwordHash) {
    showAuthFeedback("Password salah. Silakan coba lagi.", "error");
    return;
  }

  event.target.reset();
  saveSession({
    name: found.name,
    email: found.email,
    provider: "local",
  });
}

function parseJwt(token) {
  const base64Url = token.split(".")[1];
  const base64 = base64Url.replace(/-/g, "+").replace(/_/g, "/");
  const jsonPayload = decodeURIComponent(
    atob(base64)
      .split("")
      .map((c) => "%" + ("00" + c.charCodeAt(0).toString(16)).slice(-2))
      .join("")
  );
  return JSON.parse(jsonPayload);
}

function handleGoogleCredentialResponse(response) {
  try {
    const payload = parseJwt(response.credential);
    saveSession({
      name: payload.name || "Pengguna Tambak Pintar",
      email: payload.email,
      picture: payload.picture || "",
      provider: "google",
    });
  } catch (error) {
    console.error("Gagal memproses login Google:", error);
    showAuthFeedback("Gagal memproses login Google.", "error");
  }
}

function initGoogleLogin() {
  const container = document.getElementById("googleSignInBtn");
  if (!container || !window.google?.accounts?.id) return;
  if (!GOOGLE_CLIENT_ID || GOOGLE_CLIENT_ID.startsWith("ISI_DENGAN_")) {
    container.innerHTML = `<small style="color:var(--text-muted);font-size:0.75rem;">Google Sign-In belum dikonfigurasi.</small>`;
    return;
  }

  google.accounts.id.initialize({
    client_id: GOOGLE_CLIENT_ID,
    callback: handleGoogleCredentialResponse,
  });

  google.accounts.id.renderButton(container, {
    theme: "outline",
    size: "large",
    text: "signin_with",
    shape: "rectangular",
  });
}

/* =====================================================================
   CLOCK & AUTO REFRESH TIMER (5s)
===================================================================== */
function syncLiveClock() {
  const now = new Date();
  const englishDate = now.toLocaleDateString("en-US", {
    weekday: "long",
    day: "numeric",
    month: "long",
    year: "numeric",
  });
  const indoDate = now.toLocaleDateString("id-ID", {
    day: "numeric",
    month: "long",
    year: "numeric",
  });

  const pad = (n) => String(n).padStart(2, "0");
  const hudTime = `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())} ${pad(now.getHours())}:${pad(now.getMinutes())}:${pad(now.getSeconds())}`;

  const loginLiveDate = document.getElementById("loginLiveDate");
  const loginLiveTime = document.getElementById("loginLiveTime");
  const heroDateBadge = document.getElementById("heroDateBadge");
  const clockDate = document.getElementById("clockDate");
  const clockTime = document.getElementById("clockTime");
  const hudTimestamp = document.getElementById("hudTimestamp");
  const refreshTimer = document.getElementById("refreshTimer");

  const activeProfile = APP_STATE.selectedPond ? POND_PROFILES[APP_STATE.selectedPond] : null;
  const docText = activeProfile ? `DOC ${activeProfile.doc || 0} Hari` : "Belum ada lokasi";

  if (loginLiveDate) loginLiveDate.textContent = englishDate;
  if (loginLiveTime) loginLiveTime.textContent = now.toTimeString().slice(0, 8);
  if (heroDateBadge) heroDateBadge.textContent = `${indoDate} • ${docText}`;
  if (clockDate) clockDate.textContent = englishDate;
  if (clockTime) clockTime.textContent = now.toTimeString().slice(0, 5);
  if (hudTimestamp) hudTimestamp.textContent = hudTime;

  APP_STATE.refreshSecondsLeft -= 1;
  if (APP_STATE.refreshSecondsLeft <= 0) {
    APP_STATE.refreshSecondsLeft = 5;
  }
  if (refreshTimer) {
    refreshTimer.textContent = `${APP_STATE.refreshSecondsLeft}s`;
  }
}

/* =====================================================================
   NAVIGATION, SUBTABS, THEME & LANGUAGE
===================================================================== */
function switchView(viewName) {
  APP_STATE.activeView = viewName;

  document.querySelectorAll(".page-view").forEach((el) => {
    const isTarget = el.id === `view-${viewName}`;
    el.classList.toggle("hidden", !isTarget);
    el.classList.toggle("active", isTarget);
    if (isTarget) {
      triggerEnterAnimation(el, "tp-page-enter");
    }
  });

  document.querySelectorAll(".top-nav-item").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.view === viewName);
  });

  if (viewName === "webgis") {
    initWebgisMap();
    renderWebgisListsAndMarkers();
    setTimeout(() => {
      if (APP_STATE.mapInstance) APP_STATE.mapInstance.invalidateSize();
    }, 150);
  } else if (viewName === "pengaturan") {
    renderPondCrudList();
  } else if (viewName === "riwayat") {
    renderHistoryTable();
  } else if (viewName === "ai") {
    rebuildPondDropdowns();
    syncPondContext(APP_STATE.selectedPond);
  }
}

function switchSubtab(tabName) {
  APP_STATE.activeSubtab = tabName;
  document.querySelectorAll(".subtab").forEach((btn) => {
    const active = btn.dataset.subtab === tabName;
    btn.classList.toggle("active", active);
    btn.setAttribute("aria-selected", String(active));
  });

  document.querySelectorAll(".tab-panel").forEach((panel) => {
    const match = panel.id === `panel-${tabName}`;
    panel.classList.toggle("hidden", !match);
    panel.classList.toggle("active", match);
    if (match) {
      triggerEnterAnimation(panel, "tp-tab-enter");
    }
  });

  if (tabName === "analisis") {
    renderAnalysisTabAll();
  } else if (tabName === "peta") {
    renderPondMiniCards();
  }
}

function applyTheme(theme) {
  APP_STATE.config.theme = theme;
  document.documentElement.setAttribute("data-theme", theme);
  const themeLabel = document.getElementById("themeLabelText");
  const themeBtn = document.getElementById("btnThemeToggle");
  if (themeLabel) {
    themeLabel.textContent = theme === "dark" ? "Terang" : "Gelap";
  }
  if (themeBtn) {
    themeBtn.title = theme === "dark" ? "Ubah ke Mode Terang" : "Ubah ke Mode Gelap";
  }
  saveConfig();
}

function toggleTheme() {
  const next = APP_STATE.config.theme === "dark" ? "light" : "dark";
  applyTheme(next);
  showToast(`Tema diubah ke mode ${next === "dark" ? "Gelap" : "Terang"}`);
}

function applyLang(lang) {
  APP_STATE.config.lang = lang;
  document.documentElement.setAttribute("lang", lang);
  const langBtn = document.getElementById("btnLangToggle");
  if (langBtn) {
    const strong = langBtn.querySelector("strong");
    if (strong) strong.textContent = lang.toUpperCase();
  }
  const dict = I18N_DICT[lang] || I18N_DICT.id;
  document.querySelectorAll("[data-i18n]").forEach((el) => {
    const key = el.getAttribute("data-i18n");
    if (dict[key]) {
      el.textContent = dict[key];
    }
  });
  saveConfig();
}

function toggleLang() {
  const next = APP_STATE.config.lang === "id" ? "en" : "id";
  applyLang(next);
  showToast(next === "id" ? "Bahasa: Indonesia" : "Language: English");
}

/* =====================================================================
   CAMERA, PYTHON BRIDGE & RECORDING
===================================================================== */
async function toggleWebcam() {
  const pillCam = document.getElementById("pillCam");
  const btnToggleCam = document.getElementById("btnToggleCam");
  const videoEl = document.getElementById("webcamVideo");
  const standbyEl = document.getElementById("cameraStandby");
  const footerLeft = document.getElementById("camFooterLeft");

  if (APP_STATE.camActive) {
    stopWebcam();
    showToast("Kamera laptop dimatikan");
    return;
  }

  try {
    if (!navigator.mediaDevices?.getUserMedia) {
      throw new Error("Browser tidak mendukung getUserMedia");
    }
    const stream = await navigator.mediaDevices.getUserMedia({
      video: { width: { ideal: 1280 }, height: { ideal: 720 } },
      audio: false,
    });
    APP_STATE.camStream = stream;
    APP_STATE.camActive = true;

    if (videoEl) {
      videoEl.srcObject = stream;
      videoEl.classList.remove("hidden");
    }
    if (standbyEl) standbyEl.classList.add("hidden");
    if (btnToggleCam) btnToggleCam.textContent = "Matikan Kamera Laptop";
    if (pillCam) {
      pillCam.classList.remove("chip-cam");
      pillCam.classList.add("chip-on");
      pillCam.innerHTML = `<span class="chip-dot"></span><span>Kamera Laptop: ON</span>`;
    }
    if (footerLeft) {
      const locLabel = APP_STATE.selectedPond || "Lokasi Belum Dipilih";
      footerLeft.textContent = `Kamera Anco #01 • ${locLabel} (Live Webcam)`;
    }
    showToast("Kamera laptop aktif");
  } catch (err) {
    console.warn("Webcam error:", err);
    showToast("Gagal mengakses kamera. Pastikan izin kamera diberikan.");
  }
}

function stopWebcam() {
  if (APP_STATE.camStream) {
    APP_STATE.camStream.getTracks().forEach((t) => t.stop());
    APP_STATE.camStream = null;
  }
  APP_STATE.camActive = false;

  const pillCam = document.getElementById("pillCam");
  const btnToggleCam = document.getElementById("btnToggleCam");
  const videoEl = document.getElementById("webcamVideo");
  const standbyEl = document.getElementById("cameraStandby");
  const footerLeft = document.getElementById("camFooterLeft");

  if (videoEl) {
    videoEl.srcObject = null;
    videoEl.classList.add("hidden");
  }
  if (standbyEl) standbyEl.classList.remove("hidden");
  if (btnToggleCam) btnToggleCam.textContent = "Aktifkan Kamera Laptop";
  if (pillCam) {
    pillCam.classList.remove("chip-on");
    pillCam.classList.add("chip-cam");
    pillCam.innerHTML = `<span class="chip-dot"></span><span>Kamera Laptop: OFF</span>`;
  }
  if (footerLeft) {
    footerLeft.textContent = "Kamera Anco #01 • Unit Shrimpie CV (Standby)";
  }
}

async function recordSessionSnapshotToHistory(snap, sourceLabel = "Auto-Save") {
  if (!snap) return;
  const pNum = Number(snap.panjang || 0);
  const bNum = Number(snap.berat || 0);
  const gNum = Number(snap.gerak || 0);
  const tNum = Number(snap.total || 0);

  if (tNum <= 0 && pNum <= 0 && bNum <= 0 && gNum <= 0) return;

  const pondName = APP_STATE.selectedPond;
  if (!pondName || !POND_PROFILES[pondName]) {
    showToast("Tambahkan & pilih lokasi kolam terlebih dahulu di Pengaturan.");
    return;
  }

  const now = new Date();
  const pad = (n) => String(n).padStart(2, "0");
  const stamp =
    snap.timestamp ||
    `${pad(now.getDate())}/${pad(now.getMonth() + 1)}/${now.getFullYear()} ${pad(now.getHours())}:${pad(now.getMinutes())}`;

  const profile = POND_PROFILES[pondName];
  const lat = Number(profile.coords?.[0] ?? 0).toFixed(4);
  const lng = Number(profile.coords?.[1] ?? 0).toFixed(4);
  const signature = `${pondName}|${stamp}|${pNum.toFixed(2)}|${bNum.toFixed(2)}|${gNum.toFixed(2)}`;

  if (!HISTORY_RECORDS.some((r) => r._sig === signature)) {
    const created = {
      id: Date.now(),
      _sig: signature,
      pond: pondName,
      unit: `${APP_STATE.config.deviceName} (${pondName}) • ${sourceLabel}`,
      waktu: stamp,
      panjang: pNum.toFixed(2),
      berat: bNum.toFixed(2),
      gerak: gNum.toFixed(2),
      gps: `${lat}, ${lng}`,
      video: `anco_${now.getFullYear()}${pad(now.getMonth() + 1)}${pad(now.getDate())}_${pad(now.getHours())}${pad(now.getMinutes())}.mp4`,
    };
    HISTORY_RECORDS.unshift(created);
    profile.panjang = pNum;
    profile.berat = bNum;
    profile.gerak = gNum;
    profile.tanggal = stamp;

    saveCustomPondsStorage();
    await saveHistoryRecordToDb(created, tNum || 1);
    syncPondContext(pondName);
    renderHistoryTable();
    renderSparklines();
    renderAnalysisTabAll();
  }

  const recState = document.getElementById("recordStateText");
  if (recState) recState.textContent = ": Tersimpan";
}

function updateLiveMetricsFromBridge(data) {
  if (!data || typeof data !== "object") return;
  const payload = data.data && typeof data.data === "object" ? data.data : data;

  const hudStats = document.getElementById("hudStats");
  const valTotal = document.getElementById("valTotal");
  const valPanjang = document.getElementById("valPanjang");
  const valBerat = document.getElementById("valBerat");
  const valGerak = document.getElementById("valGerak");

  const fpsVal = Number(payload.fps ?? payload.camera_fps ?? 0);
  const avgVal = Number(payload.avg_fps ?? payload.avg ?? payload.panjang ?? 0);
  const totalVal = payload.total ?? payload.count ?? payload.jumlah_udang;
  const panjangVal = payload.panjang ?? payload.length_cm ?? payload.avg_panjang;
  const beratVal = payload.berat ?? payload.weight_g ?? payload.avg_berat;
  const gerakVal = payload.gerak ?? payload.speed ?? payload.aktivitas ?? payload.movement;

  const pNum = panjangVal !== undefined ? Number(panjangVal) : null;
  const bNum = beratVal !== undefined ? Number(beratVal) : null;
  const gNum = gerakVal !== undefined ? Number(gerakVal) : null;
  const tNum = totalVal !== undefined ? Number(totalVal) : null;

  const hasValidDetection =
    (tNum !== null && tNum > 0) ||
    (pNum !== null && pNum > 0) ||
    (bNum !== null && bNum > 0) ||
    (gNum !== null && gNum > 0);

  if (!hasValidDetection) {
    if (hudStats) {
      hudStats.innerHTML = `REC &nbsp;|&nbsp; FPS: ${fpsVal.toFixed(1)} &bull; AVG: ${avgVal.toFixed(2)}`;
    }
    return;
  }

  autoSavedOnDisconnect = false;

  const now = new Date();
  const pad = (n) => String(n).padStart(2, "0");
  const sampleLabel =
    payload.timestamp ||
    `${pad(now.getHours())}:${pad(now.getMinutes())}:${pad(now.getSeconds())}`;

  const activePanjang = pNum !== null && pNum > 0 ? pNum : (lastNonZeroLiveSnapshot?.panjang ?? 0);
  const activeBerat = bNum !== null && bNum > 0 ? bNum : (lastNonZeroLiveSnapshot?.berat ?? 0);
  const activeGerak = gNum !== null && gNum > 0 ? gNum : (lastNonZeroLiveSnapshot?.gerak ?? 0);

  lastNonZeroLiveSnapshot = {
    total: tNum !== null ? tNum : 1,
    panjang: activePanjang,
    berat: activeBerat,
    gerak: activeGerak,
    timestamp: sampleLabel,
  };

  [
    ["panjang", activePanjang],
    ["berat", activeBerat],
    ["gerak", activeGerak],
  ].forEach(([key, val]) => {
    LIVE_SESSION_SERIES[key].push({ date: sampleLabel, value: val });
    if (LIVE_SESSION_SERIES[key].length > MAX_LIVE_SESSION_POINTS) {
      LIVE_SESSION_SERIES[key].shift();
    }
  });

  if (hudStats) {
    hudStats.innerHTML = `REC &nbsp;|&nbsp; FPS: ${fpsVal.toFixed(1)} &bull; AVG: ${avgVal.toFixed(2)}`;
  }
  if (valTotal && tNum !== null && tNum > 0) valTotal.textContent = `: ${tNum}`;
  if (valPanjang && pNum !== null && pNum > 0) valPanjang.textContent = `: ${pNum.toFixed(2)} cm`;
  if (valBerat && bNum !== null && bNum > 0) valBerat.textContent = `: ${bNum.toFixed(2)} g`;
  if (valGerak && gNum !== null && gNum > 0) valGerak.textContent = `: ${gNum.toFixed(2)} px/s`;

  if (APP_STATE.selectedPond && POND_PROFILES[APP_STATE.selectedPond]) {
    const prof = POND_PROFILES[APP_STATE.selectedPond];
    if (pNum !== null && pNum > 0) prof.panjang = pNum;
    if (bNum !== null && bNum > 0) prof.berat = bNum;
    if (gNum !== null && gNum > 0) prof.gerak = gNum;
    prof.tanggal = sampleLabel;
    saveCustomPondsStorage();
    syncPondContext(APP_STATE.selectedPond);
    renderAnalysisTabAll();
  }

  renderSparklines();
}

function probeImageStream(streamUrl, timeoutMs = 900) {
  return new Promise((resolve) => {
    const probe = new Image();
    let settled = false;

    const finish = (ok) => {
      if (settled) return;
      settled = true;
      clearTimeout(timer);
      probe.onload = null;
      probe.onerror = null;
      resolve(ok);
    };

    const timer = setTimeout(() => finish(false), timeoutMs);
    probe.onload = () => finish(true);
    probe.onerror = () => finish(false);
    probe.src = streamUrl;
  });
}

async function checkPythonBridge(manualTrigger = false) {
  const pillYolo = document.getElementById("pillYolo");
  const streamImg = document.getElementById("pythonStreamImg");
  const standbyEl = document.getElementById("cameraStandby");
  const footerLeft = document.getElementById("camFooterLeft");
  const settingsStatus = document.getElementById("settingsBridgeStatus");
  const baseUrl = APP_STATE.config.bridgeUrl.replace(/\/+$/, "");

  const activateOnlineUi = (hasStream = false) => {
    APP_STATE.yoloConnected = true;
    autoSavedOnDisconnect = false;
    if (pillYolo) {
      pillYolo.classList.remove("chip-off");
      pillYolo.classList.add("chip-on");
      pillYolo.innerHTML = `<span class="chip-dot"></span><span>Python YOLOv8: ON</span>`;
    }
    if (settingsStatus) settingsStatus.textContent = "Terhubung";
    if (streamImg && !APP_STATE.camActive && hasStream) {
      const expectedSrc = `${baseUrl}/stream.mjpg`;
      if (!streamImg.src.startsWith(expectedSrc)) {
        streamImg.src = `${expectedSrc}?t=${Date.now()}`;
      }
      streamImg.classList.remove("hidden");
      if (standbyEl) standbyEl.classList.add("hidden");
    }
    if (footerLeft) {
      footerLeft.textContent = "Kamera Anco #01 • Live YOLOv8 Bridge (:5050)";
    }
    if (manualTrigger) {
      showToast("Terhubung ke Python YOLOv8 bridge");
    }
  };

  const activateOfflineUi = () => {
    const wasOnline = APP_STATE.yoloConnected;
    APP_STATE.yoloConnected = false;

    if (pillYolo) {
      pillYolo.classList.remove("chip-on");
      pillYolo.classList.add("chip-off");
      pillYolo.innerHTML = `<span class="chip-dot"></span><span>Python YOLOv8: OFF</span>`;
    }
    if (settingsStatus) settingsStatus.textContent = "Offline";
    if (streamImg) {
      streamImg.removeAttribute("src");
      streamImg.classList.add("hidden");
    }
    if (!APP_STATE.camActive && standbyEl) {
      standbyEl.classList.remove("hidden");
    }
    if (footerLeft) {
      footerLeft.textContent = "Kamera Anco #01 • Unit Shrimpie CV (Standby)";
    }

    if ((wasOnline || lastNonZeroLiveSnapshot) && !autoSavedOnDisconnect && lastNonZeroLiveSnapshot) {
      autoSavedOnDisconnect = true;
      recordSessionSnapshotToHistory(lastNonZeroLiveSnapshot, "Kamera Mati");
      showToast("Kamera mati — hasil terakhir tersimpan di Riwayat & Database");
    } else if (manualTrigger) {
      showToast(`Python bridge tidak merespons di ${baseUrl}`);
    }
  };

  for (const path of ["/telemetry", "/status", "/metrics"]) {
    try {
      const controller = new AbortController();
      const timer = setTimeout(() => controller.abort(), 700);
      const res = await fetch(`${baseUrl}${path}`, { signal: controller.signal });
      clearTimeout(timer);
      if (res.ok) {
        const contentType = res.headers.get("content-type") || "";
        if (contentType.includes("application/json")) {
          const jsonData = await res.json();
          updateLiveMetricsFromBridge(jsonData);
        }
        const frameOk = await probeImageStream(`${baseUrl}/frame.jpg?probe=${Date.now()}`, 650);
        activateOnlineUi(frameOk);
        return;
      }
    } catch {
      // Coba endpoint berikutnya
    }
  }

  const streamOk = await probeImageStream(`${baseUrl}/frame.jpg?probe=${Date.now()}`, 700);
  if (streamOk) {
    activateOnlineUi(true);
  } else {
    activateOfflineUi();
  }
}

async function runRealtimeBridgeCheck(manualTrigger = false) {
  if (isCheckingBridge) return;
  isCheckingBridge = true;
  try {
    await checkPythonBridge(manualTrigger);
  } finally {
    isCheckingBridge = false;
  }
}

function toggleAiDetect() {
  APP_STATE.aiDetectOn = !APP_STATE.aiDetectOn;
  const pill = document.getElementById("pillAiDetect");
  if (pill) {
    pill.classList.toggle("chip-on", APP_STATE.aiDetectOn);
    pill.classList.toggle("chip-off", !APP_STATE.aiDetectOn);
    pill.innerHTML = `<span class="chip-dot"></span><span>Deteksi AI: ${APP_STATE.aiDetectOn ? "ON" : "OFF"}</span>`;
  }
  showToast(`Deteksi AI ${APP_STATE.aiDetectOn ? "diaktifkan" : "dinonaktifkan"}`);
}

async function saveSnapshotRecord() {
  const pondName = APP_STATE.selectedPond;
  if (!pondName || !POND_PROFILES[pondName]) {
    showToast("Tambahkan lokasi kolam terlebih dahulu di menu Pengaturan.");
    return;
  }

  const now = new Date();
  const pad = (n) => String(n).padStart(2, "0");
  const stamp = `${pad(now.getDate())}/${pad(now.getMonth() + 1)}/${now.getFullYear()} ${pad(now.getHours())}:${pad(now.getMinutes())}`;
  const profile = POND_PROFILES[pondName];

  const curTotal =
    parseInt((document.getElementById("valTotal")?.textContent || "").replace(/[^0-9]/g, ""), 10) || 1;
  const curPanjang =
    parseFloat((document.getElementById("valPanjang")?.textContent || "").replace(/[^0-9.]/g, "")) ||
    Number(profile.panjang) ||
    0;
  const curBerat =
    parseFloat((document.getElementById("valBerat")?.textContent || "").replace(/[^0-9.]/g, "")) ||
    Number(profile.berat) ||
    0;
  const curGerak =
    parseFloat((document.getElementById("valGerak")?.textContent || "").replace(/[^0-9.]/g, "")) ||
    Number(profile.gerak) ||
    0;

  const created = {
    id: Date.now(),
    pond: pondName,
    unit: `${APP_STATE.config.deviceName} (${pondName})`,
    waktu: stamp,
    panjang: curPanjang.toFixed(2),
    berat: curBerat.toFixed(2),
    gerak: curGerak.toFixed(2),
    gps: `${Number(profile.coords?.[0] ?? 0).toFixed(4)}, ${Number(profile.coords?.[1] ?? 0).toFixed(4)}`,
    video: `anco_${Date.now()}_web1.mp4`,
  };

  HISTORY_RECORDS.unshift(created);
  profile.panjang = curPanjang;
  profile.berat = curBerat;
  profile.gerak = curGerak;
  profile.tanggal = stamp;

  saveCustomPondsStorage();
  await saveHistoryRecordToDb(created, curTotal);
  syncPondContext(pondName);
  renderHistoryTable();
  renderSparklines();
  renderAnalysisTabAll();

  const recState = document.getElementById("recordStateText");
  if (recState) recState.textContent = ": Tersimpan";
  showToast(`Rekaman untuk lokasi "${pondName}" disimpan ke Riwayat & Database`);
}

/* =====================================================================
   SPARKLINE CHARTS & ANALISIS PERTUMBUHAN (3 GRAFIK + DETAIL HARIAN)
===================================================================== */
function renderSparklines() {
  const configs = [
    {
      key: "panjang",
      valId: "sparkValPanjang",
      unitHtml: "<small>cm</small>",
      lineId: "linePanjang",
      areaId: "areaPanjang",
      containerId: "sparkContainerPanjang",
      crosshairId: "crosshairPanjang",
      dotId: "dotPanjang",
      tooltipId: "tooltipPanjang",
    },
    {
      key: "berat",
      valId: "sparkValBerat",
      unitHtml: "<small>gram</small>",
      lineId: "lineBerat",
      areaId: "areaBerat",
      containerId: "sparkContainerBerat",
      crosshairId: "crosshairBerat",
      dotId: "dotBerat",
      tooltipId: "tooltipBerat",
    },
    {
      key: "gerak",
      valId: "sparkValGerak",
      unitHtml: "<small>px/s</small>",
      lineId: "lineGerak",
      areaId: "areaGerak",
      containerId: "sparkContainerGerak",
      crosshairId: "crosshairGerak",
      dotId: "dotGerak",
      tooltipId: "tooltipGerak",
    },
  ];

  const width = 240;
  const topPad = 8;
  const bottomPad = 78;

  configs.forEach((cfg) => {
    const series = getSeriesForSelectedPond(cfg.key);
    const lineEl = document.getElementById(cfg.lineId);
    const areaEl = document.getElementById(cfg.areaId);
    const container = document.getElementById(cfg.containerId);
    const crosshair = document.getElementById(cfg.crosshairId);
    const dot = document.getElementById(cfg.dotId);
    const tooltip = document.getElementById(cfg.tooltipId);
    const valEl = document.getElementById(cfg.valId);

    if (!lineEl || !areaEl || !container) return;

    if (!series || series.length === 0) {
      if (valEl) valEl.innerHTML = `0.00 ${cfg.unitHtml}`;
      lineEl.setAttribute("d", "");
      areaEl.setAttribute("d", "");
      return;
    }

    const latestVal = Number(series[series.length - 1]?.value || 0);
    if (valEl) valEl.innerHTML = `${latestVal.toFixed(2)} ${cfg.unitHtml}`;

    const vals = series.map((d) => Number(d.value) || 0);
    const minVal = Math.min(...vals);
    const maxVal = Math.max(...vals);
    const span = maxVal - minVal || 1;

    const points = series.map((d, idx) => {
      const x = series.length === 1 ? width / 2 : (idx / (series.length - 1)) * (width - 12) + 6;
      const norm = (Number(d.value) - minVal) / span;
      const y = bottomPad - norm * (bottomPad - topPad);
      return { x, y, ...d };
    });

    const linePath = points.map((p, i) => `${i === 0 ? "M" : "L"}${p.x.toFixed(1)},${p.y.toFixed(1)}`).join(" ");
    const areaPath =
      points.length > 1
        ? `${linePath} L${points[points.length - 1].x.toFixed(1)},84 L${points[0].x.toFixed(1)},84 Z`
        : "";

    lineEl.setAttribute("d", linePath);
    areaEl.setAttribute("d", areaPath);

    container.onmousemove = (e) => {
      const rect = container.getBoundingClientRect();
      const relX = Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width));
      const idx = Math.min(points.length - 1, Math.round(relX * (points.length - 1)));
      const pt = points[idx];

      if (crosshair) {
        crosshair.setAttribute("x1", pt.x.toFixed(1));
        crosshair.setAttribute("x2", pt.x.toFixed(1));
        crosshair.classList.remove("hidden");
      }
      if (dot) {
        dot.setAttribute("cx", pt.x.toFixed(1));
        dot.setAttribute("cy", pt.y.toFixed(1));
        dot.classList.remove("hidden");
      }
      if (tooltip) {
        const dateSpan = tooltip.querySelector(".tt-date");
        const valStrong = tooltip.querySelector(".tt-val");
        if (dateSpan) dateSpan.textContent = pt.date;
        if (valStrong) valStrong.textContent = `value : ${Number(pt.value).toFixed(2)}`;
        tooltip.classList.remove("hidden");
      }
    };

    container.onmouseleave = () => {
      crosshair?.classList.add("hidden");
      dot?.classList.add("hidden");
      tooltip?.classList.add("hidden");
    };
  });
}

function getDailyGroupedRows() {
  const pondName = APP_STATE.selectedPond;
  if (!pondName || !POND_PROFILES[pondName]) return [];

  const fromVal = document.getElementById("analysisDateFrom")?.value || "";
  const toVal = document.getElementById("analysisDateTo")?.value || "";
  const fromDate = fromVal ? new Date(`${fromVal}T00:00:00`) : null;
  const toDate = toVal ? new Date(`${toVal}T23:59:59`) : null;

  const pondRecords = HISTORY_RECORDS.filter((r) => {
    const u = String(r.unit || "").toLowerCase();
    const p = pondName.toLowerCase();
    return r.pond === pondName || u.includes(`(${p})`) || u === p;
  });

  const filtered = pondRecords.filter((r) => {
    const dt = parseRecordDateObj(r.waktu);
    if (fromDate && dt < fromDate) return false;
    if (toDate && dt > toDate) return false;
    return true;
  });

  if (filtered.length === 0) return [];

  const groupsMap = new Map();
  filtered.forEach((rec) => {
    const dt = parseRecordDateObj(rec.waktu);
    const dayKey = toIsoDateInput(dt);
    if (!groupsMap.has(dayKey)) {
      groupsMap.set(dayKey, {
        dayKey,
        dateObj: dt,
        label: formatShortDayMonth(dt),
        pond: pondName,
        doc: Number(POND_PROFILES[pondName]?.doc || 0),
        items: [],
      });
    }
    groupsMap.get(dayKey).items.push(rec);
  });

  return Array.from(groupsMap.values())
    .sort((a, b) => b.dateObj - a.dateObj)
    .map((grp) => {
      const len = grp.items.length || 1;
      const avgPanjang = grp.items.reduce((acc, x) => acc + (parseFloat(x.panjang) || 0), 0) / len;
      const avgBerat = grp.items.reduce((acc, x) => acc + (parseFloat(x.berat) || 0), 0) / len;
      const avgGerak = grp.items.reduce((acc, x) => acc + (parseFloat(x.gerak) || 0), 0) / len;
      return {
        ...grp,
        panjang: avgPanjang,
        berat: avgBerat,
        gerak: avgGerak,
        count: grp.items.length,
      };
    });
}

function renderSingleAreaChart({ svgId, boxId, tooltipId, points, strokeColor, gradId, valuePrefix }) {
  const svg = document.getElementById(svgId);
  const box = document.getElementById(boxId);
  const tooltip = document.getElementById(tooltipId);
  if (!svg || !box) return;

  const leftX = 56;
  const rightX = 735;
  const topY = 20;
  const bottomY = 175;

  const vals = points.map((p) => Number(p.value) || 0);
  const maxRaw = vals.length ? Math.max(...vals, 1) : 12;
  const upperBound = Math.max(12, Math.ceil(maxRaw / 3) * 3);
  const ticks = [0, upperBound * 0.25, upperBound * 0.5, upperBound * 0.75, upperBound].map((v) =>
    Math.round(v)
  );

  const yFor = (v) => bottomY - (Math.max(0, v) / (upperBound || 1)) * (bottomY - topY);

  let gridSvg = `
    <defs>
      <linearGradient id="${gradId}" x1="0" y1="0" x2="0" y2="1">
        <stop offset="0%" stop-color="${strokeColor}" stop-opacity="0.34" />
        <stop offset="100%" stop-color="${strokeColor}" stop-opacity="0.02" />
      </linearGradient>
    </defs>
  `;

  ticks.forEach((tVal) => {
    const ty = yFor(tVal);
    gridSvg += `
      <line x1="${leftX}" y1="${ty.toFixed(1)}" x2="${rightX}" y2="${ty.toFixed(1)}" stroke="rgba(148,163,184,0.16)" stroke-dasharray="3 3" />
      <text x="${leftX - 10}" y="${(ty + 4).toFixed(1)}" text-anchor="end" fill="#64748b" font-size="11" font-family="JetBrains Mono, monospace">${tVal}</text>
    `;
  });

  if (points.length === 0) {
    svg.innerHTML =
      gridSvg +
      `<text x="${(leftX + rightX) / 2}" y="102" text-anchor="middle" fill="#64748b" font-size="12">Belum ada data pada lokasi / rentang tanggal ini</text>`;
    tooltip?.classList.add("hidden");
    return;
  }

  const ordered = [...points].reverse();
  const coords = ordered.map((pt, i) => {
    const x =
      ordered.length === 1
        ? (leftX + rightX) / 2
        : leftX + (i / (ordered.length - 1)) * (rightX - leftX);
    const y = yFor(pt.value);
    return { x, y, label: pt.label, value: Number(pt.value) || 0 };
  });

  const lineD = coords
    .map((c, idx) => `${idx === 0 ? "M" : "L"}${c.x.toFixed(1)},${c.y.toFixed(1)}`)
    .join(" ");

  const areaD =
    coords.length > 1
      ? `${lineD} L${coords[coords.length - 1].x.toFixed(1)},${bottomY} L${coords[0].x.toFixed(1)},${bottomY} Z`
      : `M${(coords[0].x - 24).toFixed(1)},${coords[0].y.toFixed(1)} L${(coords[0].x + 24).toFixed(1)},${coords[0].y.toFixed(1)} L${(coords[0].x + 24).toFixed(1)},${bottomY} L${(coords[0].x - 24).toFixed(1)},${bottomY} Z`;

  const xLabelsSvg = coords
    .map(
      (c) =>
        `<text x="${c.x.toFixed(1)}" y="200" text-anchor="middle" fill="#64748b" font-size="11">${escapeHtml(c.label)}</text>`
    )
    .join("");

  svg.innerHTML = `
    ${gridSvg}
    <path d="${areaD}" fill="url(#${gradId})" />
    <path d="${lineD}" fill="none" stroke="${strokeColor}" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" />
    ${xLabelsSvg}
  `;

  box.onmousemove = (e) => {
    const rect = box.getBoundingClientRect();
    const relX = Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width));
    const idx = Math.min(coords.length - 1, Math.round(relX * (coords.length - 1)));
    const target = coords[idx];
    if (!tooltip || !target) return;

    const dateSpan = tooltip.querySelector(".cht-date");
    const valStrong = tooltip.querySelector(".cht-val");
    if (dateSpan) dateSpan.textContent = target.label;
    if (valStrong) valStrong.textContent = `${valuePrefix} : ${target.value.toFixed(2)}`;
    tooltip.classList.remove("hidden");
  };

  box.onmouseleave = () => {
    tooltip?.classList.add("hidden");
  };
}

function renderDailyDetailTable(rows) {
  const tbody = document.getElementById("dailyDetailTableBody");
  if (!tbody) return;

  if (!rows || rows.length === 0) {
    tbody.innerHTML = `<tr><td colspan="9" style="text-align:center;color:var(--text-muted);padding:18px;">Belum ada detail data harian untuk lokasi / rentang tanggal ini.</td></tr>`;
    return;
  }

  tbody.innerHTML = rows
    .map((r) => {
      const isOpen = expandedDailyDates.has(r.dayKey);
      const mainRowHtml = `
        <tr>
          <td><strong>${escapeHtml(r.label)}</strong></td>
          <td>${escapeHtml(r.doc)}</td>
          <td style="color:var(--text-muted);">${escapeHtml(r.pond)}</td>
          <td>${r.panjang.toFixed(2)} cm</td>
          <td>${r.berat.toFixed(2)} g</td>
          <td>${r.gerak.toFixed(2)} px/s</td>
          <td>
            <button type="button" class="rincian-toggle-btn" data-daily-toggle="${escapeHtml(r.dayKey)}">
              <span>${r.count} data</span>
              <span>${isOpen ? "&#9652;" : "&#9662;"}</span>
            </button>
          </td>
          <td>
            <button type="button" class="text-action-btn delete-text" data-daily-del="${escapeHtml(r.dayKey)}" title="Hapus data hari ini">Hapus</button>
          </td>
          <td>
            <button type="button" class="text-action-btn loc-text" data-daily-pin="${escapeHtml(r.pond)}" title="Lihat lokasi di WebGIS">Lokasi</button>
          </td>
        </tr>
      `;

      const detailList = r.items
        .map(
          (it) =>
            `<div>• <span class="mono">${escapeHtml(it.waktu)}</span> — Panjang: <strong>${escapeHtml(it.panjang)} cm</strong>, Berat: <strong>${escapeHtml(it.berat)} g</strong>, Gerak: <strong>${escapeHtml(it.gerak)} px/s</strong></div>`
        )
        .join("");

      const subRowHtml = isOpen
        ? `<tr class="rincian-subrow"><td colspan="9">${detailList}</td></tr>`
        : "";

      return mainRowHtml + subRowHtml;
    })
    .join("");

  tbody.querySelectorAll("[data-daily-toggle]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const key = btn.dataset.dailyToggle;
      if (expandedDailyDates.has(key)) expandedDailyDates.delete(key);
      else expandedDailyDates.add(key);
      renderAnalysisTabAll();
    });
  });

  tbody.querySelectorAll("[data-daily-del]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const key = btn.dataset.dailyDel;
      const pondName = APP_STATE.selectedPond || "Kolam";
      const label = `data harian tanggal ${key} di ${pondName}`;

      if (!confirmDoubleDelete(label)) {
        showToast("Penghapusan dibatalkan");
        return;
      }

      const toDelete = [];
      HISTORY_RECORDS = HISTORY_RECORDS.filter((rec) => {
        const u = String(rec.unit || "").toLowerCase();
        const p = String(pondName).toLowerCase();
        const matchPond = rec.pond === pondName || u.includes(`(${p})`) || u === p;
        const matchDay = toIsoDateInput(parseRecordDateObj(rec.waktu)) === key;
        if (matchPond && matchDay) {
          toDelete.push(rec);
          return false;
        }
        return true;
      });

      expandedDailyDates.delete(key);
      saveHistoryStorage();
      for (const rec of toDelete) {
        await deleteHistoryRecordFromDb(rec);
      }

      renderHistoryTable();
      renderSparklines();
      renderAnalysisTabAll();
      showToast("Data harian dihapus");
    });
  });

  tbody.querySelectorAll("[data-daily-pin]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const pondName = btn.dataset.dailyPin;
      switchView("webgis");
      const prof = POND_PROFILES[pondName];
      if (prof && APP_STATE.mapInstance && Array.isArray(prof.coords)) {
        APP_STATE.mapInstance.flyTo(prof.coords, 18, { duration: 0.6 });
      }
    });
  });
}

function renderAnalysisTabAll() {
  rebuildPondDropdowns();
  const rows = getDailyGroupedRows();

  renderSingleAreaChart({
    svgId: "svgChartAktivitas",
    boxId: "chartBoxAktivitas",
    tooltipId: "tooltipChartAktivitas",
    points: rows.map((r) => ({ label: r.label, value: r.gerak })),
    strokeColor: "#818cf8",
    gradId: "gradAktivitasDaily",
    valuePrefix: "activity",
  });

  renderSingleAreaChart({
    svgId: "svgChartPanjang",
    boxId: "chartBoxPanjang",
    tooltipId: "tooltipChartPanjang",
    points: rows.map((r) => ({ label: r.label, value: r.panjang })),
    strokeColor: "#10b981",
    gradId: "gradPanjangDaily",
    valuePrefix: "length",
  });

  renderSingleAreaChart({
    svgId: "svgChartBerat",
    boxId: "chartBoxBerat",
    tooltipId: "tooltipChartBerat",
    points: rows.map((r) => ({ label: r.label, value: r.berat })),
    strokeColor: "#f59e0b",
    gradId: "gradBeratDaily",
    valuePrefix: "weight",
  });

  renderDailyDetailTable(rows);
}

function handleStockingDateReset() {
  const pondName = APP_STATE.selectedPond;
  const fromInput = document.getElementById("analysisDateFrom");
  const toInput = document.getElementById("analysisDateTo");
  if (!fromInput || !toInput) return;

  if (!pondName || !POND_PROFILES[pondName]) {
    fromInput.value = "";
    toInput.value = "";
    renderAnalysisTabAll();
    showToast("Tambahkan lokasi kolam terlebih dahulu di Pengaturan");
    return;
  }

  const recs = getRecordsForSelectedPond();
  const dates = recs.map((r) => parseRecordDateObj(r.waktu)).sort((a, b) => a - b);
  const startDate = dates[0] || parseRecordDateObj(POND_PROFILES[pondName].tanggal);
  const endDate = new Date();

  fromInput.value = toIsoDateInput(startDate);
  toInput.value = toIsoDateInput(endDate);
  renderAnalysisTabAll();
  showToast(`Rentang tanggal disesuaikan dari Stocking Date (${pondName})`);
}

function renderPondMiniCards() {
  const container = document.getElementById("pondMiniCards");
  if (!container) return;

  const entries = Object.entries(POND_PROFILES);
  if (entries.length === 0) {
    container.innerHTML = `<div class="pond-mini-badge"><strong>Belum Ada Lokasi</strong><span>Tambahkan lokasi kolam di Pengaturan</span></div>`;
    return;
  }

  container.innerHTML = entries
    .map(
      ([name, p]) => `
      <div class="pond-mini-badge">
        <strong>${escapeHtml(name)}</strong>
        <span class="mono">${Number(p.panjang || 0).toFixed(2)} cm &bull; ${Number(p.berat || 0).toFixed(2)} g</span>
      </div>
    `
    )
    .join("");
}

/* =====================================================================
   AI ADVISOR & POND CONTEXT SELECTION
===================================================================== */
function syncPondContext(pondName) {
  const keys = Object.keys(POND_PROFILES);
  if (!pondName || !POND_PROFILES[pondName]) {
    pondName = keys[0] || "";
  }
  APP_STATE.selectedPond = pondName;

  const badge = document.getElementById("aiSelectedPondBadge");
  const stripBerat = document.getElementById("aiStripBerat");
  const stripPanjang = document.getElementById("aiStripPanjang");
  const stripGerak = document.getElementById("aiStripGerak");
  const stripDate = document.getElementById("aiStripDate");
  const welcomeBubble = document.getElementById("advisorWelcomeBubble");

  const recBeratInline = document.getElementById("recBeratInline");
  const recPanjangInline = document.getElementById("recPanjangInline");
  const recMeta = document.getElementById("recMeta");

  const statusLoc = document.getElementById("statusPondLocation");
  const statusDoc = document.getElementById("statusPondDoc");

  const valPanjang = document.getElementById("valPanjang");
  const valBerat = document.getElementById("valBerat");
  const valGerak = document.getElementById("valGerak");

  if (!pondName || !POND_PROFILES[pondName]) {
    if (badge) badge.textContent = "Belum Ada Lokasi";
    if (stripBerat) stripBerat.innerHTML = `0.00 <small>gram</small>`;
    if (stripPanjang) stripPanjang.innerHTML = `0.00 <small>cm</small>`;
    if (stripGerak) stripGerak.innerHTML = `0.00 <small>px/s</small>`;
    if (stripDate) stripDate.textContent = "-";
    if (recBeratInline) recBeratInline.textContent = "0.00g";
    if (recPanjangInline) recPanjangInline.textContent = "0.00cm";
    if (recMeta) recMeta.textContent = "Belum ada data lokasi — tambahkan lokasi di Pengaturan";
    if (statusLoc) statusLoc.textContent = "Belum diatur";
    if (statusDoc) statusDoc.textContent = "DOC 0 Hari";
    if (valPanjang) valPanjang.textContent = ": 0.00 cm";
    if (valBerat) valBerat.textContent = ": 0.00 g";
    if (valGerak) valGerak.textContent = ": 0.00 px/s";
    if (welcomeBubble) {
      welcomeBubble.innerHTML = `<p>Belum ada lokasi tambak yang ditambahkan. Silakan tambahkan lokasi kolam terlebih dahulu di menu <strong>Pengaturan</strong>.</p>`;
    }
    return;
  }

  const profile = POND_PROFILES[pondName];
  const beratNum = Number(profile.berat || 0);
  const panjangNum = Number(profile.panjang || 0);
  const gerakNum = Number(profile.gerak || 0);
  const docNum = Number(profile.doc || 0);
  const tglText = profile.tanggal || "-";
  const locText = profile.region || pondName;

  if (badge) badge.textContent = pondName;
  if (stripBerat) stripBerat.innerHTML = `${beratNum.toFixed(2)} <small>gram</small>`;
  if (stripPanjang) stripPanjang.innerHTML = `${panjangNum.toFixed(2)} <small>cm</small>`;
  if (stripGerak) stripGerak.innerHTML = `${gerakNum.toFixed(2)} <small>px/s</small>`;
  if (stripDate) stripDate.textContent = tglText;

  if (recBeratInline) recBeratInline.textContent = `${beratNum.toFixed(2)}g`;
  if (recPanjangInline) recPanjangInline.textContent = `${panjangNum.toFixed(2)}cm`;
  if (recMeta) recMeta.textContent = `Lokasi: ${locText} (${pondName}) • Update: ${tglText} • DOC ${docNum} hari`;

  if (statusLoc) statusLoc.textContent = locText;
  if (statusDoc) statusDoc.textContent = `DOC ${docNum} Hari`;

  if (!lastNonZeroLiveSnapshot) {
    if (valPanjang) valPanjang.textContent = `: ${panjangNum.toFixed(2)} cm`;
    if (valBerat) valBerat.textContent = `: ${beratNum.toFixed(2)} g`;
    if (valGerak) valGerak.textContent = `: ${gerakNum.toFixed(2)} px/s`;
  }

  if (welcomeBubble) {
    welcomeBubble.innerHTML = `
      <p>Halo! Saya adalah <strong>tambakPINTAR Advisor</strong> Anda. Saya siap membantu mengelola lokasi <strong>${escapeHtml(pondName)}</strong> (${escapeHtml(locText)}).</p>
      <p class="advisor-subhead">Parameter Lokasi Saat Ini:</p>
      <ul>
        <li>Rata-rata Berat: <strong>${beratNum.toFixed(2)} gram</strong></li>
        <li>Rata-rata Panjang: <strong>${panjangNum.toFixed(2)} cm</strong></li>
        <li>Tingkat Keaktifan: <strong>${gerakNum.toFixed(2)} px/s</strong></li>
        <li>DOC (Umur Udang): <strong>${docNum} hari</strong></li>
      </ul>
      <p>Ada yang bisa saya bantu terkait penanganan di lokasi ini?</p>
    `;
  }
}

function rebuildPondDropdowns() {
  const keys = Object.keys(POND_PROFILES);
  const current = APP_STATE.selectedPond;

  ["aiPondSelect", "analysisPondSelect"].forEach((id) => {
    const select = document.getElementById(id);
    if (!select) return;
    if (keys.length === 0) {
      select.innerHTML = `<option value="">-- Belum ada lokasi --</option>`;
      select.value = "";
      return;
    }
    select.innerHTML = keys
      .map((name) => `<option value="${escapeHtml(name)}">${escapeHtml(name)}</option>`)
      .join("");
    select.value = POND_PROFILES[current] ? current : keys[0];
  });
}

function appendAiMessage(sender, htmlContent, isUser = false) {
  const history = document.getElementById("aiFullChatHistory");
  if (!history) return;

  const row = document.createElement("div");
  row.className = `advisor-message-row${isUser ? " is-user" : ""}`;

  row.innerHTML = `
    <div class="advisor-avatar" aria-hidden="true">${isUser ? "Anda" : "AI"}</div>
    <div class="advisor-bubble-wrap">
      <span class="advisor-sender">${escapeHtml(sender)}</span>
      <div class="advisor-bubble">${htmlContent}</div>
    </div>
  `;

  history.appendChild(row);
  history.scrollTop = history.scrollHeight;
}

function generateLocalAdvisorReply(question, pondName) {
  if (!pondName || !POND_PROFILES[pondName]) {
    return `<p>Belum ada lokasi yang dipilih. Silakan tambahkan lokasi kolam di menu <strong>Pengaturan</strong> terlebih dahulu.</p>`;
  }
  const profile = POND_PROFILES[pondName];
  const beratNum = Number(profile.berat || 0);
  const panjangNum = Number(profile.panjang || 0);
  const gerakNum = Number(profile.gerak || 0);
  const docNum = Number(profile.doc || 0);
  const q = question.toLowerCase();

  if (q.includes("pakan") || q.includes("feeding") || q.includes("makan")) {
    return `<p>Untuk lokasi <strong>${escapeHtml(pondName)}</strong> (${escapeHtml(profile.region || "-")}, DOC ${docNum}, berat <strong>${beratNum.toFixed(2)} g</strong>), sesuaikan pakan bertahap dan cek sisa anco secara rutin sesuai kondisi biomassa aktual.</p>`;
  }
  if (q.includes("aktif") || q.includes("gerak") || q.includes("stres") || q.includes("do")) {
    return `<p>Aktivitas tercatat di <strong>${gerakNum.toFixed(2)} px/s</strong> untuk <strong>${escapeHtml(pondName)}</strong>. Pantau DO, pH, dan suhu air di lokasi tersebut.</p>`;
  }
  return `<p>Ringkasan lokasi <strong>${escapeHtml(pondName)}</strong>: Panjang <strong>${panjangNum.toFixed(2)} cm</strong>, Berat <strong>${beratNum.toFixed(2)} g</strong>, Aktivitas <strong>${gerakNum.toFixed(2)} px/s</strong> (DOC ${docNum} hari).</p>`;
}

function submitAiPromptText(text) {
  const clean = text.trim();
  if (!clean) return;
  appendAiMessage("Anda", `<p>${escapeHtml(clean)}</p>`, true);
  setTimeout(() => {
    const reply = generateLocalAdvisorReply(clean, APP_STATE.selectedPond);
    appendAiMessage("tambakPINTAR Advisor", reply, false);
  }, 200);
}

function handleAiChatSubmit(event) {
  event.preventDefault();
  const input = document.getElementById("aiFullChatInput");
  if (!input) return;
  const text = input.value.trim();
  if (!text) return;
  input.value = "";
  submitAiPromptText(text);
}

/* =====================================================================
   WEBGIS TRACKER (LEAFLET — DARI LOKASI YANG DITAMBAHKAN)
===================================================================== */
function getWebgisPonds() {
  return Object.entries(POND_PROFILES).map(([name, p]) => ({
    id: `pond-${name.toLowerCase().replace(/\s+/g, "-")}`,
    name,
    type: "Kolam",
    coords: Array.isArray(p.coords) && p.coords.length === 2 ? p.coords : [-6.8831, 112.411],
    panjang: `${Number(p.panjang || 0).toFixed(2)} cm`,
    berat: `${Number(p.berat || 0).toFixed(2)} g`,
    aktivitas: `${Number(p.gerak || 0).toFixed(2)} px/s`,
    waktu: p.tanggal || "-",
  }));
}

function getWebgisDevices() {
  return Object.entries(POND_PROFILES).map(([name, p], idx) => ({
    id: `dev-${idx}-${name.toLowerCase().replace(/\s+/g, "-")}`,
    name: `${APP_STATE.config.deviceName} (${name})`,
    type: "Device",
    coords: Array.isArray(p.coords) && p.coords.length === 2 ? p.coords : [-6.8831, 112.411],
    panjang: `${Number(p.panjang || 0).toFixed(2)} cm`,
    berat: `${Number(p.berat || 0).toFixed(2)} g`,
    aktivitas: `${Number(p.gerak || 0).toFixed(2)} px/s`,
    waktu: p.tanggal || "-",
  }));
}

function initWebgisMap() {
  const mapEl = document.getElementById("leafletMap");
  if (!mapEl || !window.L) return;

  if (!APP_STATE.mapInstance) {
    const map = L.map("leafletMap", { zoomControl: false }).setView([-6.8831, 112.411], 15);

    const normalLayer = L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
      attribution: "&copy; OpenStreetMap",
      maxZoom: 20,
    });

    const satelliteLayer = L.tileLayer(
      "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
      {
        attribution: "Tiles &copy; Esri",
        maxZoom: 20,
      }
    );

    satelliteLayer.addTo(map);
    const markerGroup = L.layerGroup().addTo(map);

    APP_STATE.mapInstance = map;
    APP_STATE.normalTileLayer = normalLayer;
    APP_STATE.satelliteTileLayer = satelliteLayer;
    APP_STATE.mapLayerGroup = markerGroup;
  }
  renderWebgisListsAndMarkers();
}

function setMapLayerMode(mode) {
  if (!APP_STATE.mapInstance) return;
  const btnNormal = document.getElementById("btnMapNormal");
  const btnSat = document.getElementById("btnMapSatellite");

  if (mode === "normal") {
    if (APP_STATE.mapInstance.hasLayer(APP_STATE.satelliteTileLayer)) {
      APP_STATE.mapInstance.removeLayer(APP_STATE.satelliteTileLayer);
    }
    APP_STATE.normalTileLayer.addTo(APP_STATE.mapInstance);
    btnNormal?.classList.add("active");
    btnSat?.classList.remove("active");
  } else {
    if (APP_STATE.mapInstance.hasLayer(APP_STATE.normalTileLayer)) {
      APP_STATE.mapInstance.removeLayer(APP_STATE.normalTileLayer);
    }
    APP_STATE.satelliteTileLayer.addTo(APP_STATE.mapInstance);
    btnSat?.classList.add("active");
    btnNormal?.classList.remove("active");
  }
}

function selectWebgisTarget(item) {
  APP_STATE.selectedWebgisItem = item;
  const popup = document.getElementById("webgisDetailPopup");
  if (popup) {
    popup.classList.remove("hidden");
    triggerEnterAnimation(popup, "tp-tab-enter");
  }

  const titleEl = document.getElementById("wgPopupTitle");
  const typeEl = document.getElementById("wgPopupType");
  const panjangEl = document.getElementById("wgPopupPanjang");
  const beratEl = document.getElementById("wgPopupBerat");
  const aktivitasEl = document.getElementById("wgPopupAktivitas");
  const waktuEl = document.getElementById("wgPopupWaktu");

  if (titleEl) titleEl.textContent = item.name;
  if (typeEl) typeEl.textContent = item.type;
  if (panjangEl) panjangEl.textContent = item.panjang;
  if (beratEl) beratEl.textContent = item.berat;
  if (aktivitasEl) aktivitasEl.textContent = item.aktivitas;
  if (waktuEl) waktuEl.textContent = item.waktu;

  if (POND_PROFILES[item.name]) {
    syncPondContext(item.name);
    rebuildPondDropdowns();
    renderSparklines();
    renderAnalysisTabAll();
  }

  if (APP_STATE.mapInstance && Array.isArray(item.coords)) {
    APP_STATE.mapInstance.flyTo(item.coords, 18, { duration: 0.6 });
  }

  document.querySelectorAll(".webgis-list-btn").forEach((b) => {
    b.classList.toggle("active", b.dataset.wgId === item.id);
  });
}

function renderWebgisListsAndMarkers() {
  const pondListEl = document.getElementById("webgisPondList");
  const deviceListEl = document.getElementById("webgisDeviceList");
  if (!pondListEl || !deviceListEl) return;

  pondListEl.innerHTML = "";
  deviceListEl.innerHTML = "";
  APP_STATE.mapLayerGroup?.clearLayers();

  const ponds = getWebgisPonds();
  const devices = getWebgisDevices();
  const allItems = [...ponds, ...devices];

  if (ponds.length === 0) {
    pondListEl.innerHTML = `<div style="font-size:0.76rem;color:var(--text-muted);padding:6px 2px;">Belum ada lokasi kolam ditambahkan.</div>`;
  }
  if (devices.length === 0) {
    deviceListEl.innerHTML = `<div style="font-size:0.76rem;color:var(--text-muted);padding:6px 2px;">Belum ada perangkat terpasang.</div>`;
  }

  const makeRowButton = (item) => {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "webgis-list-btn";
    btn.dataset.wgId = item.id;
    btn.style.cssText =
      "display:flex;align-items:center;justify-content:space-between;padding:8px 10px;border-radius:10px;background:var(--bg-card-soft);border:1px solid var(--border-subtle);font-size:0.78rem;font-weight:600;text-align:left;";
    btn.innerHTML = `<span>${escapeHtml(item.name)}</span><span class="dot-green" style="margin-top:0;"></span>`;
    btn.addEventListener("click", () => selectWebgisTarget(item));
    return btn;
  };

  ponds.forEach((p) => pondListEl.appendChild(makeRowButton(p)));
  devices.forEach((d) => deviceListEl.appendChild(makeRowButton(d)));

  if (APP_STATE.mapInstance && APP_STATE.mapLayerGroup) {
    allItems.forEach((item) => {
      const marker = L.circleMarker(item.coords, {
        radius: 7,
        fillColor: item.type === "Kolam" ? "#10b981" : "#3b82f6",
        color: "#ffffff",
        weight: 2,
        opacity: 1,
        fillOpacity: 0.9,
      });
      marker.bindTooltip(`${item.name} (${item.type})`);
      marker.on("click", () => selectWebgisTarget(item));
      marker.addTo(APP_STATE.mapLayerGroup);
    });
  }
}

/* =====================================================================
   CRUD RIWAYAT DETEKSI & CRUD LOKASI TAMBAK
===================================================================== */
function getFilteredHistory() {
  const q = APP_STATE.historyFilter.trim().toLowerCase();
  if (!q) return HISTORY_RECORDS;
  return HISTORY_RECORDS.filter(
    (r) =>
      String(r.unit || "").toLowerCase().includes(q) ||
      String(r.pond || "").toLowerCase().includes(q) ||
      String(r.waktu || "").toLowerCase().includes(q) ||
      String(r.video || "").toLowerCase().includes(q)
  );
}

function renderHistoryTable() {
  const tbody = document.getElementById("historyTableBody");
  if (!tbody) return;

  const rows = getFilteredHistory();
  if (rows.length === 0) {
    tbody.innerHTML = `<tr><td colspan="8" style="text-align:center;color:var(--text-muted);padding:20px;">Belum ada data riwayat. Klik <strong>+ Tambah Data</strong> atau tambahkan lokasi kolam.</td></tr>`;
    return;
  }

  tbody.innerHTML = rows
    .map((row) => {
      const realIdx = HISTORY_RECORDS.indexOf(row);
      return `
      <tr>
        <td><strong>${escapeHtml(row.unit)}</strong></td>
        <td class="mono">${escapeHtml(row.waktu)}</td>
        <td class="mono">${escapeHtml(row.panjang)}</td>
        <td class="mono">${escapeHtml(row.berat)}</td>
        <td class="mono">${escapeHtml(row.gerak)}</td>
        <td class="mono">${escapeHtml(row.gps)}</td>
        <td><code>${escapeHtml(row.video)}</code></td>
        <td>
          <div class="row-actions">
            <button type="button" class="btn-edit-xs" data-hist-edit="${realIdx}">Edit</button>
            <button type="button" class="btn-danger-xs" data-hist-del="${realIdx}">Hapus</button>
          </div>
        </td>
      </tr>
    `;
    })
    .join("");

  tbody.querySelectorAll("[data-hist-edit]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const idx = Number(btn.dataset.histEdit);
      openHistoryFormForEdit(idx);
    });
  });

  tbody.querySelectorAll("[data-hist-del]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const idx = Number(btn.dataset.histDel);
      deleteHistoryRecord(idx);
    });
  });
}

function openHistoryFormForCreate() {
  const form = document.getElementById("historyCrudForm");
  if (!form) return;
  const now = new Date();
  const pad = (n) => String(n).padStart(2, "0");
  const pondName = APP_STATE.selectedPond || "";
  const prof = pondName ? POND_PROFILES[pondName] : null;
  const gpsDefault = prof?.coords ? `${Number(prof.coords[0]).toFixed(4)}, ${Number(prof.coords[1]).toFixed(4)}` : "";

  document.getElementById("editHistoryIndex").value = "-1";
  document.getElementById("histUnitInput").value = pondName ? `${APP_STATE.config.deviceName} (${pondName})` : "";
  document.getElementById("histTimeInput").value = `${pad(now.getDate())}/${pad(now.getMonth() + 1)}/${now.getFullYear()} ${pad(now.getHours())}:${pad(now.getMinutes())}`;
  document.getElementById("histLengthInput").value = "";
  document.getElementById("histWeightInput").value = "";
  document.getElementById("histSpeedInput").value = "";
  document.getElementById("histGpsInput").value = gpsDefault;
  document.getElementById("histVideoInput").value = `anco_${Date.now()}.mp4`;
  document.getElementById("btnSubmitHistoryCrud").textContent = "Simpan Rekaman";

  form.classList.remove("hidden");
  triggerEnterAnimation(form, "tp-tab-enter");
  
}


function syncModelLabels(modelName, isOnline) {
  const activeModel = (modelName || "YOLOv8").toUpperCase(); // "YOLOV8" atau "RFDETR"
  const displayLabel = activeModel === "RFDETR" ? "RFDETR" : "YOLOv8";

  // 1. Update badge status pojok kiri atas ("Python YOLOv8: ON/OFF" -> "Python RFDETR: ON/OFF")
  document.querySelectorAll("span, div, button").forEach((el) => {
    if (el.children.length === 0 && /Python (YOLOv8|RFDETR):/i.test(el.textContent)) {
      el.textContent = `Python ${displayLabel}: ${isOnline ? "ON" : "OFF"}`;
    }
    // 2. Update label kecil di pojok kanan bawah frame video ("YOLOv8 • 1280×720")
    if (el.children.length === 0 && /^(YOLOv8|RFDETR)\s*•/i.test(el.textContent.trim())) {
      el.textContent = el.textContent.replace(/^(YOLOv8|RFDETR)/i, displayLabel);
    }
    // 3. Update teks standby ("untuk stream YOLOv8.")
    if (el.children.length === 0 && /untuk stream (YOLOv8|RFDETR)\./i.test(el.textContent)) {
      el.textContent = el.textContent.replace(/untuk stream (YOLOv8|RFDETR)\./i, `untuk stream ${displayLabel}.`);
    }
  });
}

function openHistoryFormForEdit(idx) {
  const item = HISTORY_RECORDS[idx];
  const form = document.getElementById("historyCrudForm");
  if (!item || !form) return;

  document.getElementById("editHistoryIndex").value = String(idx);
  document.getElementById("histUnitInput").value = item.unit;
  document.getElementById("histTimeInput").value = item.waktu;
  document.getElementById("histLengthInput").value = item.panjang;
  document.getElementById("histWeightInput").value = item.berat;
  document.getElementById("histSpeedInput").value = item.gerak;
  document.getElementById("histGpsInput").value = item.gps;
  document.getElementById("histVideoInput").value = item.video;
  document.getElementById("btnSubmitHistoryCrud").textContent = "Perbarui Rekaman";

  form.classList.remove("hidden");
  triggerEnterAnimation(form, "tp-tab-enter");
}

async function handleHistoryCrudSubmit(event) {
  event.preventDefault();
  const idx = Number(document.getElementById("editHistoryIndex").value);
  const unitVal = document.getElementById("histUnitInput").value.trim();
  const pVal = parseFloat(document.getElementById("histLengthInput").value) || 0;
  const bVal = parseFloat(document.getElementById("histWeightInput").value) || 0;
  const gVal = parseFloat(document.getElementById("histSpeedInput").value) || 0;
  const timeVal = document.getElementById("histTimeInput").value.trim();

  const matchedPond = extractPondFromPondName(unitVal);

  const payload = {
    id: idx >= 0 && HISTORY_RECORDS[idx]?.id ? HISTORY_RECORDS[idx].id : Date.now(),
    pond: matchedPond,
    unit: unitVal,
    waktu: timeVal,
    panjang: pVal.toFixed(2),
    berat: bVal.toFixed(2),
    gerak: gVal.toFixed(2),
    gps: document.getElementById("histGpsInput").value.trim(),
    video: document.getElementById("histVideoInput").value.trim(),
  };

  if (idx >= 0 && HISTORY_RECORDS[idx]) {
    HISTORY_RECORDS[idx] = { ...HISTORY_RECORDS[idx], ...payload };
    showToast("Data riwayat diperbarui & disinkronkan ke database");
  } else {
    HISTORY_RECORDS.unshift(payload);
    showToast("Data riwayat ditambahkan & disimpan ke database");
  }

  if (matchedPond && POND_PROFILES[matchedPond]) {
    POND_PROFILES[matchedPond].panjang = pVal;
    POND_PROFILES[matchedPond].berat = bVal;
    POND_PROFILES[matchedPond].gerak = gVal;
    POND_PROFILES[matchedPond].tanggal = timeVal;
    saveCustomPondsStorage();
    syncPondContext(matchedPond);
  }

  await saveHistoryRecordToDb(payload, 1);
  renderHistoryTable();
  renderSparklines();
  renderAnalysisTabAll();
  document.getElementById("historyCrudForm")?.classList.add("hidden");
}

async function deleteHistoryRecord(idx) {
  const target = HISTORY_RECORDS[idx];
  if (!target) return;

  const label = `${target.unit} (${target.waktu})`;
  if (!confirmDoubleDelete(label)) {
    showToast("Penghapusan dibatalkan");
    return;
  }

  HISTORY_RECORDS.splice(idx, 1);
  saveHistoryStorage();
  await deleteHistoryRecordFromDb(target);

  renderHistoryTable();
  renderSparklines();
  renderAnalysisTabAll();
  showToast("Data riwayat dihapus");
}

function exportHistoryToCsv() {
  const rows = getFilteredHistory();
  const header = ["Unit/Kolam", "Waktu", "Panjang (cm)", "Berat (g)", "Gerak (px/s)", "Koordinat GPS", "Berkas Video"];
  const csvLines = [
    header.join(","),
    ...rows.map((r) =>
      [r.unit, r.waktu, r.panjang, r.berat, r.gerak, r.gps, r.video]
        .map((v) => `"${String(v).replace(/"/g, '""')}"`)
        .join(",")
    ),
  ];
  const blob = new Blob([csvLines.join("\n")], { type: "text/csv;charset=utf-8;" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `tambakpintar_riwayat_${new Date().toISOString().slice(0, 10)}.csv`;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  URL.revokeObjectURL(url);
  showToast("Riwayat berhasil diekspor ke CSV");
}

/* =====================================================================
   PENGATURAN & CRUD LOKASI TAMBAK
===================================================================== */
function populateSettingsForm() {
  const bridgeInput = document.getElementById("cfgBridgeUrl");
  const devIdInput = document.getElementById("cfgDeviceId");
  const devNameInput = document.getElementById("cfgDeviceName");
  const sbUrlInput = document.getElementById("cfgSupabaseUrl");
  const sbKeyInput = document.getElementById("cfgSupabaseKey");

  if (bridgeInput) bridgeInput.value = APP_STATE.config.bridgeUrl;
  if (devIdInput) devIdInput.value = APP_STATE.config.deviceId;
  if (devNameInput) devNameInput.value = APP_STATE.config.deviceName;
  if (sbUrlInput) sbUrlInput.value = APP_STATE.config.supabaseUrl;
  if (sbKeyInput) sbKeyInput.value = APP_STATE.config.supabaseKey;

  const gatewayLabel = document.getElementById("gatewayStatusLabel");
  if (gatewayLabel) {
    gatewayLabel.textContent = `Gateway Online • Unit ${APP_STATE.config.deviceName}`;
  }

  const devicePillLabel = document.getElementById("devicePillLabel");
  if (devicePillLabel) {
    devicePillLabel.textContent = `Device: ${APP_STATE.config.deviceName}`;
  }
}

function handleSettingsSubmit(event) {
  event.preventDefault();
  APP_STATE.config.bridgeUrl = document.getElementById("cfgBridgeUrl").value.trim();
  APP_STATE.config.deviceId = document.getElementById("cfgDeviceId").value.trim();
  APP_STATE.config.deviceName = document.getElementById("cfgDeviceName").value.trim();
  APP_STATE.config.supabaseUrl = document.getElementById("cfgSupabaseUrl").value.trim();
  APP_STATE.config.supabaseKey = document.getElementById("cfgSupabaseKey").value.trim();

  saveConfig();
  populateSettingsForm();
  runRealtimeBridgeCheck(true);
  showToast("Konfigurasi bridge & perangkat disimpan");
}

function resetPondForm() {
  document.getElementById("editingPondKey").value = "";
  document.getElementById("addPondForm")?.reset();
  document.getElementById("pondDocInput").value = "";
  document.getElementById("pondWeightInput").value = "";
  document.getElementById("pondLengthInput").value = "";
  document.getElementById("pondCrudTitle").textContent = "Kelola Lokasi Tambak & Kolam";
  document.getElementById("btnSavePondCrud").textContent = "Simpan Kolam";
  document.getElementById("btnResetPondForm")?.classList.add("hidden");
}

function startEditPond(pondName) {
  const p = POND_PROFILES[pondName];
  if (!p) return;

  document.getElementById("editingPondKey").value = pondName;
  document.getElementById("pondNameInput").value = pondName;
  document.getElementById("pondRegionInput").value = p.region || "";
  document.getElementById("pondLatInput").value = p.coords?.[0] ?? "";
  document.getElementById("pondLngInput").value = p.coords?.[1] ?? "";
  document.getElementById("pondDocInput").value = p.doc ?? 0;
  document.getElementById("pondWeightInput").value = p.berat ?? 0;
  document.getElementById("pondLengthInput").value = p.panjang ?? 0;

  document.getElementById("pondCrudTitle").textContent = `Edit Lokasi: ${pondName}`;
  document.getElementById("btnSavePondCrud").textContent = "Perbarui Kolam";
  document.getElementById("btnResetPondForm")?.classList.remove("hidden");
}

function deletePondProfile(pondName) {
  if (!POND_PROFILES[pondName]) return;

  delete POND_PROFILES[pondName];
  saveCustomPondsStorage();

  const remaining = Object.keys(POND_PROFILES);
  APP_STATE.selectedPond = remaining[0] || "";

  rebuildPondDropdowns();
  syncPondContext(APP_STATE.selectedPond);
  renderPondCrudList();
  renderSparklines();
  renderAnalysisTabAll();
  renderPondMiniCards();
  renderWebgisListsAndMarkers();
  showToast(`Lokasi "${pondName}" dihapus`);
}

async function handlePondCrudSubmit(event) {
  event.preventDefault();
  const oldKey = document.getElementById("editingPondKey").value.trim();
  const name = document.getElementById("pondNameInput").value.trim();
  const region = document.getElementById("pondRegionInput").value.trim() || name;
  const lat = parseFloat(document.getElementById("pondLatInput").value);
  const lng = parseFloat(document.getElementById("pondLngInput").value);
  const doc = parseInt(document.getElementById("pondDocInput").value, 10) || 0;
  const berat = parseFloat(document.getElementById("pondWeightInput").value) || 0;
  const panjang = parseFloat(document.getElementById("pondLengthInput").value) || 0;

  if (!name || Number.isNaN(lat) || Number.isNaN(lng)) {
    showToast("Lengkapi nama kolam/lokasi serta Latitude dan Longitude yang valid.");
    return;
  }

  const now = new Date();
  const pad = (n) => String(n).padStart(2, "0");
  const stamp = `${pad(now.getDate())}/${pad(now.getMonth() + 1)}/${now.getFullYear()} ${pad(now.getHours())}:${pad(now.getMinutes())}`;

  if (oldKey && oldKey !== name && POND_PROFILES[oldKey]) {
    delete POND_PROFILES[oldKey];
  }

  POND_PROFILES[name] = {
    berat,
    panjang,
    gerak: POND_PROFILES[oldKey]?.gerak ?? POND_PROFILES[name]?.gerak ?? 0,
    doc,
    region,
    tanggal: stamp,
    coords: [lat, lng],
    custom: true,
  };

  const initialRecord = {
    id: Date.now(),
    pond: name,
    unit: `${APP_STATE.config.deviceName} (${name})`,
    waktu: stamp,
    panjang: panjang.toFixed(2),
    berat: berat.toFixed(2),
    gerak: Number(POND_PROFILES[name].gerak || 0).toFixed(2),
    gps: `${lat.toFixed(4)}, ${lng.toFixed(4)}`,
    video: `init_${now.getTime()}.mp4`,
  };

  HISTORY_RECORDS.unshift(initialRecord);

  saveCustomPondsStorage();
  await saveHistoryRecordToDb(initialRecord, 1);
  rebuildPondDropdowns();
  syncPondContext(name);
  renderPondCrudList();
  renderHistoryTable();
  renderSparklines();
  renderAnalysisTabAll();
  renderPondMiniCards();
  renderWebgisListsAndMarkers();
  resetPondForm();

  if (APP_STATE.mapInstance) {
    APP_STATE.mapInstance.flyTo([lat, lng], 17, { duration: 0.6 });
  }

  showToast(`Lokasi "${name}" tersimpan dan hasil disesuaikan dengan lokasi`);
}

function renderPondCrudList() {
  const listEl = document.getElementById("customPondList");
  if (!listEl) return;

  const entries = Object.entries(POND_PROFILES);
  if (entries.length === 0) {
    listEl.innerHTML = `<p class="panel-desc">Belum ada lokasi kolam. Isi form di atas untuk menambahkan lokasi pertama Anda.</p>`;
    return;
  }

  listEl.innerHTML = entries
    .map(
      ([name, p]) => `
      <div class="pond-crud-item">
        <div class="pond-crud-meta">
          <strong>${escapeHtml(name)} <span class="info-tag" style="margin-left:6px;">DOC ${escapeHtml(p.doc || 0)}</span></strong>
          <span class="mono">${escapeHtml(p.region || "-")} • ${Number(p.coords?.[0] || 0).toFixed(4)}, ${Number(p.coords?.[1] || 0).toFixed(4)}</span>
        </div>
        <div class="row-actions">
          <button type="button" class="btn-edit-xs" data-pond-edit="${escapeHtml(name)}">Edit</button>
          <button type="button" class="btn-danger-xs" data-pond-del="${escapeHtml(name)}">Hapus</button>
        </div>
      </div>
    `
    )
    .join("");

  listEl.querySelectorAll("[data-pond-edit]").forEach((btn) => {
    btn.addEventListener("click", () => startEditPond(btn.dataset.pondEdit));
  });

  listEl.querySelectorAll("[data-pond-del]").forEach((btn) => {
    btn.addEventListener("click", () => deletePondProfile(btn.dataset.pondDel));
  });
}

function handleUseCurrentGps() {
  if (!navigator.geolocation) {
    showToast("Geolocation tidak didukung browser ini.");
    return;
  }
  navigator.geolocation.getCurrentPosition(
    (pos) => {
      document.getElementById("pondLatInput").value = pos.coords.latitude.toFixed(6);
      document.getElementById("pondLngInput").value = pos.coords.longitude.toFixed(6);
      showToast("Koordinat GPS berhasil diambil");
    },
    () => {
      showToast("Gagal mengambil GPS. Periksa izin lokasi browser.");
    }
  );
}

/* =====================================================================
   INITIALIZATION
===================================================================== */
window.addEventListener("DOMContentLoaded", () => {
  loadCustomPondsStorage();
  loadHistoryStorage();
  loadConfig();
  rebuildPondDropdowns();
  syncPondContext(APP_STATE.selectedPond);
  renderSparklines();
  renderAnalysisTabAll();
  renderPondMiniCards();
  renderHistoryTable();
  renderPondCrudList();
  updateFloatingScrollBtn();
  fetchHistoryFromDbServer();

  const docEl = document.getElementById("pondDocInput");
  const weightEl = document.getElementById("pondWeightInput");
  const lenEl = document.getElementById("pondLengthInput");
  if (docEl) docEl.value = "";
  if (weightEl) weightEl.value = "";
  if (lenEl) lenEl.value = "";

  document.getElementById("analysisPondSelect")?.addEventListener("change", (e) => {
    syncPondContext(e.target.value);
    rebuildPondDropdowns();
    renderSparklines();
    renderAnalysisTabAll();
    showToast(`Analisis dialihkan ke ${e.target.value || "Kosong"}`);
  });
  document.getElementById("analysisDateFrom")?.addEventListener("change", renderAnalysisTabAll);
  document.getElementById("analysisDateTo")?.addEventListener("change", renderAnalysisTabAll);
  document.getElementById("btnStockingDate")?.addEventListener("click", handleStockingDateReset);

  document.getElementById("btnExploreSolutions")?.addEventListener("click", () => scrollToDashboardView("beranda"));
  document.getElementById("btnHeroLoginToggle")?.addEventListener("click", () => {
    const rawAuth = localStorage.getItem(AUTH_STORAGE_KEY);
    if (rawAuth) {
      scrollToDashboardView("beranda");
    } else {
      openLoginGate("login");
    }
  });
  document.getElementById("btnBackToHero")?.addEventListener("click", closeLoginGate);
  document.getElementById("btnBrandScrollTop")?.addEventListener("click", scrollToTopHero);
  document.getElementById("btnFloatingScrollTop")?.addEventListener("click", scrollToTopHero);
  window.addEventListener("scroll", updateFloatingScrollBtn, { passive: true });

  document.getElementById("tabAuthLogin")?.addEventListener("click", () => setAuthMode("login"));
  document.getElementById("tabAuthRegister")?.addEventListener("click", () => setAuthMode("register"));
  document.getElementById("localLoginForm")?.addEventListener("submit", handleLoginSubmit);
  document.getElementById("localRegisterForm")?.addEventListener("submit", handleRegisterSubmit);
  document.getElementById("btnLogout")?.addEventListener("click", handleAuthButtonClick);

  document.querySelectorAll("[data-view]").forEach((btn) => {
    btn.addEventListener("click", () => switchView(btn.dataset.view));
  });
  document.querySelectorAll("[data-view-jump]").forEach((btn) => {
    btn.addEventListener("click", () => switchView(btn.dataset.viewJump));
  });

  document.querySelectorAll(".subtab").forEach((btn) => {
    btn.addEventListener("click", () => switchSubtab(btn.dataset.subtab));
  });

  document.getElementById("btnThemeToggle")?.addEventListener("click", toggleTheme);
  document.getElementById("btnLangToggle")?.addEventListener("click", toggleLang);

  document.getElementById("btnSearchTrigger")?.addEventListener("click", openSearchModal);
  document.getElementById("quickSearchInput")?.addEventListener("input", (e) => {
    renderQuickSearchResults(e.target.value);
  });
  document.getElementById("searchModal")?.addEventListener("click", (e) => {
    if (e.target.id === "searchModal") closeSearchModal();
  });
  document.addEventListener("keydown", (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
      e.preventDefault();
      openSearchModal();
    } else if (e.key === "Escape") {
      closeSearchModal();
    }
  });

  const btnNotif = document.getElementById("btnNotif");
  const notifDropdown = document.getElementById("notifDropdown");
  btnNotif?.addEventListener("click", (e) => {
    e.stopPropagation();
    notifDropdown?.classList.toggle("hidden");
  });
  document.addEventListener("click", (e) => {
    if (!notifDropdown?.contains(e.target) && e.target !== btnNotif) {
      notifDropdown?.classList.add("hidden");
    }
  });
  document.getElementById("btnClearNotif")?.addEventListener("click", () => {
    const badge = document.getElementById("notifCount");
    if (badge) badge.textContent = "0";
    notifDropdown?.classList.add("hidden");
    showToast("Semua notifikasi ditandai dibaca");
  });

  document.getElementById("btnRefresh")?.addEventListener("click", () => {
    APP_STATE.refreshSecondsLeft = 5;
    const refreshTimer = document.getElementById("refreshTimer");
    if (refreshTimer) refreshTimer.textContent = "5s";
    runRealtimeBridgeCheck(true);
  });

  document.getElementById("pillYolo")?.addEventListener("click", () => {
    APP_STATE.refreshSecondsLeft = 5;
    const refreshTimer = document.getElementById("refreshTimer");
    if (refreshTimer) refreshTimer.textContent = "5s";
    runRealtimeBridgeCheck(true);
  });

  document.getElementById("devicePillTrigger")?.addEventListener("click", () => {
    showToast(`Device UUID: ${APP_STATE.config.deviceId}`);
  });

  document.getElementById("btnToggleCam")?.addEventListener("click", toggleWebcam);
  document.getElementById("pillCam")?.addEventListener("click", toggleWebcam);
  document.getElementById("pillAiDetect")?.addEventListener("click", toggleAiDetect);
  document.getElementById("btnSaveRecord")?.addEventListener("click", saveSnapshotRecord);

  const pondImg = document.getElementById("pondAerialImg");
  pondImg?.addEventListener("error", () => {
    pondImg.classList.add("hidden");
    document.getElementById("pondSvgFallback")?.classList.remove("hidden");
  });

  document.getElementById("aiPondSelect")?.addEventListener("change", (e) => {
    syncPondContext(e.target.value);
    rebuildPondDropdowns();
    renderSparklines();
    renderAnalysisTabAll();
    showToast(`Lokasi/Kolam dialihkan ke ${e.target.value || "Kosong"}`);
  });
  document.getElementById("aiFullChatForm")?.addEventListener("submit", handleAiChatSubmit);
  document.getElementById("btnRefreshAi")?.addEventListener("click", () => {
    syncPondContext(APP_STATE.selectedPond);
    showToast("Rekomendasi penanganan diperbarui");
  });
  document.querySelectorAll(".ai-prompt-chip").forEach((chip) => {
    chip.addEventListener("click", () => {
      submitAiPromptText(chip.dataset.prompt || chip.textContent || "");
    });
  });

  document.getElementById("historySearchInput")?.addEventListener("input", (e) => {
    APP_STATE.historyFilter = e.target.value;
    renderHistoryTable();
  });
  document.getElementById("btnToggleAddHistory")?.addEventListener("click", openHistoryFormForCreate);
  document.getElementById("btnCancelHistoryCrud")?.addEventListener("click", () => {
    document.getElementById("historyCrudForm")?.classList.add("hidden");
  });
  document.getElementById("historyCrudForm")?.addEventListener("submit", handleHistoryCrudSubmit);
  document.getElementById("btnExportCsv")?.addEventListener("click", exportHistoryToCsv);

  document.getElementById("btnMapNormal")?.addEventListener("click", () => setMapLayerMode("normal"));
  document.getElementById("btnMapSatellite")?.addEventListener("click", () => setMapLayerMode("satellite"));
  document.getElementById("btnCloseWgPopup")?.addEventListener("click", () => {
    document.getElementById("webgisDetailPopup")?.classList.add("hidden");
  });
  document.getElementById("btnWgLihatRiwayat")?.addEventListener("click", () => switchView("riwayat"));

  document.getElementById("settingsForm")?.addEventListener("submit", handleSettingsSubmit);
  document.getElementById("btnTestBridge")?.addEventListener("click", () => runRealtimeBridgeCheck(true));
  document.getElementById("addPondForm")?.addEventListener("submit", handlePondCrudSubmit);
  document.getElementById("btnUseGps")?.addEventListener("click", handleUseCurrentGps);
  document.getElementById("btnResetPondForm")?.addEventListener("click", resetPondForm);

  restoreSession();
  syncLiveClock();
  runRealtimeBridgeCheck(false);

  setInterval(syncLiveClock, 1000);
  setInterval(() => {
    runRealtimeBridgeCheck(false);
  }, 1000);

  const gsiTimer = setInterval(() => {
    if (window.google?.accounts?.id) {
      initGoogleLogin();
      clearInterval(gsiTimer);
    }
  }, 200);
  setTimeout(() => clearInterval(gsiTimer), 8000);
});

// ============================================================================
// SINKRONISASI REAL-TIME 4 NODE SENSOR (TDS, pH, DO, EC) DARI KOORDINATOR
// ============================================================================
(function initTambakSensorSync() {
  const SENSOR_META = {
    tds: { badge: "Node 1", rowLabel: "TDS (Total Dissolved Solids)", decimals: 0, ideal: 3000, span: 1500 },
    ph:  { badge: "Node 2", rowLabel: "pH", decimals: 2, ideal: 8.0, span: 0.5 },
    do:  { badge: "Node 3", rowLabel: "Oksigen Terlarut (DO)", decimals: 1, ideal: 6.5, span: 1.5 },
    ec:  { badge: "Node 4", rowLabel: "EC (Electrical Conductivity)", decimals: 1, ideal: 5.25, span: 2.75 },
  };

  function ekstrakNilai(raw) {
    if (raw === null || raw === undefined) return 0;
    if (typeof raw === "number") return raw;
    if (typeof raw === "object" && "value" in raw) return Number(raw.value) || 0;
    return Number(raw) || 0;
  }

  function updateKartuSensor(key, nilai) {
    const meta = SENSOR_META[key];
    const formatted = nilai.toFixed(meta.decimals);

    // Cari kartu berdasarkan label badge ("Node 1 • TDS", dst.)
    const semuaElemen = document.querySelectorAll("span, div, badge");
    for (const el of semuaElemen) {
      if (el.children.length === 0 && el.textContent.includes(meta.badge)) {
        // Naik ke container kartu utama yang memuat teks "Optimal:" atau "Min:"
        let card = el.parentElement;
        while (card && !card.textContent.includes("Optimal:") && !card.textContent.includes("Min:")) {
          card = card.parentElement;
        }
        if (!card) continue;

        // Cari elemen angka utama di dalam kartu tersebut
        const kandidatAngka = card.querySelectorAll("div, span, h1, h2, h3, p, strong");
        for (const node of kandidatAngka) {
          if (node.children.length === 0) {
            const teks = node.textContent.trim();
            if (/^\d+(\.\d+)?$/.test(teks)) {
              node.textContent = formatted;
              return;
            }
          }
        }
      }
    }
  }

  function updateKontribusiBar(key, nilai) {
    const meta = SENSOR_META[key];
    const persen = nilai > 0
      ? Math.min(100, Math.round((Math.abs(nilai - meta.ideal) / meta.span) * 100))
      : 0;

    const semuaElemen = document.querySelectorAll("div, span, p");
    for (const el of semuaElemen) {
      if (el.children.length === 0 && el.textContent.trim() === meta.rowLabel) {
        const rowHeader = el.parentElement;
        const rowContainer = rowHeader ? rowHeader.parentElement : null;
        if (!rowContainer) continue;

        // Update teks persentase (0% -> xx%)
        rowHeader.querySelectorAll("span, div").forEach((s) => {
          if (s.children.length === 0 && s.textContent.trim().endsWith("%")) {
            s.textContent = `${persen}%`;
          }
        });

        // Update lebar progress bar
        const bars = rowContainer.querySelectorAll("div > div");
        if (bars.length > 0) {
          const fillBar = bars[bars.length - 1];
          fillBar.style.width = `${persen}%`;
          fillBar.style.backgroundColor = "#38bdf8";
          fillBar.style.transition = "width 0.4s ease";
        }
        break;
      }
    }
  }

  function updateStatusKoordinator(adaDataAktif) {
    const jamSekarang = new Date().toLocaleTimeString("id-ID", { hour12: false });

    document.querySelectorAll("span, div, button").forEach((el) => {
      if (el.children.length !== 0) return;
      const teks = el.textContent.trim();

      // Ubah badge "Standby" menjadi "Aktif" saat ada sensor mengirim data
      if ((teks === "Standby" || teks === "Aktif") && adaDataAktif) {
        el.textContent = "Aktif";
        el.style.color = "#34d399";
        el.style.borderColor = "rgba(52, 211, 153, 0.4)";
        el.style.backgroundColor = "rgba(16, 185, 129, 0.15)";
      }

      // Update indikator waktu "--:--"
      if (teks.includes("--:--") || teks.includes("• ")) {
        if (teks.includes("lokasi") || /\d{2}[.:]\d{2}[.:]\d{2}/.test(teks) || teks.includes("--:--")) {
          const prefix = teks.split("•")[0].trim();
          el.textContent = `${prefix} • ${jamSekarang}`;
        }
      }
    });
  }

  async function ambilDataSensor() {
    try {
      const res = await fetch("/api/sensors", { cache: "no-store" });
      if (!res.ok) return;
      const data = await res.json();
      const sumber = data.sensors ? data.sensors : data;

      let adaDataAktif = false;
      (["tds", "ph", "do", "ec"]).forEach((key) => {
        const nilai = ekstrakNilai(sumber[key]);
        if (nilai > 0) adaDataAktif = true;
        updateKartuSensor(key, nilai);
        updateKontribusiBar(key, nilai);
      });

      if (adaDataAktif) {
        updateStatusKoordinator(true);
      }
    } catch (err) {
      console.warn("[tambakPINTAR] Gagal membaca /api/sensors:", err);
    }
  }

  // Jalankan langsung saat halaman dimuat, lalu ulangi tiap 2 detik
  ambilDataSensor();
  setInterval(ambilDataSensor, 2000);
})();