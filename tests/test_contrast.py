"""Every theme's token pairs meet contrast targets (plan section 13, M8 acceptance).

Reads the four theme blocks from the front end's tokens.css and checks WCAG 2 contrast ratios:
text on its backgrounds at least 4.5:1 (7:1 in the high-contrast themes), interface parts such
as borders, focus rings and meter fills at least 3:1. A new token or a tweaked color that
breaks a pair fails here before anyone sees it.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

CSS = (
    Path(__file__).resolve().parents[1] / "blazor" / "SwissArmyBench.Web" / "wwwroot" / "css" / "tokens.css"
).read_text(encoding="utf-8")
THEMES = ("light", "dark", "hc-light", "hc-dark")

# (foreground token, background token, minimum normal, minimum high contrast)
TEXT_PAIRS = [
    ("fg", "bg"),
    ("fg", "surface"),
    ("fg", "surface-2"),
    ("fg", "raised"),
    ("muted", "bg"),
    ("muted", "surface"),
    ("muted", "raised"),
    ("accent", "bg"),
    ("accent", "surface"),
    ("accent-fg", "accent"),
    ("fg", "accent-soft"),
    ("on", "bg"),  # on and selected: their own accent, never the error red (the owner, 2026-11-29)
    ("on-fg", "on"),
    ("fg", "on-soft"),
    ("fg", "selected"),
    ("fg", "highlight"),
    ("fg", "changed"),
    ("fg", "row-hover"),
    ("error", "bg"),
    ("error", "error-soft"),
    ("warn", "bg"),
    ("warn", "warn-soft"),
    ("ok", "bg"),
    ("ok", "surface"),
    ("ok-fg", "ok"),
    ("agent", "bg"),
    ("agent", "agent-soft"),
]
UI_PAIRS = [
    ("border-strong", "bg"),
    ("focus", "bg"),
    ("focus", "surface"),
    ("accent", "accent-soft"),
    ("on", "on-soft"),
    ("on", "surface"),  # the rail's current bar and a main action beside the panels (the owner, 2026-11-29)
    ("on", "surface-2"),
    ("busy-spin", "raised"),  # the loading state's spinner (loading.ts, 2026-11-18)
    ("busy-spin", "busy-track"),
]
CATEGORY_PAIRS = [(f"cat-{i}", "bg") for i in range(1, 9)]


def theme_tokens(theme: str) -> dict[str, str]:
    selector = re.escape(f'html[data-theme="{theme}"]')
    block = re.search(selector + r"\s*\{(.*?)\n\}", CSS, re.S)
    assert block, f"no block for {theme}"
    return dict(re.findall(r"--([a-z0-9-]+):\s*(#[0-9a-fA-F]{6})", block.group(1)))


def luminance(hex_color: str) -> float:
    channels = [int(hex_color[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    linear = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def ratio(a: str, b: str) -> float:
    la, lb = sorted((luminance(a), luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


@pytest.mark.parametrize("theme", THEMES)
def test_text_contrast(theme: str) -> None:
    tokens = theme_tokens(theme)
    minimum = 7.0 if theme.startswith("hc") else 4.5
    failures = [
        f"{fg} on {bg}: {ratio(tokens[fg], tokens[bg]):.2f}"
        for fg, bg in TEXT_PAIRS
        if ratio(tokens[fg], tokens[bg]) < minimum
    ]
    assert not failures, f"{theme} text below {minimum}:1 -> " + "; ".join(failures)


@pytest.mark.parametrize("theme", THEMES)
def test_interface_and_chart_contrast(theme: str) -> None:
    tokens = theme_tokens(theme)
    failures = [
        f"{fg} on {bg}: {ratio(tokens[fg], tokens[bg]):.2f}"
        for fg, bg in UI_PAIRS + CATEGORY_PAIRS
        if ratio(tokens[fg], tokens[bg]) < 3.0
    ]
    assert not failures, f"{theme} interface below 3:1 -> " + "; ".join(failures)


def test_every_theme_defines_the_same_tokens() -> None:
    names = [set(theme_tokens(t)) for t in THEMES]
    assert all(n == names[0] for n in names), "themes define different token sets"


# A rule for an on or selected state (a pressed toggle, a chosen pill, a selected row, card or tab).
STATE = re.compile(r'\[aria-(pressed|selected)="true"\]|\.(selected|on|active|pressed|chosen|current)\b')


def test_on_and_selected_states_never_wear_the_red() -> None:
    """The visual review's finding 2: red (the accent, the errors') read as a problem on every pressed toggle;
    an on or selected state wears the --on tokens, in every theme."""
    folder = Path(__file__).resolve().parents[1] / "blazor" / "SwissArmyBench.Web" / "wwwroot" / "css"
    red = []
    for sheet in sorted(folder.glob("*.css")):
        text = re.sub(r"/\*.*?\*/", "", sheet.read_text(encoding="utf-8"), flags=re.S)
        for rule in re.finditer(r"([^{}]+)\{([^{}]*)\}", text):
            selector, body = rule.group(1).strip(), rule.group(2)
            if STATE.search(selector) and "var(--accent" in body:
                red.append(f"{sheet.name}: {selector}")
    assert red == []
    for theme in THEMES:
        assert {"on", "on-soft", "on-fg"} <= theme_tokens(theme).keys(), theme


# The page's one main action and the rail's current bar (the owner, 2026-11-29: "Steel blue for both"), and
# Fluent's accent fill that its own main buttons and checked boxes read.
MAIN = {
    ("app.css", ".btn.primary"),
    ("app.css", ".nav-rail-item.current::before"),
    ("app.css", ".analyze-big-verb"),
    ("canvas.css", ".cvs-run .cvs-play"),
    ("canvas.css", ".cvs-run .cvs-play-more"),
    ("canvas.css", ".cvs-run .cvs-play.running"),
}


def _rules(sheet: str) -> dict[str, str]:
    folder = Path(__file__).resolve().parents[1] / "blazor" / "SwissArmyBench.Web" / "wwwroot" / "css"
    text = re.sub(r"/\*.*?\*/", "", (folder / sheet).read_text(encoding="utf-8"), flags=re.S)
    return {m.group(1).strip(): m.group(2) for m in re.finditer(r"([^{}]+)\{([^{}]*)\}", text)}


def test_the_main_action_and_the_rails_current_bar_are_steel_blue() -> None:
    """Red means only an error or a destructive action: the main action button and the rail's current-page bar
    wear the --on steel blue in every theme, and a danger button keeps the error red."""
    for sheet, selector in sorted(MAIN):
        body = _rules(sheet)[selector]
        assert "var(--accent" not in body, f"{sheet}: {selector}"
        assert "var(--on" in body, f"{sheet}: {selector}"
    fluent = _rules("fluent-theme.css")["body"]
    assert "--accent-fill-rest: var(--on)" in fluent
    assert "--foreground-on-accent-rest: var(--on-fg)" in fluent
    assert "var(--error)" in _rules("app.css")[".btn.danger"]
    for theme in ("light", "dark"):
        tokens = theme_tokens(theme)
        assert tokens["on"] != tokens["accent"] and tokens["on"] != tokens["error"], theme
