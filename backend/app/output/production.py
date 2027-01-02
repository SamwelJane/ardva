"""The batch record and the certificate of analysis as PDF, drawn from the records. Nothing is worked out here that the records do not hold."""

from __future__ import annotations

import datetime as dt
import io
from collections.abc import Sequence
from typing import Any
from xml.sax.saxutils import escape
from zoneinfo import ZoneInfo

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, TableStyle

from app.domain.signatures import MEANING_TEXT

from .pdfa import to_pdfa
from .safe import PageTable as Table
from .render import FONT, CopyStatus, Layout, _NumberedCanvas, _signature_table, _styles

BATCH_WORD = {"planned": "NOT STARTED", "in_progress": "IN PROGRESS - NOT COMPLETE", "completed": "COMPLETED - NOT RELEASED", "released": "RELEASED", "rejected": "REJECTED"}
GRID = [("FONTNAME", (0, 0), (-1, -1), FONT), ("FONTSIZE", (0, 0), (-1, -1), 7.5), ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#999999")),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#EEEEEE")), ("VALIGN", (0, 0), (-1, -1), "TOP")]


def _n(value: Any) -> str:
    return "" if value is None else f"{float(value):.10g}"


def _limits(low: Any, high: Any, unit: Any) -> str:
    u = f" {unit}" if unit else ""
    if low is not None and high is not None:
        return f"{_n(low)} to {_n(high)}{u}"
    return f"at least {_n(low)}{u}" if low is not None else f"at most {_n(high)}{u}" if high is not None else ""


class _Page:
    """A numbered A4 record with the company's header and footer."""

    def __init__(self, layout: Layout, *, number: str, title: str, version: str, version_word: str, copy: CopyStatus, printed_by: str, printed_at: dt.datetime) -> None:
        self.styles = _styles()
        self.zone = ZoneInfo(layout.time_zone)
        local = printed_at.astimezone(self.zone)
        self.layout = layout
        self.info = {"company": layout.display_name, "number": number, "version": version, "version_word": version_word, "title": title, "status": copy, "footer_text": layout.footer_text,
                     "effective": None, "printed": f"Printed by {printed_by} on {local:%Y-%m-%d %H:%M} {local.tzname()} from the electronic record, which is the original."}
        self.meta = {"title": f"{number} {title}", "author": layout.display_name, "subject": copy.label, "creator": "Ardva Solutions"}
        self.story: list = [Paragraph(escape(title), self.styles["title"]), Spacer(1, 4)]

    def para(self, text: Any) -> Paragraph:
        return Paragraph(escape("" if text is None else str(text)), self.styles["small"])

    def when(self, at: dt.datetime | None) -> str:
        return "" if at is None else f"{at.astimezone(self.zone):%Y-%m-%d %H:%M}"

    def head(self, text: str) -> None:
        self.story += [Spacer(1, 8), Paragraph(escape(text), self.styles["h2"]), Spacer(1, 2)]

    def table(self, columns: list[str], rows: Sequence[Sequence[Any]], widths: list[float], none: str = "None.") -> None:
        if not rows:
            self.story.append(self.para(none))
            return
        t = Table([columns] + [[self.para(c) for c in row] for row in rows], colWidths=[w * mm for w in widths], repeatRows=1)
        t.setStyle(TableStyle(GRID))
        self.story.append(t)

    def facts(self, rows: list[tuple[str, Any]]) -> None:
        t = Table([[Paragraph(f"<b>{escape(a)}</b>", self.styles["small"]), self.para(b)] for a, b in rows if b not in (None, "")], colWidths=[42 * mm, 132 * mm])
        t.setStyle(TableStyle([("FONTNAME", (0, 0), (-1, -1), FONT), ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#999999")), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
        self.story.append(t)

    def finish(self, signatures: Sequence[dict]) -> bytes:
        self.head("Signatures")
        signatures = [{**s, "meaning": f"{MEANING_TEXT.get(s['meaning'], s['meaning'])} ({s['about']})"} if s.get("about") else s for s in signatures]
        self.story.append(_signature_table(signatures, self.layout, self.styles) if signatures else self.para("Not signed yet."))
        buffer = io.BytesIO()
        doc = SimpleDocTemplate(buffer, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=26 * mm, bottomMargin=24 * mm, initialFontName=FONT, **self.meta)
        doc.build(self.story, canvasmaker=lambda *a, **k: _NumberedCanvas(*a, page_info=self.info, **k))
        return to_pdfa(buffer.getvalue())


def batch_record_pdf(*, layout: Layout, batch: dict[str, Any], children: dict[str, list], signatures: Sequence[dict], printed_by: str, printed_at: dt.datetime) -> bytes:
    """The executed batch record: line clearance, every step with who did and checked it, weighings, readings, corrections, reconciliation, yield, samples and the decision."""
    status = batch["status"]
    copy = CopyStatus("controlled" if status in ("released", "rejected") else "draft", f"{BATCH_WORD[status]}{' - ON HOLD' if batch['hold_reason'] else ''} - {batch['number']}")
    page = _Page(layout, number=batch["number"], title=f"Batch record: {batch['product']}", version=batch["mbr_number"], version_word="Master record", copy=copy, printed_by=printed_by, printed_at=printed_at)
    unit = batch["unit"]
    page.facts([("Batch", batch["number"]), ("Product", batch["product"]), ("Made to", batch["mbr_number"]), ("Planned quantity", f"{_n(batch['planned_qty'])} {unit}"),
                ("Master record is for", f"{_n(batch['batch_size'])} {unit}; material quantities were scaled to this batch"), ("Production order", batch["order_number"]), ("Bulk batch", batch["source_number"]),
                ("Line", f"{batch['line']} {batch['line_name']}" if batch["line"] else None), ("Started", page.when(batch["started_at"])), ("Completed", page.when(batch["completed_at"]))])
    page.head("Line clearance")
    page.facts([("Checked", batch["clearance_note"] or "not recorded yet"), ("By", f"{batch['clearance_by_name']}, {page.when(batch['clearance_at'])}" if batch["clearance_by_name"] else None),
                ("Verified by", batch["clearance_verified_by_name"])])
    page.head("Steps")
    rows = []
    for s in children["steps"]:
        entry = "done" if s["confirmed"] else "" if s["value"] is None else f"{_n(s['value'])} {s['unit'] or ''}"
        extra = [f"original entry {_n(s['original_value'])}, corrected" if s["original_value"] is not None else "", f"lot {s['lot_number']}" if s["lot_number"] else "", s["asset_number"] or "",
                 "OUTSIDE LIMITS" if s["within_limits"] is False else "", s["deviation_ref"] or "", s["comment"] or ""]
        wanted = f"{s['material_code']} {_n(s['target_qty'])} {s['unit'] or ''}" if s["kind"] == "material" else _limits(s["min_value"], s["max_value"], s["unit"])
        rows.append([s["seq"], (f"{s['stage']}: " if s["stage"] else "") + s["instruction"] + (" (critical)" if s["critical"] else ""), wanted, "; ".join(x for x in [entry, *extra] if x) or "not recorded",
                     f"{s['performed_by_name'] or ''} {page.when(s['performed_at'])}", f"{s['verified_by_name'] or ''} {page.when(s['verified_at'])}"])
    page.table(["No.", "Instruction", "Target or limits", "Recorded", "Done by", "Verified by"], rows, [9, 48, 30, 39, 24, 24])
    if children["dispensings"]:
        page.head("Weighings")
        page.table(["Step", "Material", "Lot", "Gross", "Tare", "Net", "Balance", "By"], [[d["seq"], d["material_code"], d["lot_number"], _n(d["gross"]), _n(d["tare"]), f"{_n(d['quantity'])} {d['unit'] or ''}",
                   d["asset_number"], f"{d['by_name']} {page.when(d['at'])}"] for d in children["dispensings"]], [10, 28, 32, 18, 18, 22, 18, 28])
    if children["readings"]:
        page.head("In-process readings")
        page.table(["Step", "No.", "Units measured", "Mean", "Verdict", "Action", "By"], [[r["step_seq"], r["seq"], ", ".join(_n(u) for u in r["units"]), f"{_n(round(float(r['mean']), 6))} {r['unit'] or ''}",
                   "within" if r["within_limits"] else "OUTSIDE", r["action"], f"{r['by_name']} {page.when(r['at'])}"] for r in children["readings"]], [10, 9, 53, 22, 17, 33, 30])
    if children["corrections"]:
        page.head("Corrections")
        page.table(["Step", "Original", "Corrected", "Reason", "Asked by", "Decision"], [[c["seq"], _n(c["old_value"]), _n(c["new_value"]), c["reason"], f"{c['requested_by_name']} {page.when(c['requested_at'])}",
                   f"{c['status']} {c['decided_by_name'] or ''} {page.when(c['decided_at'])}"] for c in children["corrections"]], [10, 20, 20, 56, 34, 34])
    page.head("Reconciliation")
    page.table(["Item", "Issued", "Used", "Sampled", "Returned", "Destroyed", "Difference", "Limit", "Verified by"],
               [[r["item"], f"{_n(r['issued'])} {r['unit']}", _n(r["used"]), _n(r["sampled"]), _n(r["returned"]), _n(r["destroyed"]), f"{_n(r['difference'])} ({_n(r['difference_pct'])} %) {r['deviation_ref'] or ''}",
                 f"{_n(r['limit_pct'])} %" if r["limit_pct"] is not None else "none", r["verified_by_name"] or "not verified"] for r in children["reconciliations"] if r["status"] != "replaced"],
               [28, 20, 16, 16, 17, 17, 26, 12, 22], "Nothing to reconcile, or nothing recorded.")
    page.head("Yield and deviations")
    page.facts([("Yield", f"{_n(batch['yield_qty'])} {unit}; {_n(batch['yield_qty'])} / {_n(batch['planned_qty'])} x 100 = {_n(batch['yield_pct'])} %" if batch["yield_qty"] is not None else "not recorded yet"),
                ("Limits", _limits(batch["yield_min_pct"], batch["yield_max_pct"], "%") or "none in the master record"), ("Yield deviation", batch["yield_deviation"]),
                ("Deviations", ", ".join(batch["deviations"] or []) or "none named")])
    page.head("QC samples")
    page.table(["Sample", "Tested to", "Status", "Reviewed"], [[s["number"], s["spec_number"], s["status"], page.when(s["reviewed_at"])] for s in children["samples"]], [44, 50, 40, 40])
    page.head("Review and decision")
    page.facts([("Production review", f"{batch['reviewed_by_name']}, {page.when(batch['reviewed_at'])}: {batch['review_note']}" if batch["reviewed_by_name"] else "none"),
                ("Decision", f"{status} by {batch['released_by_name']}, {page.when(batch['released_at'])}" if batch["released_by_name"] else "not decided"), ("Basis", batch["release_note"])])
    return page.finish(signatures)


def certificate_of_analysis_pdf(*, layout: Layout, sample: dict[str, Any], tests: Sequence[dict], signatures: Sequence[dict], printed_by: str, printed_at: dt.datetime) -> bytes:
    approved = sample["status"] == "approved"
    copy = CopyStatus("controlled" if approved else "uncontrolled", f"{'APPROVED' if approved else 'REJECTED - DOES NOT COMPLY'} - {sample['number']}")
    page = _Page(layout, number=sample["number"], title="Certificate of analysis" if approved else "Report of analysis", version=sample["spec_number"], version_word="Specification", copy=copy, printed_by=printed_by,
                 printed_at=printed_at)
    page.facts([("Sample", sample["number"]), ("Of", f"{sample['source_kind']} {sample['source_ref']}"), ("Tested to", f"{sample['spec_number']} {sample['subject']}"),
                ("Sampled", f"{page.when(sample['sampled_at'])} by {sample['sampled_by_name']}"), ("Received", page.when(sample["received_at"])), ("Reviewed", f"{page.when(sample['reviewed_at'])} by {sample['reviewed_by_name']}")])
    page.head("Results")
    rows = []
    for t in tests:
        r = t["result"] or {}
        value = "" if not r else r["text_value"] if r["value"] is None else f"{float(r['value']):.{int(t['decimals'])}f}" if "decimals" in t else _n(r["value"])
        rows.append([t["name"], r.get("method_number") or t.get("method"), t["limits"], f"{value} {t.get('unit') or ''}" if r.get("value") is not None else value, "complies" if r.get("within_spec") else "does not comply"])
    page.table(["Test", "Method", "Limits", "Result", "Verdict"], rows, [44, 34, 40, 32, 24])
    page.story += [Spacer(1, 8), page.para(f"Conclusion: the sample {'complies' if approved else 'does not comply'} with {sample['spec_number']}." + (f" {sample['review_note']}" if sample["review_note"] else "")
                                          + (" This certificate is about the sample; it does not release a batch or lot." if approved else ""))]
    return page.finish(signatures)
