# Latitude Ops Forms

Tablet + web app that replaces Latitude Trucking's paper trip forms: briefing, petty cash,
declaration of shortage and documents returned. Rules and acceptance tests are in
[docs/SPEC.md](docs/SPEC.md).

Python 3.15, Django 6.1, PostgreSQL 16, HTMX, Alpine.js, Tailwind (standalone CLI), WeasyPrint.
No Node and no Docker.

- [Run it on your PC](#run-it-on-your-pc)
- [First-time setup in the app](#first-time-setup-in-the-app)
- [Open it on a tablet](#open-it-on-a-tablet)
- [Day to day](#day-to-day)
- [Troubleshooting](#troubleshooting)
- [Production server](#production-server)

## Run it on your PC

These steps are for Windows and PowerShell. Run all commands from the project folder.

### 1. Install the tools

| Tool | Used for |
|---|---|
| Git | Getting the code |
| uv | Python 3.15 and packages |
| PostgreSQL 16 | The database |
| MSYS2 + Pango | PDFs (WeasyPrint) |

```powershell
winget install --id Git.Git -e
winget install --id astral-sh.uv -e
winget install --id PostgreSQL.PostgreSQL.16 -e
winget install --id MSYS2.MSYS2 -e
```

Open a new PowerShell window, then install Pango:

```powershell
C:\msys64\usr\bin\bash.exe -lc "pacman -Sy --noconfirm --needed mingw-w64-x86_64-pango"
```

If you cannot install as administrator, use portable copies instead. See
[docs/DEV_SETUP.md](docs/DEV_SETUP.md), and adjust the paths below to match.

### 2. Get the code and Python packages

```powershell
git clone https://github.com/akarshsingh9/latitude-ops.git
```

```powershell
cd latitude-ops
```

```powershell
uv venv --python 3.15 .venv
```

```powershell
uv pip install --python .venv\Scripts\python.exe -r requirements.txt
```

### 3. Create the database

Choose a password for the database user. Use letters and numbers only, because it goes into a URL.
`psql` asks for the `postgres` password you chose when installing PostgreSQL.

```powershell
& "C:\Program Files\PostgreSQL\16\bin\psql.exe" -U postgres -h localhost -c "CREATE ROLE latitude LOGIN CREATEDB PASSWORD 'ChooseAPassword';"
```

```powershell
& "C:\Program Files\PostgreSQL\16\bin\psql.exe" -U postgres -h localhost -c "CREATE DATABASE latitude OWNER latitude;"
```

`CREATEDB` lets the tests create their own temporary database.

### 4. Create the `.env` file

```powershell
copy .env.example .env
```

Open `.env` and set:

```
DJANGO_SECRET_KEY=any-long-random-text
DJANGO_DEBUG=1
DATABASE_URL=postgres://latitude:ChooseAPassword@localhost:5432/latitude
ALLOWED_HOSTS=localhost,127.0.0.1
CSRF_TRUSTED_ORIGINS=http://localhost:8000
WEASYPRINT_DLL_DIRECTORIES=C:\msys64\mingw64\bin
```

`.env` holds passwords and is not committed to git. `DJANGO_DEBUG=1` selects the development
settings. Never use it on a production server.

### 5. Create the tables

```powershell
.venv\Scripts\python manage.py migrate
```

This also adds the starting data: trip types, the DAR - ZAMBIA route with its cost lines, products
and the briefing document list.

```powershell
.venv\Scripts\python manage.py createsuperuser
```

### 6. Build the styles

The built CSS is not in git, so without this step the pages have no styling.

```powershell
New-Item -ItemType Directory -Force bin | Out-Null
```

```powershell
Invoke-WebRequest "https://github.com/tailwindlabs/tailwindcss/releases/download/v4.3.5/tailwindcss-windows-x64.exe" -OutFile bin\tailwindcss.exe
```

```powershell
.\bin\tailwindcss.exe -i static/src/app.css -o static/css/app.css
```

### 7. Start the app

```powershell
.venv\Scripts\python manage.py runserver
```

| Address | What it is |
|---|---|
| http://localhost:8000/dashboard/ | Web dashboard |
| http://localhost:8000/admin/ | Users and tablets |
| http://localhost:8000/ | Tablet screens (needs a registered tablet, see below) |
| http://localhost:8000/health | Health check |
| http://localhost:8000/pdf-test/ | Test PDF (log in at `/admin/` first) |

## First-time setup in the app

Log in at `/admin/` with the account from step 5.

1. **Add the people** under Users. Set each one's role:

   | Role | Works on | Does |
   |---|---|---|
   | Ops Manager | Tablet | Trips, briefing, petty cash, pay out, shortage, documents |
   | Ops Head | Dashboard | Approves petty cash, shortages and briefing overrides |
   | Admin | Dashboard and admin site | Users, tablets, PIN resets |

2. **Set each Ops Manager's and Ops Head's PIN and signature.** Open the user and choose
   "Set PIN, draw signature, unlock". Nobody can sign without both. The person who prepares a
   voucher can never approve it, so you need at least one of each role.
3. **Add a tablet** under Tablets (for example code `TAB-01`). The enrolment code is shown once
   and is valid for 24 hours.
4. **Register the browser** at http://localhost:8000/tablet/enrol/ with that code. A browser on
   your PC works for testing.
5. **Add trucks, trailers and drivers** with Fleet > Import CSV on the dashboard, or from the
   command line. `--dry-run` checks a file without saving.

   ```powershell
   .venv\Scripts\python manage.py import_trucks trucks.csv --dry-run
   ```

   `import_trailers` and `import_drivers` work the same way. Column headers are
   `fleet_no, registration, status` for trucks and trailers, and `name, phone, status` for drivers.

## Open it on a tablet

The PC and the tablet must be on the same network.

1. Find the PC's address:

   ```powershell
   Get-NetIPAddress -AddressFamily IPv4 | Select-Object InterfaceAlias, IPAddress
   ```

2. Add it to `.env` (replace `192.168.1.50` with your address):

   ```
   ALLOWED_HOSTS=localhost,127.0.0.1,192.168.1.50
   CSRF_TRUSTED_ORIGINS=http://localhost:8000,http://192.168.1.50:8000
   ```

3. Start the app so other devices can reach it. Restart it after any change to `.env`.

   ```powershell
   .venv\Scripts\python manage.py runserver 0.0.0.0:8000
   ```

4. On the tablet, open `http://192.168.1.50:8000/tablet/enrol/` and enter an enrolment code.

A tablet's registration belongs to the exact address. If the PC's address changes, update `.env`
and register the tablet again with a new code.

**For an address that does not change:** turn on Windows Mobile hotspot on the PC
(Settings > Network & internet > Mobile hotspot) and connect the tablet to it. The PC is then
normally `192.168.137.1`, whatever network the PC itself is on.

Use this on a network you trust. With `DJANGO_DEBUG=1`, error pages show technical details to
anyone who can reach the app.

## Day to day

| Task | Command |
|---|---|
| Start the app | `.venv\Scripts\python manage.py runserver` |
| Rebuild styles while editing | `.\bin\tailwindcss.exe -i static/src/app.css -o static/css/app.css --watch` |
| After pulling new code | `.venv\Scripts\python manage.py migrate`, then rebuild the styles |
| All tests | `.venv\Scripts\pytest` |
| One test | `.venv\Scripts\pytest apps/pettycash/tests/test_payout.py -k rounding` |
| Lint and format | `.venv\Scripts\ruff check .` then `.venv\Scripts\ruff format .` |
| New migration | `.venv\Scripts\python manage.py makemigrations` |

Backup and restore (adjust `-PgBin` if PostgreSQL is installed elsewhere):

```powershell
.\scripts\backup-windows.ps1 -PgBin "C:\Program Files\PostgreSQL\16\bin"
```

```powershell
.\scripts\restore-windows.ps1 -PgBin "C:\Program Files\PostgreSQL\16\bin"
```

A restore goes into a new database and drops nothing. See
[docs/DEV_SETUP.md](docs/DEV_SETUP.md) for how to make it the live one.

## Troubleshooting

| Problem | Fix |
|---|---|
| Pages have no styling | Build the styles (step 6), then hard refresh with Ctrl+F5 |
| "Connection refused" for the database | Start PostgreSQL. Portable installs do not start on their own |
| "Bad Request (400)" on the tablet | Add the PC's address to `ALLOWED_HOSTS` and restart the app |
| "CSRF verification failed" | Add `http://<address>:8000` to `CSRF_TRUSTED_ORIGINS` and restart |
| Tablet times out | Start with `0.0.0.0:8000`, check both devices share a network, and allow port 8000 in Windows Firewall. Some office and guest networks block device-to-device traffic |
| Tablet asks to be registered again | The address changed, or the registration was revoked. Issue a new code |
| PDF errors about missing libraries | Install Pango and check `WEASYPRINT_DLL_DIRECTORIES` |
| "PIN locked" | In `/admin/`, open the user, then "Set PIN, draw signature, unlock" |

## Production server

Do not use these development steps on a server. From PowerShell as Administrator, on a machine with
a domain name pointing at it:

```powershell
Set-ExecutionPolicy -Scope Process Bypass
.\scripts\install-windows.ps1 -Domain ops.example.co.zm
```

It installs the software, runs the app with Waitress behind Caddy (HTTPS) as scheduled tasks, and
schedules a nightly backup. Update later with `.\scripts\update-windows.ps1`, which takes a backup
first. Keep a copy of the backups on another drive (`backup-windows.ps1 -SecondCopy`).
