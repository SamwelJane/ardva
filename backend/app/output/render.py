"""PDF and Word output of controlled documents and training certificates.

Every page of a PDF carries the company, the document number, version and
title, page n of m, and the status of the copy:
  * a controlled copy: its number and holder;
  * an uncontrolled print: "Uncontrolled when printed", with the print date;
  * any version that is not effective: "DRAFT - NOT FOR USE" across the page.
The last part is the signature block: meaning, printed name, user name, date
and time in the company's time zone and in UTC, and the reason (21 CFR 11.50).
"""

from __future__ import annotations

import datetime as dt
import io
import logging
import os
import threading
from dataclasses import dataclass
from typing import Any, Mapping, Sequence
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfgen import canvas as pdfcanvas
from reportlab.pdfbase.pdfmetrics import registerFontFamily
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, TableStyle

from app.domain.errors import PrintFailed
from app.domain.signatures import MEANING_TEXT, manifestation

from .pdfa import to_pdfa
from .safe import PageTable as Table, SafeFont, for_word

log = logging.getLogger("ardva")

# PDF/A needs every font embedded, so the standard PDF fonts (Helvetica) are
# not used: DejaVu Sans is embedded instead (Debian package fonts-dejavu-core).
FONT_DIR = os.environ.get("ARDVA_PDF_FONT_DIR", "/usr/share/fonts/truetype/dejavu")
FONT, FONT_BOLD = "Body", "Body-Bold"
_FONTS = threading.Lock()  # two first prints at the same moment


def register_family(name: str, regular_file: str, bold_file: str) -> None:
    bold_name = f"{name}-Bold"
    with _FONTS:
        if bold_name in pdfmetrics.getRegisteredFontNames():  # the last one registered
            return
        regular, bold = os.path.join(FONT_DIR, regular_file), os.path.join(FONT_DIR, bold_file)
        if not (os.path.isfile(regular) and os.path.isfile(bold)):
            log.error("The PDF fonts are missing from %s. Install fonts-dejavu-core or set ARDVA_PDF_FONT_DIR.", FONT_DIR)
            raise PrintFailed("The print could not be made: the fonts for PDF are not installed on the server. Tell your administrator.",
                              code="print_fonts_missing")
        pdfmetrics.registerFont(SafeFont(name, regular))
        registerFontFamily(name, normal=name, bold=bold_name, italic=name, boldItalic=bold_name)
        pdfmetrics.registerFont(SafeFont(bold_name, bold))


def _register_fonts() -> None:
    register_family(FONT, "DejaVuSans.ttf", "DejaVuSans-Bold.ttf")


@dataclass(frozen=True)
class Layout:
    display_name: str
    address: str = ""
    footer_text: str = ""
    time_zone: str = "UTC"


@dataclass(frozen=True)
class CopyStatus:
    kind: str                  # 'controlled', 'uncontrolled' or 'draft'
    label: str                 # the line printed on every page
    holder: str | None = None


def copy_status(*, version_status: str, copy_no: int | None, holder: str | None, printed_at: dt.datetime,
                time_zone: str) -> CopyStatus:
    from zoneinfo import ZoneInfo

    day = printed_at.astimezone(ZoneInfo(time_zone)).strftime("%Y-%m-%d")
    if version_status != "effective":
        return CopyStatus("draft", "DRAFT - NOT FOR USE")
    if copy_no is not None:
        return CopyStatus("controlled", f"CONTROLLED COPY No. {copy_no} - holder: {holder}", holder)
    return CopyStatus("uncontrolled", f"UNCONTROLLED WHEN PRINTED - valid on {day} only")


def _styles():
    _register_fonts()
    base = getSampleStyleSheet()
    body = ParagraphStyle("body", parent=base["BodyText"], fontName=FONT, fontSize=10, leading=14)
    return {
        "body": body,
        "h1": ParagraphStyle("h1", parent=body, fontName=FONT_BOLD, fontSize=13, leading=17, spaceBefore=8),
        "h2": ParagraphStyle("h2", parent=body, fontName=FONT_BOLD, fontSize=11, leading=15, spaceBefore=6),
        "small": ParagraphStyle("small", parent=body, fontSize=8, leading=10, textColor=colors.HexColor("#444444")),
        "title": ParagraphStyle("title", parent=body, fontName=FONT_BOLD, fontSize=16, leading=20,
                                alignment=TA_CENTER, spaceAfter=6),
        "centre": ParagraphStyle("centre", parent=body, alignment=TA_CENTER),
    }


def body_flowables(text: str, styles) -> list:
    """Plain text with light markup: '# ' and '## ' headings, '- ' bullets,
    blank lines between paragraphs."""
    out: list = []
    para: list[str] = []

    def flush():
        if para:
            out.append(Paragraph("<br/>".join(escape(p) for p in para), styles["body"]))
            out.append(Spacer(1, 4))
            para.clear()

    for raw in (text or "").splitlines():
        line = raw.rstrip()
        if not line.strip():
            flush()
        elif line.startswith("## "):
            flush()
            out.append(Paragraph(escape(line[3:]), styles["h2"]))
        elif line.startswith("# "):
            flush()
            out.append(Paragraph(escape(line[2:]), styles["h1"]))
        elif line.lstrip().startswith("- "):
            flush()
            out.append(Paragraph("&bull; " + escape(line.lstrip()[2:]), styles["body"]))
        else:
            para.append(line)
    flush()
    return out


class _NumberedCanvas(pdfcanvas.Canvas):
    """Draws the header, footer, status and 'page n of m' once the page count is known."""

    def __init__(self, *args, page_info: dict, **kwargs):
        super().__init__(*args, **kwargs)
        self._saved: list[dict] = []
        self._info = page_info

    def showPage(self):  # noqa: N802 (reportlab API)
        self._saved.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        total = len(self._saved)
        for state in self._saved:
            self.__dict__.update(state)
            self._decorate(total)
            super().showPage()
        super().save()

    def _decorate(self, total: int) -> None:
        info = self._info
        w, h = A4
        self.saveState()
        self.setFont(FONT_BOLD, 9)
        self.drawString(18 * mm, h - 14 * mm, info["company"][:80])
        self.drawRightString(w - 18 * mm, h - 14 * mm, f"{info['number']}  {info.get('version_word', 'Version')} {info['version']}")
        self.setFont(FONT, 8.5)
        self.drawString(18 * mm, h - 18.5 * mm, info["title"][:110])
        if info.get("effective"):
            self.drawRightString(w - 18 * mm, h - 18.5 * mm, f"Effective {info['effective']}")
        self.setStrokeColor(colors.HexColor("#888888"))
        self.line(18 * mm, h - 21 * mm, w - 18 * mm, h - 21 * mm)
        self.line(18 * mm, 17 * mm, w - 18 * mm, 17 * mm)
        status = info["status"]
        self.setFont(FONT_BOLD, 8.5)
        self.setFillColor(colors.HexColor("#B42318") if status.kind != "controlled" else colors.HexColor("#1F4FE0"))
        self.drawString(18 * mm, 12.5 * mm, status.label[:110])
        self.setFillColor(colors.black)
        self.setFont(FONT, 8)
        self.drawRightString(w - 18 * mm, 12.5 * mm, f"Page {self._pageNumber} of {total}")
        self.drawString(18 * mm, 8.5 * mm, info["printed"][:140])
        if info.get("footer_text"):
            self.drawRightString(w - 18 * mm, 8.5 * mm, info["footer_text"][:80])
        if status.kind == "draft":
            self.setFillColor(colors.Color(0.8, 0.1, 0.1, alpha=0.12))
            self.setFont(FONT_BOLD, 52)
            self.translate(w / 2, h / 2)
            self.rotate(45)
            self.drawCentredString(0, 0, "DRAFT - NOT FOR USE")
        self.restoreState()


def _signature_table(signatures: Sequence[dict], layout: Layout, styles) -> Table:
    rows = [[Paragraph("<b>Signature</b>", styles["small"]), Paragraph("<b>Signed by</b>", styles["small"]),
             Paragraph("<b>Date and time</b>", styles["small"]), Paragraph("<b>Reason or comment</b>", styles["small"])]]
    from zoneinfo import ZoneInfo

    for s in signatures:
        at: dt.datetime = s["signed_at"]
        local = at.astimezone(ZoneInfo(layout.time_zone))
        when = f"{local:%Y-%m-%d %H:%M} {local.tzname()} ({at.astimezone(dt.timezone.utc):%H:%M} UTC)"
        rows.append([Paragraph(escape(MEANING_TEXT.get(s["meaning"], s["meaning"])), styles["small"]),
                     Paragraph(escape(f"{s['signer_name']} ({s['signer_username']})"), styles["small"]),
                     Paragraph(escape(when), styles["small"]),
                     Paragraph(escape(s.get("reason") or ""), styles["small"])])
    table = Table(rows, colWidths=[30 * mm, 50 * mm, 50 * mm, 44 * mm], repeatRows=1)
    table.setStyle(TableStyle([("FONTNAME", (0, 0), (-1, -1), FONT), ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#999999")),
                               ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#EEEEEE")),
                               ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    return table


def version_pdf(*, layout: Layout, version: dict[str, Any], signatures: Sequence[dict], status: CopyStatus,
                printed_by: str, printed_at: dt.datetime) -> bytes:
    styles = _styles()
    from zoneinfo import ZoneInfo

    local = printed_at.astimezone(ZoneInfo(layout.time_zone))
    info = {"company": layout.display_name, "number": version["number"], "version": version["version_no"],
            "title": version["title"], "status": status, "footer_text": layout.footer_text,
            "effective": version["effective_at"].astimezone(ZoneInfo(layout.time_zone)).strftime("%Y-%m-%d")
            if version.get("effective_at") else None,
            "printed": f"Printed by {printed_by} on {local:%Y-%m-%d %H:%M} {local.tzname()}"}
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=26 * mm,
                            bottomMargin=24 * mm, title=f"{version['number']} v{version['version_no']} {version['title']}",
                            author=layout.display_name, subject=status.label, creator="Ardva Solutions",
                            initialFontName=FONT)
    story: list = [Paragraph(escape(version["title"]), styles["title"])]
    if layout.address:
        story.append(Paragraph(escape(layout.address), styles["centre"]))
    story += [Spacer(1, 4),
              Paragraph(escape(f"Change in this version: {version.get('change_summary') or ''}"), styles["small"]),
              Spacer(1, 8)]
    story += body_flowables(version.get("body") or "(The content of this version is in the attached file.)", styles)
    story += [Spacer(1, 12), Paragraph("<b>Signatures</b>", styles["h2"]), Spacer(1, 4),
              _signature_table(signatures, layout, styles)]
    doc.build(story, canvasmaker=lambda *a, **k: _NumberedCanvas(*a, page_info=info, **k))
    return to_pdfa(buffer.getvalue())


def version_docx(*, layout: Layout, version: dict[str, Any], exported_by: str, exported_at: dt.datetime) -> bytes:
    """Word copy of a draft, for the author to work on. It is marked as a draft
    and is never a controlled copy; changes come back through the draft editor."""
    from docx import Document
    from docx.shared import Pt

    version = for_word(version)
    d = Document()
    section = d.sections[0]
    section.header.paragraphs[0].text = (f"{layout.display_name} | {version['number']} version {version['version_no']} | "
                                         "DRAFT - NOT FOR USE")
    section.footer.paragraphs[0].text = (f"Exported by {exported_by} on {exported_at:%Y-%m-%d %H:%M} UTC. "
                                         "Not a controlled copy.")
    d.add_heading(version["title"], level=0)
    note = d.add_paragraph(f"Change in this version: {version.get('change_summary') or ''}")
    note.runs[0].font.size = Pt(9)
    for raw in (version.get("body") or "").split("\n"):
        line = raw.rstrip()
        if line.startswith("## "):
            d.add_heading(line[3:], level=2)
        elif line.startswith("# "):
            d.add_heading(line[2:], level=1)
        elif line.lstrip().startswith("- "):
            d.add_paragraph(line.lstrip()[2:], style="List Bullet")
        elif line:
            d.add_paragraph(line)
    out = io.BytesIO()
    d.core_properties.title = f"{version['number']} v{version['version_no']} {version['title']} (draft)"
    d.save(out)
    return out.getvalue()


def certificate_pdf(*, layout: Layout, trainee: str, assignment: dict[str, Any], signature: dict,
                    printed_by: str, printed_at: dt.datetime) -> bytes:
    styles = _styles()
    from zoneinfo import ZoneInfo

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4, leftMargin=25 * mm, rightMargin=25 * mm, topMargin=30 * mm,
                            bottomMargin=25 * mm, title=f"Training record {assignment['number']} {trainee}",
                            author=layout.display_name, creator="Ardva Solutions", initialFontName=FONT)
    local = printed_at.astimezone(ZoneInfo(layout.time_zone))
    sig_line = manifestation(meaning="trained", signer_name=signature["signer_name"],
                             signer_username=signature["signer_username"], signed_at=signature["signed_at"],
                             time_zone=layout.time_zone)
    course = bool(assignment.get("course"))
    rows = [*([["Certificate", str(assignment["certificate_no"])]] if course else []), ["Trainee", trainee],
            ["Course" if course else "Document", f"{assignment['number']} {assignment['document_title']}"],
            ["Version", str(assignment["version_no"])],
            ["Assessment", f"{assignment['score']:g}%" if assignment.get("score") is not None else "No assessment"],
            ["Completed", sig_line]]
    table = Table([[Paragraph(f"<b>{escape(a)}</b>", styles["body"]), Paragraph(escape(b), styles["body"])] for a, b in rows],
                  colWidths=[35 * mm, 125 * mm])
    table.setStyle(TableStyle([("FONTNAME", (0, 0), (-1, -1), FONT), ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#999999")),
                               ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    story = [Paragraph(escape(layout.display_name), styles["centre"]), Spacer(1, 10),
             Paragraph("Certificate of training" if course else "Training record", styles["title"]), Spacer(1, 10), table, Spacer(1, 16),
             *([Paragraph("This certificate shows that the course was completed. It does not authorise a person to perform an activity. "
                          "Its number can be checked in the training module.", styles["small"]), Spacer(1, 6)] if course else []),
             Paragraph(escape(f"Printed by {printed_by} on {local:%Y-%m-%d %H:%M} {local.tzname()} from the "
                              "electronic record, which is the original."), styles["small"])]
    doc.build(story)
    return to_pdfa(buffer.getvalue())


REPORT_STATUS = {"draft": "DRAFT - NOT APPROVED", "prepared": "PREPARED - WAITING FOR REVIEW", "reviewed": "REVIEWED - WAITING FOR APPROVAL",
                 "approved": "APPROVED", "withdrawn": "WITHDRAWN - NOT FOR USE", "superseded": "SUPERSEDED BY A LATER REVISION"}
STATE_WORD = {"met": "Met", "not_met": "Not met", "nothing_due": "Nothing due", "not_measured": "Not measured", "no_baseline": "No baseline"}
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def _fig(v: Any, unit: str) -> str:
    if v is None:
        return "–"
    v = float(v)
    text = str(int(v)) if v.is_integer() else f"{v:.1f}"
    return f"{text}%" if unit == "%" else text


def _target(t: dict, unit: str) -> str:
    if t["kind"] == "min":
        return f"≥ {_fig(t['value'], unit)}"
    if t["kind"] == "max":
        return f"≤ {_fig(t['value'], unit)}"
    return "falling" if t["kind"] == "falling" else "rising"


def report_pdf(*, layout: Layout, report: dict[str, Any], content: dict[str, Any], signatures: Sequence[dict],
               printed_by: str, printed_at: dt.datetime) -> bytes:
    """A numbered report drawn from its saved content: the figures it was prepared with, never worked out again."""
    from zoneinfo import ZoneInfo

    styles = _styles()
    local = printed_at.astimezone(ZoneInfo(layout.time_zone))
    status = report["status"]
    kind = "controlled" if status == "approved" else "draft" if status in ("draft", "prepared", "reviewed") else "uncontrolled"
    copy = CopyStatus(kind, f"{REPORT_STATUS[status]} - {report['number']}")
    months = content["months"]
    period = (f"{MONTHS[int(months[0][5:]) - 1]} {months[0][:4]}" if len(months) == 1
              else f"{MONTHS[int(months[0][5:]) - 1]} {months[0][:4]} to {MONTHS[int(months[-1][5:]) - 1]} {months[-1][:4]}")
    info = {"company": layout.display_name, "number": report["number"], "version": report["revision"], "version_word": "Revision", "title": f"{report['title']}, {period}",
            "status": copy, "footer_text": layout.footer_text, "effective": None,
            "printed": f"Printed by {printed_by} on {local:%Y-%m-%d %H:%M} {local.tzname()}. Content SHA-256 {report['content_sha256'][:16]}…"}
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=26 * mm, bottomMargin=24 * mm,
                            title=f"{report['number']} {report['title']}", author=layout.display_name, subject=copy.label,
                            creator="Ardva Solutions", initialFontName=FONT)
    small = styles["small"]
    grid = [("FONTNAME", (0, 0), (-1, -1), FONT), ("FONTSIZE", (0, 0), (-1, -1), 7.5), ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#999999")),
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#EEEEEE")), ("VALIGN", (0, 0), (-1, -1), "TOP")]
    story: list = [Paragraph(escape(report["title"]), styles["title"]), Paragraph(escape(period), styles["centre"]), Spacer(1, 6),
                   Paragraph(escape("Every figure is the one the KPI engine gave the dashboards for the same months when the report was "
                                    f"prepared ({content['made_at'][:16].replace('T', ' ')} UTC). The report keeps them unchanged."), small),
                   Spacer(1, 8)]
    if content.get("scorecard"):
        story += [Paragraph("<b>Scorecard by area</b>", styles["h2"]), Spacer(1, 3)]
        rows = [["Area", "Met", "Not met", "Nothing due"]] + [[s["area"], s["met"], s["not_met"], s["nothing_due"]] for s in content["scorecard"]]
        t = Table(rows, colWidths=[70 * mm, 25 * mm, 25 * mm, 25 * mm], repeatRows=1)
        t.setStyle(TableStyle(grid))
        story += [t, Spacer(1, 8)]
    last = months[-1]
    story += [Paragraph(escape(f"KPIs for {MONTHS[int(last[5:]) - 1]} {last[:4]}"), styles["h2"]), Spacer(1, 3)]
    rows = [["KPI", "Value", "x of y", "Target", "State"]]
    for k in content["kpis"]:
        pnt = k["points"][-1]
        xy = f"{pnt['numerator']:g} of {pnt['denominator']:g}" if k["unit"] == "%" and pnt["numerator"] is not None and pnt["denominator"] is not None else ""
        state = "Not measured" if k["not_measured"] else STATE_WORD.get(pnt["state"], pnt["state"])
        unit = f" {k['unit']}" if k["unit"] != "%" and pnt["value"] is not None else ""
        rows.append([Paragraph(escape(k["name"]), small), _fig(pnt["value"], k["unit"]) + unit, xy, _target(k["target"], k["unit"]), state])
    t = Table(rows, colWidths=[85 * mm, 24 * mm, 20 * mm, 22 * mm, 23 * mm], repeatRows=1)
    t.setStyle(TableStyle(grid))
    story += [t, Spacer(1, 8)]
    if len(months) > 1:
        story += [Paragraph("<b>Month by month</b>", styles["h2"]), Spacer(1, 3)]
        head = ["KPI"] + [f"{MONTHS[int(m[5:]) - 1]} {m[2:4]}" for m in months]
        rows = [head] + [[Paragraph(escape(k["name"]), small)] + [_fig(pt["value"], k["unit"]) for pt in k["points"]] for k in content["kpis"] if not k["not_measured"]]
        width = (174 - 42) / len(months)
        t = Table(rows, colWidths=[42 * mm] + [width * mm] * len(months), repeatRows=1)
        t.setStyle(TableStyle(grid + [("FONTSIZE", (0, 0), (-1, -1), 6.5), ("LEFTPADDING", (1, 0), (-1, -1), 2), ("RIGHTPADDING", (1, 0), (-1, -1), 2)]))
        story += [t, Spacer(1, 8)]
    for block in content.get("open_records", []):
        story += [Paragraph(escape(f"Open records: {block['dashboard']}"), styles["h2"]), Spacer(1, 3)]
        for lst in block["lists"]:
            story.append(Paragraph(escape(f"{lst['title']}: {len(lst['records'])}"), small))
            for r in lst["records"]:
                story.append(Paragraph(escape(f"  {r['ref']}: {r['detail']}"), small))
        story.append(Spacer(1, 6))
    story += [Spacer(1, 6), Paragraph("<b>Signatures</b>", styles["h2"]), Spacer(1, 4)]
    story.append(_signature_table(signatures, layout, styles) if signatures else Paragraph("Not signed yet.", small))
    doc.build(story, canvasmaker=lambda *a, **k: _NumberedCanvas(*a, page_info=info, **k))
    return to_pdfa(buffer.getvalue())


RESULT_WORD = {"pass": "Pass", "fail": "Fail", "na": "Not applicable"}


def validation_report_pdf(*, layout: Layout, protocol: dict[str, Any], scripts: Sequence[dict], runs: Sequence[dict],
                          steps: Mapping[Any, Sequence[dict]], deviations: Sequence[dict], signatures: Sequence[dict],
                          printed_by: str, printed_at: dt.datetime) -> bytes:
    """A validation protocol and its execution: scripts, every run with each step's expected and actual result,
    the test deviations, the conclusion and the signatures. Drawn from the records."""
    from zoneinfo import ZoneInfo

    styles = _styles()
    small = styles["small"]
    local = printed_at.astimezone(ZoneInfo(layout.time_zone))
    status = protocol["status"]
    word = {"draft": "DRAFT - NOT APPROVED", "approved": "APPROVED FOR EXECUTION - NOT CLOSED", "closed": "CLOSED", "cancelled": "CANCELLED"}[status]
    copy = CopyStatus("controlled" if status == "closed" else "draft" if status == "draft" else "uncontrolled", f"{word} - {protocol['number']}")
    info = {"company": layout.display_name, "number": protocol["number"], "version": protocol.get("template_version") or "1",
            "version_word": "Template", "title": protocol["title"], "status": copy, "footer_text": layout.footer_text, "effective": None,
            "printed": f"Printed by {printed_by} on {local:%Y-%m-%d %H:%M} {local.tzname()}"}
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=26 * mm, bottomMargin=24 * mm,
                            title=f"{protocol['number']} {protocol['title']}", author=layout.display_name, subject=copy.label,
                            creator="Ardva Solutions", initialFontName=FONT)
    grid = [("FONTNAME", (0, 0), (-1, -1), FONT), ("FONTSIZE", (0, 0), (-1, -1), 7.5), ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#999999")),
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#EEEEEE")), ("VALIGN", (0, 0), (-1, -1), "TOP")]

    def para(text: Any) -> Paragraph:
        return Paragraph(escape("" if text is None else str(text)), small)

    story: list = [Paragraph(escape(protocol["title"]), styles["title"]), Spacer(1, 4)]
    for label, value in (("Purpose", protocol["purpose"]), ("Scope", protocol["scope"]), ("Acceptance", protocol["acceptance"])):
        story.append(Paragraph(f"<b>{label}.</b> {escape(value)}", small))
    if status == "closed":
        story += [Spacer(1, 4), Paragraph(f"<b>Result: {escape(protocol['result'].replace('_', ' '))}.</b> {escape(protocol['conclusion'] or '')}", small)]
    for sc in scripts:
        story += [Spacer(1, 8), Paragraph(escape(f"Script {sc['seq']}: {sc['title']}"), styles["h2"]),
                  para(f"Objective: {sc['objective']}. Risk {sc['risk']}. Requirements: {', '.join(sc['requirement_refs']) or 'none'}."
                       + (f" Before starting: {sc['prerequisites']}" if sc.get("prerequisites") else ""))]
        for run in [r for r in runs if r["script_id"] == sc["id"]]:
            done = {s["step_seq"]: s for s in steps.get(run["id"], [])}
            story += [Spacer(1, 3), para(f"Run {run['run_no']} by {run['tester_name']} in {run['environment']}: {run['status']}"
                                         + (f" ({run['invalidate_reason']})" if run.get("invalidate_reason") else ""))]
            rows = [["Step", "Action", "Expected", "Actual", "Result"]]
            for st in sc["steps"]:
                got = done.get(st["seq"], {})
                rows.append([st["seq"], para(st["action"]), para(st["expected"]), para(got.get("actual", "")), RESULT_WORD.get(got.get("result", ""), "")])
            t = Table(rows, colWidths=[10 * mm, 45 * mm, 45 * mm, 52 * mm, 22 * mm], repeatRows=1)
            t.setStyle(TableStyle(grid))
            story.append(t)
    story += [Spacer(1, 8), Paragraph("Test deviations", styles["h2"])]
    if deviations:
        rows = [["Number", "Script / run / step", "Description", "Class", "Resolution", "Retest", "Status"]]
        rows += [[d["number"], f"{d['script_seq']} / {d['run_no']} / {d['step_seq']}", para(d["description"]), d["classification"], para(d["resolution"]),
                  "" if d["retest_required"] is None else ("yes" if d["retest_required"] else "no"), d["status"]] for d in deviations]
        t = Table(rows, colWidths=[28 * mm, 20 * mm, 50 * mm, 14 * mm, 40 * mm, 10 * mm, 12 * mm], repeatRows=1)
        t.setStyle(TableStyle(grid))
        story.append(t)
    else:
        story.append(para("None."))
    story += [Spacer(1, 8), Paragraph("Signatures", styles["h2"]), Spacer(1, 4)]
    story.append(_signature_table(signatures, layout, styles) if signatures else para("Not signed yet."))
    doc.build(story, canvasmaker=lambda *a, **k: _NumberedCanvas(*a, page_info=info, **k))
    return to_pdfa(buffer.getvalue())
