"""Turn an original resume PDF into rewritten, structured resume content with the OpenAI API.

The output matches ResumeContent in web/src/lib/types.ts and is what render/ fills the LaTeX template
with. Name, contact details, employers, dates and education are NOT taken from here: they come from the
user's profile at render time.

To keep cost down and personal data out of the request, the resume is split into sections first:
  - skills and certifications are copied by code (the model would only copy them anyway),
  - only the summary, experience and projects go to the model; the header (name, phone, email) and
    education are never sent.
If the sections can't be found, the whole resume is sent (emails, phone numbers and links removed) and
the model returns skills and certifications too.

  python -m pipeline.rewrite path/to/resume.pdf [--out content.json]   # try it on one file
"""

import argparse
import json
import logging
import os
import re
import sys
from functools import lru_cache
from pathlib import Path

import pymupdf
from openai import OpenAI
from pydantic import BaseModel, Field

from . import db as _db  # noqa: F401  (loads worker/.env)

log = logging.getLogger("rewrite")
DEFAULT_MODEL = "gpt-6-luna"  # chosen 2026-12-21 after a blind comparison, see docs/DECISIONS.md 7.2
MAX_INPUT_CHARS = 30_000  # a long resume is ~8k characters; anything bigger is not a resume


class Role(BaseModel):
    title: str = Field(description="Job title exactly as written in the resume")
    bullets: list[str]


class Project(BaseModel):
    name: str
    tech: str = Field(description="Comma-separated technologies, or empty")
    bullets: list[str]


class SkillGroup(BaseModel):
    category: str = Field(description='e.g. "Languages"')
    items: str = Field(description="Comma-separated skills, as in the resume")


class CoreContent(BaseModel):
    """What the model writes when skills and certifications were copied by code."""
    summary: str
    experience: list[Role] = Field(description="Most recent role first, one entry per role in the resume")
    projects: list[Project]


class ResumeContent(CoreContent):
    """Fallback: the model also returns skills and certifications."""
    skills: list[SkillGroup]
    certifications: list[str]


INSTRUCTIONS = """\
You rewrite a resume so the same experience reads as a fresh, specific document written by a careful person: the experience bullets are fully reworded, while the summary and the project bullets are only lightly edited. You receive the plain text of one resume and return its content in the given structure.

Faithfulness (never break these):
- Keep every number, metric, percentage, time period, tool, technology and domain term exactly as written. Never add tools, results, numbers, scope or responsibilities that are not in the original.
- Every role and project keeps exactly its number of bullets, in the same order. Never drop, split or merge bullets.
- Remove the names of the original employers and clients (write "a banking client", "a national retailer" and so on). Leave out the candidate's name and contact details entirely.

Rewording the experience bullets:
- Rewrite every experience bullet so it is clearly different from the original, not a light edit: open with a different verb than the original bullet used, change the order of the ideas (lead with the result, the purpose or the tool instead of following the original's order), and put the rest in your own words. Apart from tool names, numbers and fixed terms, never reuse more than three consecutive words from the original bullet.
- Each experience bullet starts with a past-tense action verb (present tense for a current role if the original uses it). Never use "I", "my" or "we", and never open with "Using X," or "With X,".
- Across all experience bullets, no two may start with the same verb. Choose the verb that says precisely what was done (for example Reconciled, Migrated, Forecast, Audited, Negotiated, Profiled, Containerized, Instrumented) rather than a generic one. Built, created, developed, implemented, designed, worked, helped, supported, managed and handled may each open at most one experience bullet. The same goes for result verbs: Reduced, Cut, Improved, Increased, Raised, Lowered, Boosted and Eliminated may each open at most one experience bullet; vary how results are introduced.
- Make neighbouring bullets sound different from each other: vary their structure and where the result appears. Do not reuse the same phrase (such as "to improve efficiency", "ensuring accuracy", "across teams", "data-driven decisions") in more than one bullet.
- Plain, concrete language. Do not use: leveraged, utilized, spearheaded, robust, seamless, cutting-edge, dynamic, synergy, various, comprehensive, in order to.
- Keep each bullet about as long as the original.

Summary (light edit only):
- Keep the original summary's sentences, their order, their length and most of their wording. Change only a few words or short phrases in each sentence (a synonym, a slightly different phrasing) so the summary is not identical to the original.
- Do not add or remove claims, strengths, tools, numbers or years of experience. Remove employer and client names.

Project bullets (light edit only):
- Keep each project bullet's opening verb, structure and most of its wording. Change only a few words or short phrases so it is not identical to the original. Keep project names and tech exactly.

Formatting:
- Mark 1-3 key technologies or results per bullet, and a few in the summary, with **double asterisks**. No other formatting.

Text extraction errors: if a word is missing a letter pair such as "fi", "fl" or "ff" (e.g. "workfows", "Snowfake"), restore the correct spelling.

Structure:
- experience: one entry per job, most recent first, in the order of the resume. title is the job title as written. No company names, locations or dates.
- projects: only if the resume has a projects section, otherwise an empty list. Keep project names and tech.
- skills (only if the structure asks for it): keep the resume's categories and skill names (not reworded). If the skills are not grouped, make sensible groups.
- certifications (only if the structure asks for it): certifications, awards and contributions as written, without trailing link labels such as "Verify". Empty list if none.
- Ignore education and anything else not covered above.
"""

_LIGATURES = {"ﬀ": "ff", "ﬁ": "fi", "ﬂ": "fl", "ﬃ": "ffi", "ﬄ": "ffl", "ﬅ": "st", "ﬆ": "st"}


class RewriteError(RuntimeError):
    pass


def extract_text(pdf: bytes) -> str:
    """Plain text of a PDF, one line per text line in reading order, with ligature glyphs spelled out.

    Reads characters directly: the simpler sorted text mode drops the zero-width second letter that some
    PDFs (e.g. xdvipdfmx output) use for "fl"/"fi"/"ff" ligatures, turning "workflows" into "workfows"."""
    lines = []
    with pymupdf.open(stream=pdf, filetype="pdf") as doc:
        for page in doc:
            for block in page.get_text("rawdict", sort=True)["blocks"]:
                for line in block.get("lines", []):
                    lines.append("".join(c["c"] for span in line["spans"] for c in span["chars"]).rstrip())
    text = "\n".join(lines)
    for lig, plain in _LIGATURES.items():
        text = text.replace(lig, plain)
    return text.strip()


# Section headings as they appear on their own line (lowercased, "&" → "and").
_HEADINGS = {
    "summary": {"professional summary", "summary", "career summary", "profile", "professional profile"},
    "experience": {"work experience", "experience", "professional experience", "employment history", "work history"},
    "projects": {"projects", "key projects", "academic projects", "selected projects"},
    "skills": {"technical skills", "skills", "core skills", "skills and tools", "technical skills and tools"},
    "certifications": {"certifications and contributions", "certifications", "certifications and awards",
                       "licenses and certifications", "awards", "achievements"},
    "education": {"education", "education and training"},
}
_HEADING_OF = {h: key for key, hs in _HEADINGS.items() for h in hs}
_BULLET = re.compile(r"^\s*[•▪●◦‣\-–*]\s*")
_LINK_LABEL = re.compile(r"\s*\|\s*(verify|link|credential|view|url)\s*$", re.I)
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
_PHONE = re.compile(r"(?<![\w$])\(?\+?\d(?:[\s().-]{0,2}\d){6,14}(?![\d%])")  # 7+ digits, e.g. (555) 123-4567
_URL = re.compile(r"\b(?:https?://|www\.)\S+|\blinkedin\.com/\S+|\bgithub\.com/\S+", re.I)


def split_sections(text: str) -> dict[str, list[str]]:
    """{"header": [...], "summary": [...], "experience": [...], ...}; lines before the first heading are the header."""
    sections: dict[str, list[str]] = {"header": []}
    current = "header"
    for line in text.splitlines():
        key = _HEADING_OF.get(re.sub(r"\s+", " ", line.strip().lower().replace("&", "and")))
        if key:
            current = key
            sections.setdefault(key, [])
        else:
            sections.setdefault(current, []).append(line)
    return sections


def _bullet_items(lines: list[str]) -> list[str]:
    """Bulleted lines → items, joining wrapped continuation lines."""
    items: list[str] = []
    for line in lines:
        if not line.strip():
            continue
        if _BULLET.match(line) or not items:
            items.append(_BULLET.sub("", line).strip())
        else:
            items[-1] += " " + line.strip()
    return [re.sub(r"\s+", " ", i).strip() for i in items if i.strip()]


def parse_skills(lines: list[str]) -> list[dict]:
    """"• Languages: SQL, Python" lines → [{"category": "Languages", "items": "SQL, Python"}]; [] if not that shape."""
    groups = []
    for item in _bullet_items(lines):
        category, sep, rest = item.partition(":")
        if not sep or not rest.strip() or len(category) > 60:
            return []  # not "Category: items"; let the model handle it
        groups.append({"category": category.strip(), "items": rest.strip()})
    return groups


def parse_certifications(lines: list[str]) -> list[str]:
    return [_LINK_LABEL.sub("", item) for item in _bullet_items(lines)]


def scrub(text: str) -> str:
    """Remove email addresses, phone numbers and profile links."""
    return _PHONE.sub("", _URL.sub("", _EMAIL.sub("", text)))


def prepare(text: str) -> tuple[str, dict | None]:
    """→ (text for the model, skills+certifications copied by code, or None if the model must do them)."""
    sec = split_sections(text)
    if not sec.get("experience"):  # unknown layout: send everything minus contact details and the name line
        lines = text.strip().splitlines()
        if lines and len(lines[0]) < 40 and not re.search(r"\d", lines[0]) and len(lines[0].split()) <= 4:
            lines = lines[1:]
        return scrub("\n".join(lines)), None
    body = []
    for key, title in (("summary", "Professional Summary"), ("experience", "Work Experience"), ("projects", "Projects")):
        if sec.get(key):
            body += [title, *sec[key], ""]
    skills = parse_skills(sec.get("skills", []))
    copied = {"skills": skills, "certifications": parse_certifications(sec.get("certifications", []))} if skills else None
    if copied is None:  # skills not in "Category: items" form: the model groups them
        for key, title in (("skills", "Technical Skills"), ("certifications", "Certifications")):
            if sec.get(key):
                body += [title, *sec[key], ""]
    return scrub("\n".join(body)), copied


@lru_cache(maxsize=1)
def _client() -> OpenAI:
    if not os.environ.get("OPENAI_API_KEY"):
        raise SystemExit("OPENAI_API_KEY must be set (worker/.env)")
    return OpenAI(max_retries=4, timeout=180)  # retries 429/5xx with backoff


def rewrite(resume_text: str) -> dict:
    """Resume text → rewritten content dict (ResumeContent). Raises RewriteError."""
    if len(resume_text) < 200:
        raise RewriteError("resume PDF has almost no text (scanned image?)")
    model_input, copied = prepare(resume_text)
    extra = {}
    effort = os.environ.get("OPENAI_EFFORT", "low").strip()  # blank = model default (for non-reasoning models)
    if effort:
        extra["reasoning"] = {"effort": effort}
    response = _client().responses.parse(
        model=os.environ.get("OPENAI_MODEL", "").strip() or DEFAULT_MODEL,
        instructions=INSTRUCTIONS,
        input=model_input[:MAX_INPUT_CHARS],
        text_format=CoreContent if copied else ResumeContent,
        max_output_tokens=6_000,  # also what OpenAI reserves against the per-minute token limit
        store=False,  # don't keep resumes on OpenAI's side longer than needed
        **extra,
    )
    if response.status == "incomplete":
        raise RewriteError(f"response incomplete: {getattr(response.incomplete_details, 'reason', 'unknown')}")
    for item in response.output:
        for part in getattr(item, "content", None) or []:
            if part.type == "refusal":
                raise RewriteError(f"model refused: {part.refusal[:300]}")
    content = response.output_parsed
    if content is None:
        raise RewriteError("no structured output in response")
    if not any(r.bullets for r in content.experience):
        raise RewriteError("no experience bullets found in resume")
    u = response.usage
    if u:
        log.info("tokens: %d in, %d out (%d reasoning)", u.input_tokens, u.output_tokens,
                 getattr(u.output_tokens_details, "reasoning_tokens", 0) or 0)
    result = content.model_dump()
    if copied:
        result |= copied
    return result


def _words(s: str) -> list[str]:
    return re.findall(r"[a-z0-9%+#.]+", s.lower().replace("**", ""))


def copied_ratio(original_text: str, content: dict) -> float:
    """Share of 4-word sequences in the rewritten bullets that also appear in the original text.
    Near 1.0 means the bullets were copied; well-paraphrased bullets land around 0.1-0.25."""
    orig = _words(original_text)
    seen = {tuple(orig[i:i + 4]) for i in range(len(orig) - 3)}
    grams = []
    for group in content["experience"] + content["projects"]:
        for b in group["bullets"]:
            w = _words(b)
            grams += [tuple(w[i:i + 4]) for i in range(len(w) - 3)]
    return sum(g in seen for g in grams) / len(grams) if grams else 0.0


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("pdf", type=Path)
    parser.add_argument("--out", type=Path, help="write the JSON here instead of stdout")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    for name in ("httpx", "httpx2", "openai"):
        logging.getLogger(name).setLevel(logging.WARNING)
    text = extract_text(args.pdf.read_bytes())
    try:
        content = rewrite(text)
    except RewriteError as e:
        sys.exit(f"rewrite failed: {e}")
    log.info("copied 4-word phrases: %.0f%%", 100 * copied_ratio(text, content))
    data = json.dumps(content, indent=2, ensure_ascii=False)
    if args.out:
        args.out.write_text(data, encoding="utf-8")
        print(f"wrote {args.out}")
    else:
        print(data)


if __name__ == "__main__":
    main()
