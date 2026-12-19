"""Experimental native video + aligned transparent overlay probe.

Run from the repository root:
    python tools/native_video_probe.py [path/to/video.mp4]

The video and overlay are separate top-level windows. Both use the same
rounded geometry/mask so their visible edges should align.
"""
from __future__ import annotations

import os
import sys

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QRegion
from PySide6.QtWidgets import QApplication, QFileDialog, QWidget
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtMultimediaWidgets import QVideoWidget

CORNER_RADIUS = 24


def rounded_region(width: int, height: int) -> QRegion:
    path = QPainterPath()
    path.addRoundedRect(0, 0, max(0, width), max(0, height),
                        CORNER_RADIUS, CORNER_RADIUS)
    return QRegion(path.toFillPolygon().toPolygon())


class OverlayWindow(QWidget):
    def __init__(self) -> None:
        flags = (
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.WindowTransparentForInput
        )
        super().__init__(None, flags)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)

    def resizeEvent(self, event) -> None:
        self.setMask(rounded_region(self.width(), self.height()))
        super().resizeEvent(event)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        bounds = self.rect().adjusted(1, 1, -1, -1)
        painter.setPen(QPen(QColor(255, 255, 255, 155), 2))
        painter.setBrush(QColor(15, 10, 25, 48))
        painter.drawRoundedRect(bounds, CORNER_RADIUS, CORNER_RADIUS)

        painter.setPen(QColor(255, 255, 255, 255))
        painter.setFont(QFont("Segoe UI", 23, QFont.Weight.Bold))
        painter.drawText(
            self.rect().adjusted(28, 70, -28, -70),
            Qt.AlignmentFlag.AlignCenter,
            "Lyrics · Native Video",
        )
        painter.setPen(QColor(255, 255, 255, 220))
        painter.setFont(QFont("Segoe UI", 11))
        painter.drawText(
            self.rect().adjusted(28, 0, -28, -30),
            Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignBottom,
            "Bordes sincronizados · ESC para salir",
        )


class ProbeWindow(QWidget):
    def __init__(self, video_path: str) -> None:
        super().__init__()
        self.setWindowTitle("Lyrics · Native Video Probe")
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Window)
        self.resize(520, 760)
        self.move(250, 100)

        self.video = QVideoWidget(self)
        self.video.setGeometry(self.rect())

        self.overlay = OverlayWindow()
        self.overlay.setGeometry(self.geometry())

        self.audio = QAudioOutput(self)
        self.audio.setVolume(0.0)
        self.player = QMediaPlayer(self)
        self.player.setAudioOutput(self.audio)
        self.player.setVideoOutput(self.video)
        self.player.setLoops(QMediaPlayer.Loops.Infinite)
        self.player.setSource(QUrl.fromLocalFile(os.path.abspath(video_path)))
        self.player.errorOccurred.connect(self._show_error)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._sync_overlay()
        self.overlay.show()
        self.overlay.raise_()
        self.player.play()

    def moveEvent(self, event) -> None:
        super().moveEvent(event)
        self._sync_overlay()

    def resizeEvent(self, event) -> None:
        self.video.setGeometry(self.rect())
        self.setMask(rounded_region(self.width(), self.height()))
        super().resizeEvent(event)
        self._sync_overlay()

    def _sync_overlay(self) -> None:
        if hasattr(self, "overlay"):
            # Both windows are frameless, so geometry is the same screen rect.
            self.overlay.setGeometry(self.geometry())
            self.overlay.setMask(rounded_region(self.width(), self.height()))
            if self.overlay.isVisible():
                self.overlay.raise_()

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.close()
            return
        super().keyPressEvent(event)

    def closeEvent(self, event) -> None:
        self.player.stop()
        self.overlay.close()
        super().closeEvent(event)

    def _show_error(self, _error, message: str) -> None:
        print(f"QMediaPlayer error: {message}", file=sys.stderr)


def main() -> int:
    app = QApplication(sys.argv)
    video_path = sys.argv[1] if len(sys.argv) > 1 else ""
    if not video_path:
        video_path, _ = QFileDialog.getOpenFileName(
            None, "Choose a test video", "",
            "Video files (*.mp4 *.mkv *.mov *.avi *.webm);;All files (*.*)",
        )
    if not video_path:
        return 0
    window = ProbeWindow(video_path)
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
