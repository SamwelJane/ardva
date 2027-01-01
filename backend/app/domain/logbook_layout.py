"""The printed layout of a logbook template: paper size, header fields, column
widths, signature areas. One definition is used for the preview, the blank
pages of a paper book, the print of an electronic book, and for recognising a
scanned page."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from .errors import Invalid

SIZES = {"A4": (210.0, 297.0), "A3": (297.0, 420.0), "A5": (148.0, 210.0), "Letter": (215.9, 279.4)}
# What the header can show besides the fields each logbook defines for itself.
HEADER_FIELDS = {"logbook_no": "Logbook no.", "equipment": "Equipment", "equipment_no": "Equipment no.", "location": "Location", "department": "Department",
                 "book_no": "Book no.", "page_no": "Page no.", "opened_on": "Opened on"}
NEEDED = ("logbook_no", "book_no", "page_no")
WEIGHT = {"text": 2.2, "number": 1.0, "date": 1.3, "time": 1.0, "select": 1.4, "boolean": 0.9, "calc": 1.1}
ROW_NO_MM = 9.0
SIGN_MM = {"entered_by": 26.0, "verified_by": 26.0}
MIN_COLUMN_MM = 10.0


class M(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Area(M):
    label: str = Field(min_length=3, max_length=60)


class Layout(M):
    size: Literal["A4", "A3", "A5", "Letter"] = "A4"
    orientation: Literal["portrait", "landscape"] = "landscape"
    margin: float = Field(default=12, ge=8, le=30)
    header_fields: list[str] = Field(default_factory=lambda: ["logbook_no", "equipment", "location", "department", "book_no", "page_no"], max_length=20)
    per_row: int = Field(default=3, ge=2, le=4)
    show_logo: bool = True
    row_height: float = Field(default=9, ge=6, le=30)
    rows: int = Field(default=0, ge=0, le=60)  # 0: as many as the page holds
    font_size: float = Field(default=8, ge=6.5, le=12)
    widths: dict[str, float] = Field(default_factory=dict)
    # Columns after this one go to a second sheet of the same page (wide logbooks).
    break_after: str | None = None
    entered_by: bool = True
    verified_by: bool = True
    signature_areas: list[Area] = Field(default_factory=list, max_length=4)
    print_instructions: bool = True
    footer_text: str = Field(default="", max_length=200)
    # A scanned page is compared with this format; one that does not fit is set aside for a person.
    verify_scans: bool = True

    @field_validator("header_fields")
    @classmethod
    def _needed(cls, v: list[str]) -> list[str]:
        if len(set(v)) != len(v):
            raise ValueError("a header field appears once")
        for k in NEEDED:
            if k not in v:
                raise ValueError(f"the page needs '{HEADER_FIELDS[k]}' in its header, so that a loose page can be identified")
        return v


def usable(layout: Layout) -> tuple[float, float]:
    w, h = SIZES[layout.size]
    if layout.orientation == "landscape":
        w, h = h, w
    return w - 2 * layout.margin, h - 2 * layout.margin


def sheets(layout: Layout, columns: list[dict]) -> list[list[dict]]:
    if layout.break_after:
        at = next((i for i, c in enumerate(columns) if c["key"] == layout.break_after), None)
        if at is not None and at + 1 < len(columns):
            return [columns[: at + 1], columns[at + 1:]]
    return [columns]


def column_widths(layout: Layout, columns: list[dict], *, last_sheet: bool = True) -> list[float]:
    """Widths in mm of the columns of one sheet: the ones set by the designer, the rest shared by the kind of value."""
    room = usable(layout)[0] - ROW_NO_MM
    if last_sheet:
        room -= sum(SIGN_MM[k] for k in SIGN_MM if getattr(layout, k))
    fixed = {c["key"]: float(layout.widths[c["key"]]) for c in columns if c["key"] in layout.widths}
    free = [c for c in columns if c["key"] not in fixed]
    left = room - sum(fixed.values())
    if not free:
        scale = room / sum(fixed.values())
        return [fixed[c["key"]] * scale for c in columns]
    total = sum(WEIGHT.get(c["type"], 1.5) for c in free)
    return [fixed[c["key"]] if c["key"] in fixed else left * WEIGHT.get(c["type"], 1.5) / total for c in columns]


def _head_and_foot(lay: Layout) -> float:
    """The height in mm of everything on a page but its lines."""
    head = 29 + 5.4 * ((len(lay.header_fields) + lay.per_row - 1) // lay.per_row) + 4 + 11
    return head + (22 if lay.signature_areas else 8)


def check(value: Any, columns: list[dict], header: list[dict]) -> dict[str, Any]:
    """The layout as it will be stored. An empty layout means: keep the plain page, do not check scans."""
    if not value:
        return {}
    try:
        lay = Layout.model_validate(value)
    except ValidationError as e:
        fields = {".".join(str(p) for p in x["loc"]) or "layout": x["msg"].removeprefix("Value error, ") for x in e.errors()}
        raise Invalid(next(iter(fields.values())), code="bad_layout", details={"fields": fields}) from None
    keys = {c["key"] for c in columns}
    lay.widths = {k: w for k, w in lay.widths.items() if k in keys}
    if lay.break_after not in keys:
        lay.break_after = None
    known = set(HEADER_FIELDS) | {h["key"] for h in header}
    lay.header_fields = [k for k in lay.header_fields if k in known] + [h["key"] for h in header if h["key"] not in lay.header_fields]
    problems = {}
    parts = sheets(lay, columns)
    for i, part in enumerate(parts):
        for c, w in zip(part, column_widths(lay, part, last_sheet=i == len(parts) - 1)):
            if w < MIN_COLUMN_MM:
                problems[f"widths.{c['key']}"] = f"{c['label']} is left with {max(w, 0):.0f} mm; a column needs {MIN_COLUMN_MM:.0f} mm."
    if lay.rows == 0:
        lay.rows = max(1, min(60, int((usable(lay)[1] - _head_and_foot(lay)) // lay.row_height)))
    need = _head_and_foot(lay) + lay.rows * lay.row_height
    if need > usable(lay)[1]:
        fits = int((usable(lay)[1] - (need - lay.rows * lay.row_height)) // lay.row_height)
        problems["rows"] = f"{lay.rows} lines of {lay.row_height:g} mm do not fit on the page; {max(fits, 0)} do."
    if problems:
        raise Invalid(next(iter(problems.values())) + " Use a larger page, fewer columns, or a second sheet.", code="bad_layout", details={"fields": problems})
    return lay.model_dump(mode="json")
