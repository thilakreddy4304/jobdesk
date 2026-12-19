"""Compile resume PDFs from the LaTeX template.

For every user (or one, with --user):
  - jobs whose AI content is ready but have no PDF yet → build it
  - jobs still waiting for review whose PDF is older than the last profile change → rebuild it
  - the profile preview (latest job's content, or sample content) → rebuild when stale
Decided jobs keep the PDF they were built with.

  python -m pipeline.render_jobs [--user USER_ID] [--force]

--force rebuilds every job still waiting for review, and the preview. Use it after changing the template.
"""

import argparse
import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from render import render_pdf
from render.sample import SAMPLE_CONTENT

from .db import db, ts, upload_pdf

log = logging.getLogger("render")
WORKERS = 4


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _needs_render(job: dict, profile_updated, force: bool = False) -> bool:
    if not job["resume_pdf_path"]:
        return True
    if force:
        return job["apply_status"] == "pending"
    rendered = ts(job["rendered_at"])
    return job["apply_status"] == "pending" and (rendered is None or rendered < profile_updated)


def render_job(job: dict, profile: dict) -> bool:
    path = f"{profile['user_id']}/{job['id']}.pdf"
    try:
        upload_pdf(path, render_pdf(job["resume_content"], profile))
        db().table("jobs").update({"resume_pdf_path": path, "rendered_at": _now(), "render_error": None}).eq("id", job["id"]).execute()
        return True
    except Exception as e:  # keep going with the other jobs
        log.warning("job %s: %s", job["id"], e)
        db().table("jobs").update({"render_error": str(e)[:1000]}).eq("id", job["id"]).execute()
        return False


def render_preview(profile: dict) -> None:
    latest = (
        db().table("jobs").select("resume_content").eq("user_id", profile["user_id"]).eq("processing_status", "ready")
        .not_.is_("resume_content", "null").order("pushed_at", desc=True).limit(1).execute().data
    )
    content = latest[0]["resume_content"] if latest else SAMPLE_CONTENT
    path = f"{profile['user_id']}/preview.pdf"
    upload_pdf(path, render_pdf(content, profile))
    db().table("profiles").update({"preview_pdf_path": path, "preview_rendered_at": _now()}).eq("user_id", profile["user_id"]).execute()


def render_user(profile: dict, force: bool = False) -> tuple[int, int]:
    updated = ts(profile["updated_at"])
    jobs = (
        db().table("jobs").select("id, apply_status, resume_content, resume_pdf_path, rendered_at")
        .eq("user_id", profile["user_id"]).eq("processing_status", "ready").execute().data
    )
    todo = [j for j in jobs if j["resume_content"] and _needs_render(j, updated, force)]
    ok = 0
    if todo:
        with ThreadPoolExecutor(WORKERS) as pool:
            ok = sum(pool.map(lambda j: render_job(j, profile), todo))

    preview_at = ts(profile.get("preview_rendered_at"))
    if force or preview_at is None or preview_at < updated or todo:
        try:
            render_preview(profile)
        except Exception as e:
            log.warning("preview for %s: %s", profile["user_id"], e)
    return ok, len(todo) - ok


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--user", help="only this user id")
    parser.add_argument("--force", action="store_true", help="rebuild all pending-review PDFs (after a template change)")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    for name in ("httpx", "httpx2"):  # one line per HTTP request is noise
        logging.getLogger(name).setLevel(logging.WARNING)

    q = db().table("profiles").select("*")
    if args.user:
        q = q.eq("user_id", args.user)
    for profile in q.execute().data:
        ok, failed = render_user(profile, args.force)
        log.info("user %s: %d rendered, %d failed", profile["user_id"], ok, failed)


if __name__ == "__main__":
    main()
