<#
Latitude Ops - install on a Windows server (no Docker).
Run once, in PowerShell as Administrator, from the project folder (the folder that holds manage.py):

    Set-ExecutionPolicy -Scope Process Bypass
    .\scripts\install-windows.ps1 -Domain ops.example.co.zm

Safe to run again: it skips anything already done and never overwrites .env.
Needs Windows 10/11 or Windows Server 2022+ with winget (App Installer) and internet access.
#>
param(
    [Parameter(Mandatory = $true)][string]$Domain,      # public name tablets will use, e.g. ops.example.co.zm
    [string]$DbPassword = "",                           # leave empty to generate one
    [int]$AppPort = 8000
)
$ErrorActionPreference = "Stop"

function Step($m) { Write-Host "`n== $m" -ForegroundColor Cyan }
function Have($cmd) { [bool](Get-Command $cmd -ErrorAction SilentlyContinue) }
function Refresh-Path {
    $env:Path = [Environment]::GetEnvironmentVariable("Path", "Machine") + ";" + [Environment]::GetEnvironmentVariable("Path", "User")
}
function Winget-Install($id) {
    winget install --id $id -e --silent --accept-package-agreements --accept-source-agreements
    if ($LASTEXITCODE -ne 0 -and $LASTEXITCODE -ne -1978335189) { throw "winget could not install $id (exit $LASTEXITCODE)" }
}

# ---- 0. checks
if (-not ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    throw "Run PowerShell as Administrator."
}
if (-not (Have winget)) { throw "winget is missing. Install 'App Installer' from the Microsoft Store (or Microsoft's winget page), then run this again." }
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root
if (-not (Test-Path "$Root\manage.py")) { throw "manage.py not found in $Root. Run this from the project folder." }
New-Item -ItemType Directory -Force "$Root\logs", "$Root\backups", "$Root\bin" | Out-Null

# ---- 1. software
Step "Installing Python 3.15, PostgreSQL 16, Caddy, Git, MSYS2 (for PDF libraries)"
if (-not (Have py))    { Winget-Install "Python.Python.3.15" }
if (-not (Test-Path "C:\Program Files\PostgreSQL\16\bin\psql.exe")) { Winget-Install "PostgreSQL.PostgreSQL.16" }
if (-not (Have caddy)) { Winget-Install "CaddyServer.Caddy" }
if (-not (Have git))   { Winget-Install "Git.Git" }              # update-windows.ps1 runs 'git pull'
if (-not (Test-Path "C:\msys64\usr\bin\bash.exe")) { Winget-Install "MSYS2.MSYS2" }
Refresh-Path
$Pg = "C:\Program Files\PostgreSQL\16\bin"
if (-not (Test-Path "$Pg\psql.exe")) { throw "PostgreSQL 16 not found at $Pg. If the installer asked for a postgres password, re-run it or install PostgreSQL 16 by hand, then run this script again." }

Step "Installing Pango (needed by WeasyPrint for PDFs)"
& C:\msys64\usr\bin\bash.exe -lc "pacman -Sy --noconfirm mingw-w64-x86_64-pango"
if ($LASTEXITCODE -ne 0) { throw "Could not install Pango through MSYS2." }

# ---- 2. python environment
Step "Python environment"
if (-not (Test-Path "$Root\.venv\Scripts\python.exe")) { py -3.15 -m venv "$Root\.venv" }
& "$Root\.venv\Scripts\python.exe" -m pip install --upgrade pip
& "$Root\.venv\Scripts\pip.exe" install -r "$Root\requirements.txt"
if ($LASTEXITCODE -ne 0) { throw "pip install failed." }

# ---- 3. tailwind (standalone exe)
Step "Tailwind CLI"
$TailwindVersion = "v4.3.5"    # pinned: a new major version could change how the CSS builds
$HaveTailwind = (Test-Path "$Root\bin\tailwindcss.exe") -and ((& "$Root\bin\tailwindcss.exe" --help 2>&1 | Out-String) -match [regex]::Escape("tailwindcss $TailwindVersion"))
if (-not $HaveTailwind) {
    Invoke-WebRequest "https://github.com/tailwindlabs/tailwindcss/releases/download/$TailwindVersion/tailwindcss-windows-x64.exe" -OutFile "$Root\bin\tailwindcss.exe"
}

# ---- 4. database
Step "Database"
if (-not $DbPassword) { $DbPassword = -join ((48..57) + (65..90) + (97..122) | Get-Random -Count 24 | ForEach-Object { [char]$_ }) }
if (-not (Test-Path "$Root\.env")) {
    $secret = -join ((48..57) + (65..90) + (97..122) | Get-Random -Count 60 | ForEach-Object { [char]$_ })
    @"
DJANGO_SECRET_KEY=$secret
DJANGO_DEBUG=0
DATABASE_URL=postgres://latitude:$DbPassword@localhost:5432/latitude
ALLOWED_HOSTS=$Domain,localhost,127.0.0.1
CSRF_TRUSTED_ORIGINS=https://$Domain
WEASYPRINT_DLL_DIRECTORIES=C:\msys64\mingw64\bin
"@ | Set-Content -Encoding ASCII "$Root\.env"
    Write-Host "Wrote .env (keep this file private; it is not in git)."
    $PgAdminPw = Read-Host "Enter the 'postgres' superuser password you chose when PostgreSQL was installed" -AsSecureString
    $env:PGPASSWORD = [Runtime.InteropServices.Marshal]::PtrToStringAuto([Runtime.InteropServices.Marshal]::SecureStringToBSTR($PgAdminPw))
    & "$Pg\psql.exe" -U postgres -h localhost -c "CREATE ROLE latitude LOGIN PASSWORD '$DbPassword';"
    & "$Pg\psql.exe" -U postgres -h localhost -c "CREATE DATABASE latitude OWNER latitude;"
    Remove-Item Env:\PGPASSWORD
} else {
    Write-Host ".env already exists - leaving it and the database as they are."
}

# ---- 5. app build
Step "Migrate, build CSS, collect static files"
& "$Root\.venv\Scripts\python.exe" manage.py migrate --noinput
& "$Root\bin\tailwindcss.exe" -i static/src/app.css -o static/css/app.css --minify
& "$Root\.venv\Scripts\python.exe" manage.py collectstatic --noinput
Write-Host "Create the first admin account:" -ForegroundColor Yellow
& "$Root\.venv\Scripts\python.exe" manage.py createsuperuser

# ---- 6. Caddy (HTTPS) + start-up tasks
Step "Caddy and start-up tasks"
$CaddyExe = (Get-Command caddy).Source
@"
$Domain {
    encode gzip
    reverse_proxy 127.0.0.1:$AppPort
}
"@ | Set-Content -Encoding ASCII "$Root\Caddyfile"

function Register-AppTask($name, $exe, $arguments) {
    Unregister-ScheduledTask -TaskName $name -Confirm:$false -ErrorAction SilentlyContinue
    $action   = New-ScheduledTaskAction -Execute $exe -Argument $arguments -WorkingDirectory $Root
    $trigger  = New-ScheduledTaskTrigger -AtStartup
    $settings = New-ScheduledTaskSettingsSet -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) `
                -ExecutionTimeLimit ([TimeSpan]::Zero) -StartWhenAvailable -AllowStartIfOnBatteries
    Register-ScheduledTask -TaskName $name -Action $action -Trigger $trigger -Settings $settings -User "SYSTEM" -RunLevel Highest | Out-Null
}
Register-AppTask "LatitudeOps-App"   "$Root\.venv\Scripts\waitress-serve.exe" "--listen=127.0.0.1:$AppPort --trusted-proxy=127.0.0.1 --trusted-proxy-headers=x-forwarded-proto config.wsgi:application"
Register-AppTask "LatitudeOps-Caddy" $CaddyExe "run --config `"$Root\Caddyfile`" --adapter caddyfile"

Step "Firewall (HTTPS in; the app port stays local)"
New-NetFirewallRule -DisplayName "Latitude Ops HTTP/HTTPS" -Direction Inbound -Protocol TCP -LocalPort 80,443 -Action Allow -ErrorAction SilentlyContinue | Out-Null

Start-ScheduledTask -TaskName "LatitudeOps-App"
Start-ScheduledTask -TaskName "LatitudeOps-Caddy"

Step "Nightly backup"
& "$PSScriptRoot\backup-windows.ps1" -Register

Write-Host "`nDone. Open https://$Domain from a tablet. Point the domain's DNS A record at this server first." -ForegroundColor Green
Write-Host "To update later: .\scripts\update-windows.ps1"
