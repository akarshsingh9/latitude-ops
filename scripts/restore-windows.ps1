<#
Restore a pg_dump backup (from backup-windows.ps1) into a NEW database, check it, and optionally switch the app to it.
  .\scripts\restore-windows.ps1                                  newest .\backups\*.dump into latitude_restore_<stamp>
  .\scripts\restore-windows.ps1 -File .\backups\latitude-20261124-0200.dump
  .\scripts\restore-windows.ps1 -Replace                         also make the restored database the live one
Nothing is ever dropped. With -Replace the live database is renamed to <db>_before_restore_<stamp> and kept.
-AdminUser needs CREATEDB (default postgres; its password is asked for unless it is the .env user).
Switch by hand: stop task LatitudeOps-App, then in psql (as -AdminUser, connected to the postgres database)
  ALTER DATABASE latitude RENAME TO latitude_before_restore_<stamp>;  ALTER DATABASE <restored> RENAME TO latitude;
and start the task again.
#>
param(
    [string]$File = "",
    [string]$PgBin = "C:\Program Files\PostgreSQL\16\bin",
    [string]$Database = "",
    [string]$AdminUser = "postgres",
    [switch]$Replace
)
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$envLine = (Get-Content "$Root\.env" | Where-Object { $_ -like "DATABASE_URL=*" }) -replace "^DATABASE_URL=", ""
if ($envLine -notmatch "^postgres://([^:]+):([^@]+)@([^:/]+):(\d+)/(.+)$") { throw "Cannot read DATABASE_URL from .env" }
$u, $p, $h, $port, $db = $Matches[1..5]
$stamp = "{0:yyyyMMdd_HHmm}" -f (Get-Date)

if (-not $File) {
    $newest = Get-ChildItem "$Root\backups\*.dump" -ErrorAction SilentlyContinue | Sort-Object LastWriteTime -Descending | Select-Object -First 1
    if (-not $newest) { throw "No backups found in $Root\backups. Pass -File." }
    $File = $newest.FullName
}
if (-not (Test-Path $File)) { throw "Backup file not found: $File" }
$File = (Resolve-Path $File).Path
if (-not $Database) { $Database = "${db}_restore_$stamp" }
if ($Database -notmatch "^[a-z_][a-z0-9_]*$") { throw "Database name must be lower-case letters, digits and _ : $Database" }
if (-not (Test-Path "$PgBin\pg_restore.exe")) { throw "pg_restore.exe not found in $PgBin. Pass -PgBin." }

if ($AdminUser -eq $u) {
    $adminPw = $p
} else {
    $sec = Read-Host "Password for PostgreSQL user '$AdminUser'" -AsSecureString
    $adminPw = [Runtime.InteropServices.Marshal]::PtrToStringAuto([Runtime.InteropServices.Marshal]::SecureStringToBSTR($sec))
}

function Invoke-Sql([string]$Sql, [string]$OnDb = "postgres") {
    $out = & "$PgBin\psql.exe" -U $AdminUser -h $h -p $port -d $OnDb -X -q -t -A -v ON_ERROR_STOP=1 -c $Sql
    if ($LASTEXITCODE -ne 0) { throw "psql failed: $Sql" }
    return $out
}

$env:PGPASSWORD = $adminPw
try {
    Write-Host "Backup:   $File"
    Write-Host "Database: $Database (owner $u)"
    if (Invoke-Sql "SELECT 1 FROM pg_database WHERE datname = '$Database'") { throw "Database $Database already exists. Pick another -Database." }

    Invoke-Sql "CREATE DATABASE $Database OWNER $u;" | Out-Null
    & "$PgBin\pg_restore.exe" -U $AdminUser -h $h -p $port -d $Database --no-owner --role=$u --exit-on-error $File
    if ($LASTEXITCODE -ne 0) { throw "pg_restore failed. $Database is left as it is for inspection (nothing was switched)." }

    # ---- checks
    $counts = Invoke-Sql @"
SELECT 'trips', count(*) FROM trips_trip
UNION ALL SELECT 'sign-offs', count(*) FROM signoffs_signoff
UNION ALL SELECT 'vouchers', count(*) FROM pettycash_voucher;
"@ $Database
    Write-Host "`nRow counts in ${Database}:"
    $counts | ForEach-Object { $n, $c = $_ -split "\|"; Write-Host ("  {0,-10} {1}" -f $n, $c) }

    $triggers = Invoke-Sql @"
SELECT c.relname FROM pg_trigger t JOIN pg_class c ON c.oid = t.tgrelid
WHERE t.tgname = c.relname || '_insert_only' AND t.tgenabled <> 'D'
  AND c.relname IN ('signoffs_signoff', 'signoffs_signoffcancellation', 'signoffs_formversion');
"@ $Database
    foreach ($t in "signoffs_signoff", "signoffs_signoffcancellation", "signoffs_formversion") {
        if ($triggers -notcontains $t) { throw "Insert-only trigger missing on $t in $Database. Do not use this database." }
    }
    Write-Host "Insert-only triggers present on the sign-off tables."

    $saved = $env:DATABASE_URL
    $env:DATABASE_URL = "postgres://${u}:${p}@${h}:${port}/$Database"
    try {
        & "$Root\.venv\Scripts\python.exe" "$Root\manage.py" migrate --check
        $migrateOk = ($LASTEXITCODE -eq 0)
        if (-not $migrateOk) {
            Write-Host "`nMigrations in this code that $Database does not have:"
            & "$Root\.venv\Scripts\python.exe" "$Root\manage.py" showmigrations --plan | Select-String "\[ \]" | ForEach-Object { Write-Host "  $_" }
        }
    } finally {
        if ($null -eq $saved) { Remove-Item Env:\DATABASE_URL } else { $env:DATABASE_URL = $saved }
    }
    if (-not $migrateOk) {
        Write-Host "If the backup is just older than this code, apply them to $Database, then switch by hand (see the top of this script):"
        Write-Host "  `$env:DATABASE_URL = `"postgres://${u}:<password>@${h}:${port}/$Database`"; .venv\Scripts\python manage.py migrate; Remove-Item Env:\DATABASE_URL"
        throw "migrate --check failed for $Database. Nothing was switched."
    }
    Write-Host "Migrations match the code."

    # ---- switch
    if (-not $Replace) {
        Write-Host "`nRestored into $Database. The live database ($db) is unchanged."
        Write-Host "To make it live:  .\scripts\restore-windows.ps1 -File `"$File`" -Replace"
        Write-Host "  (or by hand: stop task LatitudeOps-App, ALTER DATABASE $db RENAME TO ${db}_before_restore_$stamp;"
        Write-Host "   ALTER DATABASE $Database RENAME TO $db; start the task)"
        return
    }
    $old = "${db}_before_restore_$stamp"
    Write-Host "`nSwitching: $db -> $old, $Database -> $db"
    Stop-ScheduledTask -TaskName "LatitudeOps-App" -ErrorAction SilentlyContinue
    try {
        Invoke-Sql "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = '$db' AND pid <> pg_backend_pid();" | Out-Null
        Invoke-Sql "ALTER DATABASE $db RENAME TO $old;" | Out-Null
        try { Invoke-Sql "ALTER DATABASE $Database RENAME TO $db;" | Out-Null }
        catch { Invoke-Sql "ALTER DATABASE $old RENAME TO $db;" | Out-Null; throw "Could not rename $Database; the live database was put back." }
    } finally {
        Start-ScheduledTask -TaskName "LatitudeOps-App" -ErrorAction SilentlyContinue
    }
    Write-Host "Done. The app now uses the restored data. The previous database is kept as $old."
} finally {
    Remove-Item Env:\PGPASSWORD -ErrorAction SilentlyContinue
}
