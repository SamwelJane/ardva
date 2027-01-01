"""PDF/A-2b for every PDF the system prints (controlled and uncontrolled copies,
drafts, training records), so a print can be archived and read in decades.

pikepdf's PDF/A support adds the sRGB output intent and the XMP metadata, writes
the file and validates the bytes it wrote against its PDF/A-2b rules (derived
from the veraPDF profiles). Its validator approves only what it recognises, so
a file it passes is meant to pass; CI also runs veraPDF on sample prints.
A file that does not pass is never handed out.
"""

from __future__ import annotations

import io

import pikepdf
import pikepdf.pdfa

from app.domain.errors import PrintFailed

FLAVOUR = "2b"
LABEL = "PDF/A-2b"


class PdfaFailure(PrintFailed):
    pass


def to_pdfa(data: bytes) -> bytes:
    with pikepdf.open(io.BytesIO(data)) as pdf:
        for page in pdf.pages:
            # reportlab writes an empty page transition; it has no use in an archive copy.
            if "/Trans" in page.obj and len(page.obj["/Trans"].keys()) == 0:
                del page.obj["/Trans"]
        out = io.BytesIO()
        try:
            pikepdf.pdfa.save(pdf, out, FLAVOUR)
        except pikepdf.pdfa.PdfaError as exc:
            problems = "; ".join(str(f) for f in exc.report.findings[:5])
            raise PdfaFailure(f"The print could not be made as {LABEL}: {problems}") from exc
    return out.getvalue()


def check(data: bytes) -> list[str]:
    """Problems found when the bytes are validated as PDF/A-2b; empty when it passes."""
    report = pikepdf.pdfa.validate_written(io.BytesIO(data), FLAVOUR)
    return [] if report.passed else [str(f) for f in report.findings]
