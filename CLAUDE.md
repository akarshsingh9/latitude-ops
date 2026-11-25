# Latitude Ops Forms

Tablet + web app that replaces Latitude Trucking's paper trip forms (Lusaka, Zambia).
Fuel trucks run Dar es Salaam / Beira / Mtwara / Zimbabwe ↔ Zambia (trip type F) and local
routes (FL, L, LV, EO). This app is the source of truth for the forms; data may be sent to
Myca (the client's other platform) later. Nothing is read from Myca at runtime.

Full rules and acceptance tests: @docs/SPEC.md
Build order and stage prompts: @docs/BUILD_PLAN.md
Wireframes (exported images): docs/wireframes/

## Stack
- Python 3.15, Django 6.1 (not LTS; move to 6.2 LTS when released), PostgreSQL 16
- Server-rendered Django templates + HTMX 2 + Alpine.js; Tailwind via the standalone CLI (no Node)
- signature_pad (driver signatures), WeasyPrint (PDFs), WhiteNoise (static)
- Runs directly on Windows Server (no Docker): Waitress serves Django, Caddy does HTTPS, both run as
  Windows scheduled tasks; install/update/backup are the PowerShell scripts in `scripts/`. Hosted in Zambia.
- No gunicorn, no Linux-only packages, no shell scripts. Everything must work on Windows (use pathlib).
- Tests: pytest + pytest-django; lint/format: ruff

## Commands
- Setup (once): `uv venv --python 3.15 .venv` then `uv pip install --python .venv\Scripts\python.exe -r requirements.txt`; copy `.env.example` to `.env` (details: docs/DEV_SETUP.md)
- Run: `.venv\Scripts\python manage.py runserver` (app on http://localhost:8000)
- Tests: `.venv\Scripts\pytest`
- One test: `.venv\Scripts\pytest apps/pettycash/tests/test_payout.py -k rounding`
- Migrations: `.venv\Scripts\python manage.py makemigrations` then `.venv\Scripts\python manage.py migrate`
- Lint/format: `.venv\Scripts\ruff check .` then `.venv\Scripts\ruff format .`
- Tailwind: `.\bin\tailwindcss.exe -i static/src/app.css -o static/css/app.css --watch`

## Layout
- `config/` settings, urls
- `apps/accounts` users, roles, PINs, registered tablets
- `apps/fleet` trucks, trailers (tankers, interlink sets), drivers, briefing document lists (no expiry dates stored)
- `apps/catalog` customers, loading terminals, offload points, products, trip types, routes + cost lines, loss allowance
- `apps/trips` trip, manifest number parsing, stages
- `apps/briefing`, `apps/pettycash`, `apps/shortage`, `apps/docsreturn` one app per form
- `apps/signoffs` sign-off engine (shared by every form)
- `apps/dashboard` web dashboard: Trips, Approvals, Fleet, Settings
- `templates/tablet/` tablet screens, `templates/dashboard/` web screens, `templates/pdf/` PDF layouts

## Role names
- People see **Ops Head** (approves; stored as `ops_manager`) and **Ops Manager** (tablet; stored as `ops_officer`). Never rename the stored codes: sign-offs are insert-only, so old rows would read as the other role. In code and comments, "manager" means the Ops Head role and "officer" means the Ops Manager role. Show names through `Role(...).label` or `get_role_display()`, never by formatting the code.

## Rules that must never break
- Money is `Decimal`, never float. Round only where SPEC.md says.
- Sign-offs go through `apps/signoffs` only. A sign-off row is never updated or deleted
  (enforced by a Postgres trigger). Editing a signed form cancels its sign-offs and later ones.
- Every sign-off checks the signer's PIN on the server and records server time, device, role.
- Preparer can never approve their own voucher. No payout before approval.
- Use the server's clock, never the tablet's, for anything recorded.
- The tablet stays signed in as a registered device. Never add login/logout steps to tablet flows;
  identity comes from "who is signing" + PIN at each sign-off.
- Tablet UI: designed for 1280×800 landscape and must also work rotated to portrait (viewport `device-width`,
  no fixed-size page box; side-by-side layouts use `lg:` so they stack in portrait). Touch targets ≥ 44px, no hover-only controls.
- Keep tablet screens short: no explanatory paragraphs or subtitles.

## How to work here
- Plan first for anything bigger than one view; show the plan before editing.
- Write tests first for calculations and sign-off rules (see acceptance tests in SPEC.md).
- One feature per branch/PR; run tests and ruff before saying a task is done.
- Don't add libraries without asking. No React, no Node build step.
- Ask before changing a rule in SPEC.md; if something in SPEC.md is unclear, ask rather than guess.
