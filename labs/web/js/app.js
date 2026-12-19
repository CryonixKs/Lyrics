"use strict";
const byId = (id) => document.getElementById(id);
const clamp = (value, min, max) => Math.min(max, Math.max(min, value));
const history = { cpuSystem: [], cpuLabs: [], ramSystem: [], ramLabs: [] };
const HISTORY_LIMIT = 36;

function setMetric(valueId, barId, value, suffix = "%", decimals = 1, scale = 100) {
  const numeric = Number(value);
  const safe = Number.isFinite(numeric) ? Math.max(0, numeric) : null;
  byId(valueId).innerHTML = safe === null ? "--" : safe.toFixed(decimals) + "<small>" + suffix + "</small>";
  byId(barId).style.width = safe === null ? "0%" : clamp((safe / scale) * 100, 0, 100) + "%";
}

function pushHistory(key, value) {
  history[key].push(Number.isFinite(value) ? value : 0);
  if (history[key].length > HISTORY_LIMIT) history[key].shift();
}

function drawChart(canvasId, first, second, maxValue = 100) {
  const canvas = byId(canvasId);
  if (!canvas) return;
  const ctx = canvas.getContext("2d");
  const width = canvas.clientWidth || 500;
  const height = canvas.clientHeight || 112;
  const ratio = window.devicePixelRatio || 1;
  canvas.width = Math.round(width * ratio);
  canvas.height = Math.round(height * ratio);
  ctx.scale(ratio, ratio);
  ctx.clearRect(0, 0, width, height);
  ctx.strokeStyle = "rgba(255,255,255,.08)";
  ctx.lineWidth = 1;
  for (let i = 1; i <= 3; i++) {
    const y = (height / 4) * i;
    ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(width, y); ctx.stroke();
  }
  const drawLine = (values, color) => {
    if (!values.length) return;
    ctx.beginPath();
    values.forEach((value, index) => {
      const x = values.length === 1 ? width : (index / (HISTORY_LIMIT - 1)) * width;
      const y = height - (clamp(value / maxValue, 0, 1) * (height - 8)) - 4;
      if (index === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
    });
    ctx.strokeStyle = color; ctx.lineWidth = 2; ctx.lineJoin = "round"; ctx.lineCap = "round"; ctx.stroke();
  };
  drawLine(first, "#e98abd");
  drawLine(second, "#8e79e8");
}

function renderHistory() {
  drawChart("cpu-chart", history.cpuSystem, history.cpuLabs);
  drawChart("ram-chart", history.ramSystem, history.ramLabs);
}

async function refreshSystemStats() {
  if (!window.pywebview || !window.pywebview.api) return;
  try {
    const stats = await window.pywebview.api.get_system_stats();
    if (!stats.available) { byId("bridge-status").textContent = stats.message || "Métricas no disponibles."; return; }
    setMetric("cpu-system-value", "cpu-system-bar", stats.cpu_system_percent);
    setMetric("cpu-labs-value", "cpu-labs-bar", stats.cpu_process_percent);
    setMetric("ram-system-value", "ram-system-bar", stats.ram_system_percent);
    setMetric("ram-labs-value", "ram-labs-bar", stats.ram_process_percent, "%", 2, 5);
    byId("ram-system-detail").textContent = stats.ram_system_used_gb + " GB usados de " + stats.ram_system_total_gb + " GB";
    byId("ram-labs-detail").textContent = stats.ram_process_mb + " MB utilizados por Lyrics Labs";
    pushHistory("cpuSystem", stats.cpu_system_percent);
    pushHistory("cpuLabs", stats.cpu_process_percent);
    pushHistory("ramSystem", stats.ram_system_percent);
    pushHistory("ramLabs", stats.ram_process_percent);
    renderHistory();
    byId("bridge-status").textContent = "Conexión activa · métricas actualizadas";
  } catch (error) {
    byId("bridge-status").textContent = "No se pudieron consultar las métricas del sistema.";
    console.error("Lyrics Labs bridge:", error);
  }
}

function startInterfaceFpsCounter() {
  let frames = 0;
  let lastSample = performance.now();
  function frame(now) {
    frames += 1;
    const elapsed = now - lastSample;
    if (elapsed >= 1000) {
      const fps = Math.round((frames * 1000) / elapsed);
      byId("fps-value").innerHTML = String(fps) + "<small> FPS</small>";
      byId("fps-bar").style.width = clamp((fps / 120) * 100, 0, 100) + "%";
      frames = 0; lastSample = now;
    }
    requestAnimationFrame(frame);
  }
  requestAnimationFrame(frame);
}

window.addEventListener("pywebviewready", async () => {
  try {
    const info = await window.pywebview.api.get_app_info();
    byId("version-value").textContent = info.version;
    byId("build-version").textContent = info.version;
    byId("bridge-status").textContent = "Conexión activa con el núcleo de Python.";
    await refreshSystemStats();
    window.setInterval(refreshSystemStats, 1500);
  } catch (error) {
    byId("bridge-status").textContent = "No se pudo inicializar el puente Python.";
    console.error(error);
  }
});
window.addEventListener("resize", renderHistory);
startInterfaceFpsCounter();
