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
APP_VERSION = "0.1.2"


def resource_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    return Path(__file__).resolve().parent


class LyricsLabsAPI:
    def __init__(self) -> None:
        self._process = psutil.Process() if psutil is not None else None
        self._sample_count = 0
        # Prime both non-blocking CPU counters; the first returned sample is then meaningful.
        if psutil is not None:
            psutil.cpu_percent(interval=None)
            self._process.cpu_percent(interval=None)

    def get_app_info(self) -> dict[str, str]:
        return {"name": APP_NAME, "version": APP_VERSION, "channel": "experimental"}

    def get_system_stats(self) -> dict[str, Any]:
        if psutil is None or self._process is None:
            return {"available": False, "message": "psutil no está instalado."}
        try:
            memory = psutil.virtual_memory()
            process_memory = self._process.memory_info()
            system_cpu = psutil.cpu_percent(interval=None)
            # Normalize process CPU to total system capacity (0-100), not one core.
            process_cpu = self._process.cpu_percent(interval=None) / max(psutil.cpu_count() or 1, 1)
            self._sample_count += 1
            return {
                "available": True,
                "sample_ready": self._sample_count >= 1,
                "cpu_system_percent": round(system_cpu, 1),
                "cpu_process_percent": round(process_cpu, 1),
                "ram_system_percent": round(memory.percent, 1),
                "ram_system_used_gb": round(memory.used / (1024 ** 3), 2),
                "ram_system_total_gb": round(memory.total / (1024 ** 3), 2),
                "ram_process_mb": round(process_memory.rss / (1024 ** 2), 1),
                "ram_process_percent": round(self._process.memory_percent(), 2),
            }
        except (psutil.Error, OSError) as exc:
            return {"available": False, "message": f"No se pudieron leer las métricas: {exc}"}


def main() -> None:
    frontend = resource_dir() / "web" / "index.html"
    if not frontend.is_file():
        raise SystemExit("No se encontró la interfaz: " + str(frontend))
    webview.create_window(
        title=APP_NAME + " " + APP_VERSION + " — Experimental",
        url=frontend.as_uri(),
        js_api=LyricsLabsAPI(),
        width=1120, height=820, min_size=(820, 640),
        background_color="#101018", text_select=True,
    )
    webview.start(gui="edgechromium", debug=False)


if __name__ == "__main__":
    main()
