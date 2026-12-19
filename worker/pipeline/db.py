"""Shared Supabase access for the worker (service role: bypasses RLS, so always filter by user_id)."""

import os
import threading
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv
from supabase import Client, create_client

load_dotenv(Path(__file__).resolve().parents[1] / ".env")  # worker/.env locally; real env vars in CI

RESUME_BUCKET = "resumes"
ORIGINAL_BUCKET = "original-resumes"


_local = threading.local()


def db() -> Client:
    """Service-role client, one per thread: the underlying HTTP/2 connection is not safe to share
    between threads (concurrent use fails with 'Resource temporarily unavailable')."""
    client = getattr(_local, "client", None)
    if client is None:
        url, key = os.environ.get("SUPABASE_URL"), os.environ.get("SUPABASE_SERVICE_ROLE_KEY")
        if not url or not key:
            raise SystemExit("SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY must be set (worker/.env)")
        client = _local.client = create_client(url, key)
    return client


def ts(value: str | None) -> datetime | None:
    """Parse a Postgres timestamptz string from the API."""
    return datetime.fromisoformat(value) if value else None


def upload_pdf(path: str, data: bytes, bucket: str = RESUME_BUCKET) -> None:
    db().storage.from_(bucket).upload(path, data, {"content-type": "application/pdf", "upsert": "true"})
