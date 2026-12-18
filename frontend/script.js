// Change this if your backend runs on a different host/port
const API_BASE = "http://localhost:8000";

const $ = (id) => document.getElementById(id);
function h(tag, cls, text) {
  const el = document.createElement(tag);
  if (cls) el.className = cls;
  if (text !== undefined) el.textContent = text;
  return el;
}
const badge = (text, cls) => h("span", `badge ${cls}`, text);
const pct = (s) => `${(s * 100).toFixed(0)}%`;

let token = null;
let me = null;          // logged-in user
let villages = [];      // all villages (public list)
let staff = [];         // ASHA workers (for the official's "allot work" form)

// ---------- VIEWS ----------
function showView(name) {
  $("landing").hidden = name !== "landing";
  $("authView").hidden = name !== "auth";
  $("appShell").hidden = name !== "app";
  window.scrollTo(0, 0);
}

function showAuth(mode) {
  const login = mode === "login";
  $("tabLogin").classList.toggle("active", login);
  $("tabRegister").classList.toggle("active", !login);
  $("loginForm").hidden = !login;
  $("registerForm").hidden = login;
  $("authHeading").textContent = login ? "Welcome back" : "Join your community";
  $("authSubhead").textContent = login
    ? "Sign in to continue to your workspace."
    : "Create a villager account to share a local health concern.";
  showView("auth");
  if (window.gsap && !window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
    gsap.fromTo(".auth-card", { opacity: 0, y: 15, rotateX: 2 }, {
      opacity: 1, y: 0, rotateX: 0, duration: 0.48, ease: "power2.out", clearProps: "transform",
    });
    gsap.fromTo(".auth-visual", { opacity: 0.72, y: 9 }, {
      opacity: 1, y: 0, duration: 0.65, ease: "power2.out", clearProps: "transform",
    });
  }
}
["goLogin", "heroLogin"].forEach((id) => $(id).addEventListener("click", () => showAuth("login")));
["goRegister", "heroRegister"].forEach((id) => $(id).addEventListener("click", () => showAuth("register")));
$("tabLogin").addEventListener("click", () => showAuth("login"));
$("tabRegister").addEventListener("click", () => showAuth("register"));
$("authBack").addEventListener("click", () => showView("landing"));

// ---------- API ----------
async function api(method, path, body) {
  const headers = {};
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (token) headers["Authorization"] = `Bearer ${token}`;
  const res = await fetch(`${API_BASE}${path}`, { method, headers, body: body !== undefined ? JSON.stringify(body) : undefined });
  if (!res.ok) {
    let msg = `Request failed (${res.status})`;
    try {
      const data = await res.json();
      if (typeof data.detail === "string") msg = data.detail;
      else if (Array.isArray(data.detail)) msg = "Please check: " + data.detail.map((d) => d.loc.slice(1).join(".")).join(", ");
    } catch {}
    if (res.status === 401 && token) { logout(msg); }
    throw new Error(msg);
  }
  return res.json();
}
const apiGet = (p) => api("GET", p);
const apiPost = (p, b) => api("POST", p, b);
const apiPatch = (p, b) => api("PATCH", p, b);
const apiPut = (p, b) => api("PUT", p, b);
const apiDelete = (p) => api("DELETE", p);

function setStatus(el, text, ok) {
  el.textContent = text; el.className = `form-status ${ok ? "success" : "error"}`;
  clearTimeout(el._hide);
  // success messages go away by themselves, so they do not stay under the form forever
  if (ok && text) el._hide = setTimeout(() => { if (el.textContent === text) el.textContent = ""; }, 3000 + text.length * 50);
}
const netError = (err) => (err instanceof TypeError ? "Cannot reach the server. Is the backend running?" : err.message);

// ---------- PHONE: required, digits only, exactly 10 ----------
function showPop(input, msg) {
  const row = input.closest(".form-row");
  row.classList.add("has-pop");
  let pop = row.querySelector(".field-pop");
  if (!pop) { pop = h("div", "field-pop"); pop.setAttribute("role", "alert"); row.appendChild(pop); }
  pop.textContent = msg; pop.classList.add("show");
  clearTimeout(pop._t); pop._t = setTimeout(() => pop.classList.remove("show"), 3000);
}
function bindPhone(input) {
  input.addEventListener("input", () => {
    const raw = input.value;
    let clean = raw.replace(/\D/g, "");
    const tooLong = clean.length > 10;
    if (tooLong) clean = clean.slice(0, 10);
    if (clean !== raw) { input.value = clean; showPop(input, t("ph.digits")); }
  });
}
function phoneOk(input) {
  const v = input.value.trim();
  if (!v) { showPop(input, t("ph.req")); input.focus(); return false; }
  if (!/^\d{10}$/.test(v)) { showPop(input, t("ph.len")); input.focus(); return false; }
  return true;
}
["gPhone", "uPhone", "ePhone"].forEach((id) => bindPhone($(id)));

async function checkBackend() {
  try { await apiGet("/"); $("apiDot").className = "dot online"; $("apiStatusText").textContent = "Backend connected"; return true; }
  catch { $("apiDot").className = "dot offline"; $("apiStatusText").textContent = "Backend not running"; return false; }
}

// ---------- DATES + TABLES ----------
function parseDate(s) {
  if (!s) return null;
  return new Date(/[zZ]|[+-]\d\d:?\d\d$/.test(s) ? s : s + "Z");   // server stores UTC without "Z"
}
function formatDate(s) {
  const d = parseDate(s);
  return d ? d.toLocaleDateString() + " " + d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }) : "—";
}

// mapFn returns one value per column: text/number or a DOM node
function renderTable(tableId, rows, mapFn, onRow) {
  const table = $(tableId), tbody = table.querySelector("tbody");
  const cols = table.querySelectorAll("thead th").length;
  tbody.innerHTML = "";
  if (!rows.length) { tbody.innerHTML = `<tr class="empty-row"><td colspan="${cols}">No data yet</td></tr>`; return; }
  rows.forEach((row) => {
    const tr = document.createElement("tr");
    mapFn(row).forEach((val) => {
      const td = document.createElement("td");
      if (val instanceof Node) td.appendChild(val); else td.textContent = val ?? "—";
      tr.appendChild(td);
    });
    if (onRow) onRow(tr, row);
    tbody.appendChild(tr);
  });
}

// ---------- ROLE MENUS ----------
const MENUS = {
  admin: [["dashboard", "nav.dashboard"], ["users", "nav.users"], ["villages", "nav.villages"], ["alerts", "nav.alerts"]],
  asha: [["dashboard", "nav.dashboard"], ["health-form", "nav.health"], ["verify", "nav.verify"], ["water-form", "nav.water"], ["mywork", "nav.mywork"]],
  official: [["dashboard", "nav.dashboard"], ["tasks", "nav.tasks"], ["alerts", "nav.alerts"]],
  governance: [["dashboard", "nav.dashboard"], ["alerts", "nav.alerts"]],
  villager: [["villager-form", "nav.report"], ["myreports", "nav.myreports"]],
};
let currentTab = "dashboard";
let pendingCount = 0;

function buildNav() {
  const nav = $("nav");
  nav.innerHTML = "";
  MENUS[me.role].forEach(([tab, key]) => {
    const b = h("button", "nav-item" + (tab === currentTab ? " active" : ""), t(key));
    b.dataset.tab = tab;
    if (tab === "verify") {
      const bd = h("span", "nav-badge", String(pendingCount));
      bd.id = "pendingBadge"; bd.hidden = pendingCount === 0;
      b.appendChild(bd);
    }
    b.addEventListener("click", () => showTab(tab));
    nav.appendChild(b);
  });
}

function setPendingBadge(n) {
  pendingCount = n;
  const b = $("pendingBadge");
  if (b) { b.textContent = n; b.hidden = n === 0; }
}

function showTab(name) {
  currentTab = name;
  document.querySelectorAll(".form-status").forEach((el) => { el.textContent = ""; });
  document.querySelectorAll(".nav-item").forEach((b) => b.classList.toggle("active", b.dataset.tab === name));
  document.querySelectorAll(".tab").forEach((x) => x.classList.toggle("active", x.id === `tab-${name}`));
  if (window.gsap && !window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
    const tabContent = document.querySelector(`#tab-${name}`);
    const items = tabContent?.querySelectorAll(":scope > .section-head, :scope > .stat-grid > .stat, :scope > .chart-grid > .card, :scope > .card, :scope > .form-card, :scope > .risk-grid > .card, :scope > .two-col > .card, :scope > .village-picker, :scope > .pending-list > .pending-card, :scope > .verify-bar");
    if (items?.length) gsap.fromTo(items, { opacity: 0, y: 10 }, { opacity: 1, y: 0, duration: 0.35, stagger: 0.035, ease: "power2.out", clearProps: "transform" });
  }
  if (name === "dashboard") refreshDashboard();
  if (name === "alerts") loadAlerts();
  if (name === "villages") loadVillagesTable();
  if (name === "users") loadUsers();
  if (name === "verify") loadPending();
  if (name === "mywork") loadMyWork();
  if (name === "tasks") loadTasksPage();
  if (name === "myreports") loadMyReports();
}

// called by i18n.js after the language changes
function onLangChange() {
  if (me && !$("appShell").hidden) { buildNav(); showTab(currentTab); }
}

// ---------- LOGIN / REGISTER / LOGOUT ----------
function saveSession() { try { localStorage.setItem("jd_token", token); } catch {} }

async function enterApp(data) {
  token = data.token; me = data.user; saveSession();
  currentTab = MENUS[me.role][0][0];
  $("userName").textContent = me.name;
  $("userEmail").textContent = me.email;
  $("userRole").textContent = t("r." + me.role);
  $("pwBtn").style.display = ["asha", "official", "governance"].includes(me.role) ? "" : "none";   // not for admin / villager
  await loadVillages();
  buildNav();
  showView("app");
  showTab(currentTab);
}

function logout(message) {
  token = null; me = null;
  try { localStorage.removeItem("jd_token"); } catch {}
  showAuth("login");
  if (message) setStatus($("loginStatus"), message, false);
}
$("logoutBtn").addEventListener("click", () => logout());
$("pwBtn").addEventListener("click", () => showTab("password"));

$("loginForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const st = $("loginStatus");
  try {
    token = null;
    const data = await apiPost("/auth/login", { email: $("lEmail").value.trim(), password: $("lPass").value });
    st.textContent = ""; $("lPass").value = "";
    await enterApp(data);
  } catch (err) { setStatus(st, netError(err), false); }
});

$("registerForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const st = $("registerStatus");
  if (!phoneOk($("gPhone"))) return;
  try {
    token = null;
    const data = await apiPost("/auth/register", {
      name: $("gName").value, email: $("gEmail").value.trim(), password: $("gPass").value,
      phone: $("gPhone").value.trim(), village_id: parseInt($("gVillage").value),
    });
    e.target.reset(); st.textContent = "";
    await enterApp(data);
  } catch (err) { setStatus(st, netError(err), false); }
});

// ---------- CHANGE PASSWORD ----------
$("passwordForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const st = $("passwordStatus");
  const o = $("pwOld").value, n = $("pwNew").value, n2 = $("pwNew2").value;
  if (n.length < 6) { setStatus(st, t("pw.short"), false); return; }
  if (n !== n2) { setStatus(st, t("pw.mismatch"), false); return; }
  try {
    await apiPost("/auth/change-password", { old_password: o, new_password: n });
    e.target.reset();
    setStatus(st, t("pw.done"), true);
  } catch (err) { setStatus(st, netError(err), false); }
});

// ---------- VILLAGE LISTS ----------
function fillSelect(id, list, labelFn) {
  const sel = $(id), prev = Array.from(sel.selectedOptions).map((o) => o.value);
  sel.innerHTML = "";
  if (!list.length) { sel.innerHTML = `<option value="">—</option>`; return; }
  list.forEach((v) => {
    const o = document.createElement("option");
    o.value = v.id; o.textContent = labelFn(v);
    if (prev.includes(String(v.id))) o.selected = true;
    sel.appendChild(o);
  });
}
const villageLabel = (v) => `${v.name} (${v.district})`;

async function loadVillages() {
  try { villages = await apiGet("/villages"); } catch { villages = []; }
  fillSelect("gVillage", villages, villageLabel);
  const dashVillages = (me && me.role === "asha") ? villages.filter((v) => (me.village_ids || []).includes(v.id)) : villages;
  fillSelect("villageSelect", dashVillages, villageLabel);   // an ASHA worker opens only her own villages
  fillSelect("uVillages", villages, villageLabel);
  if (me && me.role === "asha") {
    const mine = villages.filter((v) => (me.village_ids || []).includes(v.id));
    fillSelect("hVillage", mine, villageLabel);
    fillSelect("wVillage", mine, villageLabel);
  }
  if (me && me.role === "villager") $("vfVillage").textContent = me.village_name || "—";
}

// ---------- DASHBOARD ----------
let barChart = null, trendChart = null;
const RISK_COLOR = { HIGH: "#F87171", MEDIUM: "#FBBF24", LOW: "#34D399" };

async function refreshDashboard() {
  await loadOverview();
  const id = $("villageSelect").value;
  if (id) loadVillageDetail(id);
}
$("refreshBtn").addEventListener("click", refreshDashboard);
$("villageSelect").addEventListener("change", (e) => { if (e.target.value) loadVillageDetail(e.target.value); });

async function loadOverview() {
  try {
    const [data, trend] = await Promise.all([apiGet("/stats/villages"), apiGet("/stats/trend")]);
    const s = data.summary;
    $("sumVillages").textContent = s.villages; $("sumCases").textContent = s.cases_3days;
    $("sumHigh").textContent = s.high_risk; $("sumPending").textContent = s.pending_reports;
    $("sumOpen").textContent = s.tasks_open; $("sumDone").textContent = s.tasks_completed;
    $("seasonMm").textContent = s.season_rainfall_mm;
    if (me.role === "asha") setPendingBadge(s.pending_reports);

    drawBar(data.villages);
    drawTrend(trend);
    try { drawMap(data.villages); } catch (e) { console.error("Map error:", e); }
  } catch (err) {
    console.error("Dashboard error:", err);
  }
  loadCompletedWork();
}

// ---------- DASHBOARD MAP ----------
let riskMap = null, riskLayer = null, mapFitCount = -1;
const MAP_START = [26.2, 92.0];          // north-east India, used until villages with positions exist

function openVillageFromMap(id) {
  $("villageSelect").value = id;
  loadVillageDetail(id);
  $("villageSelect").scrollIntoView({ behavior: "smooth", block: "center" });
}

// Two-finger swipe / mouse drag moves the map. Zoom is only with the + / - buttons.
function wireMapGestures(map) {
  map.getContainer().addEventListener("wheel", (e) => {
    e.preventDefault();
    if (e.ctrlKey) return;                  // pinch on a trackpad does nothing (no zoom)
    const unit = e.deltaMode === 1 ? 16 : e.deltaMode === 2 ? 400 : 1;
    map.panBy([e.deltaX * unit, e.deltaY * unit], { animate: false });
  }, { passive: false });
}

function drawMap(rows) {
  const note = $("riskMapNote");
  if (typeof L === "undefined") { note.textContent = t("map.offline"); return; }
  if (!riskMap) {
    riskMap = L.map("riskMap", { worldCopyJump: true, scrollWheelZoom: false, doubleClickZoom: false, boxZoom: false, zoomSnap: 0.25 }).setView(MAP_START, 7);
    wireMapGestures(riskMap);
    const satellite = L.layerGroup([
      L.tileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
        { maxZoom: 18, attribution: "Imagery © Esri, Maxar, Earthstar Geographics" }),
      L.tileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/Reference/World_Boundaries_and_Places/MapServer/tile/{z}/{y}/{x}",
        { maxZoom: 18 }),
    ]).addTo(riskMap);
    const street = L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png",
      { maxZoom: 19, attribution: "© OpenStreetMap contributors" });
    L.control.layers({ "Satellite": satellite, "Street map": street }, null, { position: "topright" }).addTo(riskMap);
    riskLayer = L.layerGroup().addTo(riskMap);
  }
  riskLayer.clearLayers();
  const points = [];
  rows.forEach((v) => {
    if (typeof v.latitude !== "number" || typeof v.longitude !== "number") return;
    const pos = [v.latitude, v.longitude], color = RISK_COLOR[v.risk_level] || "#34D399";
    points.push(pos);
    L.circleMarker(pos, { radius: v.risk_level === "HIGH" ? 22 : 17, stroke: false, fillColor: color, fillOpacity: 0.28, interactive: false }).addTo(riskLayer);
    const dot = L.circleMarker(pos, { radius: 9, color: "#fff", weight: 2.5, fillColor: color, fillOpacity: 1 }).addTo(riskLayer);
    dot.bindTooltip(v.name, { permanent: true, direction: "right", offset: [12, 0], className: "village-label" });
    const pop = h("div", "risk-pop");
    pop.appendChild(h("b", "", v.name));
    const lvl = h("span", "", `${v.risk_level} ${t("map.risk")} · ${pct(v.risk_score)}`);
    lvl.classList.add("lvl"); lvl.style.color = color === "#FBBF24" ? "#b7791f" : color === "#34D399" ? "#1f8f62" : "#d04d46";
    pop.appendChild(lvl);
    pop.appendChild(h("span", "", `${v.cases_3days} ${t("map.cases")}`));
    const wq = h("div", "water");
    wq.appendChild(h("em", "", t("map.water")));
    if (v.water) {
      const bad = { turb: v.water.turbidity > 5, ph: v.water.ph < 6.5 || v.water.ph > 8.5, tds: v.water.tds > 500 };
      [[t("map.turb"), `${v.water.turbidity} NTU`, bad.turb], ["pH", `${v.water.ph}`, bad.ph], ["TDS", `${v.water.tds} mg/L`, bad.tds]].forEach(([k, val, flag]) => {
        const row = h("span", flag ? "wrow warn" : "wrow");
        row.appendChild(h("i", "", k)); row.appendChild(h("b", "", flag ? `${val} ⚠` : val));
        wq.appendChild(row);
      });
      wq.appendChild(h("small", "", formatDate(v.water.date)));
    } else {
      wq.appendChild(h("small", "", t("map.nowater")));
    }
    pop.appendChild(wq);
    const btn = h("button", "", t("map.open")); btn.type = "button";
    btn.addEventListener("click", () => openVillageFromMap(v.village_id));
    pop.appendChild(btn);
    dot.bindPopup(pop);
  });
  note.textContent = points.length ? "" : t("map.none");
  setTimeout(() => {
    riskMap.invalidateSize();
    if (points.length && points.length !== mapFitCount) {
      riskMap.fitBounds(L.latLngBounds(points), { padding: [60, 60], maxZoom: 9 });
      mapFitCount = points.length;
    }
  }, 60);
}

function caseCell(n, max, level) {
  const wrap = h("div", "case-cell");
  wrap.appendChild(h("b", "", n));
  const bar = h("div", "bar"), fill = h("i", level);
  fill.style.width = `${Math.round((n / max) * 100)}%`;
  bar.appendChild(fill); wrap.appendChild(bar);
  return wrap;
}
function workCell(v) {
  const total = v.tasks_open + v.tasks_completed;
  return total === 0 ? "—" : `${v.tasks_completed}/${total} done` + (v.tasks_open ? ` · ${v.tasks_open} open` : "");
}

function chartDefaults() {
  if (typeof Chart === "undefined") return false;
  Chart.defaults.color = "#5F786A";
  Chart.defaults.borderColor = "rgba(49,104,68,0.11)";
  Chart.defaults.font.family = "DM Sans, sans-serif";
  return true;
}

function drawBar(list) {
  if (!chartDefaults()) return;
  if (barChart) barChart.destroy();
  barChart = new Chart($("barChart"), {
    type: "bar",
    data: {
      labels: list.map((v) => v.name),
      datasets: [{ label: "Verified cases (3 days)", data: list.map((v) => v.cases_3days),
        backgroundColor: list.map((v) => RISK_COLOR[v.risk_level]), borderRadius: 8, barThickness: 22 }],
    },
    options: {
      indexAxis: "y", maintainAspectRatio: false,        // horizontal bars: most dangerous village on top
      plugins: { legend: { display: false }, tooltip: { callbacks: {
        afterLabel: (c) => `Risk: ${list[c.dataIndex].risk_level} (${pct(list[c.dataIndex].risk_score)})` } } },
      scales: { x: { beginAtZero: true, ticks: { precision: 0 } }, y: { grid: { display: false } } },
    },
  });
}

function drawTrend(trend) {
  if (!chartDefaults()) return;
  if (trendChart) trendChart.destroy();
  const ctx = $("trendChart").getContext("2d");
  const grad = ctx.createLinearGradient(0, 0, 0, 300);
  grad.addColorStop(0, "rgba(54,143,87,0.30)"); grad.addColorStop(1, "rgba(54,143,87,0)");
  trendChart = new Chart(ctx, {
    type: "line",
    data: { labels: trend.map((d) => d.date.slice(5)), datasets: [{ label: "Cases", data: trend.map((d) => d.cases),
      borderColor: "#388354", backgroundColor: grad, fill: true, tension: 0.35, pointRadius: 4, pointBackgroundColor: "#69B997" }] },
    options: { maintainAspectRatio: false, plugins: { legend: { display: false } }, scales: { y: { beginAtZero: true, ticks: { precision: 0 } } } },
  });
}

async function loadCompletedWork() {
  try {
    const done = await apiGet("/tasks?status=completed&limit=8");
    renderTable("doneTable", done, (x) => [formatDate(x.completed_at), x.village_name, tWork(x.task_type), x.assignee_name, x.completion_note || "—"]);
  } catch { renderTable("doneTable", [], () => []); }
}

async function loadVillageDetail(id) {
  try {
    const risk = await apiGet(`/predict-risk/${id}`);
    $("riskLevel").textContent = risk.risk_level;
    $("riskLevel").className = `risk-level ${risk.risk_level}`;
    $("riskScore").textContent = `Score: ${pct(risk.risk_score)}`;
    $("riskMessage").textContent = risk.message;

    const reports = await apiGet(`/health-report/${id}`);
    const total = reports.filter((r) => r.status === "verified" && (Date.now() - parseDate(r.date).getTime()) / 864e5 <= 3)
      .reduce((a, r) => a + r.num_cases, 0);
    $("caseCount").textContent = total;
    renderTable("healthTable", reports.slice(-8).reverse(), (r) => [formatDate(r.date), r.reported_by, r.symptom, r.num_cases, badge(tStatus(r.status), r.status)]);

    const readings = await apiGet(`/water-reading/${id}`);
    const latest = readings[readings.length - 1];
    $("turbidityVal").textContent = latest ? `${latest.turbidity} NTU` : "—";

    const tasks = await apiGet(`/tasks?village_id=${id}&limit=20`);
    renderTable("villageTasksTable", tasks, (x) => [tWork(x.task_type), x.assignee_name, badge(x.priority, x.priority),
      badge(tStatus(x.status), x.status), x.completed_at ? formatDate(x.completed_at) : "—"]);
  } catch (err) {
    $("riskMessage").textContent = netError(err);
  }
}

// ---------- VILLAGER ----------
$("villagerForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const st = $("villagerFormStatus");
  try {
    await apiPost("/villager-report", { symptom: $("rSymptom").value, num_cases: parseInt($("rCases").value), description: $("rDesc").value.trim() || null });
    setStatus(st, "Thank you. Your report was sent. An ASHA worker will check it soon.", true);
    e.target.reset();
  } catch (err) { setStatus(st, netError(err), false); }
});

async function loadMyReports() {
  try {
    const rows = await apiGet("/my-reports");
    renderTable("myReportsTable", rows, (r) => [formatDate(r.date), r.symptom, r.num_cases, badge(tStatus(r.status), r.status), r.verified_by || "—", r.remarks || "—"]);
  } catch { renderTable("myReportsTable", [], () => []); }
}

// ---------- ASHA ----------
$("healthForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const st = $("healthFormStatus");
  try {
    await apiPost("/health-report", { village_id: parseInt($("hVillage").value), symptom: $("hSymptom").value, num_cases: parseInt($("hCases").value) });
    setStatus(st, "Report submitted successfully.", true); $("hCases").value = 1;
  } catch (err) { setStatus(st, netError(err), false); }
});

$("waterForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const st = $("waterFormStatus");
  try {
    await apiPost("/water-reading", { village_id: parseInt($("wVillage").value), turbidity: parseFloat($("wTurbidity").value), ph: parseFloat($("wPh").value), tds: parseFloat($("wTds").value) });
    setStatus(st, "Reading submitted successfully.", true);
    ["wTurbidity", "wPh", "wTds"].forEach((i) => ($(i).value = ""));
  } catch (err) { setStatus(st, netError(err), false); }
});

$("reloadPending").addEventListener("click", loadPending);

async function loadPending() {
  const list = $("pendingList");
  list.innerHTML = ""; $("verifyStatus").textContent = "";
  let pending;
  try { pending = await apiGet("/pending-reports"); }
  catch (err) { list.appendChild(h("div", "empty-box", netError(err))); return; }
  setPendingBadge(pending.length);
  if (!pending.length) { list.appendChild(h("div", "empty-box", "No reports are waiting. Everything has been checked.")); return; }
  pending.forEach((r) => list.appendChild(pendingCard(r)));
}

function pendingCard(r) {
  const card = h("div", "card pending-card");
  const top = h("div", "pending-top");
  top.append(h("strong", "", `${r.village_name} (${r.district})`), badge(tStatus("pending"), "pending"));
  card.appendChild(top);
  const meta = h("div", "pending-meta");
  meta.append(h("div", "", `${r.num_cases} case(s) of ${r.symptom}`),
    h("div", "", `${r.reported_by}` + (r.reporter_phone ? ` · Phone ${r.reporter_phone}` : "")), h("div", "", formatDate(r.date)));
  card.appendChild(meta);
  if (r.description) card.appendChild(h("div", "pending-desc", r.description));

  const fields = h("div", "pending-fields");
  const cases = document.createElement("input");
  cases.type = "number"; cases.min = 1; cases.value = r.num_cases; cases.setAttribute("aria-label", "Confirmed number of cases");
  const remarks = document.createElement("input");
  remarks.type = "text"; remarks.maxLength = 200; remarks.placeholder = "Remarks (optional)"; remarks.setAttribute("aria-label", "Remarks");
  fields.append(cases, remarks); card.appendChild(fields);

  const actions = h("div", "pending-actions");
  const ok = h("button", "btn-small", "Verify"), no = h("button", "btn-small danger", "Reject");
  ok.type = no.type = "button";
  const decide = async (action) => {
    ok.disabled = no.disabled = true;
    try {
      await apiPatch(`/health-report/${r.id}/review`, { action, num_cases: action === "verify" ? parseInt(cases.value) || null : null, remarks: remarks.value.trim() || null });
      await loadPending();
      setStatus($("verifyStatus"), action === "verify" ? "Report verified and counted." : "Report rejected.", true);
    } catch (err) { ok.disabled = no.disabled = false; setStatus($("verifyStatus"), netError(err), false); }
  };
  ok.addEventListener("click", () => decide("verify"));
  no.addEventListener("click", () => decide("reject"));
  actions.append(ok, no); card.appendChild(actions);
  return card;
}

async function loadMyWork() {
  try {
    const rows = await apiGet("/tasks?mine=true");
    renderTable("myWorkTable", rows, (x) => [x.village_name, tWork(x.task_type), x.description || "—", badge(x.priority, x.priority),
      badge(tStatus(x.status), x.status), x.assigned_by, workActions(x)]);
  } catch { renderTable("myWorkTable", [], () => []); }
}

function workActions(x) {
  const box = h("div", "row-actions");
  if (x.status === "completed") { box.textContent = x.completion_note ? `Done: ${x.completion_note}` : "Done"; return box; }
  const mk = (label, cls, status) => {
    const b = h("button", `btn-small ${cls}`, label);
    b.type = "button";
    b.addEventListener("click", async () => {
      let note = null;
      if (status === "completed") { note = window.prompt("What was done? (optional note)", ""); if (note === null) return; }
      b.disabled = true;
      try { await apiPatch(`/tasks/${x.id}`, { status, note: (note || "").trim() || null }); loadMyWork(); }
      catch (err) { b.disabled = false; setStatus($("myWorkStatus"), netError(err), false); }
    });
    return b;
  };
  if (x.status === "assigned") box.appendChild(mk("Start", "soft", "in_progress"));
  box.appendChild(mk("Mark completed", "", "completed"));
  return box;
}

// ---------- OFFICIAL: ALLOT WORK ----------
async function loadTasksPage() {
  try {
    staff = await apiGet("/staff");
    const sel = $("tOfficial"); sel.innerHTML = "";
    if (!staff.length) sel.innerHTML = `<option value="">No ASHA workers yet (ask the admin)</option>`;
    staff.forEach((s) => {
      const o = document.createElement("option");
      o.value = s.id; o.textContent = `${s.name} — ${(s.village_names || []).join(", ") || "no villages"}`;
      sel.appendChild(o);
    });
    fillTaskVillages();
  } catch (err) { setStatus($("taskFormStatus"), netError(err), false); }
  loadAllTasks();
}
function fillTaskVillages() {
  const s = staff.find((x) => String(x.id) === $("tOfficial").value);
  const mine = s ? villages.filter((v) => (s.village_ids || []).includes(v.id)) : [];
  fillSelect("tVillage", mine, villageLabel);
}
$("tOfficial").addEventListener("change", fillTaskVillages);
$("taskFilter").addEventListener("change", loadAllTasks);

$("taskForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const st = $("taskFormStatus");
  try {
    await apiPost("/tasks", { village_id: parseInt($("tVillage").value), assignee_id: parseInt($("tOfficial").value),
      task_type: $("tType").value, priority: $("tPriority").value, description: $("tDesc").value.trim() || null });
    setStatus(st, "Work allotted.", true); $("tDesc").value = ""; loadAllTasks();
  } catch (err) { setStatus(st, netError(err), false); }
});

// ----- official: edit work that is not finished -----
let editingTask = null;
function fillTaskEditVillages() {
  const s = staff.find((x) => String(x.id) === $("teOfficial").value);
  const mine = s ? villages.filter((v) => (s.village_ids || []).includes(v.id)) : [];
  fillSelect("teVillage", mine, villageLabel);
}
$("teOfficial").addEventListener("change", fillTaskEditVillages);
function openTaskEdit(x) {
  editingTask = x;
  const sel = $("teOfficial"); sel.innerHTML = "";
  staff.forEach((s) => {
    const o = document.createElement("option");
    o.value = s.id; o.textContent = `${s.name} — ${(s.village_names || []).join(", ") || "no villages"}`;
    sel.appendChild(o);
  });
  sel.value = x.assignee_id;
  fillTaskEditVillages();
  $("teVillage").value = x.village_id;
  $("teType").value = x.task_type; $("tePriority").value = x.priority; $("teDesc").value = x.description || "";
  $("taskEditStatus").textContent = "";
  $("taskEditForm").hidden = false;
  $("taskEditForm").scrollIntoView({ behavior: "smooth", block: "center" });
}
$("teCancel").addEventListener("click", () => { $("taskEditForm").hidden = true; editingTask = null; });
$("taskEditForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const st = $("taskEditStatus");
  if (!editingTask) return;
  try {
    await apiPut(`/tasks/${editingTask.id}`, { village_id: parseInt($("teVillage").value), assignee_id: parseInt($("teOfficial").value),
      task_type: $("teType").value, priority: $("tePriority").value, description: $("teDesc").value.trim() || null });
    $("taskEditForm").hidden = true; editingTask = null;
    setStatus($("taskFormStatus"), "Work updated.", true);
    loadAllTasks();
  } catch (err) { setStatus(st, netError(err), false); }
});

async function loadAllTasks() {
  const f = $("taskFilter").value;
  try {
    const rows = await apiGet(`/tasks${f ? `?status=${f}` : ""}`);
    renderTable("tasksTable", rows, (x) => [x.village_name, tWork(x.task_type), x.assignee_name, badge(x.priority, x.priority),
      badge(tStatus(x.status), x.status), formatDate(x.assigned_at), x.completion_note || "—",
      x.status === "completed" ? "—" : (() => { const b = h("button", "btn-small soft", "Edit"); b.type = "button"; b.addEventListener("click", () => openTaskEdit(x)); return b; })()]);
  } catch { renderTable("tasksTable", [], () => []); }
}

// ---------- ALERTS ----------
async function loadAlerts() {
  try {
    const rows = await apiGet("/alerts");
    renderTable("alertsTable", rows, (a) => [formatDate(a.date), a.village_name, badge(a.risk_level, a.risk_level), pct(a.risk_score), h("span", "wrap-text", a.message)]);
  } catch { renderTable("alertsTable", [], () => []); }
}

// ---------- ADMIN ----------
$("uRole").addEventListener("change", () => { $("uVillagesRow").hidden = $("uRole").value !== "asha"; });

$("userForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const st = $("userFormStatus");
  const role = $("uRole").value;
  if (!phoneOk($("uPhone"))) return;
  try {
    await apiPost("/admin/users", {
      role, name: $("uName").value, email: $("uEmail").value.trim(), password: $("uPass").value,
      phone: $("uPhone").value.trim(), district: $("uDistrict").value.trim() || null,
      village_ids: role === "asha" ? Array.from($("uVillages").selectedOptions).map((o) => parseInt(o.value)) : [],
    });
    setStatus(st, "Account created. Share the email and temporary password with the person.", true);
    ["uName", "uEmail", "uPass", "uPhone", "uDistrict"].forEach((i) => ($(i).value = ""));
    loadUsers();
  } catch (err) { setStatus(st, netError(err), false); }
});

async function loadUsers() {
  try {
    const rows = await apiGet("/admin/users");
    renderTable("usersTable", rows, (u) => [u.name, u.email, badge(t("r." + u.role), "role"),
      u.role === "asha" ? (u.village_names || []).join(", ") || "—" : u.role === "villager" ? (u.village_name || "—") : "—",
      badge(u.is_active ? "Active" : "Disabled", u.is_active ? "verified" : "rejected"), userActions(u)]);
  } catch { renderTable("usersTable", [], () => []); }
}

function userActions(u) {
  const box = h("div", "row-actions");
  const st = $("usersStatus");
  const act = (label, cls, fn) => {
    const b = h("button", `btn-small ${cls}`, label); b.type = "button";
    b.addEventListener("click", async () => { try { await fn(); await loadUsers(); } catch (err) { setStatus(st, netError(err), false); } });
    box.appendChild(b);
  };
  act("Edit", "soft", async () => openUserEdit(u));
  if (u.id !== me.id) act(u.is_active ? "Disable" : "Enable", u.is_active ? "danger" : "soft", () => apiPatch(`/admin/users/${u.id}`, { is_active: !u.is_active }));
  if (u.id !== me.id) act("Delete", "danger", async () => {
    const extra = u.role === "asha" ? "\nHer unfinished work will be removed too." : "";
    if (!window.confirm(`Delete ${u.name} (${u.email}) permanently?${extra}\nThis cannot be undone.`)) return;
    await apiDelete(`/admin/users/${u.id}`);
    setStatus(st, `${u.name} was deleted.`, true);
  });
  act("Reset password", "soft", async () => {
    const p = window.prompt(`New password for ${u.name} (min 6 characters)`);
    if (p) { await apiPatch(`/admin/users/${u.id}`, { password: p }); setStatus(st, "Password changed.", true); }
  });
  if (u.role === "asha") act("Villages", "soft", async () => {
    const list = villages.map((v) => `${v.id} = ${v.name}`).join("\n");
    const ans = window.prompt(`Village IDs for ${u.name}, comma separated:\n\n${list}`, (u.village_ids || []).join(","));
    if (ans !== null) await apiPatch(`/admin/users/${u.id}`, { village_ids: ans.split(",").map((s) => parseInt(s)).filter((n) => !isNaN(n)) });
  });
  return box;
}

// ----- admin: edit an account -----
let editingUser = null;
function openUserEdit(u) {
  editingUser = u;
  $("eInfo").textContent = `${t("r." + u.role)} · ID ${u.id}`;
  $("eName").value = u.name || ""; $("eEmail").value = u.email || ""; $("ePhone").value = u.phone || "";
  $("eDistrict").value = u.district || ""; $("ePass").value = ""; $("userEditStatus").textContent = "";
  $("eDistrictRow").hidden = u.role === "villager";
  $("eVillagesRow").hidden = u.role !== "asha";
  $("eVillageRow").hidden = u.role !== "villager";
  if (u.role === "asha") {
    fillSelect("eVillages", villages, villageLabel);
    Array.from($("eVillages").options).forEach((o) => { o.selected = (u.village_ids || []).includes(parseInt(o.value)); });
  }
  if (u.role === "villager") {
    fillSelect("eVillage", villages, villageLabel);
    if (u.village_id) $("eVillage").value = u.village_id;
  }
  $("userEditForm").hidden = false;
  $("userEditForm").scrollIntoView({ behavior: "smooth", block: "center" });
}
$("eCancel").addEventListener("click", () => { $("userEditForm").hidden = true; editingUser = null; });
$("userEditForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const st = $("userEditStatus");
  if (!editingUser) return;
  if (!phoneOk($("ePhone"))) return;
  const body = { name: $("eName").value.trim(), email: $("eEmail").value.trim(), phone: $("ePhone").value.trim() };
  if (editingUser.role !== "villager") body.district = $("eDistrict").value.trim();
  if (editingUser.role === "asha") body.village_ids = Array.from($("eVillages").selectedOptions).map((o) => parseInt(o.value)).filter((n) => !isNaN(n));
  if (editingUser.role === "villager" && $("eVillage").value) body.village_id = parseInt($("eVillage").value);
  const pw = $("ePass").value;
  if (pw) { if (pw.length < 6) { setStatus(st, "Password must be at least 6 characters.", false); return; } body.password = pw; }
  try {
    await apiPatch(`/admin/users/${editingUser.id}`, body);
    if (editingUser.id === me.id) { me = await apiGet("/auth/me"); $("userName").textContent = me.name; }
    setStatus($("usersStatus"), `${body.name} was updated.`, true);
    $("userEditForm").hidden = true; editingUser = null;
    loadUsers();
  } catch (err) { setStatus(st, netError(err), false); }
});

$("villageForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const st = $("villageFormStatus");
  try {
    const lat = $("vLat").value.trim(), lng = $("vLng").value.trim();
    if ((lat === "") !== (lng === "")) { setStatus(st, "Enter both latitude and longitude, or leave both empty.", false); return; }
    await apiPost("/villages", { name: $("vName").value, district: $("vDistrict").value, population: parseInt($("vPopulation").value),
      latitude: lat === "" ? null : parseFloat(lat), longitude: lng === "" ? null : parseFloat(lng) });
    setStatus(st, "Village added.", true); e.target.reset(); $("vPopulation").value = 1000;
    await loadVillages(); loadVillagesTable();
  } catch (err) { setStatus(st, netError(err), false); }
});

// ----- admin: edit a village -----
let editingVillage = null;
function openVillageEdit(v) {
  editingVillage = v;
  $("veName").value = v.name; $("veDistrict").value = v.district; $("vePop").value = v.population;
  $("veLat").value = v.latitude ?? ""; $("veLng").value = v.longitude ?? "";
  $("villageEditStatus").textContent = "";
  $("villageEditForm").hidden = false;
  $("villageEditForm").scrollIntoView({ behavior: "smooth", block: "center" });
}
$("veCancel").addEventListener("click", () => { $("villageEditForm").hidden = true; editingVillage = null; });
$("villageEditForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const st = $("villageEditStatus");
  if (!editingVillage) return;
  const lat = $("veLat").value.trim(), lng = $("veLng").value.trim();
  if ((lat === "") !== (lng === "")) { setStatus(st, "Enter both latitude and longitude, or leave both empty.", false); return; }
  try {
    await apiPut(`/villages/${editingVillage.id}`, { name: $("veName").value.trim(), district: $("veDistrict").value.trim(),
      population: parseInt($("vePop").value), latitude: lat === "" ? null : parseFloat(lat), longitude: lng === "" ? null : parseFloat(lng) });
    $("villageEditForm").hidden = true; editingVillage = null;
    await loadVillages(); loadVillagesTable();
  } catch (err) { setStatus(st, netError(err), false); }
});

async function loadVillagesTable() {
  await loadVillages();
  renderTable("villagesTable", villages, (v) => [v.id, v.name, v.district, v.population,
    v.latitude ?? "—", v.longitude ?? "—",
    (() => { const b = h("button", "btn-small soft", "Edit"); b.type = "button"; b.addEventListener("click", () => openVillageEdit(v)); return b; })()]);
}

// ---------- INIT ----------
(async function init() {
  applyLang();
  const online = await checkBackend();
  await loadVillages();           // public: the register form needs it
  let saved = null;
  try { saved = localStorage.getItem("jd_token"); } catch {}
  if (online && saved) {
    token = saved;
    try { const user = await apiGet("/auth/me"); await enterApp({ token: saved, user }); }
    catch { token = null; try { localStorage.removeItem("jd_token"); } catch {} showView("landing"); }
  } else {
    showView("landing");
  }
  setInterval(checkBackend, 15000);
})();