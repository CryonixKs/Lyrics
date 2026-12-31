#!/usr/bin/env python3
"""
Letras Spotify: detecta lo que suena en Spotify y muestra la letra sincronizada.

No necesita cuenta de desarrollador ni claves: lee el reproductor de tu sistema
(Windows, macOS o Linux) y busca la letra en LRCLIB (https://lrclib.net).

Botones: anterior, pausa, siguiente, mini, anclar y click-through.

Atajos GLOBALES (Windows, funcionan dentro de un juego):
  Ctrl+Alt+P ....... pausar / reproducir
  Ctrl+Alt+N ....... siguiente canción
  Ctrl+Alt+B ....... canción anterior
  Ctrl+Alt+↑/↓ ..... subir / bajar volumen de Spotify
  Ctrl+Shift+V ..... tocar la app / volver a click-through
  Ctrl+Alt+M ....... modo mini
  Ctrl+Alt+H ....... ocultar / mostrar

Atajos globales: Ctrl+Alt+P/N/B/M/H/T/F y Ctrl+Alt+←/→; Ctrl+Shift+V.
Con Lyrics seleccionada: ↑/↓ o +/- ajustan solo el volumen de Spotify.
Esc cierra la app. También hay un icono junto al reloj.

Prueba sin Spotify:  python letras_spotify.py --demo
"""
import asyncio
import math
import json
import os
import queue
import re
import subprocess
import sys
import tempfile
import shutil
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timezone

import requests
from lyrics_features import (
    effective_theme as get_effective_theme,
    format_clock,
    frame_interval_ms,
    get_greeting,
    get_welcome_message,
    is_christmas_day,
    theme_accent,
    valid_update_download_url,
)
from PySide6.QtCore import QObject, QPointF, QRectF, Qt, QTimer, Signal, QUrl
from PySide6.QtGui import (QColor, QFont, QFontMetrics, QIcon, QImage, QLinearGradient,
                           QPainter, QPainterPath, QPen, QPixmap, QPolygonF, QRadialGradient, QRegion)
from PySide6.QtWidgets import QApplication, QFileDialog, QMenu, QMessageBox, QSystemTrayIcon, QWidget
from PySide6.QtWebChannel import QWebChannel
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtMultimedia import QMediaPlayer, QAudioOutput, QVideoSink
from PySide6.QtMultimediaWidgets import QVideoWidget
from providers.manager import LyricsProviderManager

LYRICS_PROVIDERS = LyricsProviderManager()

# Versión instalada y endpoint público del manifiesto de actualizaciones.
APP_VERSION = "1.0.5"
UPDATE_MANIFEST_URL = (
    "https://raw.githubusercontent.com/CryonixKs/Lyrics/main/version.json"
)


def version_tuple(value):
    """Convierte versiones numéricas como 1.2.3 en una tupla comparable."""
    parts = re.findall(r"\d+", str(value or ""))
    if not parts:
        raise ValueError("Formato de versión inválido")
    return tuple(int(part) for part in parts)


def resource_path(relative_path):
    """Ruta compatible con ejecución normal y PyInstaller."""
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, relative_path)


@dataclass
class Track:
    title: str
    artist: str
    album: str
    duration: float            # segundos
    position: float            # segundos, medido en el instante 'stamp'
    playing: bool
    stamp: float               # time.monotonic()
    art: bytes | None = None

    @property
    def key(self):
        return (self.title, self.artist, self.album)

    def now(self):
        pos = self.position + (time.monotonic() - self.stamp if self.playing else 0)
        return max(0.0, min(pos, self.duration) if self.duration else pos)


# ─────────────────────────── Lectores del reproductor ───────────────────────────
class WindowsReader:
    def __init__(self):
        from winrt.windows.media.control import \
            GlobalSystemMediaTransportControlsSessionManager as Manager
        from winrt.windows.storage.streams import Buffer, InputStreamOptions
        import winrt.windows.foundation              # noqa: F401
        import winrt.windows.foundation.collections  # noqa: F401
        self.Manager, self.Buffer, self.Options = Manager, Buffer, InputStreamOptions
        self.loop = asyncio.new_event_loop()
        self.manager = None
        self.art_key, self.art, self.art_tries = None, None, 0

    def read(self):
        return self.loop.run_until_complete(self._read())

    def control(self, action):
        self.loop.run_until_complete(self._control(action))

    async def _session(self):
        if self.manager is None:
            self.manager = await self.Manager.request_async()
        return next((s for s in self.manager.get_sessions()
                     if "spotify" in s.source_app_user_model_id.lower()), None)

    async def _control(self, action):
        session = await self._session()
        if session is None:
            return
        if action == "play":
            await session.try_toggle_play_pause_async()
        elif action == "next":
            await session.try_skip_next_async()
        elif action == "prev":
            await session.try_skip_previous_async()

    async def _read(self):
        session = await self._session()
        if session is None:
            return None
        props = await session.try_get_media_properties_async()
        if not props.title:
            return None
        timeline = session.get_timeline_properties()
        playing = int(session.get_playback_info().playback_status) == 4
        position = timeline.position.total_seconds()
        if playing:  # Windows actualiza la posición solo de vez en cuando
            age = (datetime.now(timezone.utc) - timeline.last_updated_time).total_seconds()
            if 0 <= age < 3600:
                position += age

        key = (props.title, props.artist)
        if key != self.art_key:
            self.art_key, self.art, self.art_tries = key, None, 0
        if self.art is None and self.art_tries < 5 and props.thumbnail:
            self.art_tries += 1
            try:
                stream = await props.thumbnail.open_read_async()
                buf = self.Buffer(stream.size)
                await stream.read_async(buf, stream.size, self.Options.READ_AHEAD)
                self.art = bytes(memoryview(buf))[:buf.length]
            except OSError:
                pass
        return Track(props.title, props.artist, props.album_title,
                     timeline.end_time.total_seconds(), position, playing,
                     time.monotonic(), self.art)


class CommandReader:
    """Base para macOS y Linux: ejecuta un comando y descarga la portada."""

    def __init__(self):
        self.art_url, self.art = None, None

    def run(self, cmd):
        result = subprocess.run(cmd, capture_output=True, text=True,
                                encoding="utf-8", timeout=5)
        return result.stdout.rstrip("\n") if result.returncode == 0 else ""

    def artwork(self, url):
        if url != self.art_url:
            self.art_url, self.art = url, None
        if url and self.art is None:
            try:
                if url.startswith("file://"):
                    from urllib.parse import unquote, urlparse
                    with open(unquote(urlparse(url).path), "rb") as f:
                        self.art = f.read()
                else:
                    r = requests.get(url, timeout=6)
                    r.raise_for_status()
                    self.art = r.content
            except (OSError, requests.RequestException):
                pass
        return self.art


class MacReader(CommandReader):
    SCRIPT = '''
    if application "Spotify" is not running then return ""
    tell application "Spotify"
        if player state is stopped then return ""
        set d to (ASCII character 31)
        set t to current track
        return (player state as string) & d & (name of t) & d & (artist of t) & d & (album of t) & d & (duration of t) & d & (player position) & d & (artwork url of t)
    end tell
    '''

    def control(self, action):
        verb = {"play": "playpause", "next": "next track", "prev": "previous track"}[action]
        self.run(["osascript", "-e", f'tell application "Spotify" to {verb}'])

    def read(self):
        parts = self.run(["osascript", "-e", self.SCRIPT]).split("\x1f")
        if len(parts) != 7:
            return None
        state, title, artist, album, dur, pos, url = parts
        return Track(title, artist, album, float(dur.replace(",", ".")) / 1000,
                     float(pos.replace(",", ".")), state == "playing",
                     time.monotonic(), self.artwork(url))


class LinuxReader(CommandReader):
    FORMAT = "\x1f".join("{{%s}}" % k for k in (
        "status", "title", "artist", "album", "mpris:length", "position", "mpris:artUrl"))

    def control(self, action):
        verb = {"play": "play-pause", "next": "next", "prev": "previous"}[action]
        self.run(["playerctl", "-p", "spotify", verb])

    def read(self):
        parts = self.run(["playerctl", "-p", "spotify", "metadata",
                          "--format", self.FORMAT]).split("\x1f")
        if len(parts) != 7 or not parts[1]:
            return None
        state, title, artist, album, dur, pos, url = parts
        return Track(title, artist, album, float(dur or 0) / 1e6, float(pos or 0) / 1e6,
                     state == "Playing", time.monotonic(), self.artwork(url))


class DemoReader:
    def __init__(self):
        self.start = time.monotonic() - 13

    def control(self, action):
        pass

    def read(self):
        return Track("Noche de Mariposas", "Artista de Prueba", "Demo", 60,
                     (time.monotonic() - self.start) % 60, True, time.monotonic())


# ──────────────────────────────────── Letras ────────────────────────────────────
def parse_lrc(text):
    """Convierte '[mm:ss.xx] frase' en una lista ordenada de (segundos, frase)."""
    lines = []
    for raw in text.splitlines():
        stamps = re.findall(r"\[(\d+):(\d+(?:\.\d+)?)\]", raw)
        phrase = re.sub(r"\[[^\]]*\]", "", raw).strip()
        for minutes, seconds in stamps:
            lines.append((int(minutes) * 60 + float(seconds), phrase or "♪"))
    return sorted(lines)


def fetch_lyrics(track):
    """Obtiene letras y conserva el nombre del proveedor en el estado visible."""
    result = LYRICS_PROVIDERS.fetch_result(track)
    lines, synced, message = result.legacy_tuple()
    if result.found and result.provider:
        source = "Fuente: " + result.provider
        message = (message + " · " + source) if message else source
    if result.attribution:
        message = (message + " · " + result.attribution) if message else result.attribution
    return lines, synced, message



HOTKEYS = {
    "P": "play", "N": "next", "B": "prev", "V": "touch",
    "M": "mini", "H": "hide", "T": "pin", "F": "fullscreen", "C": "competitive",
    "LEFT": "offset_back", "RIGHT": "offset_forward",
    "UP": "volume_up", "DOWN": "volume_down",
}


def listen_hotkeys(emit, failed):
    """Registra y escucha atajos globales de Windows en un hilo dedicado."""
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.RegisterHotKey.argtypes = (
        wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT
    )
    user32.RegisterHotKey.restype = wintypes.BOOL
    user32.UnregisterHotKey.argtypes = (wintypes.HWND, ctypes.c_int)
    user32.UnregisterHotKey.restype = wintypes.BOOL
    user32.PeekMessageW.argtypes = (
        ctypes.POINTER(wintypes.MSG), wintypes.HWND,
        wintypes.UINT, wintypes.UINT, wintypes.UINT
    )
    user32.PeekMessageW.restype = wintypes.BOOL
    user32.GetMessageW.argtypes = (
        ctypes.POINTER(wintypes.MSG), wintypes.HWND,
        wintypes.UINT, wintypes.UINT
    )
    user32.GetMessageW.restype = ctypes.c_int

    actions = list(HOTKEYS.items())
    registered = []
    labels = {
        "LEFT": "←", "RIGHT": "→", "UP": "↑", "DOWN": "↓"
    }

    # Fuerza la creación de la cola de mensajes de este hilo antes de registrar.
    msg = wintypes.MSG()
    user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 0x0000)

    try:
        for number, (key, _) in enumerate(actions):
            modifiers = 0x0002 | (0x0004 if key == "V" else 0x0001)
            vk = {
                "LEFT": 0x25, "UP": 0x26,
                "RIGHT": 0x27, "DOWN": 0x28,
            }.get(key, ord(key) if len(key) == 1 else 0)

            if user32.RegisterHotKey(None, number, modifiers | 0x4000, vk):
                registered.append(number)
            else:
                error = ctypes.get_last_error()
                shown = labels.get(key, key)
                combo = "Ctrl+Shift+" if key == "V" else "Ctrl+Alt+"
                failed(f"No se pudo activar {combo}{shown} (error de Windows {error})")

        if registered:
            failed(f"Atajos globales activos: {len(registered)}/{len(actions)}")
        else:
            failed("Windows no permitió activar ningún atajo global de Lyrics")

        while True:
            result = user32.GetMessageW(ctypes.byref(msg), None, 0, 0)
            if result <= 0:
                if result == -1:
                    failed(f"Error al escuchar atajos (Windows {ctypes.get_last_error()})")
                break
            if msg.message == 0x0312:  # WM_HOTKEY
                hotkey_id = int(msg.wParam)
                if 0 <= hotkey_id < len(actions) and hotkey_id in registered:
                    emit(actions[hotkey_id][1])
    except Exception as exc:
        failed(f"Error del sistema de atajos: {exc}")
    finally:
        for hotkey_id in registered:
            user32.UnregisterHotKey(None, hotkey_id)


class SpotifyVolumeController:
    """Controla exclusivamente la sesión de audio de Spotify en Windows."""
    def __init__(self):
        self.available = sys.platform == "win32"

    @staticmethod
    def _session_is_spotify(session):
        # Pycaw no siempre expone Process; el PID y los metadatos de sesión
        # permiten reconocer también sesiones cuyo objeto Process es None.
        candidates = []
        for attr in ("DisplayName", "IconPath", "Identifier"):
            try:
                value = getattr(session, attr, "")
                if value:
                    candidates.append(str(value).lower())
            except Exception:
                pass
        try:
            process = getattr(session, "Process", None)
            if process is not None:
                candidates.append(str(process.name()).lower())
        except Exception:
            pass
        try:
            pid = int(getattr(session, "ProcessId", 0) or 0)
            if pid:
                import psutil
                candidates.append(psutil.Process(pid).name().lower())
        except Exception:
            pass
        return any("spotify" in item for item in candidates)

    def _session(self):
        if not self.available:
            return None
        try:
            from pycaw.pycaw import AudioUtilities
            sessions = AudioUtilities.GetAllSessions()
            for session in sessions:
                if self._session_is_spotify(session):
                    return session
        except Exception as exc:
            print("No se pudieron enumerar las sesiones de audio:", exc, file=sys.stderr)
        return None

    def get(self):
        session = self._session()
        if session is None:
            return None
        try:
            return max(0.0, min(1.0, float(session.SimpleAudioVolume.GetMasterVolume())))
        except Exception as exc:
            print("No se pudo leer el volumen de Spotify:", exc, file=sys.stderr)
            return None

    def set(self, value):
        session = self._session()
        if session is None:
            return False
        try:
            session.SimpleAudioVolume.SetMasterVolume(max(0.0, min(1.0, float(value))), None)
            return True
        except Exception as exc:
            print("No se pudo cambiar el volumen de Spotify:", exc, file=sys.stderr)
            return False


class LoopbackAudioCapture:
    """Captura el audio de salida de Windows y calcula bandas FFT normalizadas."""
    def __init__(self, on_levels):
        self.on_levels = on_levels
        self.stop_event = threading.Event()
        self.thread = threading.Thread(target=self._run, daemon=True, name="LyricsAudioCapture")
        self.started = False
        self.error = None

    def start(self):
        if not self.started:
            self.started = True
            self.thread.start()

    def stop(self):
        self.stop_event.set()

    def _run(self):
        try:
            import numpy as np
            import soundcard as sc
            speaker = sc.default_speaker()
            if speaker is None:
                raise RuntimeError("Windows no devolvió un dispositivo de salida predeterminado")
            # El nombre es el identificador esperado por soundcard en Windows.
            loopback = sc.get_microphone(id=str(speaker.name), include_loopback=True)
            if loopback is None:
                raise RuntimeError("No se encontró el dispositivo WASAPI loopback")
            smooth = np.full(32, 0.025, dtype=float)
            with loopback.recorder(samplerate=22050, channels=2, blocksize=1024) as recorder:
                while not self.stop_event.is_set():
                    samples = recorder.record(numframes=2048)
                    if samples is None or len(samples) == 0:
                        continue
                    mono = np.asarray(samples, dtype=float).mean(axis=1)
                    rms = float(np.sqrt(np.mean(mono * mono)))
                    if rms < 0.00015:
                        target = np.full(32, 0.025, dtype=float)
                    else:
                        window = np.hanning(len(mono))
                        spectrum = np.abs(np.fft.rfft(mono * window))
                        # Omitimos DC y repartimos las frecuencias audibles en 32 bandas.
                        bins = spectrum[2:]
                        chunks = np.array_split(bins[:min(len(bins), 900)], 32)
                        target = np.array([
                            float(np.sqrt(np.mean(chunk * chunk))) if len(chunk) else 0.0
                            for chunk in chunks
                        ])
                        peak = max(float(target.max()), 1e-9)
                        target = np.clip((target / peak) ** 0.65 * min(1.0, rms * 18.0), 0.025, 1.0)
                    smooth = np.maximum(target, smooth * 0.72)
                    smooth = smooth * 0.82 + target * 0.18
                    self.on_levels(smooth.tolist())
        except Exception as exc:
            self.error = str(exc)
            print("Visualizador de audio no disponible:", exc, file=sys.stderr)
            self.on_levels(None)



class SpotifyProcessAudioCapture:
    """Captura PCM únicamente del árbol de procesos de Spotify mediante WASAPI."""
    def __init__(self, on_levels, on_error=None, on_status=None):
        self.on_levels = on_levels
        self.on_error = on_error
        self.on_status = on_status
        self.stop_event = threading.Event()
        self.thread = threading.Thread(target=self._run, daemon=True, name="LyricsSpotifyAudioCapture")
        self.started = False
        self.error = None

    def start(self):
        if not self.started:
            self.started = True
            self.thread.start()

    def stop(self):
        self.stop_event.set()

    def _run(self):
        try:
            import numpy as np
            import capture_system_or_process_audio as cspa
        except Exception as exc:
            self.error = str(exc)
            if self.on_error:
                self.on_error("Falta la dependencia de captura exclusiva de Spotify: " + str(exc)[:100])
            self.on_levels(None)
            return

        smooth = np.full(32, 0.025, dtype=float)
        reported_error = None

        while not self.stop_event.is_set():
            try:
                # find_app resuelve Spotify y agrupa sus procesos auxiliares cuando el backend lo permite.
                target = cspa.find_app("Spotify")
                converter = cspa.OutputConverter(
                    rate=22050, channels=2, sample_format=cspa.SampleType.F32
                )
                with cspa.capture(
                    target,
                    output_converter=converter,
                    silence_on_idle=True,
                ) as stream:
                    reported_error = None
                    self.error = None
                    if self.on_status:
                        self.on_status("Captura exclusiva de Spotify activada.")
                    while not self.stop_event.is_set():
                        outcome = stream.read(frames=2048, timeout_ms=250)
                        for block in outcome.blocks:
                            if self.stop_event.is_set():
                                break
                            samples = block.to_numpy(copy=False)
                            mono = np.asarray(samples, dtype=float).mean(axis=1)
                            if mono.size == 0:
                                continue
                            rms = float(np.sqrt(np.mean(mono * mono)))
                            if rms < 0.00015:
                                target_levels = np.full(32, 0.025, dtype=float)
                            else:
                                window = np.hanning(len(mono))
                                spectrum = np.abs(np.fft.rfft(mono * window))
                                bins = spectrum[2:]
                                chunks = np.array_split(bins[:min(len(bins), 900)], 32)
                                target_levels = np.array([
                                    float(np.sqrt(np.mean(chunk * chunk))) if len(chunk) else 0.0
                                    for chunk in chunks
                                ])
                                peak = max(float(target_levels.max()), 1e-9)
                                target_levels = np.clip(
                                    (target_levels / peak) ** 0.65 * min(1.0, rms * 18.0),
                                    0.025, 1.0
                                )
                            smooth = np.maximum(target_levels, smooth * 0.72)
                            smooth = smooth * 0.82 + target_levels * 0.18
                            self.on_levels(smooth.tolist())
            except Exception as exc:
                if self.stop_event.is_set():
                    break
                self.error = str(exc)
                message = "Captura exclusiva de Spotify: " + str(exc)[:110]
                if message != reported_error and self.on_error:
                    self.on_error(message)
                    reported_error = message
                self.on_levels(None)
                self.stop_event.wait(1.2)


class Signals(QObject):
    audio_levels = Signal(object)
    action = Signal(str)
    notice = Signal(str)
    track = Signal(object)
    lyrics = Signal(object, object, bool, str)
    translation = Signal(object, object, str)
    error = Signal(str)
    update_check = Signal(object)
    update_download = Signal(object)
    ping = Signal(object)


class NativeCanvasWindow(QWidget):
    """Ventana nativa de vídeo, separada de la capa de letras."""
    def __init__(self, owner):
        flags = Qt.Tool | Qt.FramelessWindowHint | Qt.WindowTransparentForInput
        super().__init__(None, flags)
        self.owner = owner
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.video = QVideoWidget(self)
        self.video.setGeometry(self.rect())
        self.audio = QAudioOutput(self)
        self.audio.setVolume(0.0)
        self.player = QMediaPlayer(self)
        self.player.setAudioOutput(self.audio)
        self.player.setVideoOutput(self.video)
        self.player.setLoops(QMediaPlayer.Loops.Infinite)
        self._active = False
        self._mask_size = None

    def set_source(self, path):
        self.player.stop()
        self.player.setSource(QUrl.fromLocalFile(os.path.abspath(path)) if path else QUrl())

    def set_active(self, active):
        self._active = bool(active)
        if self._active and self.owner.isVisible():
            self.sync_geometry()
        else:
            self.player.pause()
            self.hide()

    def _update_shape(self):
        size = self.size()
        if size == self._mask_size:
            return
        self._mask_size = size
        radius = 0 if self.owner.isFullScreen() else 26
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()), radius, radius)
        self.setMask(QRegion(path.toFillPolygon().toPolygon()))

    def sync_geometry(self):
        if not self._active or not self.owner.isVisible():
            return
        target = self.owner.geometry()
        if self.geometry() != target:
            self.setGeometry(target)
        if self.video.geometry() != self.rect():
            self.video.setGeometry(self.rect())
        self._update_shape()
        # Show/raise only on the hidden-to-visible transition. Repeating these
        # operations for every move event causes native-surface flicker.
        if not self.isVisible():
            self.show()
            self.owner.raise_()
        if self.player.playbackState() != QMediaPlayer.PlaybackState.PlayingState:
            self.player.play()

    def resizeEvent(self, event):
        if self.video.geometry() != self.rect():
            self.video.setGeometry(self.rect())
        self._update_shape()
        super().resizeEvent(event)


# ─────────────────────────────────── Interfaz ───────────────────────────────────
class WebUIBridge(QObject):
    """Puente entre los eventos de la interfaz web y el controlador nativo."""
    action = Signal(str, float)
    moveRequested = Signal()

    @Slot(str, float)
    def sendAction(self, name, value=0.0):
        self.action.emit(str(name), float(value))

    @Slot()
    def beginMove(self):
        self.moveRequested.emit()


class LyricsWindow(QWidget):
    def __init__(self, reader):
        super().__init__()
        self.reader = reader
        self.setWindowTitle("Lyrics")
        self.setWindowIcon(QIcon(resource_path("Lyricsicon.ico")))
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.Window)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setMouseTracking(True)
        self.setMinimumSize(380, 520)
        self.resize(520, 760)

        self.track = None
        self.lines, self.synced, self.message = [], False, "Abre Spotify y pon una canción"
        self.translation_enabled = False
        self.translated_lines = []
        self.cover, self.backdrop = None, None
        self.art_data = None
        self.accent = QColor("#b98cff")
        self.scroll = 0.0
        self.manual = 0.0
        self.offset = 0.0
        self.toast, self.toast_until = "", 0
        self.layout_key, self.layout_cache = None, []
        self.cache = {}
        self.commands = queue.Queue()
        self.mini = self.pinned = self.through = self.blur = False
        self.blur_level = 0.0
        self.full_geometry = None
        self.buttons = {}
        # Preferencias persistentes y estado visual de la interfaz.
        self.settings_path = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")),
                                          "Lyrics", "settings.json")
        self.settings = {
            "visualizer_enabled": True, "spotify_only_capture": False, "visualizer_style": "Spectrum",
            "visualizer_speed": 1.0, "visualizer_height": 34,
            "visualizer_color": "#e879d5", "background_opacity": 0.80,
            "darkening": 0.45, "background_blur": 0.35,
            "animation_enabled": True, "accent": "#e879d5",
            "appearance": "Sakura", "no_background": False,
            "canvas_enabled": True, "canvas_video_path": "", "native_video_renderer": True,
            "spotify_volume": 1.0, "window_geometry": None,
            "mini_transition": True, "ambient_animation": True,
            "competitive_corner": "top-right"
        }
        self._volume_control_touched = False
        self.competitive_mode = False
        self.competitive_geometry = None
        self.competitive_screen = None
        # Conserva el estado anterior para restaurarlo al salir del HUD.
        self._competitive_previous_pin = None
        self._competitive_previous_through = None
        self.network_ping = None
        self._ping_stop = threading.Event()
        self._last_frame_time = time.monotonic()
        self.display_fps = 0.0
        self.welcome_started = time.monotonic()
        self.track_transition_started = 0.0
        self._seasonal_date = None
        self.load_settings()
        self.refresh_seasonal_theme(force=True)
        self.volume_controller = SpotifyVolumeController()
        self.audio_levels = [0.04] * 32
        self.audio_capture = LoopbackAudioCapture(self.signals_audio_callback) if sys.platform == "win32" else None
        self.spotify_audio_capture = None
        self.mini_line_index = None
        self.mini_previous_line = ""
        self.mini_transition_started = 0.0
        self.mini_current_line = ""
        self.spotify_volume = float(self.settings.get("spotify_volume", 1.0))
        self._volume_applied = False
        if not self._volume_control_touched:
            current_volume = self.volume_controller.get()
            if current_volume is not None:
                self.spotify_volume = current_volume
        saved_geometry = self.settings.get("window_geometry")
        if isinstance(saved_geometry, list) and len(saved_geometry) == 4:
            try:
                self.setGeometry(*[int(v) for v in saved_geometry])
            except (TypeError, ValueError):
                pass

        # Canvas fijo: un único vídeo local para todas las canciones.
        # Coloca el archivo en assets/canvas.mp4.
        self.canvas_frame = QImage()
        default_canvas = resource_path(os.path.join("assets", "canvas.mp4"))
        self.canvas_path = self.settings.get("canvas_video_path") or default_canvas
        self.canvas_sink = QVideoSink(self)
        self.canvas_sink.videoFrameChanged.connect(self.on_canvas_frame)
        self.canvas_player = QMediaPlayer(self)
        self.canvas_audio = QAudioOutput(self)
        self.canvas_audio.setVolume(0.0)
        self.canvas_player.setAudioOutput(self.canvas_audio)
        self.canvas_player.setVideoSink(self.canvas_sink)
        self.canvas_player.setLoops(QMediaPlayer.Loops.Infinite)
        self.native_canvas = NativeCanvasWindow(self)
        if not os.path.isfile(self.canvas_path):
            self.canvas_path = default_canvas
        if os.path.isfile(self.canvas_path):
            source = QUrl.fromLocalFile(os.path.abspath(self.canvas_path))
            self.canvas_player.setSource(source)
            self.native_canvas.set_source(self.canvas_path)
        if self.settings.get("native_video_renderer", True):
            self.canvas_player.pause()
        self.update_canvas_playback()

        self.settings_open = False
        self.settings_progress = 0.0
        self._background_snapshot = None
        self.settings_category = "Background Studio"
        self.visualizer_phase = 0.0
        self.drag_setting = None
        self._settings_hitboxes = {}
        self.update_status = "Aún no se ha comprobado si hay actualizaciones."
        self._update_check_running = False
        self._update_download_running = False
        self.available_update = None

        self.signals = Signals()
        self.signals.audio_levels.connect(self.set_audio_levels)
        if self.settings.get("visualizer_enabled", True):
            if self.settings.get("spotify_only_capture", False):
                self.switch_audio_capture(True)
            elif self.audio_capture:
                self.audio_capture.start()
        self.signals.track.connect(self.on_track)
        self.signals.lyrics.connect(self.on_lyrics)
        self.signals.translation.connect(self.on_translation)
        self.signals.error.connect(self.on_error)
        self.signals.action.connect(self.do)
        self.signals.notice.connect(self.notify)
        self.signals.update_check.connect(self.on_update_check_result)
        self.signals.update_download.connect(self.on_update_download_result)
        self.signals.ping.connect(self.set_network_ping)
        if sys.platform == "win32":
            threading.Thread(target=self._ping_worker, daemon=True, name="LyricsNetworkPing").start()
        self.make_tray()
        self._setup_web_ui()
        if sys.platform == "win32":
            threading.Thread(target=listen_hotkeys, daemon=True, args=(
                self.signals.action.emit, self.signals.notice.emit)).start()
        self.top_timer = QTimer(self, interval=2000)
        self.top_timer.timeout.connect(self.keep_on_top)
        self.top_timer.start()
        threading.Thread(target=self.poll, daemon=True).start()

        self.timer = QTimer(self, interval=frame_interval_ms(self.settings.get("animation_enabled", True)))
        self.timer.timeout.connect(self.animation_tick)
        self.settings_target = 0.0
        self.timer.start()

    def _setup_web_ui(self):
        """Monta la interfaz HTML dentro de la ventana nativa de Lyrics."""
        self.web_view = QWebEngineView(self)
        self.web_view.setObjectName("lyricsWebView")
        self.web_view.setAttribute(Qt.WA_TranslucentBackground, True)
        self.web_view.setStyleSheet("background: transparent; border: 0")
        self.web_view.page().setBackgroundColor(Qt.transparent)
        self.web_bridge = WebUIBridge(self)
        self.web_bridge.action.connect(self._on_web_action)
        self.web_bridge.moveRequested.connect(self._start_web_move)
        self.web_channel = QWebChannel(self.web_view.page())
        self.web_channel.registerObject("lyricsHost", self.web_bridge)
        self.web_view.page().setWebChannel(self.web_channel)
        self._web_loaded = False
        self.web_view.loadFinished.connect(self._on_web_loaded)
        self.web_view.load(QUrl.fromLocalFile(resource_path(os.path.join("web_ui", "index.html"))))
        self.web_view.setGeometry(self.rect())
        self.web_view.show()

    def _start_web_move(self):
        handle = self.windowHandle()
        if handle is not None and hasattr(handle, "startSystemMove"):
            handle.startSystemMove()

    def _on_web_loaded(self, ok):
        self._web_loaded = bool(ok)
        if ok:
            self.sync_web_ui()

    def _on_web_action(self, action, value=0.0):
        actions = {
            "play": "play", "previous": "prev", "next": "next",
            "mini": "mini", "pin": "pin", "blur": "blur", "transparency": "blur", "settings": "settings",
        }
        if action == "seek":
            self.notify("La búsqueda de posición aún no está disponible")
        elif action == "expand":
            self.set_mini(False)
        elif action == "settings-close":
            self.settings_target = 0.0
        elif action in actions:
            self.do(actions[action])

    def sync_web_ui(self):
        """Sincroniza la página con el estado real sin saturar Chromium."""
        if not getattr(self, "_web_loaded", False):
            return
        now = time.monotonic()
        if now - getattr(self, "_web_last_sync", 0.0) < 0.12:
            return
        self._web_last_sync = now
        track = self.track
        if track:
            track_signature = (track.key, bool(track.playing), hash(track.art) if track.art else None)
            duration = float(track.duration or 0)
            position = float(track.now())
        else:
            track_signature = None
            duration = position = 0.0

        scripts = []
        if track_signature != getattr(self, "_web_last_track_signature", object()):
            if track:
                import base64
                artwork = ("data:image/png;base64," + base64.b64encode(track.art).decode("ascii")
                           if track.art else "")
                payload = {"title": track.title, "artist": track.artist,
                           "duration": duration, "playing": bool(track.playing),
                           "artworkUrl": artwork, "lyrics": []}
            else:
                payload = {"title": "Sin reproducción", "artist": "Abre Spotify y reproduce algo",
                           "duration": 0, "playing": False, "artworkUrl": "", "lyrics": []}
            scripts.append("window.LyricsUI.updateTrack(" + json.dumps(payload, ensure_ascii=False) + ");")
            self._web_last_track_signature = track_signature

        lyrics_signature = tuple(self.lines)
        active = 0
        if self.lines and self.synced and track:
            active = max((i for i, (stamp, _) in enumerate(self.lines)
                          if stamp <= position + self.offset), default=0)
        lyric_state = (lyrics_signature, active)
        if lyric_state != getattr(self, "_web_last_lyric_state", None):
            lines = [{"time": float(stamp), "text": str(line)} for stamp, line in self.lines]
            scripts.append("window.LyricsUI.updateLyrics(" +
                           json.dumps(lines, ensure_ascii=False) + "," + str(active) + ");")
            self._web_last_lyric_state = lyric_state

        scripts.append("window.LyricsUI.updateProgress({position:" + str(position) +
                       ",duration:" + str(duration) + "});")
        visual_state = (self.mini, self.pinned, self.blur)
        if visual_state != getattr(self, "_web_last_visual_state", None):
            scripts.append("window.LyricsUI.setMiniMode(" + ("true" if self.mini else "false") + ");")
            scripts.append("window.LyricsUI.setPinned(" + ("true" if self.pinned else "false") + ");")
            scripts.append("window.LyricsUI.setBlurred(" + ("true" if self.blur else "false") + ");")
            scripts.append("window.LyricsUI.setTransparent(" + ("true" if self.blur else "false") + ");")
            self._web_last_visual_state = visual_state
        if scripts:
            self.web_view.page().runJavaScript("if(window.LyricsUI){" + "".join(scripts) + "}")

    def choose_canvas_video(self):
        """Permite elegir un vídeo propio y recuerda su ruta para próximos inicios."""
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Elegir vídeo de fondo",
            os.path.dirname(self.canvas_path) if os.path.isfile(self.canvas_path) else os.path.expanduser("~"),
            "Vídeos (*.mp4 *.mkv *.mov *.avi *.webm);;Todos los archivos (*.*)"
        )
        if not path:
            return
        self.canvas_player.stop()
        self.native_canvas.player.stop()
        self.canvas_frame = QImage()
        self.canvas_path = os.path.abspath(path)
        self.canvas_player.setSource(QUrl.fromLocalFile(self.canvas_path))
        self.native_canvas.set_source(self.canvas_path)
        self.settings["canvas_video_path"] = self.canvas_path
        self.save_settings()
        self.update_canvas_playback()
        self.notify("Vídeo de fondo actualizado")

    def on_canvas_frame(self, frame):
        image = frame.toImage()
        if not image.isNull():
            self.canvas_frame = image.copy()
        self.update()

    def update_canvas_playback(self):
        enabled = (self.settings.get("canvas_enabled", True)
                   and not self.settings.get("no_background", False)
                   and os.path.isfile(self.canvas_path))
        if self.settings.get("native_video_renderer", True):
            self.canvas_player.pause()
            self.native_canvas.set_active(enabled)
        else:
            self.native_canvas.set_active(False)
            if enabled:
                if self.canvas_player.playbackState() != QMediaPlayer.PlaybackState.PlayingState:
                    self.canvas_player.play()
            else:
                self.canvas_player.pause()
        self.update()

    def christmas_theme_active(self):
        """The Christmas theme is enabled automatically by the calendar."""
        return is_christmas_day()

    def effective_theme(self):
        return get_effective_theme(self.settings.get("appearance", "Sakura"))

    def refresh_seasonal_theme(self, force=False):
        today = datetime.now().date()
        if force or today != self._seasonal_date:
            self._seasonal_date = today
            self.accent = QColor(theme_accent(self.effective_theme()))
            if hasattr(self, "settings"):
                self.update()

    def animation_tick(self):
        self.refresh_seasonal_theme()
        desired_interval = frame_interval_ms(self.settings.get("animation_enabled", True))
        if self.timer.interval() != desired_interval:
            self.timer.setInterval(desired_interval)
        target = self.settings_target
        if self.settings.get("animation_enabled", True):
            self.settings_progress += (target - self.settings_progress) * 0.24
            if abs(self.settings_progress-target) < 0.006:
                self.settings_progress = target
        else:
            self.settings_progress = target
        if self._volume_control_touched and not self._volume_applied:
            if self.volume_controller and self.volume_controller.get() is not None:
                self._volume_applied = self.volume_controller.set(self.spotify_volume)
        now = time.monotonic()
        elapsed = now - self._last_frame_time
        self._last_frame_time = now
        if elapsed > 0:
            instant = min(240.0, 1.0 / elapsed)
            self.display_fps = instant if not self.display_fps else self.display_fps * 0.82 + instant * 0.18
        if self.isVisible():
            self.update()
            self.sync_web_ui()

    def _ping_worker(self):
        """Mide RTT aproximado a Cloudflare; no representa la intensidad de la señal Wi-Fi."""
        while not self._ping_stop.is_set():
            value = None
            try:
                if sys.platform == "win32":
                    result = subprocess.run(
                        ["ping", "-n", "1", "-w", "1200", "1.1.1.1"],
                        capture_output=True,
                        text=True,
                        timeout=2.5,
                        creationflags=subprocess.CREATE_NO_WINDOW
                    )
                    # Windows puede responder "time=..." o "tiempo=..." según el idioma.
                    output = (result.stdout or "") + "\n" + (result.stderr or "")
                    match = re.search(r"(?:time|tiempo)\s*[=<]\s*(<\s*1|\d+)\s*ms", output, re.I)
                    if match:
                        raw_ping = match.group(1).replace(" ", "")
                        value = "<1" if raw_ping.startswith("<") else int(raw_ping)

                self.signals.ping.emit(value)

            except Exception:
                self.signals.ping.emit(None)

            self._ping_stop.wait(3.0)

    def set_network_ping(self, value):
        self.network_ping = value
        self.update()

    def _competitive_screen_geometry(self):
        """Devuelve el área utilizable del monitor donde está Lyrics."""
        screen = self.competitive_screen
        if screen is None:
            center = self.frameGeometry().center()
            screen = QApplication.screenAt(center) or self.screen() or QApplication.primaryScreen()
            self.competitive_screen = screen
        if screen is None:
            return QApplication.primaryScreen().availableGeometry()
        return screen.availableGeometry()

    def position_competitive_window(self):
        """Ancla el HUD a la esquina elegida usando la resolución actual."""
        if not self.competitive_mode:
            return
        area = self._competitive_screen_geometry()
        margin = 12
        width, height = self.width(), self.height()
        corner = self.settings.get("competitive_corner", "top-right")
        x = area.left() + margin if corner.endswith("left") else area.right() - width + 1 - margin
        y = area.top() + margin if corner.startswith("top") else area.bottom() - height + 1 - margin
        self.move(x, y)

    def set_competitive_mode(self, enabled):
        enabled = bool(enabled)
        if enabled == self.competitive_mode:
            return
        if enabled:
            self.competitive_geometry = self.geometry()
            center = self.frameGeometry().center()
            self.competitive_screen = QApplication.screenAt(center) or self.screen() or QApplication.primaryScreen()
            self._competitive_previous_pin = self.pinned
            self._competitive_previous_through = self.through
            self.competitive_mode = True
            self.settings_open = False
            self.settings_target = self.settings_progress = 0.0
            self.mini = False
            self.setMinimumSize(420, 76)
            self.resize(470, 82)
            # El HUD queda siempre encima y deja pasar los clics al juego.
            self.pinned = True
            self.through = True
            self.apply_flags()
            self.position_competitive_window()
            self.notify("Modo competitivo activado · fijado y click-through")
        else:
            self.competitive_mode = False
            self.competitive_screen = None
            self.pinned = bool(self._competitive_previous_pin)
            self.through = bool(self._competitive_previous_through)
            self._competitive_previous_pin = None
            self._competitive_previous_through = None
            self.apply_flags()
            self.setMinimumSize(380, 520)
            if self.competitive_geometry is not None:
                self.setGeometry(self.competitive_geometry)
            else:
                self.resize(520, 760)
            self.notify("Modo competitivo desactivado · ajustes anteriores restaurados")
        self.update()

    def switch_audio_capture(self, spotify_only):
        """Cambia entre loopback general de Windows y captura aislada de Spotify."""
        if sys.platform != "win32":
            self.settings["spotify_only_capture"] = False
            self.notify("La captura exclusiva de Spotify solo está disponible en Windows.")
            return

        if spotify_only:
            if self.audio_capture:
                self.audio_capture.stop()
                self.audio_capture = None
            if self.spotify_audio_capture:
                self.spotify_audio_capture.stop()
            self.spotify_audio_capture = SpotifyProcessAudioCapture(
                self.signals_audio_callback,
                on_error=self.signals.notice.emit,
                on_status=self.signals.notice.emit,
            )
            self.spotify_audio_capture.start()
            self.notify("Buscando Spotify para capturar solo su audio…")
        else:
            if self.spotify_audio_capture:
                self.spotify_audio_capture.stop()
                self.spotify_audio_capture = None
            if self.audio_capture is None:
                self.audio_capture = LoopbackAudioCapture(self.signals_audio_callback)
                self.audio_capture.start()
            self.notify("Captura general de audio de Windows activada.")
        self.update()

    def signals_audio_callback(self, levels):
        # Los hilos de captura nunca modifican widgets directamente.
        signals = getattr(self, "signals", None)
        if signals is not None:
            signals.audio_levels.emit(levels)

    def set_audio_levels(self, levels):
        if levels is not None:
            old = self.audio_levels
            self.audio_levels = [max(float(v), old[i] * 0.68) for i, v in enumerate(levels)]
        else:
            self.audio_levels = [0.025] * 32
            capture_error = getattr(self.audio_capture, "error", None)
            if capture_error:
                self.notify("No se pudo capturar el audio: " + str(capture_error)[:90])

    # ── datos ──
    def poll(self):
        while True:
            try:
                self.signals.track.emit(self.reader.read())
            except FileNotFoundError:
                self.signals.error.emit("Falta instalar playerctl")
            except Exception as e:  # el monitor nunca debe detenerse
                print("Aviso:", e, file=sys.stderr)
            try:  # espera 0,5 s o atiende un botón al instante
                self.reader.control(self.commands.get(timeout=0.5))
                time.sleep(0.15)
            except queue.Empty:
                pass
            except Exception as e:
                print("Aviso:", e, file=sys.stderr)

    # ── acciones ──
    def do(self, action):
        if action == "settings":
            self.toggle_settings()
        elif action in ("play", "next", "prev"):
            self.commands.put(action)
        elif action == "mini":
            self.set_mini(not self.mini)
        elif action == "fullscreen":
            self.toggle_fullscreen()
        elif action == "offset_back":
            self.offset -= 0.25
            self.notify(f"Ajuste de letra: {self.offset:+.2f} s")
        elif action == "offset_forward":
            self.offset += 0.25
            self.notify(f"Ajuste de letra: {self.offset:+.2f} s")
        elif action == "pin":
            self.pinned = not self.pinned
            self.apply_flags()
            self.notify("Anclada encima" if self.pinned else "Desanclada")
        elif action == "through":
            self.through = not self.through
            if self.through:
                self.pinned = True
            self.apply_flags()
            self.notify("Click-through: Ctrl+Shift+V para tocarla" if self.through
                        else "Click-through desactivado")
        elif action == "touch":
            # Si no se podía tocar (o estaba oculta), ahora sí; si no, click-through
            if self.through or not self.isVisible():
                self.through = False
                self.apply_flags()
                self.show()
                self.raise_()
                self.notify("Ya puedes tocar la app")
            else:
                self.do("through")
        elif action == "blur":
            self.blur = not self.blur
            self.notify("Fondo transparente" if self.blur else "Fondo sólido")
        elif action == "competitive":
            self.set_competitive_mode(not self.competitive_mode)
        elif action in ("volume_up", "volume_down"):
            delta = 0.05 if action == "volume_up" else -0.05
            self.set_setting("spotify_volume", self.spotify_volume + delta)
            self.notify(f"Volumen Spotify: {int(self.spotify_volume * 100)}%")
        elif action == "hide":
            self.setVisible(not self.isVisible())
        elif action == "quit":
            QApplication.quit()

    def apply_flags(self):
        flags = Qt.FramelessWindowHint | Qt.Window
        if self.pinned:
            flags |= Qt.WindowStaysOnTopHint
        if self.through:
            flags |= Qt.WindowTransparentForInput
        if self.mini:  # para no quitarle el foco al juego al hacer clic
            flags |= Qt.WindowDoesNotAcceptFocus
        visible = self.isVisible()
        self.setWindowFlags(flags)
        if visible:
            self.show()

    def keep_on_top(self):
        if self.competitive_mode and self.isVisible():
            self.position_competitive_window()
        if self.isVisible() and sys.platform == "win32":
            import ctypes
            from ctypes import wintypes
            # Mantiene el vídeo detrás de Lyrics, pero ambos en el mismo nivel Z.
            target = wintypes.HWND(-1 if self.pinned else -2)
            if hasattr(self, "native_canvas") and self.native_canvas.isVisible():
                ctypes.windll.user32.SetWindowPos(
                    wintypes.HWND(int(self.native_canvas.winId())), target, 0, 0, 0, 0,
                    0x0001 | 0x0002 | 0x0010)
            if self.pinned:
                ctypes.windll.user32.SetWindowPos(
                    wintypes.HWND(int(self.winId())), wintypes.HWND(-1), 0, 0, 0, 0,
                    0x0001 | 0x0002 | 0x0010)

    def set_mini(self, on):
        if on == self.mini:
            return
        if on:
            if self.isFullScreen():
                self.showNormal()
            self.full_geometry = self.geometry()
            self.mini = self.pinned = True
            self.setMinimumSize(300, 150)
            self.resize(380, 165)
        else:
            self.mini = False
            self.setMinimumSize(380, 520)
            self.setGeometry(self.full_geometry)
        self.layout_key = None
        self.apply_flags()

    def make_tray(self):
        icon = QPixmap(64, 64)
        icon.fill(Qt.transparent)
        p = QPainter(icon)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#8b5cf6"))
        p.drawEllipse(2, 2, 60, 60)
        p.setPen(Qt.white)
        p.setFont(self.font_px(38, QFont.Bold))
        p.drawText(icon.rect(), Qt.AlignCenter, "♫")
        p.end()
        self.tray = QSystemTrayIcon(QIcon(icon), self)
        menu = QMenu(self)
        for text, action in (("Pausar / reproducir", "play"), ("Siguiente", "next"),
                             ("Anterior", "prev"), ("Modo mini", "mini"),
                             ("Anclar encima", "pin"), ("Click-through", "through"),
                             ("Fondo transparente", "blur"), ("Modo competitivo · Ctrl+Alt+C", "competitive"),
                             ("Mostrar / ocultar", "hide"), ("Salir", "quit")):
            menu.addAction(text).triggered.connect(lambda _=False, a=action: self.do(a))

        # Selector compacto de proveedor. Auto prueba todos los proveedores
        # registrados; la selección manual se intenta primero y conserva fallback.
        provider_menu = menu.addMenu("Proveedor de letras")
        self.provider_actions = []
        for provider_name in LYRICS_PROVIDERS.available_providers():
            action = provider_menu.addAction(provider_name)
            action.setCheckable(True)
            action.setChecked(provider_name == LYRICS_PROVIDERS.selected_provider)
            action.triggered.connect(
                lambda checked=False, name=provider_name: self.select_provider(name)
            )
            self.provider_actions.append((provider_name, action))
        menu.addSeparator()
        self.translation_action = menu.addAction("Traducir letras al español")
        self.translation_action.setCheckable(True)
        self.translation_action.setChecked(self.translation_enabled)
        self.translation_action.triggered.connect(self.toggle_translation)
        self.tray.setContextMenu(menu)
        self.tray.setToolTip("Letras Spotify")
        self.tray.show()

    def select_provider(self, name):
        try:
            LYRICS_PROVIDERS.select(name)
            for provider_name, action in self.provider_actions:
                action.setChecked(provider_name == name)
            if self.track:
                self.message = "Buscando letra con " + name + "…"
                threading.Thread(target=self.load_lyrics, args=(self.track,), daemon=True).start()
        except ValueError as exc:
            self.message = str(exc)

    def toggle_translation(self, enabled):
        self.translation_enabled = bool(enabled)
        self.translated_lines = []
        self.layout_key = None
        if self.translation_enabled and self.track and self.lines:
            self.translate_lines_async(self.track, list(self.lines))
            self.notify("Traduciendo letras al español…")
        else:
            self.notify("Traducción desactivada" if not self.translation_enabled else "Esperando letra…")
        self.update()

    def translate_lines_async(self, track, lines):
        def worker():
            try:
                from providers.translator import MyMemoryTranslator
                translated = MyMemoryTranslator().translate_lines(
                    lines, target_language="es", source_language="en"
                )
                self.signals.translation.emit(track.key, translated, "")
            except Exception as exc:
                self.signals.translation.emit(track.key, [], str(exc))
        threading.Thread(target=worker, daemon=True, name="LyricsTranslation").start()

    def on_translation(self, key, translated, error):
        if not self.track or self.track.key != key or not self.translation_enabled:
            return
        self.translated_lines = list(translated or [])
        self.layout_key = None
        if error:
            self.notify("No se pudo traducir: " + str(error)[:90])
        else:
            self.notify("Traducción al español lista")
        self.update()

    def on_error(self, text):
        self.message = text

    def on_track(self, track):
        if track is None:
            self.track, self.lines, self.cover, self.backdrop = None, [], None, None
            self.art_data = None
            self.message = "Abre Spotify y pon una canción"
            self.sync_web_ui()
            return
        changed = self.track is None or self.track.key != track.key
        # Evita pequeños saltos por el retraso de cada lectura
        if not changed and track.playing and self.track.playing \
                and abs(track.now() - self.track.now()) < 0.35:
            track.position, track.stamp = self.track.position, self.track.stamp
        self.track = track
        if changed or track.art != self.art_data:
            self.set_art(track.art)
        if changed:
            self.lines, self.synced, self.scroll, self.manual = [], False, 0.0, 0.0
            self.translated_lines = []
            self.layout_key = None
            self.message = "Buscando la letra…"
            if isinstance(self.reader, DemoReader):
                demo = ["Luces que despiertan la ciudad", "El viento canta bajito",
                        "Alas de colores al volar", "Y yo sigo el caminito",
                        "Brilla la noche sobre el mar", "Todo se vuelve infinito"]
                self.on_lyrics(track.key, [(i * 5, t) for i, t in enumerate(demo)], True, "")
            elif track.key in self.cache:
                self.on_lyrics(track.key, *self.cache[track.key])
            else:
                threading.Thread(target=self.load_lyrics, args=(track,), daemon=True).start()
        self.sync_web_ui()

    def load_lyrics(self, track):
        try:
            result = fetch_lyrics(track)
            self.cache[track.key] = result
        except (requests.RequestException, ValueError):
            result = ([], False, "Sin conexión con el servidor de letras")
        self.signals.lyrics.emit(track.key, *result)

    def on_lyrics(self, key, lines, synced, message):
        if self.track and self.track.key == key:
            self.lines, self.synced, self.message = lines, synced, message
            self.track_transition_started = time.monotonic()
            self.layout_key = None
            self.translated_lines = []
            if self.translation_enabled and lines:
                self.translate_lines_async(self.track, list(lines))
            self.sync_web_ui()

    def set_art(self, data):
        self.art_data = data
        image = QImage.fromData(data) if data else QImage()
        if image.isNull():
            self.cover, self.backdrop = None, None
            self.accent = QColor("#b98cff")
            return
        self.cover = image
        self.rebuild_backdrop()
        tiny = image.scaled(24, 24, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
        colors = [tiny.pixelColor(x, y) for x in range(24) for y in range(24)]
        best = max(colors, key=lambda c: c.hsvSaturationF() * c.valueF())
        hue = max(best.hsvHueF(), 0.0)
        self.accent = QColor.fromHsvF(hue, min(best.hsvSaturationF(), 0.65), 1.0)

    def rebuild_backdrop(self):
        if self.cover is None or self.cover.isNull():
            self.backdrop = None
            return
        blur = max(0.0, min(1.0, float(self.settings.get("background_blur", 0.35))))
        # Menor resolución = mayor suavizado. Se calcula solo al cambiar portada/ajuste.
        dimension = max(12, int(256 * (1.0 - blur)))
        tiny = self.cover.scaled(dimension, dimension, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
        self.backdrop = tiny.scaled(96, 96, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)

    # ── dibujo ──
    def font_px(self, size, weight=QFont.Normal):
        font = QFont()
        font.setFamilies(["Segoe UI Variable Display", "Segoe UI", "SF Pro Display",
                          "Helvetica Neue", "Inter", "Noto Sans"])
        font.setPixelSize(max(8, int(size)))
        font.setWeight(weight)
        return font

    def paintEvent(self, _):
        # Transición suave de opacidad del fondo (0 = sólido → 1 = transparente)
        target = 1.0 if self.blur else 0.0
        self.blur_level += (target - self.blur_level) * 0.18
        if abs(self.blur_level - target) < 0.005:
            self.blur_level = target

        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing
                         | QPainter.SmoothPixmapTransform)
        w, h, t = self.width(), self.height(), time.monotonic()
        clip = QPainterPath()
        radius = 0 if self.isFullScreen() else 26
        clip.addRoundedRect(QRectF(self.rect()), radius, radius)
        p.setClipPath(clip)
        self.paint_background(p, w, h, t)

        self.buttons = {}
        # Las preferencias se inicializan una sola vez en __init__.
        # Aquí solo se regeneran las zonas clicables del panel.
        self._settings_hitboxes = {}
        if self.competitive_mode:
            self.paint_competitive(p, w, h)
        elif self.mini:
            self.paint_mini(p, w, h)
        else:
            margin = max(26, w * 0.07)
            self.paint_header(p, w, margin)
            self.paint_visualizer(p, w, t)
            self.paint_button(p, "settings", QPointF(158, 24), 14)
            self.paint_controls(p, w / 2, h - 34, 22)
            if self.settings_progress < 0.995:
                p.save()
                p.setOpacity(1.0 - self.settings_progress)
                top, bottom = 165, h - 125
                if self.lines:
                    self.paint_lyrics(p, w, margin, top, bottom)
                else:
                    p.setPen(QColor(255, 255, 255, 190))
                    p.setFont(self.font_px(22, QFont.DemiBold))
                    p.drawText(QRectF(margin, top, w - 2 * margin, bottom - top),
                               Qt.AlignCenter | Qt.TextWordWrap, self.message)
                self.paint_footer(p, w, h, margin, t)
                p.restore()
            if self.settings_progress > 0.005:
                self.paint_settings_panel(p, w, h, self.settings_progress)
            for i, name in enumerate(("mini", "pin", "through", "blur")):
                self.paint_button(p, name, QPointF(22 + i * 34, 24), 14)
        if t < self.toast_until:
            box = QRectF(14, h / 2 - 22, w - 28, 44)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(10, 8, 18, 225))
            p.drawRoundedRect(box, 14, 14)
            p.setPen(Qt.white)
            p.setFont(self.font_px(13, QFont.DemiBold))
            p.drawText(box, Qt.AlignCenter | Qt.TextWordWrap, self.toast)
        if not self.mini and not self.competitive_mode and not self.settings_open:
            self.paint_welcome(p, w, h)

    def paint_welcome(self, p, w, h):
        elapsed = time.monotonic() - self.welcome_started
        duration = 6.5
        if elapsed >= duration:
            return
        fade_in = min(1.0, elapsed / 0.32)
        fade_out = min(1.0, max(0.0, (duration - elapsed) / 0.55))
        opacity = max(0.0, min(fade_in, fade_out))
        p.save()
        p.setOpacity(opacity)
        panel = QRectF(w * 0.12, h * 0.36, w * 0.76, 150)
        p.setPen(QPen(QColor(self.accent.red(), self.accent.green(), self.accent.blue(), 105), 1))
        p.setBrush(QColor(12, 10, 20, 205))
        p.drawRoundedRect(panel, 24, 24)
        title_font = self.font_px(30, QFont.Bold)
        p.setFont(title_font)
        p.setPen(Qt.white)
        p.drawText(QRectF(panel.left()+18, panel.top()+28, panel.width()-36, 48),
                   Qt.AlignCenter, get_greeting())
        p.setPen(QColor(255, 255, 255, 190))
        p.setFont(self.font_px(12, QFont.Medium))
        p.drawText(QRectF(panel.left()+24, panel.top()+82, panel.width()-48, 42),
                   Qt.AlignCenter | Qt.TextWordWrap, get_welcome_message())
        p.restore()

    def paint_competitive(self, p, w, h):
        """HUD compacto con canción, FPS, ping y reloj local."""
        p.save()
        p.fillRect(self.rect(), QColor(13, 10, 20, 238))
        p.setPen(QPen(QColor(215, 166, 184, 95), 1))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(QRectF(1, 1, w-2, h-2), 15, 15)
        title = self.track.title if self.track else "Esperando Spotify…"
        artist = self.track.artist if self.track else ""
        p.setPen(Qt.white)
        p.setFont(self.font_px(14, QFont.DemiBold))
        p.drawText(QRectF(16, 12, max(120, w*0.48), 24), Qt.AlignVCenter,
                   QFontMetrics(self.font_px(14, QFont.DemiBold)).elidedText(title, Qt.ElideRight, int(w*0.46)))
        p.setPen(QColor(255,255,255,165))
        p.setFont(self.font_px(10, QFont.Medium))
        p.drawText(QRectF(16, 39, max(120, w*0.48), 19), Qt.AlignVCenter,
                   QFontMetrics(self.font_px(10, QFont.Medium)).elidedText(artist, Qt.ElideRight, int(w*0.46)))

        split = int(w*0.55)
        right_left, right_width = split + 5, max(1, w - split - 12)
        column_width = right_width / 3
        for index in (0, 1, 2):
            x = right_left + column_width * index
            if index:
                p.setPen(QColor(255,255,255,45))
                p.drawLine(int(x), 17, int(x), h-17)
        labels = ("FPS", "PING", "HORA")
        values = (
            str(int(round(self.display_fps))),
            f"{self.network_ping} ms" if self.network_ping is not None else "—",
            format_clock(),
        )
        for index, (label, value) in enumerate(zip(labels, values)):
            x = right_left + column_width * index
            p.setPen(QColor(255,255,255,145))
            p.setFont(self.font_px(8, QFont.Medium))
            p.drawText(QRectF(x, 12, column_width, 16), Qt.AlignCenter, label)
            p.setPen(QColor(255,255,255,240))
            p.setFont(self.font_px(15 if index == 2 else 17, QFont.Bold))
            p.drawText(QRectF(x, 29, column_width, 28), Qt.AlignCenter, value)
        p.setPen(QColor(255,255,255,95))
        p.setFont(self.font_px(8))
        p.drawText(QRectF(w-18, 3, 14, 12), Qt.AlignCenter, "×")
        p.restore()

    def paint_mini(self, p, w, h):
        title = f"{self.track.title}  ·  {self.track.artist}" if self.track else "Letras Spotify"
        font = self.font_px(12, QFont.Medium)
        p.setFont(font)
        p.setPen(QColor(255, 255, 255, 150))
        p.drawText(QRectF(18, 10, w - 56, 20), Qt.AlignLeft | Qt.AlignVCenter,
                   QFontMetrics(font).elidedText(title, Qt.ElideRight, w - 56))
        current, following = self.message, ""
        if self.lines and self.synced:
            pos = self.track.now() + self.offset
            i = -1
            for n, (start, _) in enumerate(self.lines):
                if start <= pos:
                    i = n
            current = self.lines[i][1] if i >= 0 else "♪"
            following = self.lines[i + 1][1] if i + 1 < len(self.lines) else ""
        elif self.lines:
            current = "Letra sin sincronizar: usa el modo grande"
        if current != self.mini_current_line:
            if self.mini_current_line:
                self.mini_previous_line = self.mini_current_line
            self.mini_current_line = current
            self.mini_transition_started = time.monotonic()
        box = QRectF(18, 32, w - 36, h - 98)
        size = 21
        while size > 11 and QFontMetrics(self.font_px(size, QFont.Bold)).boundingRect(
                box.toRect(), Qt.TextWordWrap, current).height() > box.height():
            size -= 1
        progress = min(1.0, (time.monotonic() - self.mini_transition_started) / 0.32)
        if not self.settings.get("mini_transition", True):
            progress = 1.0
        p.save()
        if self.mini_previous_line and progress < 1.0:
            p.setOpacity(1.0 - progress)
            old_box = box.translated(0, -14 * progress)
            p.setFont(self.font_px(size, QFont.Bold))
            p.setPen(QColor(255, 255, 255, 180))
            p.drawText(old_box, Qt.AlignCenter | Qt.TextWordWrap, self.mini_previous_line)
        p.setOpacity(progress)
        new_box = box.translated(0, 14 * (1.0-progress))
        p.setFont(self.font_px(size, QFont.Bold))
        p.setPen(Qt.white)
        p.drawText(new_box, Qt.AlignCenter | Qt.TextWordWrap, current)
        p.restore()
        if progress >= 1.0:
            self.mini_previous_line = ""
        font = self.font_px(12)
        p.setFont(font)
        p.setPen(QColor(255, 255, 255, 105))
        p.drawText(QRectF(18, h - 66, w - 36, 18), Qt.AlignCenter,
                   QFontMetrics(font).elidedText(following, Qt.ElideRight, w - 36))
        if not self.through:
            self.paint_controls(p, w / 2, h - 27, 17)
            self.paint_button(p, "mini", QPointF(28, h - 27), 13)
            self.paint_button(p, "pin", QPointF(w - 98, h - 27), 13)
            self.paint_button(p, "through", QPointF(w - 66, h - 27), 13)
            self.paint_button(p, "blur", QPointF(w - 34, h - 27), 13)
            p.setFont(self.font_px(14))
            p.setPen(QColor(255, 255, 255, 150))
            p.drawText(QRectF(w - 34, 8, 24, 24), Qt.AlignCenter, "✕")

    def paint_controls(self, p, cx, cy, r):
        self.paint_button(p, "prev", QPointF(cx - r * 2.5, cy), r * 0.85)
        self.paint_button(p, "play", QPointF(cx, cy), r)
        self.paint_button(p, "next", QPointF(cx + r * 2.5, cy), r * 0.85)

    def paint_button(self, p, name, c, r):
        """Dibuja un botón con iconos vectoriales y guarda su zona de clic."""
        self.buttons[name] = QRectF(c.x() - r, c.y() - r, 2 * r, 2 * r)
        active = ((name == "pin" and self.pinned) or
                  (name == "through" and self.through) or
                  (name == "blur" and self.blur) or
                  (name == "settings" and self.settings_open))
        p.save()
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(255, 255, 255, 235) if name == "play"
                   else self.accent if active else QColor(255, 255, 255, 28))
        p.drawEllipse(c, r, r)
        ink = QColor("#15121f") if name == "play" or active else QColor(255, 255, 255, 225)
        p.translate(c)
        p.scale(r / 20, r / 20)
        p.setBrush(ink)
        pen = QPen(ink, 2.2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
        def shape(*points):
            p.drawPolygon(QPolygonF([QPointF(x, y) for x, y in points]))
        if name == "play":
            if self.track and self.track.playing:
                p.drawRoundedRect(QRectF(-7, -8, 5, 16), 1.5, 1.5)
                p.drawRoundedRect(QRectF(2, -8, 5, 16), 1.5, 1.5)
            else:
                shape((-5, -9), (9, 0), (-5, 9))
        elif name == "settings":
            p.drawEllipse(QRectF(-7, -7, 14, 14))
            p.drawEllipse(QRectF(-2, -2, 4, 4))
        elif name in ("next", "prev"):
            if name == "prev":
                p.scale(-1, 1)
            shape((-8, -8), (4, 0), (-8, 8))
            p.drawRoundedRect(QRectF(5, -8, 3, 16), 1, 1)
        else:
            p.setBrush(Qt.NoBrush)
            p.setPen(pen)
            if name == "mini":
                p.drawRoundedRect(QRectF(-10, -8, 20, 16), 2, 2)
                p.setBrush(ink)
                p.drawRect(QRectF(0, 0, 7, 5))
            elif name == "pin":
                shape((-5, -10), (5, -10), (3, -2), (7, 2), (-7, 2), (-3, -2))
                p.drawLine(QPointF(0, 2), QPointF(0, 11))
            elif name == "blur":
                # Icono de transparencia / cristal: cuadrado con recorte
                p.drawRoundedRect(QRectF(-8, -8, 16, 16), 2.5, 2.5)
                p.setBrush(ink)
                p.setPen(Qt.NoPen)
                p.drawRoundedRect(QRectF(-4, -4, 10, 10), 1.5, 1.5)
            else:  # cursor (through)
                shape((-6, -10), (8, 3), (1, 3), (5, 10), (1, 11), (-2, 4), (-6, 8))
        p.restore()

    def paint_background(self, p, w, h, t):
        # El modo sin fondo deja pasar la transparencia real de la ventana.
        if self.settings.get("no_background", False):
            return
        bg_alpha = 1.0 - self.blur_level * 0.82
        christmas = self.christmas_theme_active()
        base = QColor("#101b18" if christmas else "#0d0b14")
        base.setAlphaF(bg_alpha)
        native_video_visible = (self.settings.get("native_video_renderer", True)
                                and self.settings.get("canvas_enabled", True)
                                and os.path.isfile(self.canvas_path))
        if not native_video_visible:
            p.fillRect(self.rect(), base)
        else:
            # Simula la opacidad del Canvas con una capa ligera, sin capturar fotogramas.
            video_opacity = max(0.1, min(1.0, float(self.settings.get("background_opacity", 0.80))))
            tint_alpha = int((1.0 - video_opacity) * 255)
            if tint_alpha:
                p.fillRect(self.rect(), QColor(8, 6, 14, tint_alpha))

        if not self.settings.get("no_background", False):
            # El Canvas es un vídeo fijo: no cambia al cambiar de canción.
            if native_video_visible:
                pass
            elif self.settings.get("canvas_enabled", True) and not self.canvas_frame.isNull():
                image = self.canvas_frame
                iw, ih = image.width(), image.height()
                scale = max(w / max(1, iw), h / max(1, ih))
                dw, dh = iw * scale, ih * scale
                target = QRectF((w - dw) / 2, (h - dh) / 2, dw, dh)
                p.save()
                p.setOpacity(float(self.settings.get("background_opacity", 0.80)) * bg_alpha)
                p.drawImage(target, image)
                p.restore()
            else:
                # Alternativa si el Canvas está apagado o el vídeo no existe.
                image = self.backdrop
                if image is not None:
                    side = max(w, h) * 1.35
                    dx, dy = math.sin(t / 9) * side * 0.06, math.cos(t / 11) * side * 0.06
                    p.save()
                    p.setOpacity(float(self.settings.get("background_opacity", 0.80)) * bg_alpha)
                    p.drawImage(QRectF((w-side)/2 + dx, (h-side)/2 + dy, side, side), image)
                    p.restore()

            shade = QLinearGradient(0, 0, 0, h)
            dark = int(125 + 90 * float(self.settings.get("darkening", 0.45)))
            if christmas:
                shade.setColorAt(0, QColor(8, 28, 20, int(dark * bg_alpha)))
                shade.setColorAt(1, QColor(42, 12, 22, int(min(245, dark + 35) * bg_alpha)))
            else:
                shade.setColorAt(0, QColor(8, 6, 14, int(dark * bg_alpha)))
                shade.setColorAt(1, QColor(8, 6, 14, int(min(245, dark + 35) * bg_alpha)))
            p.fillRect(self.rect(), shade)
            self.paint_ambient_animation(p, w, h, t, christmas)
        # En modo sin fondo queda únicamente la base translúcida/oscura.

    def paint_ambient_animation(self, p, w, h, t, christmas=False):
        """Partículas flotantes de bajo coste; nieve automática el 24 de diciembre."""
        if not christmas and not self.settings.get("ambient_animation", True):
            return
        p.save()
        p.setPen(Qt.NoPen)
        for index in range(12 if christmas else 8):
            x = (index * 97 + math.sin(t * 0.32 + index) * 24) % max(1, w)
            y = (index * 83 + t * (22 + index % 4 * 5)) % max(1, h)
            if christmas:
                p.setBrush(QColor(245, 250, 255, 115))
                radius = 1.5 + (index % 3) * 0.45
            else:
                p.setBrush(QColor(self.accent.red(), self.accent.green(), self.accent.blue(), 55))
                radius = 1.5
            p.drawEllipse(QPointF(x, y), radius, radius)
        p.restore()

    # ── configuración integrada / visualizer ──
    def load_settings(self):
        try:
            with open(self.settings_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                self.settings.update({k: v for k, v in data.items() if k in self.settings})
                self._volume_control_touched = "spotify_volume" in data
        except (OSError, ValueError, TypeError):
            pass

    def save_settings(self):
        try:
            os.makedirs(os.path.dirname(self.settings_path), exist_ok=True)
            temp = self.settings_path + ".tmp"
            with open(temp, "w", encoding="utf-8") as f:
                json.dump(self.settings, f, ensure_ascii=False, indent=2)
            os.replace(temp, self.settings_path)
        except OSError as e:
            print("No se pudieron guardar los ajustes:", e, file=sys.stderr)

    def set_setting(self, key, value):
        self.settings[key] = value
        if key == "accent":
            self.accent = QColor(value)
        if key == "appearance":
            self.refresh_seasonal_theme(force=True)
        if key == "visualizer_enabled":
            if value:
                self.switch_audio_capture(bool(self.settings.get("spotify_only_capture", False)))
            else:
                if self.audio_capture:
                    self.audio_capture.stop()
                    self.audio_capture = None
                if self.spotify_audio_capture:
                    self.spotify_audio_capture.stop()
                    self.spotify_audio_capture = None
                self.audio_levels = [0.025] * 32
        if key in ("canvas_enabled", "native_video_renderer"):
            self.update_canvas_playback()
        if key == "spotify_only_capture":
            if self.settings.get("visualizer_enabled", True):
                self.switch_audio_capture(bool(value))
        if key == "spotify_volume":
            self._volume_control_touched = True
            self.spotify_volume = max(0.0, min(1.0, float(value)))
            self._volume_applied = self.volume_controller.set(self.spotify_volume)
            if not self._volume_applied:
                self.notify("No se detectó la sesión de audio de Spotify. Reproduce una canción en la app de escritorio.")
        if key == "background_blur" and self.cover is not None:
            self.rebuild_backdrop()
        temporary_background_keys = {"background_blur", "darkening", "background_opacity"}
        if not (self.settings.get("no_background", False) and key in temporary_background_keys):
            self.save_settings()
        self.update()

    def check_for_updates(self, silent=True):
        """Consulta version.json en segundo plano sin bloquear la interfaz."""
        if self._update_check_running:
            if not silent:
                self.notify("Ya estoy buscando actualizaciones…")
            return
        self._update_check_running = True
        self.update_status = "Comprobando GitHub…"
        self.update()

        def worker():
            result = {"ok": False, "silent": silent, "error": "No se pudo conectar con GitHub."}
            try:
                response = requests.get(
                    UPDATE_MANIFEST_URL,
                    timeout=8,
                    headers={"Cache-Control": "no-cache", "Pragma": "no-cache"},
                )
                response.raise_for_status()
                manifest = response.json()
                if not isinstance(manifest, dict):
                    raise ValueError("El manifiesto de GitHub no tiene un formato válido.")
                latest = str(manifest.get("version", "")).strip()
                latest_tuple = version_tuple(latest)
                current_tuple = version_tuple(APP_VERSION)
                result = {
                    "ok": True,
                    "silent": silent,
                    "current_version": APP_VERSION,
                    "latest_version": latest,
                    "has_update": latest_tuple > current_tuple,
                    "download_url": str(manifest.get("download_url", "")).strip(),
                    "sha256": str(manifest.get("sha256", "")).strip().lower(),
                    "release_notes": str(manifest.get("release_notes", "")).strip(),
                }
            except (requests.RequestException, ValueError, TypeError, KeyError) as exc:
                result = {"ok": False, "silent": silent, "error": str(exc) or "Respuesta inválida de GitHub."}
            except Exception as exc:
                result = {"ok": False, "silent": silent, "error": str(exc)}
            self.signals.update_check.emit(result)

        threading.Thread(target=worker, daemon=True, name="LyricsUpdateCheck").start()

    def on_update_check_result(self, result):
        self._update_check_running = False
        if not result.get("ok"):
            self.update_status = "No se pudo comprobar: " + result.get("error", "Error desconocido")
            if not result.get("silent"):
                self.notify("No se pudo conectar con GitHub")
            self.update()
            return

        latest = result["latest_version"]
        if result["has_update"]:
            self.available_update = result
            if valid_update_download_url(latest, result.get("download_url")) and re.fullmatch(r"[a-f0-9]{64}", result.get("sha256", "")):
                self.update_status = f"Lyrics {latest} disponible. Pulsa «Instalar actualización»."
            else:
                self.update_status = f"Lyrics {latest} detectado, pero falta el ZIP o su SHA-256 en version.json."
            self.notify(f"Hay una actualización: Lyrics {latest}")
            notes = result.get("release_notes")
            if notes:
                print("Novedades de Lyrics:", notes)
        else:
            self.available_update = None
            self.update_status = f"Lyrics está actualizado · versión {APP_VERSION}"
            if not result.get("silent"):
                self.notify("Lyrics ya está actualizado")
        self.update()

    def download_update(self):
        """Descarga y verifica el ZIP de actualización en un hilo secundario."""
        update = self.available_update
        if not update or self._update_download_running:
            return
        url = update.get("download_url", "")
        expected_hash = update.get("sha256", "")
        if not valid_update_download_url(update.get("latest_version"), url) or not re.fullmatch(r"[a-f0-9]{64}", expected_hash):
            self.notify("El Release todavía no tiene una descarga o SHA-256 válido.")
            return

        self._update_download_running = True
        self.update_status = f"Descargando Lyrics {update['latest_version']}…"
        self.notify("Descargando actualización…")
        self.update()

        def worker():
            result = {"ok": False, "error": "No se pudo descargar la actualización."}
            try:
                response = requests.get(url, timeout=(10, 90), stream=True)
                response.raise_for_status()
                temp_dir = os.path.join(os.environ.get("TEMP", os.path.expanduser("~")), "LyricsUpdates")
                os.makedirs(temp_dir, exist_ok=True)
                safe_version = re.sub(r"[^A-Za-z0-9._-]", "_", update["latest_version"])
                archive_path = os.path.join(temp_dir, f"Lyrics-{safe_version}.zip")
                digest = __import__("hashlib").sha256()
                with open(archive_path + ".part", "wb") as output:
                    for chunk in response.iter_content(chunk_size=1024 * 256):
                        if chunk:
                            output.write(chunk)
                            digest.update(chunk)
                actual_hash = digest.hexdigest()
                if actual_hash.lower() != expected_hash.lower():
                    try:
                        os.remove(archive_path + ".part")
                    except OSError:
                        pass
                    raise ValueError("La comprobación SHA-256 no coincide. Se canceló la instalación.")
                os.replace(archive_path + ".part", archive_path)
                result = {"ok": True, "archive": archive_path}
            except Exception as exc:
                result = {"ok": False, "error": str(exc)}
            self.signals.update_download.emit(result)

        threading.Thread(target=worker, daemon=True, name="LyricsUpdateDownload").start()

    def on_update_download_result(self, result):
        self._update_download_running = False
        if not result.get("ok"):
            self.update_status = "Error al descargar: " + result.get("error", "Error desconocido")
            self.notify("No se pudo preparar la actualización")
            self.update()
            return

        if not getattr(sys, "frozen", False):
            self.update_status = "La instalación automática solo funciona desde la versión .exe."
            self.notify("Prueba el actualizador desde Lyrics.exe")
            self.update()
            return

        app_dir = os.path.dirname(os.path.abspath(sys.executable))
        helper = os.path.join(app_dir, "LyricsUpdater.exe")
        helper_copy = os.path.join(tempfile.gettempdir(), f"LyricsUpdater_{os.getpid()}.exe")
        command = [helper_copy]

        if not os.path.isfile(helper):
            self.update_status = "Falta LyricsUpdater. Hay que compilarlo junto con la aplicación."
            self.notify("No se encontró el instalador auxiliar")
            self.update()
            return

        answer = QMessageBox.question(
            self,
            "Actualizar Lyrics",
            "La descarga está verificada. Lyrics se cerrará para instalar la actualización y volverá a abrirse.\n\n"
            "Tus ajustes y el Canvas personalizado se conservarán. ¿Continuar?",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.Yes,
        )
        if answer != QMessageBox.Yes:
            self.update_status = "Actualización descargada y verificada; instalación cancelada."
            self.update()
            return

        args = command + [
            "--pid", str(os.getpid()),
            "--install-dir", app_dir,
            "--archive", result["archive"],
            "--exe", os.path.join(app_dir, "Lyrics.exe"),
        ]
        try:
            # El auxiliar se copia a TEMP para poder renombrar la carpeta de Lyrics
            # aunque el ejecutable original esté dentro de ella.
            shutil.copy2(helper, helper_copy)
            subprocess.Popen(args, cwd=tempfile.gettempdir())
            self.update_status = "Instalando actualización…"
            self.tray.hide()
            QApplication.quit()
        except OSError as exc:
            self.update_status = "No se pudo iniciar el instalador: " + str(exc)
            self.notify("No se pudo iniciar el actualizador")
            self.update()

    def paint_visualizer(self, p, w, t):
        if not self.settings.get("visualizer_enabled", True):
            return
        speed = float(self.settings.get("visualizer_speed", 1.0))
        self.visualizer_phase += 0.035 * speed
        color = QColor(theme_accent("Christmas") if self.christmas_theme_active()
                       else self.settings.get("visualizer_color", "#e879d5"))
        height = int(self.settings.get("visualizer_height", 34))
        count = max(24, min(90, int((w - 210) / 9)))
        left, right = 184, w - 28
        if right <= left:
            return
        levels = self.audio_levels
        p.save()
        p.setPen(Qt.NoPen)
        style = self.settings.get("visualizer_style", "Spectrum")
        for i in range(count):
            x = left + (right-left) * i / max(1, count-1)
            band = min(31, int(i * 32 / max(1, count)))
            amp = max(0.025, min(1.0, levels[band]))
            if style == "Waveform":
                bar_h = max(2, height * (0.10 + amp * 0.72))
            elif style == "Particles":
                pulse = (i * 7 + int(self.visualizer_phase * 10)) % 11 == 0
                bar_h = 3 + (height * amp if pulse else height * amp * 0.12)
            elif style == "Minimal":
                bar_h = max(2, height * (0.12 + amp * 0.28))
            else:
                bar_h = max(2, height * amp)
            c = QColor(color)
            c.setAlpha(95 + int(150 * amp))
            p.setBrush(c)
            p.drawRoundedRect(QRectF(x, 43-bar_h, 3.2, bar_h), 1.6, 1.6)
        p.restore()

    def paint_settings_panel(self, p, w, h, progress):
        # Desplazamiento horizontal + fade; el panel ocupa el mismo QWidget.
        p.save()
        p.setOpacity(max(0.0, min(1.0, progress)))
        p.translate((1.0-progress)*34, 0)
        panel = QRectF(12, 151, w-24, h-135)
        p.setPen(QPen(QColor(225, 150, 220, 95), 1))
        p.setBrush(QColor(20, 14, 29, 224))
        p.drawRoundedRect(panel, 22, 22)
        p.setFont(self.font_px(17, QFont.DemiBold))
        p.setPen(Qt.white)
        p.drawText(QRectF(30, 164, 170, 30), Qt.AlignVCenter, "Configuración")
        self._settings_hitboxes = {"close": QRectF(w-58, 162, 30, 30)}
        p.setFont(self.font_px(11, QFont.Medium))
        cats = ["Background Studio", "Visualizer Studio", "Animation Studio", "Appearance"]
        x = 28
        widths = [112, 112, 112, 88]
        for cat, cw in zip(cats, widths):
            r = QRectF(x, 202, cw, 34)
            active = self.settings_category == cat
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(211, 91, 190, 95) if active else QColor(255,255,255,17))
            p.drawRoundedRect(r, 13, 13)
            p.setPen(QColor(255,255,255,245 if active else 170))
            p.drawText(r, Qt.AlignCenter, cat)
            self._settings_hitboxes["cat:"+cat] = r
            x += cw + 7
        p.setPen(QColor(255,255,255,225))
        p.setFont(self.font_px(13, QFont.DemiBold))
        cat = self.settings_category
        if cat == "Background Studio":
            p.drawText(QPointF(34, 270), "Fondo y transparencia")
            self._draw_setting_row(p, "Blur del fondo", "background_blur", 0, 1, 300)
            self._draw_setting_row(p, "Oscurecimiento", "darkening", 0, 1, 350)
            self._draw_setting_row(p, "Opacidad del fondo", "background_opacity", 0.1, 1, 400)
            p.setFont(self.font_px(11)); p.setPen(QColor(230,190,225,190))
            p.drawText(QRectF(34, 438, w-68, 20), Qt.TextWordWrap,
                       "Elige tu propio vídeo; se repetirá con todas las canciones.")
            choose_rect = QRectF(34, 462, 166, 32)
            self._settings_hitboxes["choose_canvas_video"] = choose_rect
            p.setPen(Qt.NoPen); p.setBrush(QColor(211, 91, 190, 105))
            p.drawRoundedRect(choose_rect, 11, 11)
            p.setPen(QColor(255,255,255,235)); p.setFont(self.font_px(11, QFont.DemiBold))
            p.drawText(choose_rect, Qt.AlignCenter, "Elegir mi vídeo…")
            current_name = os.path.basename(self.canvas_path) if self.canvas_path else "Ningún vídeo elegido"
            p.setPen(QColor(255,255,255,160)); p.setFont(self.font_px(10))
            p.drawText(QRectF(210, 462, w-244, 32), Qt.AlignVCenter,
                       QFontMetrics(self.font_px(10)).elidedText(current_name, Qt.ElideMiddle, max(50, w-244)))
            self._draw_toggle_row(p, "Canvas de vídeo fijo", "canvas_enabled", 510)
            self._draw_toggle_row(p, "Modo sin fondo", "no_background", 550)
            self._draw_toggle_row(p, "Renderizado nativo (experimental)", "native_video_renderer", 585)
        elif cat == "Visualizer Studio":
            p.drawText(QPointF(34, 270), "Fuente de audio del visualizador")
            self._draw_toggle_row(p, "Activar visualizer", "visualizer_enabled", 296)
            self._draw_toggle_row(p, "Capturar solo Spotify", "spotify_only_capture", 334)
            self._draw_setting_row(p, "Altura", "visualizer_height", 8, 58, 374, percent=False)
            self._draw_setting_row(p, "Velocidad", "visualizer_speed", .2, 2.5, 420, percent=False)
            p.setFont(self.font_px(11))
            p.setPen(QColor(255,255,255,180))
            p.drawText(QPointF(34, 474), "Estilo: " + str(self.settings.get("visualizer_style", "Spectrum")))
            self._settings_hitboxes["style"] = QRectF(34, 482, 250, 32)
            p.setPen(QColor(255,255,255,230))
            p.drawText(QRectF(34, 482, 250, 32), Qt.AlignCenter, "Spectrum  ·  Waveform  ·  Particles  ·  Minimal")
            self._settings_hitboxes["color"] = QRectF(w-190, 474, 145, 34)
            p.setPen(Qt.NoPen); p.setBrush(QColor(self.settings.get("visualizer_color", "#e879d5")))
            p.drawRoundedRect(self._settings_hitboxes["color"], 12, 12)
            p.setPen(QColor(35,20,35)); p.drawText(self._settings_hitboxes["color"], Qt.AlignCenter, "Color")
            self._draw_setting_row(p, "Volumen Spotify", "spotify_volume", 0, 1, 530)
            p.setFont(self.font_px(10)); p.setPen(QColor(255,255,255,145))
            p.drawText(QRectF(34, 552, w-68, 24), Qt.TextWordWrap,
                       "Activado: analiza únicamente Spotify. Desactivado: analiza todo el audio de Windows.")
        elif cat == "Animation Studio":
            p.drawText(QPointF(34, 270), "Movimiento de la interfaz")
            self._draw_toggle_row(p, "Animaciones suaves", "animation_enabled", 300)
            self._draw_toggle_row(p, "Transición de Lyrics Mini", "mini_transition", 345)
            self._draw_toggle_row(p, "Partículas ambientales", "ambient_animation", 390)
            p.setFont(self.font_px(11)); p.setPen(QColor(255,255,255,175))
            p.drawText(QRectF(34, 445, w-68, 54), Qt.TextWordWrap,
                       "El tema navideño se activa automáticamente del 24 de diciembre al 1 de enero.")
        else:
            p.drawText(QPointF(34, 270), "Apariencia")
            p.setFont(self.font_px(12)); p.setPen(QColor(255,255,255,185))
            shown_theme = "Navidad · automático" if self.christmas_theme_active() else str(self.settings.get("appearance", "Sakura"))
            p.drawText(QPointF(34, 310), "Tema actual: " + shown_theme)
            self._settings_hitboxes["theme"] = QRectF(34, 325, 180, 38)
            p.setPen(Qt.NoPen); p.setBrush(QColor(211,91,190,90)); p.drawRoundedRect(self._settings_hitboxes["theme"], 12, 12)
            p.setPen(Qt.white); p.drawText(self._settings_hitboxes["theme"], Qt.AlignCenter, "Cambiar tema")
            p.setPen(QColor(255,255,255,210)); p.setFont(self.font_px(12, QFont.DemiBold))
            p.drawText(QPointF(34, 390), "Posición del modo competitivo")
            corners = {
                "top-right": "Esquina superior derecha",
                "top-left": "Esquina superior izquierda",
                "bottom-right": "Esquina inferior derecha",
                "bottom-left": "Esquina inferior izquierda",
            }
            corner = self.settings.get("competitive_corner", "top-right")
            corner_rect = QRectF(34, 402, 250, 36)
            self._settings_hitboxes["competitive_corner"] = corner_rect
            p.setPen(Qt.NoPen); p.setBrush(QColor(211, 91, 190, 105))
            p.drawRoundedRect(corner_rect, 11, 11)
            p.setPen(QColor(255,255,255,240)); p.setFont(self.font_px(11, QFont.DemiBold))
            p.drawText(corner_rect, Qt.AlignCenter, corners.get(corner, corners["top-right"]))
            p.setPen(QColor(255,255,255,135)); p.setFont(self.font_px(10))
            p.drawText(QRectF(34, 442, w-68, 28), Qt.TextWordWrap,
                       "Se ajusta automáticamente al tamaño de pantalla y respeta la barra de tareas.")
            update_rect = QRectF(34, 480, 190, 38)
            self._settings_hitboxes["check_updates"] = update_rect
            p.setPen(Qt.NoPen); p.setBrush(QColor(211, 91, 190, 110))
            p.drawRoundedRect(update_rect, 12, 12)
            p.setPen(Qt.white); p.setFont(self.font_px(11, QFont.DemiBold))
            update_label = "Instalar actualización" if self.available_update else "Buscar actualizaciones"
            p.drawText(update_rect, Qt.AlignCenter, update_label)
            p.setPen(QColor(255,255,255,165)); p.setFont(self.font_px(10))
            p.drawText(QRectF(34, 526, w-68, 48), Qt.TextWordWrap, self.update_status)
            p.setPen(QColor(255,255,255,115))
            p.drawText(QRectF(34, 574, w-68, 28), Qt.TextWordWrap,
                       "Las descargas automáticas se habilitarán cuando publiquemos un Release.")
        p.setPen(QColor(255,255,255,105)); p.setFont(self.font_px(10))
        p.drawText(QRectF(30, h-34, w-60, 18), Qt.AlignLeft | Qt.AlignVCenter,
                   "Lyrics  ·  Configuración integrada")
        p.restore()

    def _draw_setting_row(self, p, label, key, minimum, maximum, y, percent=True):
        value = float(self.settings.get(key, minimum))
        x1, x2 = 190, self.width()-90
        p.setFont(self.font_px(11)); p.setPen(QColor(255,255,255,210))
        p.drawText(QRectF(34, y-9, 145, 24), Qt.AlignVCenter, label)
        p.setPen(Qt.NoPen); p.setBrush(QColor(255,255,255,45))
        p.drawRoundedRect(QRectF(x1, y, max(20,x2-x1), 5), 2.5, 2.5)
        ratio = max(0, min(1, (value-minimum)/(maximum-minimum)))
        p.setBrush(QColor(self.settings.get("accent", "#e879d5")))
        p.drawRoundedRect(QRectF(x1, y, (x2-x1)*ratio, 5), 2.5, 2.5)
        p.drawEllipse(QPointF(x1+(x2-x1)*ratio, y+2.5), 6, 6)
        p.setPen(QColor(255,255,255,210))
        shown = f"{int(value*100)}%" if percent else f"{value:.1f}"
        p.drawText(QRectF(x2+12, y-10, 48, 24), Qt.AlignVCenter, shown)
        self._settings_hitboxes[key] = QRectF(x1-8, y-12, x2-x1+16, 29)

    def _draw_toggle_row(self, p, label, key, y):
        p.setFont(self.font_px(12)); p.setPen(QColor(255,255,255,220))
        p.drawText(QRectF(34, y, 240, 28), Qt.AlignVCenter, label)
        r = QRectF(self.width()-104, y+2, 54, 26)
        p.setPen(Qt.NoPen); p.setBrush(QColor(220,90,185,220) if self.settings.get(key) else QColor(255,255,255,55))
        p.drawRoundedRect(r, 13, 13)
        p.setBrush(QColor(255,255,255,245)); p.drawEllipse(QPointF(r.right()-14 if self.settings.get(key) else r.left()+14, r.center().y()), 10, 10)
        self._settings_hitboxes[key] = r

    def toggle_no_background(self):
        if not self.settings.get("no_background", False):
            self._background_snapshot = {
                key: self.settings.get(key) for key in
                ("background_blur", "darkening", "background_opacity")
            }
            self.settings["no_background"] = True
        else:
            self.settings["no_background"] = False
            if self._background_snapshot:
                self.settings.update(self._background_snapshot)
                self._background_snapshot = None
                self.rebuild_backdrop()
                self.save_settings()
        self.update_canvas_playback()
        self.update()

    def toggle_settings(self):
        self.settings_open = not self.settings_open
        self.settings_target = 1.0 if self.settings_open else 0.0
        self.update()

    def paint_header(self, p, w, margin):
        art = QRectF(margin, 48, 86, 86)
        path = QPainterPath()
        path.addRoundedRect(art, 16, 16)
        p.save()
        p.setClipPath(path, Qt.IntersectClip)
        if self.cover:
            p.drawImage(art, self.cover)
        else:
            p.fillRect(art, QColor(255, 255, 255, 28))
            p.setPen(self.accent)
            p.setFont(self.font_px(38))
            p.drawText(art, Qt.AlignCenter, "♫")
        p.restore()

        x = art.right() + 18
        width = w - x - margin
        title = self.track.title if self.track else "Letras Spotify"
        artist = self.track.artist if self.track else "Esperando música"
        for text, y, size, weight, alpha in (
                (title, 58, 23, QFont.Bold, 255), (artist, 92, 16, QFont.Medium, 170)):
            font = self.font_px(size, weight)
            p.setFont(font)
            p.setPen(QColor(255, 255, 255, alpha))
            text = QFontMetrics(font).elidedText(text, Qt.ElideRight, int(width))
            p.drawText(QRectF(x, y, width, size * 1.6), Qt.AlignLeft | Qt.AlignVCenter, text)

        p.setFont(self.font_px(14, QFont.DemiBold))
        p.setPen(QColor(255, 255, 255, 175))
        p.drawText(QRectF(w - 145, 10, 66, 28), Qt.AlignCenter, format_clock())

        p.setFont(self.font_px(18))
        p.setPen(QColor(255, 255, 255, 130))
        p.drawText(QRectF(w - 70, 10, 28, 28), Qt.AlignCenter, "–")
        p.drawText(QRectF(w - 42, 10, 28, 28), Qt.AlignCenter, "✕")

    def line_layout(self, font, width):
        key = (id(self.lines), id(self.translated_lines), self.translation_enabled,
               font.pixelSize(), int(width))
        if key != self.layout_key:
            metrics, y, out = QFontMetrics(font), 0, []
            small_font = self.font_px(max(11, int(font.pixelSize() * 0.43)), QFont.Medium)
            small_metrics = QFontMetrics(small_font)
            for index, (_, text) in enumerate(self.lines):
                original_height = metrics.boundingRect(
                    0, 0, int(width), 10000, Qt.TextWordWrap, text or " "
                ).height()
                translated = (
                    self.translated_lines[index][1]
                    if self.translation_enabled and index < len(self.translated_lines)
                    else ""
                )
                translated_height = small_metrics.boundingRect(
                    0, 0, int(width), 10000, Qt.TextWordWrap, translated
                ).height() if translated else 0
                total_height = original_height + (6 + translated_height if translated else 0)
                out.append((y, total_height, original_height, translated_height))
                y += total_height + font.pixelSize() * 0.75
            self.layout_key, self.layout_cache = key, out
        return self.layout_cache

    def paint_lyrics(self, p, w, margin, top, bottom):
        font = self.font_px(min(44, max(22, w * 0.054)), QFont.Bold)
        width = (w - 2 * margin) / 1.07
        layout = self.line_layout(font, width)
        pos = self.track.now() + self.offset
        active = -1
        if self.synced:
            for i, (start, _) in enumerate(self.lines):
                if start <= pos:
                    active = i
            y, height, _, _ = layout[max(active, 0)]
            target = y + height / 2
            anchor = top + (bottom - top) * 0.38
        else:
            total = layout[-1][0] + layout[-1][1]
            visible = bottom - top - 60
            auto = max(0, total - visible) * min(1, pos / (self.track.duration or 1))
            target = max(0, min(auto + self.manual, max(0, total - visible)))
            anchor = top + 40
        self.scroll += (target - self.scroll) * 0.10

        # Las líneas se dibujan en una capa aparte para poder difuminar los bordes
        ratio = self.devicePixelRatioF()
        layer = QImage(int(w * ratio), int((bottom - top) * ratio),
                       QImage.Format_ARGB32_Premultiplied)
        layer.setDevicePixelRatio(ratio)
        layer.fill(Qt.transparent)
        q = QPainter(layer)
        q.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing)
        q.setFont(font)
        for i, ((y, height, original_height, translated_height), (_, text)) in enumerate(zip(layout, self.lines)):
            sy = anchor - top + y - self.scroll
            if sy > bottom - top or sy + height < 0:
                continue
            if not self.synced:
                alpha, scale = 215, 1.0
            elif i == active:
                alpha, scale = 255, 1.07
            else:
                alpha, scale = max(40, 125 - abs(i - active) * 24), 1.0
            q.save()
            transition = 1.0
            if i == active and self.settings.get("animation_enabled", True) and self.track_transition_started:
                transition = min(1.0, max(0.0, (time.monotonic() - self.track_transition_started) / 0.34))
            q.setOpacity(transition)
            q.translate(margin, sy + height / 2 + (1.0-transition) * 9)
            q.scale(scale, scale)
            box = QRectF(0, -height / 2, width, original_height)
            if i == active:  # resplandor del color de la portada
                glow = QColor(self.accent)
                glow.setAlpha(28)
                q.setPen(glow)
                for dx, dy in ((-2, 0), (2, 0), (0, -2), (0, 2), (-1, -1), (1, 1)):
                    q.drawText(box.translated(dx, dy), Qt.TextWordWrap, text)
            q.setPen(QColor(255, 255, 255, alpha))
            q.drawText(box, Qt.TextWordWrap, text)
            translated = (
                self.translated_lines[i][1]
                if self.translation_enabled and i < len(self.translated_lines)
                else ""
            )
            if translated and translated_height:
                q.setFont(self.font_px(max(11, int(font.pixelSize() * 0.43)), QFont.Medium))
                q.setPen(QColor(196, 174, 244, min(230, alpha + 20)))
                translation_box = QRectF(
                    0, -height / 2 + original_height + 5,
                    width, translated_height,
                )
                q.drawText(translation_box, Qt.TextWordWrap, translated)
            q.restore()
        fade = QLinearGradient(0, 0, 0, bottom - top)
        for stop, alpha in ((0, 0), (0.12, 255), (0.84, 255), (1, 0)):
            fade.setColorAt(stop, QColor(0, 0, 0, alpha))
        q.setCompositionMode(QPainter.CompositionMode_DestinationIn)
        q.fillRect(QRectF(0, 0, w, bottom - top), fade)
        q.end()
        p.drawImage(QPointF(0, top), layer)

    def paint_footer(self, p, w, h, margin, t):
        if not self.track:
            return
        pos, dur = self.track.now(), self.track.duration
        y, width = h - 102, w - 2 * margin
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(255, 255, 255, 45))
        p.drawRoundedRect(QRectF(margin, y, width, 5), 2.5, 2.5)
        done = width * (pos / dur if dur else 0)
        p.setBrush(self.accent)
        p.drawRoundedRect(QRectF(margin, y, done, 5), 2.5, 2.5)
        p.drawEllipse(QPointF(margin + done, y + 2.5), 6, 6)

        p.setFont(self.font_px(13, QFont.Medium))
        p.setPen(QColor(255, 255, 255, 150))
        fmt = lambda s: f"{int(s) // 60}:{int(s) % 60:02d}"
        area = QRectF(margin, y + 14, width, 22)
        p.drawText(area, Qt.AlignLeft, fmt(pos))
        p.drawText(area, Qt.AlignRight, fmt(dur))

    # ── interacción ──
    def notify(self, text):
        self.toast, self.toast_until = text, time.monotonic() + 2.5

    def edges_at(self, point):
        edges = Qt.Edge(0)
        if point.x() < 8:
            edges |= Qt.LeftEdge
        if point.x() > self.width() - 8:
            edges |= Qt.RightEdge
        if point.y() < 8:
            edges |= Qt.TopEdge
        if point.y() > self.height() - 8:
            edges |= Qt.BottomEdge
        return edges

    def mousePressEvent(self, e):
        if e.button() != Qt.LeftButton:
            return
        pt = e.position()
        if not self.mini and self.settings_progress > 0.01:
            for name, area in self._settings_hitboxes.items():
                if area.contains(pt):
                    if name == "close":
                        self.toggle_settings()
                    elif name.startswith("cat:"):
                        self.settings_category = name.split(":", 1)[1]
                    elif name in ("visualizer_enabled", "spotify_only_capture"):
                        self.set_setting(name, not self.settings.get(name, name == "visualizer_enabled"))
                    elif name in ("animation_enabled", "mini_transition", "ambient_animation"):
                        self.set_setting(name, not self.settings.get(name, True))
                    elif name == "no_background":
                        self.toggle_no_background()
                    elif name in ("canvas_enabled", "native_video_renderer"):
                        self.set_setting(name, not self.settings.get(name, True))
                    elif name == "choose_canvas_video":
                        self.choose_canvas_video()
                    elif name == "style":
                        styles = ["Spectrum", "Waveform", "Particles", "Minimal"]
                        current = self.settings.get("visualizer_style", "Spectrum")
                        self.set_setting("visualizer_style", styles[(styles.index(current)+1) % len(styles)])
                    elif name == "color":
                        colors = ["#e879d5", "#b98cff", "#77d9e8", "#f3b66b", "#ffffff"]
                        current = self.settings.get("visualizer_color", colors[0])
                        self.set_setting("visualizer_color", colors[(colors.index(current)+1) % len(colors)])
                    elif name == "theme":
                        themes = ["Sakura", "Midnight", "Lavender", "Ocean"]
                        current = self.settings.get("appearance", "Sakura")
                        self.set_setting("appearance", themes[(themes.index(current)+1) % len(themes)])
                    elif name == "competitive_corner":
                        corners = ["top-right", "top-left", "bottom-right", "bottom-left"]
                        current = self.settings.get("competitive_corner", "top-right")
                        next_corner = corners[(corners.index(current) + 1) % len(corners)] if current in corners else corners[0]
                        self.set_setting("competitive_corner", next_corner)
                        if self.competitive_mode:
                            self.position_competitive_window()
                    elif name == "check_updates":
                        if self.available_update:
                            self.download_update()
                        else:
                            self.check_for_updates(silent=False)
                    elif name in ("background_blur", "darkening", "background_opacity", "visualizer_height", "visualizer_speed", "spotify_volume"):
                        self.drag_setting = name
                        self.update_setting_from_x(name, pt.x())
                    return
        for name, area in self.buttons.items():
            if area.contains(pt):
                self.do(name)
                return
        if pt.y() < 40 and pt.x() > self.width() - 42:
            self.close()
        elif not self.mini and pt.y() < 40 and pt.x() > self.width() - 70:
            self.showMinimized()
        elif self.edges_at(pt):
            self.windowHandle().startSystemResize(self.edges_at(pt))
        else:
            self.windowHandle().startSystemMove()

    def update_setting_from_x(self, key, x):
        ranges = {"background_blur": (0.0, 1.0), "darkening": (0.0, 1.0),
                  "background_opacity": (0.1, 1.0), "visualizer_height": (8, 58),
                  "visualizer_speed": (0.2, 2.5), "spotify_volume": (0.0, 1.0)}
        lo, hi = ranges[key]
        left, right = 190, self.width()-90
        value = lo + max(0.0, min(1.0, (x-left)/max(1, right-left))) * (hi-lo)
        self.set_setting(key, round(value, 2))

    def mouseMoveEvent(self, e):
        if self.drag_setting:
            self.update_setting_from_x(self.drag_setting, e.position().x())
        else:
            super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        self.drag_setting = None
        super().mouseReleaseEvent(e)

    def mouseDoubleClickEvent(self, e):
        if any(area.contains(e.position()) for area in self.buttons.values()):
            self.mousePressEvent(e)
        elif not self.mini:
            self.toggle_fullscreen()

    def moveEvent(self, event):
        super().moveEvent(event)
        if hasattr(self, "native_canvas"):
            self.native_canvas.sync_geometry()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "native_canvas"):
            self.native_canvas.sync_geometry()
        if hasattr(self, "web_view"):
            self.web_view.setGeometry(self.rect())

    def showEvent(self, event):
        super().showEvent(event)
        if hasattr(self, "native_canvas"):
            self.native_canvas.sync_geometry()

    def hideEvent(self, event):
        if hasattr(self, "native_canvas"):
            self.native_canvas.player.pause()
            self.native_canvas.hide()
        super().hideEvent(event)

    def closeEvent(self, e):
        self.settings["window_geometry"] = [self.x(), self.y(), self.width(), self.height()]
        self.save_settings()
        self.tray.hide()
        if hasattr(self, "web_view"):
            self.web_view.stop()
        self.canvas_player.stop()
        self.native_canvas.player.stop()
        self.native_canvas.close()
        if self.audio_capture:
            self.audio_capture.stop()
        if self.spotify_audio_capture:
            self.spotify_audio_capture.stop()
        self._ping_stop.set()
        QApplication.quit()
        e.accept()

    def toggle_fullscreen(self):
        self.set_mini(False)
        self.showNormal() if self.isFullScreen() else self.showFullScreen()

    def wheelEvent(self, e):
        if not self.synced:
            self.manual -= e.angleDelta().y() / 2

    def keyPressEvent(self, e):
        key = e.key()
        if key == Qt.Key_Escape:
            self.close()
        elif key == Qt.Key_F:
            self.toggle_fullscreen()
        elif key == Qt.Key_T:
            self.do("pin")
        elif key == Qt.Key_M:
            self.do("mini")
        elif key == Qt.Key_Space:
            self.do("play")
        elif key in (Qt.Key_Up, Qt.Key_Plus, Qt.Key_Equal):
            self.set_setting("spotify_volume", min(1.0, self.spotify_volume + 0.05))
            self.notify(f"Volumen Spotify: {int(self.spotify_volume * 100)}%")
        elif key in (Qt.Key_Down, Qt.Key_Minus):
            self.set_setting("spotify_volume", max(0.0, self.spotify_volume - 0.05))
            self.notify(f"Volumen Spotify: {int(self.spotify_volume * 100)}%")
        elif key in (Qt.Key_Left, Qt.Key_Right):
            self.offset += 0.25 if key == Qt.Key_Right else -0.25
            self.notify(f"Ajuste de letra: {self.offset:+.2f} s")


def make_reader():
    if "--demo" in sys.argv:
        return DemoReader()
    if sys.platform == "win32":
        return WindowsReader()
    if sys.platform == "darwin":
        return MacReader()
    return LinuxReader()


if __name__ == "__main__":
    # Identidad propia para que Windows asocie correctamente el icono en la barra de tareas.
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
                "Cryonix.Lyrics.Desktop"
            )
        except Exception:
            pass

    app = QApplication(sys.argv)
    app.setApplicationName("Lyrics")
    app.setWindowIcon(QIcon(resource_path("Lyricsicon.ico")))
    app.setQuitOnLastWindowClosed(False)
    try:
        reader = make_reader()
    except ImportError as e:
        sys.exit(f"Falta una librería de Windows ({e}). Revisa el comando pip de instalación.")
    window = LyricsWindow(reader)
    window.show()
    QTimer.singleShot(1800, window.check_for_updates)
    sys.exit(app.exec())
