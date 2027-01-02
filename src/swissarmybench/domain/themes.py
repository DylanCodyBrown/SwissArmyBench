"""Colours readable by construction (WCAG 2): a colour's contrast against another, and a colour moved just far
enough from its background to meet a ratio, its hue kept. The kind colours (domain/kind_colours.py) and the
connection colours (domain/connection_colours.py) use it. The Analyze board's twenty themes and the user's
imported ones went with the Analyze page (2027-01-01).
"""

from __future__ import annotations

import re

HEX = re.compile(r"^#(?:[0-9a-fA-F]{6})$")


# ===== colour arithmetic (sRGB, WCAG 2 relative luminance) =====


def _rgb(color: str) -> tuple[float, float, float]:
    return tuple(int(color[i : i + 2], 16) / 255 for i in (1, 3, 5))  # type: ignore[return-value]


def _hex(rgb: tuple[float, float, float]) -> str:
    return "#" + "".join(f"{round(max(0.0, min(1.0, c)) * 255):02x}" for c in rgb)


def luminance(color: str) -> float:
    def channel(c: float) -> float:
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = (channel(c) for c in _rgb(color))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a: str, b: str) -> float:
    hi, lo = sorted((luminance(a), luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def _mix(color: str, toward: str, share: float) -> str:
    a, b = _rgb(color), _rgb(toward)
    return _hex((a[0] + (b[0] - a[0]) * share, a[1] + (b[1] - a[1]) * share, a[2] + (b[2] - a[2]) * share))


def readable(color: str, background: str, ratio: float) -> str:
    """`color`, moved toward black (on a light background) or white (on a dark one) just far enough to
    stand `ratio` apart from `background`. Its hue stays."""
    if contrast(color, background) >= ratio:
        return color
    target = "#000000" if luminance(background) > 0.18 else "#ffffff"
    low, high = 0.0, 1.0
    for _ in range(30):
        middle = (low + high) / 2
        if contrast(_mix(color, target, middle), background) >= ratio:
            high = middle
        else:
            low = middle
    return _mix(color, target, high)
