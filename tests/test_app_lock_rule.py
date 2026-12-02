"""One lock, drawn by the shell (the owner, 2026-12-01: "work on one uniform way to lock the whole app"): the
shell's Layout/AppLockOverlay is the only blocking overlay. No page makes itself inert or draws a busy
cover over the window of its own; a new full-window layer in the CSS is one of the known kinds (a dialog,
a menu, a palette, the tour, What's New, a closed area's gate, the Canvas's full screen) or the app's
lock, never a page's own lock.
"""

from __future__ import annotations

import re
from pathlib import Path

WEB = Path(__file__).resolve().parents[1] / "blazor" / "SwissArmyBench.Web"
LOCK = "Layout/AppLockOverlay.razor"
# The full-window layers that are not a lock: each lets the user act (a dialog, a menu, a palette, the
# tour) or is the frame itself; .app-lock is the one lock.
FULL_WINDOW = {
    ".page-frame",
    ".dialog-shade",
    ".whatsnew-shade",
    ".menu-shade",
    ".wb-lineage-shade",
    ".app-lock",
    ".wb-palette-shade",
    ".gate-cover",
    ".palette-shade",
    ".pin-reader",  # a pinned document read full screen: the user reads and edits it (2026-12-02)
}
RULE = re.compile(r"([^{}]+)\{([^{}]*)\}")


def _razor() -> list[Path]:
    return [p for p in WEB.rglob("*.razor") if "/obj/" not in p.as_posix() and "/bin/" not in p.as_posix()]


def test_no_page_makes_itself_inert_or_draws_a_lock_of_its_own() -> None:
    found = []
    for path in _razor():
        name = path.relative_to(WEB).as_posix()
        text = path.read_text(encoding="utf-8")
        if name in (LOCK, "Layout/MainLayout.razor", "Components/Busy.razor"):
            continue
        if "inert=" in text or re.search(r'role="alertdialog"[^>]*aria-busy', text):
            found.append(name)
    assert found == []


def test_the_shell_draws_the_one_lock() -> None:
    layout = (WEB / "Layout" / "MainLayout.razor").read_text(encoding="utf-8")
    assert layout.count("<AppLockOverlay />") == 1
    assert 'inert="@AppLock.Showing"' in layout


def test_every_full_window_layer_is_a_known_kind() -> None:
    layers = set()
    for css in (WEB / "wwwroot" / "css").glob("*.css"):
        for match in RULE.finditer(css.read_text(encoding="utf-8")):
            body = match.group(2)
            if "position: fixed" in body and re.search(r"inset:\s*0(\s|;)", body):
                selector = match.group(1).strip().splitlines()[-1].strip()
                layers.add(selector.split(",")[0].split(" ")[0])
    # The Canvas and a History change's difference full screen are a view of their own, not a layer over one.
    views = {".tour-shade", ".canvas-full", ".tour", ".history-diff.full"}
    assert layers - FULL_WINDOW - views == set(), layers
