"""Monaco's dark theme in the editors (interop/codeEditor.js): its strings lightened so the Git-style diff's
removed highlight (tokens.css --diff-removed-text, dark) stays readable (the owner's query history follow-up,
2026-11-29)."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "blazor"
EDITOR = ROOT / "interop" / "codeEditor.js"
TOKENS = ROOT / "SwissArmyBench.Web" / "wwwroot" / "css" / "tokens.css"


def luminance(colour: str) -> float:
    parts = [int(colour[i : i + 2], 16) / 255 for i in (0, 2, 4)]
    lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in parts]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def contrast(a: str, b: str) -> float:
    high, low = sorted((luminance(a), luminance(b)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def test_the_dark_editor_theme_is_ours_with_lighter_strings() -> None:
    text = EDITOR.read_text(encoding="utf-8")
    assert 'dark: "sab-dark"' in text and 'defineTheme("sab-dark"' in text
    string = re.search(r'DARK_STRING = "([0-9a-f]{6})"', text)
    assert string is not None
    tokens = TOKENS.read_text(encoding="utf-8")
    block = tokens[tokens.index('html[data-theme="dark"]') : tokens.index('html[data-theme="hc-light"]')]
    dark = re.findall(r"--diff-removed-text: #([0-9a-f]{6})", block)
    assert dark
    for background in dark:
        assert contrast(string.group(1), background) >= 7, background
    assert contrast("ce9178", "5a2428") < 7  # vs-dark's own string colour, as it was
