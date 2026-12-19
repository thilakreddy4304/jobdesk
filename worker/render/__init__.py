"""Resume rendering: merge AI content with a profile, fill the LaTeX template (templates/resume/resume.tex.j2), compile to PDF."""

from .latex import compile_pdf, render_tex
from .merge import merge_resume

__all__ = ["compile_pdf", "merge_resume", "render_tex", "render_pdf"]


def render_pdf(content: dict, profile: dict) -> bytes:
    """Content (ResumeContent JSON) + profile row → PDF bytes."""
    return compile_pdf(render_tex(merge_resume(content, profile)))
