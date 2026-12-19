#!/usr/bin/env python3
"""
LyricsUpdater: reemplaza de forma segura una instalación PyInstaller onedir.
Se ejecuta como proceso separado para que Lyrics.exe pueda cerrarse antes
de sustituir sus archivos.
"""
import argparse
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path, PurePosixPath


def wait_for_process(pid, timeout=90):
    """Espera a que el proceso principal termine."""
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes
        SYNCHRONIZE = 0x00100000
        WAIT_OBJECT_0 = 0
        WAIT_TIMEOUT = 0x00000102
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel32.OpenProcess.restype = wintypes.HANDLE
        kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        kernel32.WaitForSingleObject.restype = wintypes.DWORD
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.CloseHandle.restype = wintypes.BOOL
        handle = kernel32.OpenProcess(SYNCHRONIZE, False, int(pid))
        if not handle:
            error = ctypes.get_last_error()
            if error == 87:  # ERROR_INVALID_PARAMETER: el proceso ya terminó.
                return
            raise ctypes.WinError(error)
        try:
            result = kernel32.WaitForSingleObject(handle, int(timeout * 1000))
            if result == WAIT_TIMEOUT:
                raise TimeoutError("Lyrics sigue abierto; no se pudo completar la actualización.")
            if result != WAIT_OBJECT_0:
                raise OSError("Windows no pudo esperar al cierre de Lyrics.")
        finally:
            kernel32.CloseHandle(handle)
    else:
        deadline = time.time() + timeout
        while time.time() < deadline:
            try:
                os.kill(int(pid), 0)
            except OSError:
                return
            time.sleep(0.25)
        raise TimeoutError("Lyrics sigue abierto; no se pudo completar la actualización.")


def validate_archive(zf, max_entries=100000, max_uncompressed=2 * 1024**3):
    """Reject unsafe ZIP paths and archives without a valid onedir installation."""
    infos = zf.infolist()
    if not infos or len(infos) > max_entries:
        raise ValueError("El ZIP está vacío o contiene demasiados archivos.")

    names = set()
    total_size = 0
    for info in infos:
        raw_name = info.filename
        if not raw_name or "\x00" in raw_name:
            raise ValueError("El ZIP contiene un nombre de archivo inválido.")
        normalized = raw_name.replace("\\", "/")
        path = PurePosixPath(normalized)
        if (path.is_absolute() or not path.parts or
                any(part in ("", ".", "..") for part in path.parts) or
                ":" in path.parts[0]):
            raise ValueError("El ZIP contiene una ruta no permitida.")
        mode = (info.external_attr >> 16) & 0xFFFF
        if stat.S_ISLNK(mode):
            raise ValueError("El ZIP contiene enlaces simbólicos no permitidos.")
        if normalized in names:
            raise ValueError("El ZIP contiene rutas duplicadas.")
        names.add(normalized)
        if not info.is_dir():
            total_size += info.file_size
            if info.file_size < 0 or total_size > max_uncompressed:
                raise ValueError("El ZIP supera el tamaño de instalación permitido.")

    root_valid = "Lyrics.exe" in names and any(
        name.startswith("_internal/") and not name.endswith("/")
        for name in names
    )
    nested_valid = any(
        name.count("/") == 1 and name.endswith("/Lyrics.exe") and
        any(other.startswith(name.rsplit("/", 1)[0] + "/_internal/")
            and not other.endswith("/") for other in names)
        for name in names
    )
    if not (root_valid or nested_valid):
        raise ValueError("El ZIP no contiene Lyrics.exe y la carpeta _internal.")
    return True


def find_payload(extract_dir):
    """Acepta ZIP con los archivos directamente o dentro de una carpeta Lyrics/."""
    root = Path(extract_dir)
    if (root / "Lyrics.exe").is_file() and (root / "_internal").is_dir():
        return root
    candidates = [p for p in root.iterdir() if p.is_dir()]
    for candidate in candidates:
        if (candidate / "Lyrics.exe").is_file() and (candidate / "_internal").is_dir():
            return candidate
    raise ValueError("El ZIP no contiene Lyrics.exe y la carpeta _internal.")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--pid", required=True, type=int)
    parser.add_argument("--install-dir", required=True)
    parser.add_argument("--archive", required=True)
    parser.add_argument("--exe", required=True)
    args = parser.parse_args()

    install_dir = Path(args.install_dir).resolve()
    archive = Path(args.archive).resolve()
    old_exe = Path(args.exe).resolve()
    if not archive.is_file():
        raise FileNotFoundError(f"No se encontró el ZIP: {archive}")
    if not install_dir.is_dir() or old_exe.parent != install_dir or old_exe.name.lower() != "lyrics.exe":
        raise ValueError("La carpeta de instalación o la ruta de Lyrics.exe no son válidas.")
    if not old_exe.is_file():
        raise FileNotFoundError(f"No se encontró la aplicación instalada: {old_exe}")

    wait_for_process(args.pid)

    work_root = Path(tempfile.mkdtemp(prefix="LyricsUpdater_"))
    extracted = work_root / "extracted"
    staged = work_root / "new_install"
    # La instalación puede estar en otra unidad (por ejemplo E:) mientras
    # que %TEMP% está en C:. La sustitución final debe prepararse en la
    # misma unidad que install_dir para que os.replace no cruce volúmenes.
    install_stage = install_dir.with_name(install_dir.name + "_new_install")
    backup = install_dir.with_name(install_dir.name + "_backup")
    try:
        extracted.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(archive, "r") as zf:
            validate_archive(zf)
            zf.extractall(extracted)

        payload = find_payload(extracted)
        shutil.copytree(payload, staged)

        # Si el usuario guardó su Canvas personalizado dentro de la carpeta
        # de instalación, conservarlo en la misma ruta relativa.
        appdata = os.environ.get("APPDATA")
        if appdata:
            settings_file = Path(appdata) / "Lyrics" / "settings.json"
            try:
                import json
                settings = json.loads(settings_file.read_text(encoding="utf-8"))
                canvas_value = settings.get("canvas_video_path", "")
                if canvas_value:
                    canvas_file = Path(canvas_value).resolve()
                    try:
                        relative_canvas = canvas_file.relative_to(install_dir)
                    except ValueError:
                        relative_canvas = None
                    if relative_canvas and canvas_file.is_file():
                        destination = staged / relative_canvas
                        destination.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(canvas_file, destination)
            except (OSError, ValueError, TypeError):
                pass

        # Copiar el payload preparado desde %TEMP% a un staging junto a
        # la instalación. Esta copia funciona incluso si TEMP y Lyrics
        # están en unidades diferentes; ambos os.replace siguientes quedan
        # dentro de la unidad de instalación.
        if install_stage.exists():
            shutil.rmtree(install_stage)
        shutil.copytree(staged, install_stage)

        if backup.exists():
            shutil.rmtree(backup)
        os.replace(install_dir, backup)
        try:
            os.replace(install_stage, install_dir)
        except Exception:
            os.replace(backup, install_dir)
            raise

        new_exe = install_dir / "Lyrics.exe"
        if not new_exe.is_file():
            # Revertir si el ZIP no dejó la aplicación en su lugar.
            shutil.rmtree(install_dir, ignore_errors=True)
            os.replace(backup, install_dir)
            raise FileNotFoundError("No apareció Lyrics.exe después de extraer la actualización.")

        try:
            subprocess.Popen([str(new_exe)], cwd=str(install_dir))
        except OSError:
            shutil.rmtree(install_dir, ignore_errors=True)
            os.replace(backup, install_dir)
            raise
        # La copia de seguridad se conserva para permitir recuperación manual.
        print(f"Lyrics actualizado. Copia anterior: {backup}")
    finally:
        shutil.rmtree(install_stage, ignore_errors=True)
        shutil.rmtree(work_root, ignore_errors=True)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"No se pudo actualizar Lyrics: {exc}", file=sys.stderr)
        input("Presiona Enter para cerrar...")
        raise
