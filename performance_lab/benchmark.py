"""Isolated A/B renderer benchmark for Lyrics. Does not import or modify Lyrics.py."""
from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path

from PySide6.QtCore import QTimer, QUrl
from PySide6.QtWidgets import QApplication

ROOT = Path(__file__).resolve().parent
WARMUP_SECONDS = 30
MEASURE_SECONDS = 60
DURATION_SECONDS = WARMUP_SECONDS + MEASURE_SECONDS
SAMPLE_MS = 5000


class Bench:
    def __init__(self, app: QApplication, engine: str):
        self.app = app
        self.engine = engine
        self.started = time.monotonic()
        self.last_sample = self.started
        self.samples = []
        self.frame_count = 0
        self.fps = 0.0
        self.process = None
        try:
            import psutil
            self.psutil = psutil
            self.process = psutil.Process(os.getpid())
            self.process.cpu_percent(None)
        except Exception:
            self.psutil = None

        if engine == "qml":
            from PySide6.QtQuick import QQuickView
            
            self.view = QQuickView()
            self.view.setResizeMode(QQuickView.ResizeMode.SizeRootObjectToView)
            self.view.setSource(QUrl.fromLocalFile(str(ROOT / "qml" / "Main.qml")))
            self.view.setWidth(960)
            self.view.setHeight(600)
            self.view.frameSwapped.connect(self._frame_swapped)
            self.root = self.view.rootObject()
        else:
            from PySide6.QtWebEngineWidgets import QWebEngineView
            self.view = QWebEngineView()
            self.view.resize(960, 600)
            self.view.load(QUrl.fromLocalFile(str(ROOT / "web" / "index.html")))
            self.root = None

        if engine == "qml":
    self.view.setTitle(f"Lyrics Rendering Lab — {engine.upper()}")
else:
    self.view.setWindowTitle(f"Lyrics Rendering Lab — {engine.upper()}")
        self.view.show()

        self.tick = QTimer()
        self.tick.setInterval(100)
        self.tick.timeout.connect(self.update_track)
        self.tick.start()

        self.sampler = QTimer()
        self.sampler.setInterval(SAMPLE_MS)
        self.sampler.timeout.connect(self.sample)
        self.sampler.start()

        QTimer.singleShot(1500, self.update_track)

    def _frame_swapped(self):
        self.frame_count += 1

    def update_track(self):
        elapsed = time.monotonic() - self.started
        position = elapsed % 214.0
        state = {
            "title": "No Scrubs",
            "artist": "TLC",
            "album": "FanMail",
            "position": position,
            "duration": 214.0,
            "playing": True,
        }
        if self.engine == "qml" and self.root:
            self.root.setProperty("trackTitle", state["title"])
            self.root.setProperty("trackArtist", state["artist"])
            self.root.setProperty("position", position)
            self.root.setProperty("duration", 214.0)
        elif self.engine == "web":
            js = (
                "window.setTrackState && window.setTrackState("
                + __import__("json").dumps(state)
                + ");"
            )
            self.view.page().runJavaScript(js)

    def sample(self):
        now = time.monotonic()
        interval = now - self.last_sample
        if self.engine == "qml":
            fps = self.frame_count / interval if interval > 0 else 0.0
            self.frame_count = 0
        else:
            self.view.page().runJavaScript(
                "window.__lyricsLabFps || 0",
                lambda value: self._finish_sample(now, value),
            )
            return
        self._finish_sample(now, fps)

    def _finish_sample(self, now, fps):
        cpu = float("nan")
        memory_mb = float("nan")
        if self.process and self.psutil:
            # Qt WebEngine spawns renderer/GPU subprocesses; include the full tree.
            processes = [self.process]
            try:
                processes.extend(self.process.children(recursive=True))
            except self.psutil.Error:
                pass
            cpu_values, rss_values = [], []
            for proc in processes:
                try:
                    cpu_values.append(proc.cpu_percent(None))
                    rss_values.append(proc.memory_info().rss)
                except self.psutil.Error:
                    continue
            if cpu_values:
                cpu = sum(cpu_values)
            if rss_values:
                memory_mb = sum(rss_values) / (1024 * 1024)
        elapsed = now - self.started
        row = (elapsed, float(fps or 0), cpu, memory_mb)
        if elapsed >= WARMUP_SECONDS:
            self.samples.append(row)
            label = "MEDICIÓN"
        else:
            label = "CALENTAMIENTO"
        print(
            f"[{label} {row[0]:6.1f}s] FPS: {row[1]:5.1f} | "
            f"CPU app + procesos hijos: {row[2]:5.1f}% | RAM RSS: {row[3]:7.1f} MB",
            flush=True,
        )
        if elapsed >= DURATION_SECONDS:
            self.shutdown()

    def shutdown(self):
        self.tick.stop()
        self.sampler.stop()
        if self.samples:
            fps_values = [x[1] for x in self.samples]
            cpu_values = [x[2] for x in self.samples]
            ram_values = [x[3] for x in self.samples]
            print("\n--- RESUMEN ---")
            print(f"Motor: {self.engine.upper()}")
            print(f"FPS promedio muestreado: {sum(fps_values)/len(fps_values):.1f}")
            print(f"CPU promedio del proceso: {sum(cpu_values)/len(cpu_values):.1f}%")
            print(f"RAM RSS promedio: {sum(ram_values)/len(ram_values):.1f} MB")
        self.app.quit()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--engine", choices=("qml", "web"), required=True)
    args = parser.parse_args()
    app = QApplication(sys.argv)
    bench = Bench(app, args.engine)
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
