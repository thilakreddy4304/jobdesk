"""Job URL normalization, so the same posting pushed twice is recognized as one job."""

from urllib.parse import parse_qsl, urlencode, urlsplit

# Query parameters that only track where a click came from; everything else (e.g. jobId=123) is kept.
_TRACKING = {"gclid", "fbclid", "msclkid", "mc_cid", "mc_eid", "ref", "referrer", "src", "source", "trk",
             "trackingid", "_ga", "_gl", "igshid", "si"}


def url_key(url: str) -> str:
    """'HTTPS://www.Example.com/jobs/123/?utm_source=x&jobId=9#apply' → 'example.com/jobs/123?jobid=9'"""
    parts = urlsplit((url or "").strip())
    host = (parts.hostname or "").lower().removeprefix("www.")
    if parts.port and parts.port not in (80, 443):
        host += f":{parts.port}"
    path = parts.path.rstrip("/")
    query = sorted(
        (k.lower(), v) for k, v in parse_qsl(parts.query, keep_blank_values=True)
        if not k.lower().startswith("utm_") and k.lower() not in _TRACKING
    )
    return host + path + (f"?{urlencode(query)}" if query else "")
