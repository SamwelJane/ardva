"""One blank page of a logbook format that is not in anybody's register yet: the real page, marked as a preview."""

from __future__ import annotations

from app.domain import logbook_layout, logbook_schema
from app.domain.logbook_layout import Layout
from app.output.logbook_page import Book, blank_pages


def checked(data: dict) -> dict:
    """Columns, header and layout as they will be stored; an Invalid names every problem."""
    columns = logbook_schema.validate_columns(data["columns"])
    header = logbook_schema.validate_header(data.get("header"))
    return {"columns": columns, "header": header, "layout": logbook_layout.check(data.get("layout") or Layout().model_dump(), columns, header)}


def sample_page(data: dict, identity: dict, *, logo: bytes | None = None, mark: str = "PREVIEW - NOT FOR USE", watermark: str = "PREVIEW") -> bytes:
    c = checked(data)
    values = {"logbook_no": "(number)", "book_no": "1", "department": (identity.get("department") or {}).get("name", "")}
    return blank_pages(Book(title=data.get("name") or "Untitled logbook", layout=Layout.model_validate(c["layout"]), columns=c["columns"], header=c["header"], identities=[identity], values=values,
                            format_no=data.get("format_no") or "(given at approval)", revision=str(data.get("version_no") or 1), instructions=data.get("instructions") or "", logo=logo, mark=mark, watermark=watermark), 1, 1)
