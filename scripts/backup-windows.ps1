<#
Database backup (pg_dump) to .\backups, optionally copied to a second location.
  .\scripts\backup-windows.ps1                       run a backup now
  .\scripts\backup-windows.ps1 -Register             also schedule it nightly at 02:00
  .\scripts\backup-windows.ps1 -SecondCopy "E:\LatitudeBackups"   copy to another drive / network share
Keeps the last 30 backups. A backup that stays on the same disk is not a real backup: set -SecondCopy.
#>
param([switch]$Register, [string]$SecondCopy = "", [string]$PgBin = "C:\Program Files\PostgreSQL\16\bin")
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$Pg = $PgBin
$envLine = (Get-Content "$Root\.env" | Where-Object { $_ -like "DATABASE_URL=*" }) -replace "^DATABASE_URL=", ""
if ($envLine -notmatch "^postgres://([^:]+):([^@]+)@([^:/]+):(\d+)/(.+)$") { throw "Cannot read DATABASE_URL from .env" }
$u, $p, $h, $port, $db = $Matches[1..5]

New-Item -ItemType Directory -Force "$Root\backups" | Out-Null
$file = "$Root\backups\latitude-{0:yyyyMMdd-HHmm}.dump" -f (Get-Date)
$env:PGPASSWORD = $p
& "$Pg\pg_dump.exe" -U $u -h $h -p $port -Fc -f $file $db
if ($LASTEXITCODE -ne 0) { Remove-Item Env:\PGPASSWORD; throw "pg_dump failed" }
Remove-Item Env:\PGPASSWORD
Write-Host "Backup written: $file"

if ($SecondCopy) {
    New-Item -ItemType Directory -Force $SecondCopy | Out-Null
    Copy-Item $file $SecondCopy
}
Get-ChildItem "$Root\backups\*.dump" | Sort-Object LastWriteTime -Descending | Select-Object -Skip 30 | Remove-Item

if ($Register) {
    $arg = "-NoProfile -ExecutionPolicy Bypass -File `"$PSScriptRoot\backup-windows.ps1`""
    if ($SecondCopy) { $arg += " -SecondCopy `"$SecondCopy`"" }
    $arg += " -PgBin `"$PgBin`""
    Unregister-ScheduledTask -TaskName "LatitudeOps-Backup" -Confirm:$false -ErrorAction SilentlyContinue
    Register-ScheduledTask -TaskName "LatitudeOps-Backup" -User "SYSTEM" -RunLevel Highest `
        -Action (New-ScheduledTaskAction -Execute "powershell.exe" -Argument $arg) `
        -Trigger (New-ScheduledTaskTrigger -Daily -At 2am) | Out-Null
    Write-Host "Scheduled nightly at 02:00 (task LatitudeOps-Backup)."
}
