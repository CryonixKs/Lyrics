$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

Write-Host "LYRICS LABS - WINDOWS BUILD" -ForegroundColor Magenta
if (-not (Get-Command py -ErrorAction SilentlyContinue)) {
    throw "No se encontró el lanzador de Python (py). Instala Python y vuelve a intentarlo."
}

Write-Host "[1/3] Instalando dependencias..." -ForegroundColor Cyan
py -m pip install -r requirements-labs.txt
Write-Host "[2/3] Comprobando sintaxis..." -ForegroundColor Cyan
py -m py_compile labs/app.py
Write-Host "[3/3] Compilando Lyrics Labs (ejecutable único)..." -ForegroundColor Cyan
py -m PyInstaller --noconfirm --clean --windowed --onefile `
    --name "Lyrics Labs" `
    --icon "Lyricsicon.ico" `
    --add-data "labs\web;web" `
    --collect-all webview `
    --collect-all clr_loader `
    --collect-all pythonnet `
    labs/app.py
Write-Host "Compilación terminada." -ForegroundColor Green
Write-Host "Ejecutable: dist\Lyrics Labs.exe" -ForegroundColor Green
Write-Host "Esta build es independiente de Lyrics Stable." -ForegroundColor Yellow
