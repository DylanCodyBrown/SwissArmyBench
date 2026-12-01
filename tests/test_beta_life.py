"""The beta log catches every crash, reload and the app's own life (the owner, 2026-12-01: "several crashes
and
reloads that were not captured" / "The log need more comprehensive logging and even from the MCP server").

Each kind of line is made here and read back: the run before that crashed (Python's fatal error, an end with
no
clean stop), the loop held (tests/test_loop_lag.py), every request in a summary, the live sockets, the
windows,
an Allow the agent waited on, a notice of a failure, a background job that failed, a kernel interrupted, the
page's own events (errors, .NET's, the error bar, reloads, navigation, timings, its socket, its start), the
desktop
app's lines and the MCP server's (their own files), the file's first line, the export, and the shared caps.
And
none of them holds the made-up secret, value or path.
"""

from __future__ import annotations

import asyncio
import json
import os
import time
import zipfile
from pathlib import Path
from typing import Any

import pytest

from swissarmybench.adapters.beta_log import PREFIXES, BetaFiles, CrashWatch, ProcessLog
from swissarmybench.domain import beta_log as rules
from swissarmybench.mcp.calls_log import CallsLog
from swissarmybench.services import background

from .conftest import AUTH, make_client

SECRET = "Zq9-hunter2-SECRET"
VALUE = "Globex-Acme-77"
PATH = "/home/alice/clients/acme_q3.csv"
NAUGHTY = f"password={SECRET} value '{VALUE}' file {PATH}"
FORBIDDEN = (SECRET, VALUE, PATH, "alice", "acme_q3")


def logged(state: Path, prefix: str = "") -> list[dict[str, Any]]:
    out = []
    for path in sorted((state / "logs").glob(f"{prefix}*.jsonl")):
        out += [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    return out


def clean(state: Path) -> None:
    text = "".join(p.read_text(encoding="utf-8") for p in (state / "logs").glob("*.jsonl"))
    for word in FORBIDDEN:
        assert word not in text


@pytest.fixture(autouse=True)
def beta_on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SWISSARMYBENCH_BETA", "1")


def test_a_crash_before_this_run_is_said_at_the_next_start(tmp_path: Path) -> None:
    """A run's mark left behind (killed, the power) and Python's fatal error file: said once, with frames."""
    logs = tmp_path / "state" / "logs"
    running = logs / "running"
    running.mkdir(parents=True)
    (running / "server-999999.json").write_text(
        json.dumps({"version": "0.0.43", "started": time.time() - 90})
    )
    (running / "server-999999.fault").write_text(
        "Fatal Python error: Segmentation fault\n\nCurrent thread 0x1 (most recent call first):\n"
        '  File "C:\\Users\\alice\\swissarmybench\\services\\grids.py", line 120 in rows\n'
        '  File "C:\\Python312\\Lib\\asyncio\\events.py", line 88 in _run\n'
    )
    (running / "server-999998.json").write_text(json.dumps({"version": "0.0.43", "started": time.time() - 5}))
    with make_client(tmp_path):
        pass
    crashes = [e for e in logged(tmp_path / "state") if e["kind"] == "crash"]
    assert {e["what"] for e in crashes} == {"fatal", "unclean"}
    fatal = next(e for e in crashes if e["what"] == "fatal")
    assert fatal["error"].startswith("Fatal Python error: Segmentation fault")
    assert fatal["frames"] == [
        "python/asyncio/events.py:88 in _run",
        "swissarmybench/services/grids.py:120 in rows",
    ]
    assert fatal["version"] == "0.0.43" and fatal["ran_seconds"] >= 89
    # Read once: the marks are gone, and this run's own mark went with its clean stop.
    assert list(running.glob("*")) == []
    clean(tmp_path / "state")


def test_a_crash_watch_marks_its_run_and_takes_the_mark_away_at_a_clean_stop(tmp_path: Path) -> None:
    watch = CrashWatch(tmp_path, "mcp", lambda pid: False)
    watch.arm({"version": "1"})
    assert len(list((tmp_path / "running").glob("mcp-*.json"))) == 1
    watch.disarm()
    assert list((tmp_path / "running").glob("*")) == []
    assert rules.last_run(None, "", time.time()) is None


def test_every_request_is_counted_into_one_summary_line(tmp_path: Path) -> None:
    with make_client(tmp_path) as client:
        for _ in range(3):
            client.get("/datasets", headers=AUTH)
        client.get("/datasets/nothing-here/info", headers=AUTH)
    summaries = [e for e in logged(tmp_path / "state") if e["kind"] == "requests"]
    assert summaries, "the stop writes the counts it holds"
    routes = summaries[-1]["routes"]
    assert routes["GET /datasets 200"][0] == 3
    assert all(len(v) == 3 for v in routes.values())  # count, total ms, worst ms


def test_sockets_windows_approvals_and_failure_notices(tmp_path: Path) -> None:
    with make_client(tmp_path) as client:
        ctx = client.app.state.ctx  # type: ignore[attr-defined]
        with client.websocket_connect(
            "/ws?page=tables", headers={"Host": "127.0.0.1:8765"} | AUTH, subprotocols=["swissarmybench"]
        ) as socket:
            socket.send_text('{"type":"focus"}')
            time.sleep(0.1)
        time.sleep(0.1)

        async def asked() -> None:
            approvals = ctx.agent.approvals
            approvals.waited("export", 1.5, "declined")
            await ctx.live.broadcast({"type": "project_installs", "state": "failed", "error": NAUGHTY})
            await ctx.live.broadcast({"type": "pop_outs", "popped": [{"key": "table:3"}], "mains": 1})

        assert client.portal is not None
        client.portal.call(asked)
    every = logged(tmp_path / "state")
    sockets = [e for e in every if e["kind"] == "socket"]
    assert [e["event"] for e in sockets][:2] == ["open", "close"] and sockets[0]["window"] == "tables"
    assert "seconds" in sockets[1]
    assert any(e["kind"] == "window" and e["event"] == "focus" for e in every)
    assert any(e["kind"] == "window" and e["event"] == "pop_outs" and e["window"] == "1_out" for e in every)
    approval = next(e for e in every if e["kind"] == "approval")
    assert approval == approval | {"action": "export", "seconds": 1.5, "answer": "declined", "who": "agent"}
    notice = next(e for e in every if e["kind"] == "notice")
    assert notice["type"] == "project_installs"
    clean(tmp_path / "state")


def test_a_background_job_that_fails_is_an_error_where_task(tmp_path: Path) -> None:
    with make_client(tmp_path) as client:

        async def fails() -> None:
            async def job() -> None:
                raise ValueError(NAUGHTY)

            background.keep(job(), "a made-up job")
            await asyncio.sleep(0.05)

        assert client.portal is not None
        client.portal.call(fails)
    errors = [e for e in logged(tmp_path / "state") if e["kind"] == "error" and e.get("where") == "task"]
    assert errors and errors[0]["type"] == "ValueError"
    assert any(f.endswith(" in job") for f in errors[0]["frames"])  # a file not the app's: its name hidden
    clean(tmp_path / "state")


def test_the_pages_own_events_are_kept_in_their_shape(tmp_path: Path) -> None:
    sent = [
        {
            "what": "error",
            "page": "tables",
            "message": NAUGHTY,
            "stack": "at f (http://127.0.0.1:1/blazor/js/a.js:1:2)",
        },
        {"what": "rejection", "page": "tables", "message": "failed to fetch"},
        {
            "what": "dotnet",
            "page": "scripts",
            "message": "crit: Unhandled exception rendering component",
            "stack": "",
        },
        {
            "what": "error-ui",
            "page": "scripts",
            "message": "The page showed: Something went wrong in the page.",
        },
        {"what": "reload", "page": "home", "asked": False},
        {"what": "navigation", "page": "tables", "from": "home", "to": "tables", "ms": 420},
        {
            "what": "timing",
            "page": "tables",
            "action": "button.btn.primary",
            "first_ms": 35,
            "settled_ms": 820,
        },
        {"what": "socket", "page": "home", "event": "dropped", "seconds": 61.25, "code": 1006},
        {"what": "socket", "page": "home", "event": "back", "tries": 2},
        {"what": "boot", "page": "home", "ms": 2400, "wasm_ms": 900},
        {"what": "window", "page": "home", "event": "close", "at": "2026-12-01T10:00:00.000Z"},
        {"what": "made-up", "page": "x", "message": NAUGHTY},
        {
            "what": "timing",
            "page": "tables",
            "action": "button",
            "first_ms": "not a number",
            "secret": SECRET,
        },
    ]
    with make_client(tmp_path) as client:
        answer = client.post("/beta/page-events", json={"events": sent}, headers=AUTH)
        assert answer.status_code == 200 and answer.json()["kept"] == 12
    pages = [e for e in logged(tmp_path / "state") if e["kind"] == "page"]
    whats = [e["what"] for e in pages]
    assert whats == [
        "error", "rejection", "dotnet", "error-ui", "reload", "navigation", "timing", "socket", "socket",
        "boot",
        "window", "timing",
    ]  # fmt: skip
    assert pages[0]["frames"] == ["f @ /blazor/js/a.js:1:2"]
    assert pages[4]["asked"] is False and pages[5]["ms"] == 420 and pages[6]["settled_ms"] == 820
    assert pages[7] == pages[7] | {"seconds": 61.2, "code": 1006} and pages[10]["at"].startswith("2026-12-01")
    assert "first_ms" not in pages[11] and "secret" not in pages[11]
    clean(tmp_path / "state")


def test_the_mcp_server_says_each_call_and_the_app_gone_and_back(tmp_path: Path) -> None:
    log = ProcessLog(tmp_path, "mcp", {"version": "9.9"}, lambda pid: False, variable="1")
    calls = CallsLog(log)
    log.started()

    class CommandError(Exception):
        pass

    def refused() -> Any:
        raise CommandError(f"422: The table {VALUE} has no column. Pick another.")

    def gone() -> Any:
        raise CommandError("Swiss Army Bench isn't running. Start it with the swissarmybench command.")

    def timed_out() -> Any:
        raise CommandError("The server did not answer within 240 seconds.")

    def broken() -> Any:
        raise KeyError("x")

    assert calls.call("datasets_list", [], lambda: "[]") == "[]"
    for run in (refused, gone, timed_out, broken):
        with pytest.raises(Exception):  # noqa: B017 (each raised again as it came)
            calls.call("table_rows", ["grid", "limit"], run)
    assert calls.call("datasets_list", [], lambda: "[]") == "[]"
    log.stopped()
    lines = logged(tmp_path, "mcp")
    assert lines[0]["kind"] == "file" and lines[0]["version"] == "9.9"
    said = [(e.get("event"), e.get("outcome")) for e in lines if e["kind"] == "mcp"]
    assert said == [
        ("call", "ok"), ("call", "refused"), ("unreachable", None), ("call", "unreachable"),
        ("reached", None),
        ("call", "timeout"), ("call", "error"), ("call", "ok"),
    ]  # fmt: skip
    refusal = next(e for e in lines if e.get("outcome") == "refused")
    assert (
        refusal["type"] == "status 422"
        and refusal["args"] == ["grid", "limit"]
        and VALUE not in json.dumps(lines)
    )
    assert [e["kind"] for e in lines if e["kind"] in ("start", "stop")] == ["start", "stop"]


def test_the_desktop_apps_own_lines_and_its_uncaught_errors(tmp_path: Path) -> None:
    log = ProcessLog(tmp_path, "desktop", {"version": "9.9", "qt": "6.12"}, lambda pid: False, variable="1")
    log.started()
    log.event(
        {"kind": "desktop", "event": "page_process_ended", "status": "CrashedTerminationStatus", "code": 11}
    )
    log.event({"kind": "desktop", "event": "load", "outcome": "loaded", "made_ms": 40, "loaded_ms": 900})
    try:
        raise RuntimeError(NAUGHTY)
    except RuntimeError as error:
        log.error(error, "desktop")
    log.stopped()
    lines = logged(tmp_path, "desktop")
    kinds = [(e["kind"], e.get("event") or e.get("where")) for e in lines]
    assert ("desktop", "page_process_ended") in kinds and ("error", "desktop") in kinds
    assert all(word not in json.dumps(lines) for word in FORBIDDEN)


def test_beta_mode_off_writes_nothing_from_the_other_processes(tmp_path: Path) -> None:
    log = ProcessLog(tmp_path, "mcp", {"version": "9.9"}, lambda pid: False, variable="0")
    log.started()
    log.event({"kind": "mcp", "event": "call"})
    log.stopped()
    assert not (tmp_path / "logs").exists() or list((tmp_path / "logs").glob("*.jsonl")) == []


def test_the_log_reads_exports_and_caps_every_processs_files_together(tmp_path: Path) -> None:
    folder = tmp_path / "logs"
    server = BetaFiles(folder, 64 * 1024, 7, prefix="beta", header={"version": "1"})
    mcp = BetaFiles(folder, 64 * 1024, 7, prefix="mcp", header={"version": "1"})
    server.write({"time": "2026-12-01T10:00:00.000+00:00", "kind": "start"})
    mcp.write({"time": "2026-12-01T10:00:01.000+00:00", "kind": "mcp", "event": "call"})
    server.flush()
    mcp.flush()
    read = server.read()
    assert [e.get("source") for e in read if e["kind"] != "file"] == [None, "mcp"]
    made = server.zip_to(str(tmp_path / "beta.zip"), [], False)
    with zipfile.ZipFile(made["path"]) as archive:
        names = archive.namelist()
        readme = archive.read("README.txt").decode()
    assert any(n.startswith("logs/mcp-") for n in names) and any(n.startswith("logs/beta-") for n in names)
    for kind in (
        "crash",
        "lag",
        "requests",
        "socket",
        "window",
        "approval",
        "notice",
        "desktop",
        "mcp",
        "file",
    ):
        assert f"  {kind}" in readme
    assert set(PREFIXES) == {"beta", "mcp", "desktop"}
    # The cap holds for every file together: the oldest parts go, whichever process wrote them.
    for n in range(2, 9):
        old = folder / f"mcp-2026-11-0{n}-01.jsonl"
        old.write_text("x" * 20000)
        os.utime(old, (time.time() - 3600, time.time() - 3600))
    server.write({"time": "2026-12-01T10:00:02.000+00:00", "kind": "stop"})
    server.flush()
    (folder / "beta-2026-12-02-01.jsonl").unlink(missing_ok=True)
    server.part_bytes = 1  # the next write starts a new part, which prunes
    server.write({"time": "2026-12-01T10:00:03.000+00:00", "kind": "stop"})
    server.flush()
    assert sum(p.stat().st_size for p in folder.glob("*.jsonl")) <= 64 * 1024 + 4096


def test_a_kernel_interrupt_is_a_process_event() -> None:
    entry = rules.process("kernel", "interrupt", None, 3.2)
    assert entry == {"kind": "process", "process": "kernel", "event": "interrupt", "seconds": 3.2}
