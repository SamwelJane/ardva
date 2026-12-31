"""Writes one print of each kind (draft, controlled, uncontrolled, training
record) to a folder, with made-up demo content, so CI can run veraPDF on them:

  python -m app.output.samples /tmp/prints
"""

from __future__ import annotations

import datetime as dt
import sys
from pathlib import Path

from app.output import render

NOW = dt.datetime(2027, 1, 4, 9, 30, tzinfo=dt.timezone.utc)
LAYOUT = render.Layout("Demo Company Alpha (sample)", "Plot 1, Industrial Area", "Form DOC-01", "Africa/Nairobi")
VERSION = {"number": "SOP-0001", "version_no": 2, "title": "Gowning for grade C areas (sample)", "effective_at": NOW,
           "change_summary": "Face mask added", "body": "# Scope\nAll staff.\n## Steps\n- Wash hands\n- Put on the coverall"}
SIGS = [{"meaning": "approved", "signer_name": "Approver One", "signer_username": "approver.one", "signed_at": NOW,
         "reason": "Fit for use"}]


def write(folder: Path) -> list[Path]:
    folder.mkdir(parents=True, exist_ok=True)
    out = []
    for kind, status in (("draft", "in_review"), ("controlled", "effective"), ("uncontrolled", "effective")):
        st = render.copy_status(version_status=status, copy_no=4 if kind == "controlled" else None, holder="QA office",
                                printed_at=NOW, time_zone="UTC")
        path = folder / f"sample-{kind}.pdf"
        version = {**VERSION, "effective_at": None} if kind == "draft" else VERSION
        path.write_bytes(render.version_pdf(layout=LAYOUT, version=version, signatures=SIGS, status=st,
                                            printed_by="QA One", printed_at=NOW))
        out.append(path)
    path = folder / "sample-training-record.pdf"
    path.write_bytes(render.certificate_pdf(
        layout=LAYOUT, trainee="Operator One (operator.one)",
        assignment={"number": "SOP-0001", "document_title": "Gowning", "version_no": 2, "score": 100.0},
        signature={"signer_name": "Operator One", "signer_username": "operator.one", "signed_at": NOW},
        printed_by="QA One", printed_at=NOW))
    out.append(path)
    return out


if __name__ == "__main__":
    for p in write(Path(sys.argv[1] if len(sys.argv) > 1 else "prints")):
        print(p)
