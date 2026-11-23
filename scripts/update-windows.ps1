<# Update Latitude Ops on the server after new code is pushed. Run in PowerShell as Administrator. #>
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

& "$PSScriptRoot\backup-windows.ps1"          # safety copy before changing anything
git pull --ff-only
& "$Root\.venv\Scripts\pip.exe" install -r requirements.txt
& "$Root\.venv\Scripts\python.exe" manage.py migrate --noinput
& "$Root\bin\tailwindcss.exe" -i static/src/app.css -o static/css/app.css --minify
& "$Root\.venv\Scripts\python.exe" manage.py collectstatic --noinput

Stop-ScheduledTask  -TaskName "LatitudeOps-App" -ErrorAction SilentlyContinue
Start-ScheduledTask -TaskName "LatitudeOps-App"
Write-Host "Updated. Check https://<your-domain>/health" -ForegroundColor Green
