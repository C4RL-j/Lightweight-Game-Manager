$ErrorActionPreference = "Stop"

.\.venv\Scripts\python -m PyInstaller "LightweightGameManager.spec" --noconfirm --clean

Write-Host ""
Write-Host "Build complete:"
Write-Host "dist\LightweightGameManager\LightweightGameManager.exe"
