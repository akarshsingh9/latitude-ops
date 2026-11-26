# Build plan — prompts for Claude Code

Work one stage at a time. For each prompt: start Claude Code in plan mode, read the plan, adjust,
then let it build. Finish each stage with tests passing, `ruff` clean, and a demo on the tablet.
Run `/clear` between unrelated tasks so old context doesn't pile up.

## Stage 0 — Skeleton (day 1–2)
> Read CLAUDE.md and docs/SPEC.md. Create the Django 5.2 project skeleton described in CLAUDE.md:
> a requirements.txt (Waitress, no gunicorn), settings split for dev/prod, the apps listed under Layout
> (empty), base templates for the tablet (1280×800) and the dashboard with HTMX, Alpine and Tailwind
> (standalone CLI, Windows .exe) wired up, pytest + ruff configured, and a GitHub Actions workflow that runs tests
> on a Windows runner. Everything must run on Windows. Add a /health page and a test PDF page that renders a
> WeasyPrint PDF, so I can prove PDFs work on the server. scripts/ already has the Windows install, update and
> backup scripts; don't rewrite them, but tell me if the app needs something they don't set up.
> Don't build features yet. Show me the plan first.

## Stage 1 — Accounts, devices, sign-off engine (week 1)
> Build apps/accounts and apps/signoffs per SPEC.md sections 1, 2 and 11: roles, Argon2 PINs with lockout,
> registered tablets that stay signed in, the "Signing as + PIN" modal (HTMX), the insert-only SignOff
> table with a Postgres trigger in a migration, canonical-JSON SHA-256 fingerprints, form versioning that
> cancels later sign-offs. Write tests for acceptance tests 6, 7, 8 and 11 first.

## Stage 2 — Master data, fleet, settings (week 2)
> Build apps/fleet and apps/catalog per SPEC.md section 3, with dashboard pages for Fleet (Trucks,
> Trailers, Drivers) and Settings. Add CSV import commands for trucks, trailers and drivers that
> normalise registrations and phone numbers and report rows they couldn't fix. Seed trip types and the
> DAR - ZAMBIA route cost lines from SPEC.md. Provisional entries from the tablet show in a "to confirm" list.

## Stage 3 — Trips and briefing (week 3)
> Build the tablet Home screen, Start a trip (SPEC.md section 4, manifest prefix → trip type) and the
> Briefing form (section 5) following docs/wireframes. Add the dashboard Trips list. Tests for acceptance test 10.

## Stage 4 — Petty cash, approvals, pay out (weeks 4–5)
> Build petty cash (section 6) with route cost lines, rate × quantity lines and the payout breakdown;
> the dashboard Approvals tab with badge (section 7) working at phone width; the pay-out screen with
> signature_pad and the Ops Manager's PIN. Tests for acceptance tests 1, 2, 3 and 6 first.

## Stage 5 — Return forms and close (week 6)
> Build Declaration of shortage (9) with the pre-written declaration (the debrief, 8, and the dispute flow were dropped), and
> Documents returned (10) as one flat paper-sheet tick list (nothing mandatory, no waiver, Ops Manager PIN only). Tests for acceptance tests 4 and 9.

## Stage 6 — Records and output (week 7)
> Build the trip record page with the sign-off log (no fingerprint column), WeasyPrint PDFs per signed
> form with the record link printed in the footer (QR code later), a ZIP of the trip pack, and the CSV export (section 13).

## Stage 7 — Hardening and pilot prep (week 8)
> Make the tablet app installable (manifest + small service worker that caches static files only), add the
> "last save N ms" indicator, idle lock screen, a restore script (scripts/backup-windows.ps1 already does the nightly
> pg_dump; add restore-windows.ps1 and test a restore into a fresh database). Replay the three real trip packs end to end and fix anything that doesn't match docs/SPEC.md.

Then pilot for about 4 weeks on a few DAR - ZAMBIA trucks with paper running alongside.
