"""Lyrics Labs: isolated Python backend and local web interface."""
import sys
from pathlib import Path
from typing import Any

try:
    import webview
except ImportError as exc:
    raise SystemExit("Falta pywebview. Instala requirements-labs.txt.") from exc

try:
    import psutil
except ImportError:
    psutil = None

APP_NAME = "Lyrics Labs"
APP_VERSION = "0.1.0"


def resource_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    return Path(__file__).resolve().parent


class LyricsLabsAPI:
    def get_app_info(self) -> dict[str, str]:
        return {"name": APP_NAME, "version": APP_VERSION, "channel": "experimental"}

    def get_system_stats(self) -> dict[str, Any]:
        if psutil is None:
            return {"available": False, "message": "psutil no está instalado."}
        memory = psutil.virtual_memory()
        return {
            "available": True,
            "cpu_percent": psutil.cpu_percent(interval=None),
            "ram_percent": memory.percent,
            "ram_used_gb": round(memory.used / (1024 ** 3), 1),
            "ram_total_gb": round(memory.total / (1024 ** 3), 1),
        }


def main() -> None:
    frontend = resource_dir() / "web" / "index.html"
    if not frontend.is_file():
        raise SystemExit("No se encontró la interfaz: " + str(frontend))
    webview.create_window(
        title=APP_NAME + " " + APP_VERSION + " — Experimental",
        url=frontend.as_uri(),
        js_api=LyricsLabsAPI(),
        width=1120, height=760, min_size=(820, 580),
        background_color="#101018", text_select=True,
    )
    webview.start(gui="edgechromium", debug=False)


if __name__ == "__main__":
    main()
