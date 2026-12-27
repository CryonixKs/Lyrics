/* =========================================================
   LYRICS REBIRTH · UI PREVIEW
   01. Elementos
   02. Estado local de demostración
   03. Play / pausa compartido entre vistas
   04. Modo principal y modo mini
   05. Progreso y tiempo
   06. Apariencia de la ventana
   07. Acciones de demostración
   ========================================================= */

/* 01 · ELEMENTOS */
const windowRoot = document.getElementById('lyricsWindow');
const miniBtn = document.getElementById('miniBtn');
const expandBtn = document.getElementById('expandBtn');
const playBtn = document.getElementById('playBtn');
const miniPlayBtn = document.getElementById('miniPlayBtn');
const progress = document.getElementById('progress');
const currentTime = document.getElementById('currentTime');
const miniProgressFill = document.getElementById('miniProgressFill');

/* 02 · ESTADO LOCAL: solo sirve para probar la interfaz. */
const state = {
  playing: false,
  mini: false,
  pinned: false,
  transparent: false,
  blurred: false,
  seconds: Number(progress.value),
  duration: Number(progress.max)
};

/* 03 · PLAY / PAUSA COMPARTIDO ENTRE LAS DOS VISTAS
   Ambos botones muestran el mismo estado. No controla audio real todavía. */
function renderPlaybackState() {
  [playBtn, miniPlayBtn].forEach(button => {
    button.classList.toggle('is-playing', state.playing);
    button.setAttribute('aria-label', state.playing ? 'Reproducir' : 'Pausar');
    button.title = state.playing ? 'Reproducir' : 'Pausar';
  });
}
function togglePlayback() {
  state.playing = !state.playing;
  renderPlaybackState();
}
playBtn.addEventListener('click', togglePlayback);
miniPlayBtn.addEventListener('click', togglePlayback);

/* 04 · MODO PRINCIPAL Y MODO MINI
   El mini tiene una composición propia; no se escala la ventana completa. */
function setMiniMode(enabled) {
  state.mini = enabled;
  windowRoot.classList.toggle('mini-mode', enabled);
  miniBtn.classList.toggle('is-active', enabled);
  miniBtn.setAttribute('aria-label', enabled ? 'Volver a ventana principal' : 'Cambiar a modo mini');
  miniBtn.title = enabled ? 'Volver a ventana principal' : 'Modo mini';
}
miniBtn.addEventListener('click', () => setMiniMode(true));
expandBtn.addEventListener('click', () => setMiniMode(false));

/* 05 · PROGRESO Y TIEMPO */
function formatTime(totalSeconds) {
  const minutes = Math.floor(totalSeconds / 60);
  const seconds = String(totalSeconds % 60).padStart(2, '0');
  return `${minutes}:${seconds}`;
}
function renderProgress() {
  const percentage = (state.seconds / state.duration) * 100;
  progress.value = String(state.seconds);
  progress.style.background = `linear-gradient(90deg,#b18cf3 ${percentage}%,rgba(255,255,255,.19) ${percentage}%)`;
  currentTime.textContent = formatTime(state.seconds);
  miniProgressFill.style.width = `${percentage}%`;
}
progress.addEventListener('input', () => {
  state.seconds = Number(progress.value);
  renderProgress();
});
renderProgress();

/* 06 · APARIENCIA DE LA VENTANA */
document.getElementById('pinBtn').addEventListener('click', event => {
  state.pinned = !state.pinned;
  event.currentTarget.classList.toggle('is-active', state.pinned);
  // La fijación real (always-on-top) se conectará posteriormente con PySide6.
});

document.getElementById('blurBtn').addEventListener('click', event => {
  state.blurred = !state.blurred;
  windowRoot.classList.toggle('is-blurred', state.blurred);
  windowRoot.classList.toggle('is-lyric-blurred', state.blurred);
  event.currentTarget.classList.toggle('is-active', state.blurred);
});

document.getElementById('transparencyBtn').addEventListener('click', event => {
  state.transparent = !state.transparent;
  windowRoot.classList.toggle('is-transparent', state.transparent);
  event.currentTarget.classList.toggle('is-active', state.transparent);
});

/* 07 · ACCIONES DE DEMOSTRACIÓN
   No se cambia de canción ni se cierra la aplicación: no hay backend conectado. */
function showDemoNotice(message) {
  const title = document.getElementById('songTitle');
  title.title = message;
  title.dataset.notice = message;
}
document.getElementById('previousBtn').addEventListener('click', () => showDemoNotice('Anterior: requiere conexión con Python'));
document.getElementById('nextBtn').addEventListener('click', () => showDemoNotice('Siguiente: requiere conexión con Python'));
document.getElementById('miniPreviousBtn').addEventListener('click', () => showDemoNotice('Anterior: requiere conexión con Python'));
document.getElementById('miniNextBtn').addEventListener('click', () => showDemoNotice('Siguiente: requiere conexión con Python'));
document.getElementById('closeLookBtn').addEventListener('click', () => {
  windowRoot.classList.toggle('is-hidden-preview');
});


/* 08 · CONFIGURACIÓN INTEGRADA
   Estado local de la vista previa. Los cambios aún no se guardan en settings.json
   ni ejecutan funciones de PySide6; esa conexión corresponde a la siguiente fase. */
const settingsPanel = document.getElementById('settingsPanel');
const settingsBtn = document.getElementById('settingsBtn');
const settingsCloseBtn = document.getElementById('settingsCloseBtn');

function setSettingsOpen(open) {
  settingsPanel.classList.toggle('is-open', open);
  windowRoot.classList.toggle('settings-open', open);
  settingsPanel.setAttribute('aria-hidden', String(!open));
  settingsBtn.classList.toggle('is-active', open);
}
settingsBtn.addEventListener('click', () => setSettingsOpen(true));
settingsCloseBtn.addEventListener('click', () => setSettingsOpen(false));

document.querySelectorAll('[data-settings-tab]').forEach(tab => {
  tab.addEventListener('click', () => {
    const name = tab.dataset.settingsTab;
    document.querySelectorAll('[data-settings-tab]').forEach(item => item.classList.toggle('is-active', item === tab));
    document.querySelectorAll('[data-settings-page]').forEach(page => page.classList.toggle('is-active', page.dataset.settingsPage === name));
  });
});

function bindRange(inputId, outputId, suffix = '', decimals = 0) {
  const input = document.getElementById(inputId);
  const output = document.getElementById(outputId);
  const update = () => {
    const value = Number(input.value);
    output.textContent = `${value.toFixed(decimals)}${suffix}`;
    const pct = ((value - Number(input.min)) / (Number(input.max) - Number(input.min))) * 100;
    input.style.background = `linear-gradient(90deg,#cf91dc ${pct}%,rgba(255,255,255,.18) ${pct}%)`;
  };
  input.addEventListener('input', update);
  update();
}
bindRange('backgroundBlur','backgroundBlurValue','%');
bindRange('darkening','darkeningValue','%');
bindRange('backgroundOpacity','backgroundOpacityValue','%');
bindRange('visualizerHeight','visualizerHeightValue','',0);
bindRange('visualizerSpeed','visualizerSpeedValue','',1);
bindRange('spotifyVolume','spotifyVolumeValue','%');

document.getElementById('backgroundVideo').addEventListener('change', event => {
  const file = event.target.files && event.target.files[0];
  document.getElementById('selectedVideoName').textContent = file ? file.name : 'Ningún vídeo elegido';
});

const visualizerStyles = ['Spectrum','Waveform','Particles','Minimal'];
let visualizerStyleIndex = 0;
document.getElementById('visualizerStyle').addEventListener('click', () => {
  visualizerStyleIndex = (visualizerStyleIndex + 1) % visualizerStyles.length;
  document.getElementById('visualizerStyle').innerHTML = `${visualizerStyles[visualizerStyleIndex]} <span>⌄</span>`;
});
const visualizerColors = [
  {name:'Rosa',hex:'#e879d5'},
  {name:'Lavanda',hex:'#b98cff'},
  {name:'Celeste',hex:'#77d9e8'},
  {name:'Ámbar',hex:'#f3b66b'},
  {name:'Blanco',hex:'#ffffff'}
];
let visualizerColorIndex = 0;
document.getElementById('visualizerColor').addEventListener('click', () => {
  visualizerColorIndex = (visualizerColorIndex + 1) % visualizerColors.length;
  const color = visualizerColors[visualizerColorIndex];
  document.querySelector('.color-dot').style.background = color.hex;
  document.querySelector('.color-dot').style.boxShadow = `0 0 8px ${color.hex}66`;
  document.getElementById('visualizerColorName').textContent = color.name;
});

const themes = ['Sakura','Midnight','Lavender','Ocean'];
let themeIndex = 0;
document.getElementById('changeThemeBtn').addEventListener('click', () => {
  themeIndex = (themeIndex + 1) % themes.length;
  document.getElementById('currentThemeLabel').textContent = themes[themeIndex];
});
const positions = ['Esquina superior derecha','Esquina superior izquierda','Esquina inferior derecha','Esquina inferior izquierda'];
let positionIndex = 0;
document.getElementById('changePositionBtn').addEventListener('click', () => {
  positionIndex = (positionIndex + 1) % positions.length;
  document.getElementById('competitivePositionLabel').textContent = positions[positionIndex];
});
document.getElementById('checkUpdatesBtn').addEventListener('click', () => {
  document.getElementById('updateStatus').textContent = 'Vista previa: conecta el backend para consultar GitHub Releases';
});
