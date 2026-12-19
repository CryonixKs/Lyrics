"use strict";
const byId = (id) => document.getElementById(id);
const clamp = (value, min, max) => Math.min(max, Math.max(min, value));

function setMetric(valueId, barId, value, suffix = "%") {
  const safe = Number.isFinite(value) ? clamp(value, 0, 100) : null;
  byId(valueId).innerHTML = safe === null ? "--" : String(Math.round(safe)) + "<small>" + suffix + "</small>";
  byId(barId).style.width = safe === null ? "0%" : String(safe) + "%";
}

async function refreshSystemStats() {
  if (!window.pywebview || !window.pywebview.api) return;
  try {
    const stats = await window.pywebview.api.get_system_stats();
    if (!stats.available) { byId("bridge-status").textContent = stats.message || "Métricas no disponibles."; return; }
    setMetric("cpu-value", "cpu-bar", stats.cpu_percent);
    setMetric("ram-value", "ram-bar", stats.ram_percent);
    byId("ram-detail").textContent = stats.ram_used_gb + " GB utilizados de " + stats.ram_total_gb + " GB";
    byId("bridge-status").textContent = "Conexión activa con el núcleo Python.";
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
      frames = 0;
      lastSample = now;
    }
    requestAnimationFrame(frame);
  }
  requestAnimationFrame(frame);
}

window.addEventListener("pywebviewready", async () => {
  try {
    const info = await window.pywebview.api.get_app_info();
    byId("version-value").textContent = info.version;
    byId("bridge-status").textContent = "Conexión activa con el núcleo Python.";
    await refreshSystemStats();
    window.setInterval(refreshSystemStats, 1500);
  } catch (error) {
    byId("bridge-status").textContent = "No se pudo inicializar el puente Python.";
    console.error(error);
  }
});
startInterfaceFpsCounter();
