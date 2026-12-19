"""Merge AI-rewritten resume content with the user's profile.

Role mapping (most recent first):
  - content role i → profile employer i (company, location, dates; title from the resume unless overridden)
  - more content roles than employers → extra bullet groups are appended to the last employer
  - more employers than content roles → those employers are listed without bullets
  - no employers in the profile → roles keep their resume titles as the heading
"""


def _s(v) -> str:
    return v.strip() if isinstance(v, str) else ""


def merge_resume(content: dict, profile: dict) -> dict:
    groups = content.get("experience") or []
    employers = [w for w in (profile.get("work_history") or []) if _s(w.get("company"))]

    if not employers:
        roles = [{"company": _s(g.get("title")), "title": "", "location": "", "dates": "", "bullets": list(g.get("bullets") or [])}
                 for g in groups]
    else:
        roles = []
        for i, e in enumerate(employers):
            group = groups[i] if i < len(groups) else None
            fallback_title = _s(groups[-1].get("title")) if groups else ""
            roles.append({
                "company": _s(e.get("company")),
                "title": _s(e.get("title_override")) or (_s(group.get("title")) if group else "") or fallback_title,
                "location": _s(e.get("location")),
                "dates": _s(e.get("dates")),
                "bullets": list(group.get("bullets") or []) if group else [],
            })
        for extra in groups[len(employers):]:
            roles[-1]["bullets"].extend(extra.get("bullets") or [])

    return {
        "name": _s(profile.get("full_name")) or "Your Name",
        "location": _s(profile.get("location")),
        "phone": _s(profile.get("phone")),
        "email": _s(profile.get("email")),
        "linkedin_url": _s(profile.get("linkedin_url")),
        "summary": _s(content.get("summary")),
        "roles": roles,
        "projects": content.get("projects") or [],
        "skills": content.get("skills") or [],
        "certifications": content.get("certifications") or [],
        "education": [e for e in (profile.get("education") or []) if _s(e.get("school")) or _s(e.get("degree"))],
    }
