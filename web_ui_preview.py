# =========================================================
# LYRICS REBIRTH
# 01. IMPORTACIONES
# =========================================================

import sys
from pathlib import Path

from PySide6.QtWidgets import QApplication, QMainWindow
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtCore import QUrl


# =========================================================
# 02. CONFIGURACIÓN
# =========================================================

BASE_DIR = Path(__file__).resolve().parent
HTML_FILE = BASE_DIR / "web_ui" / "index.html"


# =========================================================
# 03. APLICACIÓN
# =========================================================

app = QApplication(sys.argv)

window = QMainWindow()

window.setWindowTitle("Lyrics Rebirth - Preview")
window.resize(1200, 800)


# =========================================================
# 04. MOTOR WEB
# =========================================================

web_view = QWebEngineView()

web_view.load(QUrl.fromLocalFile(str(HTML_FILE)))

window.setCentralWidget(web_view)


# =========================================================
# 05. MOSTRAR VENTANA
# =========================================================

window.show()

sys.exit(app.exec())
