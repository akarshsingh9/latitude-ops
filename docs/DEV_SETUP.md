# Dev setup (Windows, no admin)

Tools live outside the repo in `D:\Dev drive\softwares\`.

| Tool | Where |
|---|---|
| Python 3.15 | `D:\Dev drive\softwares\python`, used through uv |
| PostgreSQL 16 (portable zip) | `D:\Dev drive\softwares\pgsql16`, data in `pgdata16` |
| Pango for WeasyPrint (MSYS2) | `D:\Dev drive\softwares\msys64\mingw64\bin` |
| Tailwind CLI v4.3.5 | `bin\tailwindcss.exe` |

## One-time
```powershell
uv venv --python 3.15 .venv
uv pip install --python .venv\Scripts\python.exe -r requirements.txt
copy .env.example .env      # then set the DATABASE_URL password and WEASYPRINT_DLL_DIRECTORIES
.venv\Scripts\python manage.py migrate
.venv\Scripts\python manage.py createsuperuser
.\bin\tailwindcss.exe -i static/src/app.css -o static/css/app.css
```

## PostgreSQL (no Windows service; start it after a reboot)
```powershell
$pg = "D:\Dev drive\softwares\pgsql16\bin"; $data = "D:\Dev drive\softwares\pgdata16"
& "$pg\pg_ctl.exe" -D $data -l "D:\Dev drive\softwares\pg16.log" start
& "$pg\pg_ctl.exe" -D $data stop
```
The `latitude` role needs CREATEDB so pytest can create `test_latitude`.

## Restore
`scripts\restore-windows.ps1` restores a `.\backups\*.dump` (newest by default) into a new database
`latitude_restore_<stamp>`, then prints row counts (trips, sign-offs, vouchers), checks the sign-off
insert-only triggers and runs `migrate --check` against it. It never drops anything.
```powershell
$pg = "D:\Dev drive\softwares\pgsql16\bin"
.\scripts\backup-windows.ps1 -PgBin $pg
.\scripts\restore-windows.ps1 -PgBin $pg -AdminUser latitude      # dev: latitude has CREATEDB, no password prompt
```
On the server the defaults apply (`-AdminUser postgres` asks for its password). Add `-Replace` to make the
restored database live: it stops `LatitudeOps-App`, renames `latitude` to `latitude_before_restore_<stamp>`
(kept), renames the restored one to `latitude` and starts the task. If `migrate --check` fails because the
backup is older than the code, the script prints the missing migrations and how to apply them; switch by hand
afterwards (steps at the top of the script). Drop old `*_restore_*` / `*_before_restore_*` databases by hand once you
are sure.

## Day to day
See the Commands section in CLAUDE.md. Pages to check: `/health`, `/`, `/dashboard/`, `/pdf-test/` (log in at `/admin/` first).
