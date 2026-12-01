"""Embedded pages run in a process of their own (the owner, 2026-12-01: "app canvases get their own
threads"): a frame busy for 2 s freezes the page around it only when it shares the page's site. The control,
a frame of the app's own site, holds the page; an HTML cell's sandboxed frame (/blazor/design.html, as the
Workbench and a document's preview draw it, and a code app's live page) and a frame of another site
(localhost) leave it answering within 100 ms. A canvas playing and a widget running are still framed from the
app's own site (Streamlit's upload needs its cookie there): they share the page's process.
"""

from __future__ import annotations

import json
import time
from typing import Any

import pytest
from playwright.sync_api import Browser, Page

from .conftest import open_page

BUSY = (
    "<script>setTimeout(function(){var t=performance.now();while(performance.now()-t<2000){}},300)</script>"
)


def _held(page: Page, src: str, sandbox: bool) -> float:
    """The longest the page took to answer while the frame at `src` was busy (ms)."""
    page.evaluate(
        """([src, sandbox, html]) => { const f = document.createElement('iframe'); f.id = 'busy';
            if (sandbox) f.setAttribute('sandbox', 'allow-scripts');
            addEventListener('message', function take(e) { if (e.source !== f.contentWindow) return;
              removeEventListener('message', take); f.contentWindow.postMessage(html, '*');
              window.__busyAt = 1; });
            f.src = src; document.body.append(f); }""",
        [src, sandbox, BUSY],
    )
    page.wait_for_function("window.__busyAt === 1", timeout=15_000)
    worst = 0.0
    ends = time.monotonic() + 2.6
    while time.monotonic() < ends:
        began = time.perf_counter()
        page.evaluate("1")
        worst = max(worst, (time.perf_counter() - began) * 1000)
        page.wait_for_timeout(50)
    page.evaluate("document.getElementById('busy').remove(); delete window.__busyAt")
    return worst


@pytest.mark.parametrize(
    ("where", "sandbox", "frees"),
    [("same site", False, False), ("sandboxed", True, True), ("other loopback name", False, True)],
)
def test_a_busy_frame_holds_the_page_only_on_its_own_site(
    browser: Browser, server: dict[str, Any], where: str, sandbox: bool, frees: bool
) -> None:
    page = open_page(browser, server)
    try:
        page.wait_for_selector(".nav-rail a")
        host = "localhost" if where == "other loopback name" else "127.0.0.1"
        src = f"http://{host}:{server['port']}/blazor/design.html"
        held = _held(page, src, sandbox)
        if frees:
            assert held < 100, json.dumps({where: held})
        else:
            assert held > 1000, json.dumps({where: held})  # the control: the measure sees a shared process
    finally:
        page.close()
