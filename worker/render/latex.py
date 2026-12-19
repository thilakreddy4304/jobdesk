"""Fill the LaTeX resume template safely and compile it with Tectonic (XeTeX engine; the template uses fontspec)."""

import re
import shutil
import subprocess
import tempfile
from pathlib import Path

import jinja2

TEMPLATE_DIR = Path(__file__).resolve().parents[2] / "templates" / "resume"
TEMPLATE_NAME = "resume.tex.j2"

_env = jinja2.Environment(
    loader=jinja2.FileSystemLoader(TEMPLATE_DIR),
    block_start_string="((*", block_end_string="*))",
    variable_start_string="(((", variable_end_string=")))",
    comment_start_string="((=", comment_end_string="=))",
    trim_blocks=True, lstrip_blocks=True, autoescape=False,
    undefined=jinja2.StrictUndefined,
)

# Typographic characters mapped to plain equivalents (TeX turns -- / --- back into dashes). Applied before escaping.
_UNICODE = {
    "‘": "'", "’": "'", "“": '"', "”": '"', "–": "--", "—": "---",
    "•": "-", "…": "...", " ": " ", "→": "->", "≤": "<=", "≥": ">=",
    "™": "(TM)", "®": "(R)", "−": "-", "×": "x", "\t": " ",
}
_SPECIAL = {
    "\\": r"\textbackslash{}", "&": r"\&", "%": r"\%", "$": r"\$", "#": r"\#", "_": r"\_",
    "{": r"\{", "}": r"\}", "~": r"\textasciitilde{}", "^": r"\textasciicircum{}",
    "<": r"\textless{}", ">": r"\textgreater{}", '"': "''",
}
_BOLD = re.compile(r"\*\*(.+?)\*\*")


def _clean(s: str) -> str:
    s = "".join(_UNICODE.get(ch, ch) for ch in s)
    # Keep Latin-1 (accented names work); drop anything else (emoji, CJK, symbols) that Latin Modern can't draw.
    s = "".join(ch for ch in s if ord(ch) < 256 and (ch.isprintable() or ch == " "))
    return re.sub(r"\s+", " ", s).strip()


def _escape(s: str) -> str:
    return "".join(_SPECIAL.get(ch, ch) for ch in s)


def tex(s) -> str:
    """Plain text → LaTeX-safe text."""
    return _escape(_clean(s if isinstance(s, str) else ""))


def rich(s) -> str:
    """Text with **bold** markers → LaTeX-safe text with \\textbf{}. Cleans the whole string once so
    spaces around bold words survive."""
    parts = _BOLD.split(_clean(s if isinstance(s, str) else ""))
    out = []
    for i, part in enumerate(parts):
        part = part.replace("**", "")
        out.append(rf"\textbf{{{_escape(part)}}}" if i % 2 and part.strip() else _escape(part))
    return "".join(out)


def url(s: str) -> str:
    """URL for \\href: only http(s), with the few characters hyperref needs escaped."""
    s = _clean(s)
    if not re.match(r"^https?://", s, re.I):
        return ""
    return s.replace("\\", "").replace("%", r"\%").replace("#", r"\#").replace("{", "").replace("}", "")


def render_tex(r: dict) -> str:
    """Merged resume (see merge.py) → LaTeX source."""
    linkedin = url(r["linkedin_url"])
    email_url = re.sub(r"[\\%#{}\s]", "", r["email"])
    contact = [tex(r.get("location", "")), tex(r["phone"])]
    if r["email"].strip():
        contact.append(rf"\href{{mailto:{email_url}}}{{{tex(r['email'])}}}")
    if linkedin:
        short = re.sub(r"^https?://(www\.)?", "", r["linkedin_url"].strip()).rstrip("/")
        contact.append(rf"\href{{{linkedin}}}{{{tex(short)}}}")
    ctx = {
        "contact": [c for c in contact if c],
        "name": tex(r["name"]),
        "phone": tex(r["phone"]),
        "email": tex(r["email"]),
        "email_url": email_url,
        "linkedin_url": linkedin,
        "linkedin_text": tex(r["linkedin_url"]),
        "summary": rich(r["summary"]),
        "education": [{k: tex(e.get(k, "")) for k in ("school", "location", "degree", "dates")} for e in r["education"]],
        # Not "items"/"values": in the template those names resolve to dict methods.
        "skills": [{"category": tex(s.get("category", "")), "text": rich(s.get("items", ""))}
                   for s in r["skills"] if s.get("items")],
        "roles": [{"company": tex(x["company"]), "title": tex(x["title"]), "location": tex(x["location"]),
                   "dates": tex(x["dates"]), "bullets": [rich(b) for b in x["bullets"] if _clean(b)]} for x in r["roles"]],
        "projects": [{"name": tex(p.get("name", "")), "tech": tex(p.get("tech", "")),
                      "bullets": [rich(b) for b in p.get("bullets") or [] if _clean(b)]} for p in r["projects"]],
        "certifications": [rich(c) for c in r["certifications"] if _clean(c)],
    }
    return _env.get_template(TEMPLATE_NAME).render(**ctx)


class LatexError(RuntimeError):
    pass


def compile_pdf(source: str, timeout: int = 180) -> bytes:
    """Compile LaTeX source with Tectonic and return the PDF bytes."""
    exe = shutil.which("tectonic")
    if not exe:
        raise LatexError("tectonic is not installed (brew install tectonic)")
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "resume.tex"
        src.write_text(source, encoding="utf-8")
        proc = subprocess.run(
            # --untrusted disables shell-escape and other risky TeX features.
            [exe, "-X", "compile", "--untrusted", "--keep-logs", "--outdir", tmp, str(src)],
            capture_output=True, text=True, timeout=timeout,
        )
        pdf = Path(tmp) / "resume.pdf"
        if proc.returncode != 0 or not pdf.exists():
            log_file = Path(tmp) / "resume.log"
            errors = [ln for ln in log_file.read_text(errors="replace").splitlines() if ln.startswith("!")] if log_file.exists() else []
            detail = "; ".join(errors[:5]) or (proc.stderr or proc.stdout or "").strip()[-1500:]
            raise LatexError(f"LaTeX compile failed: {detail}")
        return pdf.read_bytes()
