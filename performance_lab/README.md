# Lyrics — Rendering Benchmark Lab

A/B prototype to compare two UI renderers without changing the production app.

- **QML:** Qt Quick scene graph + PySide6.
- **Web:** Qt WebEngine + HTML/CSS/JavaScript.
- Both use the same 960×600 window, mock track, lyric content, progress updates and visual effects.
- Python remains the controller and updates track state in both modes.

## Setup (Windows)

Use the same Python environment and machine for both tests:

```powershell
py -m pip install PySide6 PySide6-Addons psutil
```

Qt WebEngine must be available in the PySide6 installation for the Web mode.

## Run

```powershell
py performance_lab/benchmark.py --engine qml
py performance_lab/benchmark.py --engine web
```

Let each renderer warm up for 30 seconds, then observe it for at least 60 seconds.
Keep window size, power mode, display refresh rate and background apps the same.
Repeat each run three times, alternating QML/Web order.

The terminal reports process CPU, resident memory (RSS), and observed frame rate.
These are prototype measurements, not a guarantee of performance on every PC.
Do not compare a cold first launch against a warmed-up second launch.

## Scope

This is an isolated experiment. It does not replace `Lyrics.py`, change Spotify integration,
or modify the stable release. The mock animation intentionally avoids video playback so
we can first compare UI rendering without Canvas/video decoding confounding the result.
