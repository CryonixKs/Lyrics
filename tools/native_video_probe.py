"""Experimental native video rendering probe for Lyrics.

Run:
    python tools/native_video_probe.py [path/to/video.mp4]

This is deliberately isolated from Lyrics.py. It tests whether QVideoWidget can
render a local video behind a transparent QWidget overlay on Windows/Qt.
"""
from __future__ import annotations

import os
import sys

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QApplication, QFileDialog, QWidget
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtMultimediaWidgets import QVideoWidget


class Overlay(QWidget):
    """Transparent sibling overlay used to validate native video composition."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        # QVideoWidget may use a native video surface; request Qt to keep this
        # translucent overlay above sibling widgets/video surfaces.
        self.setAttribute(Qt.WidgetAttribute.WA_AlwaysStackOnTop, True)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(QColor(255, 255, 255, 90), 1))
        painter.setBrush(QColor(15, 10, 25, 115))
        painter.drawRoundedRect(self.rect().adjusted(14, 14, -14, -14), 24, 24)

        painter.setPen(QColor(255, 255, 255, 245))
        title_font = QFont("Segoe UI", 23, QFont.Weight.Bold)
        painter.setFont(title_font)
        painter.drawText(self.rect().adjusted(28, 70, -28, -70),
                         Qt.AlignmentFlag.AlignCenter,
                         "Lyrics · Native Video")

        painter.setPen(QColor(255, 255, 255, 190))
        painter.setFont(QFont("Segoe UI", 11))
        painter.drawText(self.rect().adjusted(28, 0, -28, -30),
                         Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignBottom,
                         "Overlay QWidget sobre QVideoWidget · ESC para salir")


class ProbeWindow(QWidget):
    def __init__(self, video_path: str) -> None:
        super().__init__()
        self.setWindowTitle("Lyrics · Native Video Probe")
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Window)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.resize(520, 760)

        self.video = QVideoWidget(self)
        self.video.setGeometry(self.rect())
        self.video.lower()

        self.overlay = Overlay(self)
        self.overlay.setGeometry(self.rect())
        self.overlay.raise_()

        self.audio = QAudioOutput(self)
        self.audio.setVolume(0.0)
        self.player = QMediaPlayer(self)
        self.player.setAudioOutput(self.audio)
        self.player.setVideoOutput(self.video)
        self.player.setLoops(QMediaPlayer.Loops.Infinite)
        self.player.setSource(QUrl.fromLocalFile(os.path.abspath(video_path)))
        self.player.errorOccurred.connect(self._show_error)
        self.player.play()

    def resizeEvent(self, event) -> None:
        self.video.setGeometry(self.rect())
        self.overlay.setGeometry(self.rect())
        super().resizeEvent(event)

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.close()
            return
        super().keyPressEvent(event)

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
