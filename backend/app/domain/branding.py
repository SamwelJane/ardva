"""The colours a company may choose for its workspace. A colour is refused when text on it, or a mark in it, could not be
read (WCAG 2.2 AA), and when the main button would look like the red of a failure. The colours of a state are fixed.

The same sums run in frontend/src/lib/theme.ts to show the answer while a colour is being chosen; this one decides."""

from __future__ import annotations

from .errors import Invalid

FONTS = ("system", "arial", "verdana", "georgia")
WHITE = "#ffffff"
SUBTLE = "#f4f6fa"    # the tinted surface of the screens: links stand on it too
FAILURE = "#b42318"   # --bad of the screens
PRIMARY, SECONDARY, ACCENT, TOO_RED = 4.5, 7.0, 3.0, 0.11


def _linear(colour: str) -> list[float]:
    return [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in (int(colour[i:i + 2], 16) / 255 for i in (1, 3, 5))]


def contrast(a: str, b: str) -> float:
    """The WCAG contrast of two #rrggbb colours, 1 to 21."""
    light, dark = sorted((0.2126 * r + 0.7152 * g + 0.0722 * bl for r, g, bl in (_linear(a), _linear(b))), reverse=True)
    return (light + 0.05) / (dark + 0.05)


def difference(a: str, b: str) -> float:
    """How far apart two colours look: the distance in OKLab, 0 to about 1."""
    def lab(colour: str) -> tuple[float, float, float]:
        r, g, b_ = _linear(colour)
        x, y, z = ((0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b_) ** (1 / 3),
                   (0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b_) ** (1 / 3),
                   (0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b_) ** (1 / 3))
        return (0.2104542553 * x + 0.7936177850 * y - 0.0040720468 * z, 1.9779984951 * x - 2.4285922050 * y + 0.4505937099 * z,
                0.0259040371 * x + 0.7827717662 * y - 0.8086757660 * z)
    return sum((p - q) ** 2 for p, q in zip(lab(a), lab(b), strict=True)) ** 0.5


def problems(primary: str | None, secondary: str | None, accent: str | None) -> dict[str, str]:
    """What is wrong with each colour. None is the platform's own colour and always right."""
    out: dict[str, str] = {}
    if primary:
        if min(contrast(primary, WHITE), contrast(primary, SUBTLE)) < PRIMARY:
            out["primary_colour"] = "Too light: white text on a button, and links on a page, would be hard to read. Choose a darker colour."
        elif difference(primary, FAILURE) < TOO_RED:
            out["primary_colour"] = "Too close to the red that means failed or overdue. Use it for the menu or as the accent instead."
    if secondary and contrast(secondary, WHITE) < SECONDARY:
        out["secondary_colour"] = "Too light: the white words of the menu would be hard to read. Choose a darker colour."
    if accent and contrast(accent, WHITE) < ACCENT:
        out["accent_colour"] = "Too light to be seen on a white page. Choose a darker colour."
    return out


def check(primary: str | None, secondary: str | None, accent: str | None) -> None:
    found = problems(primary, secondary, accent)
    if found:
        raise Invalid("These colours cannot be used.", code="bad_branding", details={"fields": found})
