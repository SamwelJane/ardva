"""What a scanned code says, and how GS1 codes are written: element strings (GS1 DataMatrix, GS1-128), GS1 Digital Link
addresses and retail numbers (EAN-13, UPC-A, ITF-14). Pure rules, no database.

Only the Application Identifiers this system writes or can make use of are known here. An unknown one stops the reading
with a remark: where it ends cannot be known, and a guess could put part of one field into another."""

from __future__ import annotations

import calendar
import datetime as dt
import re
from dataclasses import dataclass, field
from urllib.parse import quote, unquote, urlsplit

from .errors import Invalid

GS = "\x1d"  # what a reader sends for FNC1 between two fields
# The characters GS1 allows in a batch or serial number (character set 82).
CHARSET = re.compile(r"""^[!"%&'()*+,\-./0-9:;<=>?A-Z_a-z]+$""")


@dataclass(frozen=True)
class Ai:
    name: str
    longest: int
    fixed: bool = False  # a fixed length needs no separator after it
    digits: bool = True
    date: bool = False


AIS: dict[str, Ai] = {
    "00": Ai("Logistics unit (SSCC)", 18, True), "01": Ai("GTIN", 14, True), "02": Ai("GTIN of the contents", 14, True),
    "10": Ai("Batch or lot", 20, digits=False), "11": Ai("Made on", 6, True, date=True), "13": Ai("Packed on", 6, True, date=True),
    "15": Ai("Best before", 6, True, date=True), "16": Ai("Sell by", 6, True, date=True), "17": Ai("Expiry date", 6, True, date=True),
    "20": Ai("Variant", 2, True), "21": Ai("Serial number", 20, digits=False), "22": Ai("Consumer variant", 20, digits=False),
    "30": Ai("Count", 8), "37": Ai("Count of the contents", 8), "240": Ai("Additional item number", 30, digits=False),
    "241": Ai("Customer part number", 30, digits=False), "400": Ai("Customer order", 30, digits=False),
    "410": Ai("Ship to (GLN)", 13, True), "412": Ai("Bought from (GLN)", 13, True), "414": Ai("Place (GLN)", 13, True),
}
CHECKED = {"00": 18, "01": 14, "02": 14, "410": 13, "412": 13, "414": 13}  # the last figure is a check digit
TOKEN = re.compile(r"^[0-9A-HJKMNP-TV-Z]{16}$")  # no I, L, O or U: they are misread when typed


def check_digit(body: str) -> int:
    """Weights 3, 1, 3, ... from the right."""
    return -sum(int(d) * (3 if i % 2 == 0 else 1) for i, d in enumerate(reversed(body))) % 10


def digit_ok(number: str) -> bool:
    return number.isascii() and number.isdigit() and len(number) > 1 and check_digit(number[:-1]) == int(number[-1])


def read_date(text: str, today: dt.date | None = None) -> dt.date | None:
    """YYMMDD. The century is the one within 50 years of today (GS1 General Specifications, 7.12); day 00 is the last of the month."""
    if not re.fullmatch(r"[0-9]{6}", text):
        return None
    yy, month, day = int(text[:2]), int(text[2:4]), int(text[4:])
    now = (today or dt.date.today()).year
    gap = yy - now % 100
    year = now - now % 100 + yy + (-100 if gap >= 51 else 100 if gap <= -50 else 0)
    try:
        return dt.date(year, month, day or calendar.monthrange(year, month)[1])
    except (ValueError, IndexError, calendar.IllegalMonthError):
        return None


@dataclass
class Reading:
    """kind: 'code' (one of our own codes), 'gs1', 'number' (a record number or plain text) or 'foreign' (an address of somebody else)."""
    kind: str
    token: str | None = None
    parts: dict[str, str] = field(default_factory=dict)
    number: str | None = None
    problems: list[str] = field(default_factory=list)

    def expiry(self) -> dt.date | None:
        return read_date(self.parts.get("17", ""))


def problem(ai: str, value: str) -> str | None:
    rule = AIS[ai]
    if not value or len(value) > rule.longest or (rule.fixed and len(value) != rule.longest):
        return f"{rule.name} ({ai}) has the wrong length."
    if rule.digits and not (value.isascii() and value.isdigit()):
        return f"{rule.name} ({ai}) must be figures only."
    if not rule.digits and not CHARSET.match(value):
        return f"{rule.name} ({ai}) has characters that GS1 does not allow."
    if ai in CHECKED and not digit_ok(value):
        return f"The check digit of the {rule.name} ({ai}) is wrong."
    if rule.date and read_date(value) is None:
        return f"{rule.name} ({ai}) is not a date."
    return None


def _take(out: Reading, ai: str, value: str) -> None:
    if ai in out.parts and out.parts[ai] != value:
        out.problems.append(f"{AIS[ai].name} ({ai}) is there twice and differs.")
    out.parts.setdefault(ai, value)
    if wrong := problem(ai, value):
        out.problems.append(wrong)


def _elements(text: str) -> Reading:
    out, rest = Reading("gs1"), text
    while rest := rest.lstrip(GS):
        ai = next((rest[:n] for n in (2, 3) if rest[:n] in AIS), None)
        if ai is None:
            out.problems.append(f"The code has a part this system does not know, from “{rest[:4]}” on.")
            break
        rule, rest = AIS[ai], rest[len(ai):]
        if rule.fixed:
            value, rest = rest[:rule.longest], rest[rule.longest:]
        else:
            value, _, rest = rest.partition(GS)
        _take(out, ai, value)
    return out


def _brackets(text: str) -> Reading:
    out = Reading("gs1")
    for ai, value in re.findall(r"\((\d{2,4})\)(.*?)(?=\(\d{2,4}\)|$)", text):
        if ai in AIS:
            _take(out, ai, value.strip(GS + " "))
        else:
            out.problems.append(f"The code has a part this system does not know: ({ai}).")
    return out


def _link(text: str) -> Reading:
    """Our own short address, or a GS1 Digital Link of anybody: /01/<GTIN>[/22/..][/10/..][/21/..]?17=.."""
    url = urlsplit(text)
    steps = [unquote(s) for s in url.path.split("/") if s]
    if len(steps) >= 2 and steps[-2] == "c" and TOKEN.match(steps[-1].upper()):
        return Reading("code", token=steps[-1].upper())
    first = next((i for i, s in enumerate(steps) if s in ("01", "00", "414") and i + 1 < len(steps) and steps[i + 1].isdigit()), None)
    if first is None:
        return Reading("foreign", problems=["This is an address of another website, not a code of this system. It was not opened."])
    out, tail = Reading("gs1"), steps[first:]
    pairs = list(zip(tail[::2], tail[1::2]))
    pairs += [(k, unquote(v)) for k, _, v in (q.partition("=") for q in url.query.replace(";", "&").split("&")) if k in AIS]
    if len(tail) % 2:
        out.problems.append("The address ends in the middle of a part.")
    for ai, value in pairs:
        if ai not in AIS:
            out.problems.append(f"The address has a part this system does not know: {ai}.")
            continue
        if ai in ("01", "02") and value.isdigit() and len(value) in (8, 12, 13):
            value = value.zfill(14)
        _take(out, ai, value)
    return out


def read(text: str) -> Reading:
    """Any text from a camera, a handheld reader or a keyboard."""
    raw = "".join(c for c in text if c.isprintable() or c == GS).strip()
    aim = re.match(r"^\](\w\w)", raw)  # the reader says which kind of symbol it was
    body = raw[3:] if aim else raw
    if re.match(r"(?i)^https?://", body):
        return _link(body)
    if (m := re.match(r"(?i)^ADS:(\w+)$", body)) and TOKEN.match(m[1].upper()):
        return Reading("code", token=m[1].upper())
    if re.match(r"^\((\d{2,4})\)", body):
        return _brackets(body)
    plain = body.lstrip(GS)
    if GS in body or re.match(r"^(01|02)\d{14}", plain) or re.match(r"^00\d{18}$", plain) or (aim and aim[1] in ("d2", "C1", "Q3", "e0")):
        return _elements(plain)
    if plain.isascii() and plain.isdigit() and len(plain) in (12, 13, 14) and digit_ok(plain):
        # A retail number. It may also be somebody's own numbering, so the number itself stays known.
        return Reading("gs1", parts={"01": plain.zfill(14)}, number=plain)
    return Reading("number", number=plain.strip().upper())


# ---- writing ----------------------------------------------------------------------------------------------------------
# Fixed lengths first, so the code needs as few separators as possible.
ORDER = ("00", "01", "02", "11", "13", "15", "16", "17", "20", "410", "412", "414", "10", "21", "22", "30", "37", "240", "241", "400")


def _checked(parts: dict[str, str]) -> list[tuple[str, str]]:
    for ai, value in parts.items():
        wrong = problem(ai, value) if ai in AIS else f"({ai}) is not known."
        if wrong:
            raise Invalid(wrong, code="bad_gs1")
        if re.search(r"[()\[\]]", value):
            raise Invalid(f"{AIS[ai].name} has brackets in it. They cannot be told from those of the code: use the QR code of the record.", code="bad_gs1")
    return [(ai, parts[ai]) for ai in ORDER if ai in parts]


def bracketed(parts: dict[str, str]) -> str:
    """The line people read: (01)09506000134352(17)271231(10)B-77. The brackets are never in the symbol."""
    return "".join(f"({ai}){value}" for ai, value in _checked(parts))


def element_string(parts: dict[str, str]) -> str:
    """What the symbol holds after its FNC1: a separator follows every field of variable length but the last."""
    out, pairs = "", _checked(parts)
    for i, (ai, value) in enumerate(pairs):
        out += ai + value + ("" if AIS[ai].fixed or i == len(pairs) - 1 else GS)
    return out


def digital_link(base: str, parts: dict[str, str]) -> str:
    """GS1 Digital Link, uncompressed: the keys in the path in their fixed order, dates and the rest in the query."""
    have = dict(_checked(parts))
    if "01" not in have:
        raise Invalid("A GS1 Digital Link needs a GTIN.", code="bad_gs1")
    path = "".join(f"/{ai}/{quote(have[ai], safe='')}" for ai in ("01", "22", "10", "21") if ai in have)
    rest = "&".join(f"{ai}={quote(v, safe='')}" for ai, v in have.items() if ai not in ("01", "22", "10", "21"))
    return base.rstrip("/") + path + (f"?{rest}" if rest else "")


def identity(parts: dict[str, str]) -> str:
    """What is named, without what is only said about it: the same for a DataMatrix, a GS1-128 and a Digital Link of one batch."""
    return "".join(f"({ai}){parts[ai].upper() if ai != '21' else parts[ai]}" for ai in ("00", "01", "10", "21") if ai in parts)


def gs1_date(day: dt.date) -> str:
    return day.strftime("%y%m%d")
