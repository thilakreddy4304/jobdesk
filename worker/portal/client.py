"""Read-only client for the source job portal. (Portal-specific notes are kept outside this repository.)

  - Login is a plain form (one text field, one password field, Enter submits).
  - /dashboard is server-rendered with every job in the page; three tab buttons switch the visible table:
    Latest (no Yes/No decision yet), Not Applied and Applied. Switching tabs sends no request.
  - GET /api/resume/{id} returns the resume PDF for the logged-in session.

Nothing here clicks Yes/No or submits anything except the login form.
"""

import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

import httpx
from playwright.sync_api import Page, sync_playwright
from playwright.sync_api import TimeoutError as PlaywrightTimeout

NAV_TIMEOUT = 120_000  # the portal sleeps when idle and can take ~60s to wake up
PASSWORD_FIELD = "input[type=password]"
USER_FIELD = "input[type=email], input[name*=user i], input[name*=email i], input[id*=user i], input[id*=email i], input[type=text]"
TABS = {  # tab button labels look like "⚡ Latest Jobs (6)", "✕ Not Applied (1395)", "✓ Applied (3678)"
    "latest": re.compile(r"Latest Jobs\s*\((\d+)\)"),
    "not_applied": re.compile(r"Not Applied\s*\((\d+)\)"),
    "applied": re.compile(r"^\W*Applied\s*\((\d+)\)"),
}
RESUME_ID = re.compile(r"/api/resume/(\d+)")


class PortalError(RuntimeError):
    pass


@dataclass
class PortalJob:
    source_job_id: str  # the portal's resume id ("" if the row has no resume link yet)
    company: str
    job_url: str
    category: str
    work_location: str
    pushed_at: datetime  # timezone-aware
    status: str  # portal's resume status: "completed" when the resume is ready ("waiting"/"failed" before that)
    tab: str  # latest / not_applied / applied

    @property
    def resume_ready(self) -> bool:
        return self.status == "completed" and bool(self.source_job_id)


# Reads the visible job table by header name, so a column reorder doesn't break it.
_EXTRACT_ROWS = """() => {
  const visible = el => !!(el.offsetWidth || el.offsetHeight || el.getClientRects().length);
  const table = [...document.querySelectorAll('table')].find(visible);
  if (!table) return null;
  const headers = [...table.querySelectorAll('thead th')].map(th => th.textContent.trim().toUpperCase());
  const col = name => headers.indexOf(name);
  return [...table.querySelectorAll('tbody tr')].filter(visible).map(tr => {
    const td = tr.querySelectorAll('td');
    const text = name => (col(name) >= 0 && td[col(name)]) ? td[col(name)].textContent.trim() : '';
    const companyCell = col('COMPANY') >= 0 ? td[col('COMPANY')] : null;
    const link = companyCell ? companyCell.querySelector('a[href]') : null;
    const resume = tr.querySelector('a[href*="/api/resume/"]');
    return {
      company: text('COMPANY'), job_url: link ? link.href : '', category: text('CATEGORY'),
      location: text('LOCATION'), pushed: text('PUSHED AT'), status: text('STATUS'),
      resume: resume ? resume.getAttribute('href') : '',
    };
  });
}"""


def parse_pushed_at(text: str, tz: ZoneInfo, now: datetime | None = None) -> datetime:
    """'Dec 18 09:37' (no year, shown in the browser timezone) → aware datetime. A date that would be in
    the future belongs to last year (e.g. 'Dec 31' read on Jan 2)."""
    now = now or datetime.now(tz)
    try:
        dt = datetime.strptime(f"{now.year} {text.strip()}", "%Y %b %d %H:%M").replace(tzinfo=tz)
    except ValueError:
        return now  # unknown format: treat as just pushed
    if dt > now + timedelta(days=1):
        dt = dt.replace(year=now.year - 1)
    return dt


class PortalSession:
    """with PortalSession(url, user, password, timezone) as s: s.tab_jobs("latest"); s.download_resume(id)"""

    def __init__(self, portal_url: str, username: str, password: str, timezone: str = "America/New_York"):
        parts = urlparse(portal_url.strip())
        if parts.scheme not in ("http", "https") or not parts.netloc:
            raise PortalError(f"invalid portal URL: {portal_url!r}")
        self.origin = f"{parts.scheme}://{parts.netloc}"
        self.username, self.password = username, password
        self.tz = ZoneInfo(timezone or "America/New_York")
        self._pw = self._browser = self._context = None
        self._cookies: dict[str, str] = {}
        self._user_agent = "Mozilla/5.0"
        self.page: Page | None = None

    def __enter__(self) -> "PortalSession":
        self._pw = sync_playwright().start()
        self._browser = self._pw.chromium.launch(headless=True)
        # The portal shows times in the browser's timezone; pin it so CI (UTC) reads the same times.
        self._context = self._browser.new_context(timezone_id=str(self.tz), locale="en-US")
        self._context.set_default_timeout(NAV_TIMEOUT)
        self.page = self._context.new_page()
        self._login()
        return self

    def __exit__(self, *exc) -> None:
        for closer in (self._context, self._browser):
            try:
                closer and closer.close()
            except Exception:
                pass
        if self._pw:
            self._pw.stop()

    def _settle(self) -> None:
        try:
            self.page.wait_for_load_state("networkidle", timeout=15_000)
        except PlaywrightTimeout:
            pass

    def _login(self) -> None:
        page = self.page
        page.goto(f"{self.origin}/dashboard", wait_until="domcontentloaded")
        self._settle()
        if page.locator(PASSWORD_FIELD).count():
            page.locator(USER_FIELD).first.fill(self.username)
            page.locator(PASSWORD_FIELD).first.fill(self.password)
            page.locator(PASSWORD_FIELD).first.press("Enter")
            try:
                page.get_by_role("button", name=TABS["latest"]).first.wait_for(timeout=60_000)
            except PlaywrightTimeout:
                if page.locator(PASSWORD_FIELD).count() and page.locator(PASSWORD_FIELD).first.is_visible():
                    raise PortalError("login failed: still on the login page (check the portal username/password in Settings)")
        if "/dashboard" not in page.url:
            page.goto(f"{self.origin}/dashboard", wait_until="domcontentloaded")
            self._settle()

    def tab_jobs(self, tab: str = "latest") -> list[PortalJob]:
        """Every row of one tab (latest / not_applied / applied), including rows still waiting for a resume."""
        page, label = self.page, TABS[tab]
        button = page.get_by_role("button", name=label).first
        try:
            button.wait_for(timeout=60_000)
        except PlaywrightTimeout:
            raise PortalError(f"dashboard did not load: {tab} tab not found (the portal may have changed)")
        expected = int(label.search(button.inner_text().strip()).group(1))
        button.click()  # only switches the visible table; no request is sent
        page.wait_for_timeout(300)
        if expected:  # wait until the table holds as many rows as the tab says (large tabs take a moment)
            try:
                page.wait_for_function(
                    "n => { const t = [...document.querySelectorAll('table')].find(t => t.offsetParent);"
                    " return t && t.querySelectorAll('tbody tr').length >= n; }", arg=expected, timeout=30_000)
            except PlaywrightTimeout:
                pass  # read what is there; the count check below decides

        rows = page.evaluate(_EXTRACT_ROWS)
        if not rows:
            if expected == 0:
                return []
            raise PortalError(f"{tab} tab says {expected} jobs but no rows were read (the portal may have changed)")

        jobs, now = [], datetime.now(self.tz)
        for r in rows:
            if not r["job_url"].startswith(("http://", "https://")):
                continue  # no usable job link
            m = RESUME_ID.search(r["resume"] or "")
            jobs.append(PortalJob(
                source_job_id=m.group(1) if m else "", company=r["company"], job_url=r["job_url"],
                category=r["category"], work_location=r["location"],
                pushed_at=parse_pushed_at(r["pushed"], self.tz, now), status=r["status"].strip().lower(), tab=tab,
            ))
        return jobs

    def download_resume(self, source_job_id: str) -> bytes:
        """The resume PDF for one job. Uses the logged-in session's cookies over plain HTTP, so it is safe to
        call from several threads at once (Playwright's own objects must stay on the thread that made them).
        Call cookies_snapshot() on the session's thread first."""
        if not source_job_id.isdigit():
            raise PortalError(f"bad resume id {source_job_id!r}")
        resp = httpx.get(f"{self.origin}/api/resume/{source_job_id}", cookies=self._cookies,
                         headers={"User-Agent": self._user_agent}, timeout=NAV_TIMEOUT / 1000, follow_redirects=True)
        if resp.status_code != 200 or not resp.content.startswith(b"%PDF"):
            raise PortalError(f"resume {source_job_id}: HTTP {resp.status_code}, not a PDF")
        return resp.content

    def cookies_snapshot(self) -> None:
        """Copy the browser session's cookies for download_resume (run on the session's own thread)."""
        self._cookies = {c["name"]: c["value"] for c in self._context.cookies(self.origin)}
        self._user_agent = self.page.evaluate("navigator.userAgent")
