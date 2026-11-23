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

## Day to day
See the Commands section in CLAUDE.md. Pages to check: `/health`, `/`, `/dashboard/`, `/pdf-test/` (log in at `/admin/` first).
