"""Every kind of print is PDF/A-2b: checked with pikepdf's validator (built
from the veraPDF rules) and on the points an archive relies on."""

from __future__ import annotations

import io
import tempfile
from pathlib import Path

import pikepdf
import pytest

from app.output import pdfa, samples

def prints():
    with tempfile.TemporaryDirectory() as tmp:
        return [(p.stem.removeprefix("sample-"), p.read_bytes()) for p in samples.write(Path(tmp))]


@pytest.mark.parametrize("kind,data", prints(), ids=lambda x: x if isinstance(x, str) else "")
def test_each_print_is_pdfa_2b(kind, data):
    assert pdfa.check(data) == [], kind
    with pikepdf.open(io.BytesIO(data)) as pdf:
        meta = pdf.open_metadata()
        assert (meta.get("pdfaid:part"), meta.get("pdfaid:conformance")) == ("2", "B")
        assert str(pdf.Root.OutputIntents[0].S) == "/GTS_PDFA1" and "/DestOutputProfile" in pdf.Root.OutputIntents[0]
        assert "/Encrypt" not in pdf.trailer and "/ID" in pdf.trailer
        fonts = [o for o in pdf.objects if isinstance(o, pikepdf.Dictionary) and o.get("/Type") == "/Font"]
        assert fonts and all("/FontFile2" in f.FontDescriptor for f in fonts), "every font is embedded"
        assert meta.get("dc:title") == str(pdf.docinfo["/Title"]), "XMP and the document info agree"


def test_a_file_that_is_not_pdfa_is_reported():
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    c.drawString(100, 700, "Helvetica is not embedded")
    c.save()
    assert pdfa.check(buf.getvalue()), "a plain reportlab file is not PDF/A"
    with pytest.raises(pdfa.PdfaFailure):
        pdfa.to_pdfa(buf.getvalue())
