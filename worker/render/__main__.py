"""Render the sample resume locally:  python -m render out.pdf [--tex out.tex]"""

import sys
from pathlib import Path

from .latex import compile_pdf, render_tex
from .merge import merge_resume
from .sample import SAMPLE_CONTENT, SAMPLE_PROFILE

if __name__ == "__main__":
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "sample_resume.pdf")
    source = render_tex(merge_resume(SAMPLE_CONTENT, SAMPLE_PROFILE))
    if "--tex" in sys.argv:
        Path(sys.argv[sys.argv.index("--tex") + 1]).write_text(source)
    out.write_bytes(compile_pdf(source))
    print(f"wrote {out}")
