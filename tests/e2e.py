"""End-to-end test of JobDesk in a real browser, with a temporary user.

What it checks (36 checks): sign-in, the dashboard tabs and day cards, Yes / No-with-reason / Undo, resume
PDFs (built by the worker, opened through short-lived links), profile changes rebuilding pending resumes,
the profile preview, retention (files removed 7 days after "Not applied", kept for "Applied"; Undo then
Rebuild), the encrypted portal password, the portal status line and error banner, and sign-out.

Needs:
  - the web app running locally:      cd web && npm run dev
  - the worker installed (worker/.venv with requirements, plus Tectonic for LaTeX)
  - web/.env pointing at the Supabase project (it uses the service-role key)

It creates a temporary user in that Supabase project, seeds 10 fictional jobs for it, and deletes the
user (and with it all of its rows) at the end, even if a check fails. Real users' data isn't touched.

  worker/.venv/bin/python tests/e2e.py [--app http://localhost:3000]

Screenshots go to tests/out/ (git-ignored). Exit code 1 if any check fails.
"""
import argparse
import subprocess
import sys
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
from dotenv import dotenv_values
from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
WEB, OUT = ROOT / "web", ROOT / "tests" / "out"
_args = argparse.ArgumentParser(description="JobDesk end-to-end test")
_args.add_argument("--app", default="http://localhost:3000", help="URL of the running web app")
ARGS = _args.parse_args()
OUT.mkdir(parents=True, exist_ok=True)
env = dotenv_values(WEB / ".env")
SB, KEY = env["NEXT_PUBLIC_SUPABASE_URL"], env["SUPABASE_SERVICE_ROLE_KEY"]
# How the app names the portal (SOURCE_PORTAL_NAME in web/.env; see web/src/lib/portal-name.ts)
PORTAL = (env.get("SOURCE_PORTAL_NAME") or "").strip()
PORTAL_THE = PORTAL or "the job portal"
H = {"apikey": KEY, "Authorization": f"Bearer {KEY}"}
APP = ARGS.app.rstrip("/")

try:
    httpx.get(f"{APP}/login", timeout=10)
except httpx.HTTPError:
    sys.exit(f"The web app isn't reachable at {APP}. Start it first: cd web && npm run dev")

email = f"e2e-{int(time.time())}@example.com"
password = f"Pw-{uuid.uuid4()}"
user = httpx.post(f"{SB}/auth/v1/admin/users", headers=H, json={"email": email, "password": password, "email_confirm": True}).json()
uid = user["id"]
results = []


def shows(locator, timeout=20_000):
    """Wait for the element (the dashboard streams in after the page shell)."""
    try:
        expect(locator).to_be_visible(timeout=timeout)
        return True
    except AssertionError:
        return False


def check(name, ok):
    results.append((name, ok))
    print(("PASS " if ok else "FAIL ") + name, flush=True)


try:
    seed = subprocess.run(["npx", "tsx", "--tsconfig", "tsconfig.json", "scripts/seed.ts", email], cwd=WEB, capture_output=True, text=True)
    check("seed sample jobs: " + seed.stdout.strip(), seed.returncode == 0)

    WORKER = ROOT / "worker"
    def render():
        r = subprocess.run([str(WORKER / ".venv/bin/python"), "-m", "pipeline.render_jobs", "--user", uid], cwd=WORKER, capture_output=True, text=True)
        return r.returncode == 0, (r.stdout + r.stderr).strip().splitlines()[-1:] 
    ok, tail = render()
    check(f"worker builds PDFs from the LaTeX template {tail}", ok)

    with sync_playwright() as p:
        b = p.chromium.launch()
        ctx = b.new_context(viewport={"width": 1440, "height": 1000}, accept_downloads=True)
        page = ctx.new_page()
        page.set_default_timeout(60_000)

        page.goto(f"{APP}/login")
        page.fill("#email", email)
        page.fill("#password", password)
        page.click("button[type=submit]")
        page.wait_for_url(f"{APP}/")
        expect(page.locator("table tbody tr").first).to_be_visible()
        check("login lands on dashboard", True)

        rows = page.locator("table tbody tr")
        check(f"'To review' tab shows 8 pending jobs (got {rows.count()})", rows.count() == 8)
        page.screenshot(path=OUT / "1_dashboard.png", full_page=True)

        # Yes on the first row
        first_company = rows.first.locator("td").first.inner_text()
        rows.first.get_by_role("button", name="Yes").click()
        expect(page.locator("table tbody tr")).to_have_count(7)
        check("Yes moves the job out of 'To review'", True)

        # No without a reason must not submit; with a reason it does
        row = page.locator("table tbody tr").first
        row.get_by_role("button", name="No").click()
        dialog = page.locator("dialog[open]")
        expect(dialog).to_be_visible()
        submit = dialog.get_by_role("button", name="Mark as not applied")
        check("reason box blocks submit until a reason is chosen", submit.is_disabled())
        dialog.locator("select").select_option("Visa / sponsorship")
        dialog.locator("textarea").fill("Requires US citizenship")
        page.screenshot(path=OUT / "2_reason_dialog.png")
        submit.click()
        expect(page.locator("dialog[open]")).to_have_count(0)
        expect(page.locator("table tbody tr")).to_have_count(6)
        check("No + reason moves the job to 'Not applied'", True)

        # Applied tab contains the first company
        page.get_by_role("link", name="✓ Applied").click()
        expect(page.locator("table tbody")).to_contain_text(first_company.replace(" ↗", "").strip())
        check("job appears in 'Applied' tab", True)
        page.get_by_role("link", name="✕ Not applied").click()
        expect(page.locator("table tbody")).to_contain_text("Visa / sponsorship — Requires US citizenship")
        check("reason shown in 'Not applied' tab", True)
        page.screenshot(path=OUT / "3_not_applied.png", full_page=True)

        # Undo goes back to review
        page.locator("table tbody tr").filter(has_text="Visa").get_by_role("button", name="Undo").click()
        expect(page.locator("table tbody tr").filter(has_text="Visa")).to_have_count(0)
        check("Undo returns the job to 'To review'", True)

        # Stat cards
        page.goto(f"{APP}/")
        cards = page.locator(".card .text-3xl").all_inner_texts()
        check(f"today's cards pushed/applied/not/pending = {cards}", cards == ["6", "1", "0", "5"])

        # Resume: stored PDF via short-lived link; no Word link any more
        import pymupdf
        href = page.locator("table").get_by_role("link", name="View", exact=True).first.get_attribute("href")
        pdf = ctx.request.get(f"{APP}{href}")
        check(f"resume PDF served ({pdf.status}, {pdf.headers.get('content-type')})", pdf.ok and pdf.body()[:4] == b"%PDF")
        (OUT / "resume.pdf").write_bytes(pdf.body())
        check("PDF uses the resume template (Technical Skills section)", "Technical Skills" in pymupdf.open(stream=pdf.body(), filetype="pdf")[0].get_text().title())
        dl = ctx.request.get(f"{APP}{href}?download=1", max_redirects=0)
        check("Download link redirects to a private, short-lived file link", dl.status == 302 and "token=" in (dl.headers.get("location") or ""))
        check("no Word link on the dashboard", page.get_by_role("link", name="Word").count() == 0)

        # Profile save → resume reflects it
        page.goto(f"{APP}/profile")
        page.fill("input[name=full_name]", "Jordan Example")
        page.fill("input[name=phone]", "555-0100")
        page.fill("input[name=location]", "Austin, TX")
        page.locator("input[placeholder='Company name']").first.fill("Acme Corp")
        page.locator("input[placeholder='May 2025 - Present']").first.fill("Jan 2024 - Present")
        page.locator("input[placeholder='University name']").first.fill("State University")
        page.get_by_role("button", name="Save profile").click()
        expect(page.get_by_text("Saved. Resumes waiting for review will update within a few minutes.")).to_be_visible()
        check("profile saves", True)
        page.screenshot(path=OUT / "4_profile.png", full_page=True)
        page.goto(f"{APP}/")
        check("dashboard marks pending resumes as updating", page.get_by_text("updating…").count() >= 1)
        ok, tail = render()
        check(f"worker rebuilds stale PDFs {tail}", ok)
        page.reload()
        check("'updating' badges gone after rebuild", page.get_by_text("updating…").count() == 0)
        pdf2 = ctx.request.get(f"{APP}{href}")
        text = pymupdf.open(stream=pdf2.body(), filetype="pdf")[0].get_text()
        check("rebuilt resume shows new name and employer", "Jordan Example" in text and "Acme Corp" in text)
        (OUT / "resume_after_profile.pdf").write_bytes(pdf2.body())
        prev = ctx.request.get(f"{APP}/api/resume/preview")
        check("profile preview opens a PDF", prev.ok and prev.body()[:4] == b"%PDF")
        applied = httpx.get(f"{SB}/rest/v1/jobs?user_id=eq.{uid}&apply_status=eq.applied&select=rendered_at", headers=H).json()
        prof = httpx.get(f"{SB}/rest/v1/profiles?user_id=eq.{uid}&select=updated_at", headers=H).json()[0]
        check("already-decided job keeps its original PDF", all(a["rendered_at"] < prof["updated_at"] for a in applied) and len(applied) >= 1)

        # Retention: Not applied > 7 days loses its files, Applied at 30 days keeps them; Undo → Rebuild
        rest = f"{SB}/rest/v1/jobs?user_id=eq.{uid}"
        na = httpx.get(f"{rest}&apply_status=eq.not_applied&select=id,resume_pdf_path", headers=H).json()
        ap = httpx.get(f"{rest}&apply_status=eq.applied&select=id,resume_pdf_path", headers=H).json()
        if not na:  # make one Not applied decision if the flow above left none
            pick = httpx.get(f"{rest}&apply_status=eq.pending&resume_pdf_path=not.is.null&select=id,resume_pdf_path&limit=1", headers=H).json()
            httpx.patch(f"{SB}/rest/v1/jobs?id=eq.{pick[0]['id']}", headers=H, json={"apply_status": "not_applied", "not_applied_reason": "Location mismatch", "decided_at": "2026-12-01T00:00:00Z"}).raise_for_status()
            na = pick
        old = (datetime.now(timezone.utc) - timedelta(days=8)).isoformat()
        recent = (datetime.now(timezone.utc) - timedelta(days=30)).isoformat()
        httpx.patch(f"{SB}/rest/v1/jobs?id=eq.{na[0]['id']}", headers=H, json={"decided_at": old}).raise_for_status()
        httpx.patch(f"{SB}/rest/v1/jobs?id=eq.{ap[0]['id']}", headers=H, json={"decided_at": recent}).raise_for_status()
        rr = subprocess.run([str(WORKER / ".venv/bin/python"), "-m", "pipeline.retention", "--user", uid], cwd=WORKER, capture_output=True, text=True)
        after_na = httpx.get(f"{SB}/rest/v1/jobs?id=eq.{na[0]['id']}&select=resume_pdf_path,resume_content,files_removed_at", headers=H).json()[0]
        after_ap = httpx.get(f"{SB}/rest/v1/jobs?id=eq.{ap[0]['id']}&select=resume_pdf_path,files_removed_at", headers=H).json()[0]
        check("retention removes Not applied files after 7 days " + rr.stdout.strip()[-80:],
              rr.returncode == 0 and after_na["files_removed_at"] and not after_na["resume_pdf_path"] and after_na["resume_content"] is None)
        check("retention keeps Applied files at 30 days", after_ap["resume_pdf_path"] and not after_ap["files_removed_at"])
        gone = httpx.post(f"{SB}/storage/v1/object/sign/resumes/{na[0]['resume_pdf_path']}", headers=H, json={"expiresIn": 60})
        check("removed PDF is deleted from storage", gone.status_code in (400, 404))
        r410 = page.request.get(f"{APP}/api/jobs/{na[0]['id']}/resume")
        check("resume link explains removal (410)", r410.status == 410)
        page.goto(f"{APP}/?tab=not_applied")
        check("Not applied tab shows 'Removed after 7 days'", shows(page.get_by_text("Removed after 7 days")))
        page.locator("table tbody tr").filter(has_text="Removed after 7 days").get_by_role("button", name="Undo").click()
        expect(page.get_by_text("Removed after 7 days")).to_have_count(0, timeout=15_000)  # wait for Undo to finish (slower on a deployed app)
        page.goto(f"{APP}/")
        check("after Undo, To review offers Rebuild", shows(page.get_by_role("button", name="Rebuild")))
        page.get_by_role("button", name="Rebuild").click()
        # The button turns into "Queued…" while saving, so wait for the database rather than the button.
        queued = lambda r: r["processing_status"] == "pending" and r["files_removed_at"] is None and r["apply_status"] == "pending"
        for _ in range(30):
            row = httpx.get(f"{SB}/rest/v1/jobs?id=eq.{na[0]['id']}&select=processing_status,files_removed_at,apply_status", headers=H).json()[0]
            if queued(row):
                break
            time.sleep(0.5)
        check(f"Rebuild queues the job for the worker {row}", queued(row))

        # Settings: connect portal (dummy values) and confirm password is stored encrypted
        page.goto(f"{APP}/settings")
        page.fill("input[name=portal_url]", "https://example.com/dashboard")
        page.fill("input[name=portal_username]", "demo-user")
        page.fill("input[name=portal_password]", "demo-pass-123")
        page.get_by_role("button", name="Connect").click()
        expect(page.get_by_text("Saved.")).to_be_visible()
        row = httpx.get(f"{SB}/rest/v1/source_accounts?user_id=eq.{uid}&select=portal_password_enc", headers=H).json()
        enc = row[0]["portal_password_enc"] if row else ""
        check("portal password stored encrypted (not plain text)", bool(enc) and "demo-pass" not in enc)
        page.screenshot(path=OUT / "5_settings.png", full_page=True)

        # Dashboard scraper status: not checked yet → failed login banner → healthy with waiting jobs
        acct = f"{SB}/rest/v1/source_accounts?user_id=eq.{uid}"
        page.goto(f"{APP}/")
        page.locator("table").wait_for()
        check("status line before first check", shows(page.get_by_text(f"{PORTAL_THE[0].upper() + PORTAL_THE[1:]} hasn't been checked yet")))
        check("no error banner when healthy", page.get_by_role("alert").filter(has_text=PORTAL_THE).count() == 0)
        httpx.patch(acct, headers=H, json={"last_checked_at": "2026-12-18T12:05:00Z", "last_scraped_at": "2026-12-18T11:00:00Z",
                                           "last_error": "login failed: still on the login page (check the portal username/password in Settings)"}).raise_for_status()
        page.reload()
        alert = page.get_by_role("alert").filter(has_text=PORTAL_THE)
        check("login failure shows red banner pointing to Settings",
              shows(alert) and f"Couldn't log in to {PORTAL_THE}" in alert.inner_text() and alert.get_by_role("link", name="Settings").count() == 1)
        page.screenshot(path=OUT / "6_banner.png", full_page=True)
        httpx.patch(acct, headers=H, json={"last_error": None, "jobs_waiting": 3, "last_checked_at": "2026-12-18T12:10:00Z"}).raise_for_status()
        page.reload()
        waiting_ok = shows(page.get_by_text(f"3 jobs waiting for {PORTAL_THE} to finish the resume"))
        check("banner gone after a good check", page.get_by_role("alert").filter(has_text=PORTAL_THE).count() == 0)
        check("status line shows last check and waiting count", waiting_ok and shows(page.get_by_text(f"Last checked {PORTAL_THE}: Dec 18, 07:10")))

        # Sign out
        page.get_by_role("button", name="Sign out").click()
        page.wait_for_url(f"{APP}/login")
        check("sign out returns to login", True)
        b.close()
finally:
    # Remove the user's PDFs first: deleting the user removes its database rows, not its Storage files.
    for bucket in ("resumes", "original-resumes"):
        files = httpx.post(f"{SB}/storage/v1/object/list/{bucket}", headers=H, json={"prefix": uid, "limit": 1000}).json()
        paths = [f"{uid}/{f['name']}" for f in files if f.get("id")]
        if paths:
            httpx.request("DELETE", f"{SB}/storage/v1/object/{bucket}", headers=H, json={"prefixes": paths})
    httpx.delete(f"{SB}/auth/v1/admin/users/{uid}", headers=H)
    print("temporary user and its files deleted")

failed = [n for n, ok in results if not ok]
print(f"\n{len(results) - len(failed)}/{len(results)} passed")
sys.exit(1 if failed else 0)
