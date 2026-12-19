$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

Write-Host "LYRICS LABS 0.1.2 - WINDOWS BUILD" -ForegroundColor Magenta
if (-not (Get-Command py -ErrorAction SilentlyContinue)) {
    throw "No se encontró el lanzador de Python (py). Instala Python y vuelve a intentarlo."
}

Write-Host "[1/5] Instalando dependencias fijadas..." -ForegroundColor Cyan
py -m pip install --upgrade pip
py -m pip install --force-reinstall -r requirements-labs.txt
Write-Host "[2/5] Verificando Python.NET..." -ForegroundColor Cyan
py -c "import clr; print('Python.NET cargado correctamente')"
Write-Host "[3/5] Ejecutando pruebas..." -ForegroundColor Cyan
py -m compileall -q labs
py -m unittest labs.test_labs -v
Write-Host "[4/5] Compilando Lyrics Labs (un solo EXE)..." -ForegroundColor Cyan
if (Test-Path "dist") { Remove-Item "dist" -Recurse -Force }
if (Test-Path "build") { Remove-Item "build" -Recurse -Force }
py -m PyInstaller --noconfirm --clean --windowed --onefile `
    --name "Lyrics Labs" `
    --icon "Lyricsicon.ico" `
    --add-data "labs\web;web" `
    --hidden-import clr `
    --collect-all webview `
    --collect-all clr_loader `
    --collect-all pythonnet `
    labs/app.py
if (-not (Test-Path "dist\Lyrics Labs.exe")) { throw "No se generó dist\Lyrics Labs.exe" }
if (Test-Path "dist\_internal") { throw "La compilación no es onefile: se encontró dist\_internal" }
Write-Host "[5/5] Compilación terminada." -ForegroundColor Green
Write-Host "Ejecutable: dist\Lyrics Labs.exe" -ForegroundColor Green
Write-Host "Esta build es independiente de Lyrics Stable." -ForegroundColor Yellow
