"""Bar codes and 2D codes as modules (the smallest squares and bars), and the proof that they can be read.

zxing-cpp writes the symbol and reads it back. A GS1 DataMatrix is a real one (FNC1 first, separators between fields), not a
DataMatrix or QR code with GS1-like text in it. Nothing is handed out that was not read back with the same content."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from PIL import Image

from app.domain import gs1
from app.domain.errors import Invalid, PrintFailed

INCH = 25.4


def _library() -> Any:
    """Loaded when a code is drawn or read: an installation without it loses the labels, not the whole system."""
    try:
        import zxingcpp
    except ImportError as e:
        raise PrintFailed("Codes cannot be drawn: the program part zxing-cpp is not installed on this server.", code="symbols_missing") from e
    return zxingcpp


@dataclass(frozen=True)
class Kind:
    name: str
    format: str           # its name in zxing-cpp
    quiet: int            # light modules needed on each side
    least_mm: float       # smallest module or narrow bar this system prints
    linear: bool = False
    gs1: bool = False
    aim: str = ""         # what a reader must report


# The smallest sizes. GS1 asks 0.396 mm for a QR code with a Digital Link, 0.264 mm for EAN-13 on consumer packs, and 0.495 mm for
# GS1-128 and ITF-14 in general distribution, 0.25 mm where the item has no room for that (docs/identification.md, section 3).
KINDS: dict[str, Kind] = {
    "qr": Kind("QR code", "QRCode", 4, 0.33, aim="]Q1"),
    "gs1_link": Kind("QR code with GS1 Digital Link", "QRCode", 4, 0.396, aim="]Q1"),
    "gs1_datamatrix": Kind("GS1 DataMatrix", "DataMatrix", 2, 0.25, gs1=True, aim="]d2"),
    "gs1_128": Kind("GS1-128", "Code128", 10, 0.25, linear=True, gs1=True, aim="]C1"),
    "code128": Kind("Code 128", "Code128", 10, 0.19, linear=True, aim="]C0"),
    "ean13": Kind("EAN-13", "EAN13", 11, 0.264, linear=True, aim="]E0"),
    "itf14": Kind("ITF-14", "ITF", 10, 0.25, linear=True, aim="]I"),
}


@dataclass(frozen=True)
class Symbol:
    kind: str
    content: str                      # as given: for GS1 the line with brackets
    rows: tuple[tuple[bool, ...], ...]  # True is dark; a bar code has one row

    @property
    def width(self) -> int:
        return len(self.rows[0])

    @property
    def height(self) -> int:
        return len(self.rows)

    @property
    def rule(self) -> Kind:
        return KINDS[self.kind]


def _pixels(image: object) -> Image.Image:
    view = memoryview(image)  # type: ignore[arg-type]
    height, width = view.shape or (0, 0)
    return Image.frombytes("L", (width, height), view.tobytes())


def make(kind: str, content: str) -> Symbol:
    k = KINDS[kind]
    if kind in ("ean13", "itf14") and not (len(content) == (13 if kind == "ean13" else 14) and gs1.digit_ok(content)):
        raise Invalid(f"{k.name} needs a number of {13 if kind == 'ean13' else 14} figures with a right check digit.", code="bad_symbol")  # the writer would fill it up with zeros
    options: dict[str, object] = {"gs1": True} if k.gs1 else {}
    if kind == "gs1_datamatrix":
        options["force_square"] = True  # read by more readers than the rectangular sizes
    if k.format == "QRCode":
        options["ec_level"] = "M"
    zx = _library()
    try:
        code = zx.create_barcode(content, getattr(zx.BarcodeFormat, k.format), **options)
        im = _pixels(code.to_image(scale=1, add_quiet_zones=False))
    except (ValueError, RuntimeError) as e:
        raise Invalid(f"This cannot be written as a {k.name}.", code="bad_symbol") from e
    w, h = im.size
    dark = [p < 128 for p in im.tobytes()]
    rows = tuple(tuple(dark[y * w:(y + 1) * w]) for y in range(1 if k.linear else h))
    out = Symbol(kind, content, rows)
    if not reads_as(draw(out, 3), kind, content):
        raise PrintFailed("The code could not be read back, so it was not made.", code="symbol_not_readable")
    return out


def draw(s: Symbol, dots: int, bar_height: int = 0) -> Image.Image:
    """The symbol with its quiet zone, each module exactly `dots` dots."""
    q, tall = s.rule.quiet * dots, (bar_height or 60) if s.rule.linear else s.height * dots
    small = Image.new("L", (s.width, s.height), 255)
    small.frombytes(bytes(0 if d else 255 for row in s.rows for d in row))
    out = Image.new("L", (s.width * dots + 2 * q, tall + 2 * (4 if s.rule.linear else q)), 255)
    out.paste(small.resize((s.width * dots, tall), Image.Resampling.NEAREST), (q, 4 if s.rule.linear else q))
    return out


def raw_of(kind: str, content: str) -> bytes:
    """The bytes a reader sends."""
    if not KINDS[kind].gs1:
        return content.encode()
    return gs1.element_string(gs1.read(content).parts).encode()


def reads_as(image: Image.Image, kind: str, content: str) -> bool:
    zx = _library()
    found = zx.read_barcodes(image.convert("L"), formats=getattr(zx.BarcodeFormat, KINDS[kind].format))
    want = raw_of(kind, content)
    return any(bytes(f.bytes) == want and f.symbology_identifier.startswith(KINDS[kind].aim) for f in found)


def decode(image: Image.Image) -> list[tuple[str, str]]:
    """Everything that can be read on a picture: (identifier of the kind of symbol, text with separators)."""
    return [(f.symbology_identifier, bytes(f.bytes).decode("utf-8", "replace")) for f in _library().read_barcodes(image.convert("L"))]


def svg(s: Symbol, module_mm: float, bar_mm: float = 12) -> str:
    """For artwork: real size in millimetres, quiet zone included, dark runs joined."""
    q, h = s.rule.quiet, bar_mm / module_mm if s.rule.linear else s.height
    w, full = s.width + 2 * q, h + (0 if s.rule.linear else 2 * q)
    top = 0 if s.rule.linear else q
    path = "".join(f"M{q + a} {top + y:g}h{b - a}v{h if s.rule.linear else 1:g}h{a - b}z" for y, row in enumerate(s.rows) for a, b in runs(row))
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w * module_mm:.3f}mm" height="{full * module_mm:.3f}mm" viewBox="0 0 {w} {full:g}" shape-rendering="crispEdges">'
            f'<rect width="{w}" height="{full:g}" fill="#fff"/><path d="{path}" fill="#000"/></svg>')


def runs(row: tuple[bool, ...]) -> list[tuple[int, int]]:
    out, start = [], None
    for i, d in enumerate((*row, False)):
        if d and start is None:
            start = i
        elif not d and start is not None:
            out.append((start, i))
            start = None
    return out
