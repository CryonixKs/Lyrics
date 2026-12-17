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
  Ctrl+Shift+V ..... tocar la app / volver a click-through
  Ctrl+Alt+M ....... modo mini
  Ctrl+Alt+H ....... ocultar / mostrar

Con la ventana seleccionada: M mini, T anclar, F pantalla completa,
← → ajustar la letra, Esc salir. También hay un icono junto al reloj.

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
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timezone

import requests
from PySide6.QtCore import QObject, QPointF, QRectF, Qt, QTimer, Signal, QUrl
from PySide6.QtGui import (QColor, QFont, QFontMetrics, QIcon, QImage, QLinearGradient,
                           QPainter, QPainterPath, QPen, QPixmap, QPolygonF)
from PySide6.QtWidgets import QApplication, QFileDialog, QMenu, QSystemTrayIcon, QWidget
from PySide6.QtMultimedia import QMediaPlayer, QAudioOutput, QVideoSink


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
    """Devuelve (lineas, sincronizada, mensaje)."""
    http = requests.Session()
    http.headers["User-Agent"] = "LetrasSpotify/1.0 (uso personal)"
    base = "https://lrclib.net/api/"
    params = {"track_name": track.title, "artist_name": track.artist}
    found = []

    r = http.get(base + "get", timeout=10, params={
        **params, "album_name": track.album, "duration": round(track.duration)})
    if r.status_code == 200:
        found.append(r.json())

    if not any(x.get("syncedLyrics") for x in found):
        clean = re.sub(r"\s*(\(.*?\)|\[.*?\]| - .*)", "", track.title).strip()
        r = http.get(base + "search", timeout=10,
                     params={**params, "track_name": clean or track.title})
        r.raise_for_status()
        found += r.json()

    # Para sincronizar, la duración debe ser casi igual (misma versión)
    def gap(x):
        return abs((x.get("duration") or 0) - track.duration)

    synced = [x for x in found if x.get("syncedLyrics") and (not track.duration or gap(x) <= 4)]
    if synced:
        return parse_lrc(min(synced, key=gap)["syncedLyrics"]), True, ""
    if any(x.get("instrumental") and gap(x) <= 4 for x in found):
        return [], False, "Canción instrumental. Disfrútala ♪"
    plain = [x for x in found if x.get("plainLyrics")]
    if plain:
        lines = min(plain, key=gap)["plainLyrics"].splitlines()
        return [(0, t.strip()) for t in lines], False, ""
    return [], False, "No encontré la letra de esta canción"


HOTKEYS = {"P": "play", "N": "next", "B": "prev", "V": "touch", "M": "mini", "H": "hide"}


def listen_hotkeys(emit, failed):
    """Atajos Ctrl+Alt+letra que funcionan aunque otra ventana tenga el foco."""
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    actions = list(HOTKEYS.items())
    for number, (letter, _) in enumerate(actions):
        # 0x0001 Alt | 0x0002 Ctrl | 0x0004 Shift | 0x4000 sin repetición
        extra = 0x0004 if letter == "V" else 0x0001
        if not user32.RegisterHotKey(None, number, 0x0002 | extra | 0x4000, ord(letter)):
            name = "Ctrl+Shift+" if letter == "V" else "Ctrl+Alt+"
            failed(f"{name}{letter} ya lo usa otro programa")
    msg = wintypes.MSG()
    while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
        if msg.message == 0x0312:  # WM_HOTKEY
            emit(actions[msg.wParam][1])


class Signals(QObject):
    action = Signal(str)
    notice = Signal(str)
    track = Signal(object)
    lyrics = Signal(object, object, bool, str)
    error = Signal(str)


# ─────────────────────────────────── Interfaz ───────────────────────────────────
class LyricsWindow(QWidget):
    def __init__(self, reader):
        super().__init__()
        self.reader = reader
        self.setWindowTitle("Letras Spotify")
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.Window)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setMouseTracking(True)
        self.setMinimumSize(380, 520)
        self.resize(520, 760)

        self.track = None
        self.lines, self.synced, self.message = [], False, "Abre Spotify y pon una canción"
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
            "visualizer_enabled": True, "visualizer_style": "Spectrum",
            "visualizer_speed": 1.0, "visualizer_height": 34,
            "visualizer_color": "#e879d5", "background_opacity": 0.80,
            "darkening": 0.45, "background_blur": 0.35,
            "animation_enabled": True, "accent": "#e879d5",
            "appearance": "Sakura", "no_background": False,
            "canvas_enabled": True
        }
        self.load_settings()

        # Canvas fijo: un único vídeo local para todas las canciones.
        # Coloca el archivo en assets/canvas.mp4.
        self.canvas_frame = QImage()
        default_canvas = resource_path(os.path.join("assets", "canvas.mp4"))
        self.canvas_path = self.settings.get("canvas_video_path") or default_canvas
        self.canvas_sink = QVideoSink(self)
        self.canvas_sink.videoFrameChanged.connect(self.on_canvas_frame)
        self.canvas_player = QMediaPlayer(self)
        self.canvas_audio = QAudioOutput(self)
        self.canvas_audio.setVolume(0.0)  # el vídeo es solo visual
        self.canvas_player.setAudioOutput(self.canvas_audio)
        self.canvas_player.setVideoSink(self.canvas_sink)
        self.canvas_player.setLoops(QMediaPlayer.Loops.Infinite)
        if os.path.isfile(self.canvas_path):
            self.canvas_player.setSource(QUrl.fromLocalFile(os.path.abspath(self.canvas_path)))
            if self.settings.get("canvas_enabled", True) and not self.settings.get("no_background", False):
                self.canvas_player.play()
        else:
            self.canvas_path = default_canvas
            if os.path.isfile(self.canvas_path):
                self.canvas_player.setSource(QUrl.fromLocalFile(os.path.abspath(self.canvas_path)))
                if self.settings.get("canvas_enabled", True) and not self.settings.get("no_background", False):
                    self.canvas_player.play()

        self.settings_open = False
        self.settings_progress = 0.0
        self._background_snapshot = None
        self.settings_category = "Background Studio"
        self.visualizer_phase = 0.0
        self.drag_setting = None
        self._settings_hitboxes = {}

        self.signals = Signals()
        self.signals.track.connect(self.on_track)
        self.signals.lyrics.connect(self.on_lyrics)
        self.signals.error.connect(self.on_error)
        self.signals.action.connect(self.do)
        self.signals.notice.connect(self.notify)
        self.make_tray()
        if sys.platform == "win32":
            threading.Thread(target=listen_hotkeys, daemon=True, args=(
                self.signals.action.emit, self.signals.notice.emit)).start()
        self.top_timer = QTimer(self, interval=2000)
        self.top_timer.timeout.connect(self.keep_on_top)
        self.top_timer.start()
        threading.Thread(target=self.poll, daemon=True).start()

        self.timer = QTimer(self, interval=16)
        self.timer.timeout.connect(self.animation_tick)
        self.settings_target = 0.0
        self.timer.start()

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
        self.canvas_frame = QImage()
        self.canvas_path = os.path.abspath(path)
        self.canvas_player.setSource(QUrl.fromLocalFile(self.canvas_path))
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
        if enabled:
            if self.canvas_player.playbackState() != QMediaPlayer.PlaybackState.PlayingState:
                self.canvas_player.play()
        else:
            self.canvas_player.pause()
        self.update()

    def animation_tick(self):
        target = self.settings_target
        if self.settings.get("animation_enabled", True):
            self.settings_progress += (target - self.settings_progress) * 0.24
            if abs(self.settings_progress-target) < 0.006:
                self.settings_progress = target
        else:
            self.settings_progress = target
        self.update()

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
        if self.pinned and self.isVisible() and sys.platform == "win32":
            import ctypes
            from ctypes import wintypes
            # HWND_TOPMOST, sin mover, sin cambiar tamaño y sin activar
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
                             ("Fondo transparente", "blur"),
                             ("Mostrar / ocultar", "hide"), ("Salir", "quit")):
            menu.addAction(text).triggered.connect(lambda _=False, a=action: self.do(a))
        self.tray.setContextMenu(menu)
        self.tray.setToolTip("Letras Spotify")
        self.tray.show()

    def on_error(self, text):
        self.message = text

    def on_track(self, track):
        if track is None:
            self.track, self.lines, self.cover, self.backdrop = None, [], None, None
            self.art_data = None
            self.message = "Abre Spotify y pon una canción"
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
            self.layout_key = None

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
        if self.mini:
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
        box = QRectF(18, 32, w - 36, h - 98)
        size = 21
        while size > 11 and QFontMetrics(self.font_px(size, QFont.Bold)).boundingRect(
                box.toRect(), Qt.TextWordWrap, current).height() > box.height():
            size -= 1
        p.setFont(self.font_px(size, QFont.Bold))
        p.setPen(Qt.white)
        p.drawText(box, Qt.AlignCenter | Qt.TextWordWrap, current)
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
        base = QColor("#0d0b14")
        base.setAlphaF(bg_alpha)
        p.fillRect(self.rect(), base)

        if not self.settings.get("no_background", False):
            # El Canvas es un vídeo fijo: no cambia al cambiar de canción.
            if self.settings.get("canvas_enabled", True) and not self.canvas_frame.isNull():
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
            shade.setColorAt(0, QColor(8, 6, 14, int(dark * bg_alpha)))
            shade.setColorAt(1, QColor(8, 6, 14, int(min(245, dark + 35) * bg_alpha)))
            p.fillRect(self.rect(), shade)
        # En modo sin fondo queda únicamente la base translúcida/oscura.

    # ── configuración integrada / visualizer ──
    def load_settings(self):
        try:
            with open(self.settings_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                self.settings.update({k: v for k, v in data.items() if k in self.settings})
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
            palette = {"Sakura": "#e879d5", "Midnight": "#9b8cff",
                       "Lavender": "#bd9cff", "Ocean": "#70cfe0"}
            self.accent = QColor(palette.get(value, "#e879d5"))
        if key == "canvas_enabled":
            self.update_canvas_playback()
        if key == "background_blur" and self.cover is not None:
            self.rebuild_backdrop()
        temporary_background_keys = {"background_blur", "darkening", "background_opacity"}
        if not (self.settings.get("no_background", False) and key in temporary_background_keys):
            self.save_settings()
        self.update()

    def paint_visualizer(self, p, w, t):
        if not self.settings.get("visualizer_enabled", True):
            return
        playing = bool(self.track and self.track.playing)
        speed = float(self.settings.get("visualizer_speed", 1.0))
        self.visualizer_phase += (0.035 * speed if playing else 0.006 * speed)
        color = QColor(self.settings.get("visualizer_color", "#e879d5"))
        height = int(self.settings.get("visualizer_height", 34))
        count = max(24, min(90, int((w - 210) / 9)))
        left, right = 184, w - 28
        if right <= left:
            return
        p.save()
        p.setPen(Qt.NoPen)
        style = self.settings.get("visualizer_style", "Spectrum")
        for i in range(count):
            x = left + (right-left) * i / max(1, count-1)
            wave = (math.sin(self.visualizer_phase + i*.43) +
                    .48*math.sin(self.visualizer_phase*.63 - i*.19) +
                    .22*math.cos(i*.77 + self.visualizer_phase*.31)) / 1.7
            amp = (0.12 + 0.88 * abs(wave)) if playing else 0.10 + 0.05*abs(wave)
            if style == "Waveform":
                bar_h = max(2, height * (.12 + .38 * (1 + wave)))
            elif style == "Particles":
                bar_h = 3 + (height*.55 if (i*7 + int(self.visualizer_phase*10)) % 11 == 0 else 0)
            elif style == "Minimal":
                bar_h = max(2, height*.18 + height*.22*amp)
            else:
                bar_h = max(2, height * amp)
            c = QColor(color)
            c.setAlpha(100 + int(130 * amp))
            p.setBrush(c)
            p.drawRoundedRect(QRectF(x, 43-bar_h, 3.2, bar_h), 1.6, 1.6)
        p.restore()

    def paint_settings_panel(self, p, w, h, progress):
        # Desplazamiento horizontal + fade; el panel ocupa el mismo QWidget.
        p.save()
        p.setOpacity(max(0.0, min(1.0, progress)))
        p.translate((1.0-progress)*34, 0)
        panel = QRectF(12, 151, w-24, h-163)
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
        elif cat == "Visualizer Studio":
            p.drawText(QPointF(34, 270), "Visualizer decorativo")
            self._draw_toggle_row(p, "Activar visualizer", "visualizer_enabled", 296)
            self._draw_setting_row(p, "Altura", "visualizer_height", 8, 58, 344, percent=False)
            self._draw_setting_row(p, "Velocidad", "visualizer_speed", .2, 2.5, 392, percent=False)
            p.setFont(self.font_px(11))
            p.setPen(QColor(255,255,255,180))
            p.drawText(QPointF(34, 450), "Estilo: " + str(self.settings.get("visualizer_style", "Spectrum")))
            self._settings_hitboxes["style"] = QRectF(34, 458, 250, 32)
            p.setPen(QColor(255,255,255,230))
            p.drawText(QRectF(34, 458, 250, 32), Qt.AlignCenter, "Spectrum  ·  Waveform  ·  Particles  ·  Minimal")
            self._settings_hitboxes["color"] = QRectF(w-190, 450, 145, 34)
            p.setPen(Qt.NoPen); p.setBrush(QColor(self.settings.get("visualizer_color", "#e879d5")))
            p.drawRoundedRect(self._settings_hitboxes["color"], 12, 12)
            p.setPen(QColor(35,20,35)); p.drawText(self._settings_hitboxes["color"], Qt.AlignCenter, "Color")
        elif cat == "Animation Studio":
            p.drawText(QPointF(34, 270), "Movimiento de la interfaz")
            self._draw_toggle_row(p, "Animaciones suaves", "animation_enabled", 300)
            p.setFont(self.font_px(11)); p.setPen(QColor(255,255,255,175))
            p.drawText(QRectF(34, 345, w-68, 55), Qt.TextWordWrap,
                       "Las transiciones del panel utilizan el temporizador de dibujo existente; no crean temporizadores adicionales.")
        else:
            p.drawText(QPointF(34, 270), "Apariencia")
            p.setFont(self.font_px(12)); p.setPen(QColor(255,255,255,185))
            p.drawText(QPointF(34, 310), "Tema actual: " + str(self.settings.get("appearance", "Sakura")))
            self._settings_hitboxes["theme"] = QRectF(34, 325, 180, 38)
            p.setPen(Qt.NoPen); p.setBrush(QColor(211,91,190,90)); p.drawRoundedRect(self._settings_hitboxes["theme"], 12, 12)
            p.setPen(Qt.white); p.drawText(self._settings_hitboxes["theme"], Qt.AlignCenter, "Cambiar tema")
            p.setPen(QColor(255,255,255,145)); p.drawText(QRectF(34, 390, w-68, 50), Qt.TextWordWrap,
                       "Las preferencias se guardan en la carpeta de datos de Lyrics y se aplican inmediatamente.")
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

        p.setFont(self.font_px(18))
        p.setPen(QColor(255, 255, 255, 130))
        p.drawText(QRectF(w - 70, 10, 28, 28), Qt.AlignCenter, "–")
        p.drawText(QRectF(w - 42, 10, 28, 28), Qt.AlignCenter, "✕")

    def line_layout(self, font, width):
        key = (id(self.lines), font.pixelSize(), int(width))
        if key != self.layout_key:
            metrics, y, out = QFontMetrics(font), 0, []
            for _, text in self.lines:
                height = metrics.boundingRect(0, 0, int(width), 10000,
                                              Qt.TextWordWrap, text or " ").height()
                out.append((y, height))
                y += height + font.pixelSize() * 0.75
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
            y, height = layout[max(active, 0)]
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
        for i, ((y, height), (_, text)) in enumerate(zip(layout, self.lines)):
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
            q.translate(margin, sy + height / 2)
            q.scale(scale, scale)
            box = QRectF(0, -height / 2, width, height)
            if i == active:  # resplandor del color de la portada
                glow = QColor(self.accent)
                glow.setAlpha(28)
                q.setPen(glow)
                for dx, dy in ((-2, 0), (2, 0), (0, -2), (0, 2), (-1, -1), (1, 1)):
                    q.drawText(box.translated(dx, dy), Qt.TextWordWrap, text)
            q.setPen(QColor(255, 255, 255, alpha))
            q.drawText(box, Qt.TextWordWrap, text)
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
                    elif name == "visualizer_enabled":
                        self.set_setting(name, not self.settings.get(name, True))
                    elif name == "animation_enabled":
                        self.set_setting(name, not self.settings.get(name, True))
                    elif name == "no_background":
                        self.toggle_no_background()
                    elif name == "canvas_enabled":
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
                    elif name in ("background_blur", "darkening", "background_opacity", "visualizer_height", "visualizer_speed"):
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
                  "visualizer_speed": (0.2, 2.5)}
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

    def closeEvent(self, e):
        self.tray.hide()
        self.canvas_player.stop()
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
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    try:
        reader = make_reader()
    except ImportError as e:
        sys.exit(f"Falta una librería de Windows ({e}). Revisa el comando pip de instalación.")
    window = LyricsWindow(reader)
    window.show()
    sys.exit(app.exec())