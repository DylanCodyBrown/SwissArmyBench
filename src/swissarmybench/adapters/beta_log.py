"""The beta log's files (domain/beta_log.py has the rules): one JSON line per event in the state folder's
`logs/` folder, written by a thread of its own so no request ever waits on the disk.

  logs/beta-2026-11-15-01.jsonl   a day's events, in parts of a tenth of the cap each (the server's)
  logs/mcp-2026-11-15-01.jsonl    the MCP server's own lines (its own process: it logs when the app is down)
  logs/desktop-2026-11-15-01.jsonl  the desktop app's own lines (its windows, its page processes)
  logs/running/<process>-<pid>.json   a process running now: removed at its clean stop; left behind, the next
                                  start of its kind says the last run ended in a crash
  logs/running/<process>-<pid>.fault  Python's own fatal error (faulthandler) for that process, read the same
  way
  logs/pictures/<note id>.png     a note's picture, only when the user ticked "Attach a picture"
  beta.json                       beta mode, on or off, as the user last set it (the state folder)

Kept: about the last 7 days, at most about 20 MB for every file together (the oldest part goes first,
whichever process wrote it). A full queue drops the event rather than wait. Nothing is sent anywhere;
"Export beta log…" writes one zip where the user picks.
"""

from __future__ import annotations

import faulthandler
import json
import logging
import os
import queue
import threading
import time
import zipfile
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from swissarmybench.adapters.atomic_files import replacing

QUEUE_SIZE = 2000
# Each process's own files, by their first word: the server's, the MCP server's, the desktop app's.
PREFIXES: tuple[str, ...] = ("beta", "mcp", "desktop")
README = (
    "A beta log of the app. No cell values, SQL, code, secrets or full paths; table and column names\n"
    "are aliases (table#1, col#3). Pictures are here only if a note's 'Attach a picture' was ticked.\n"
    "Send this zip to Claude.\n"
    "\n"
    "logs/beta-*.jsonl     the app's server; logs/mcp-*.jsonl the MCP server the agent talks to;\n"
    "logs/desktop-*.jsonl  the desktop app (its windows). One JSON line an event; its `kind` says what:\n"
    "  file       the first line of each file: the version and when the process started\n"
    "  start, stop  a process started, or stopped cleanly (its version, OS and Python)\n"
    "  crash      the run before ended badly: `fatal` (Python's own fatal error, its frames) or `unclean`\n"
    "             (killed, the power, a crash below Python); its version and how long it ran\n"
    "  error      an exception nobody expected: `where` is request, logger, loop, task (a background job),\n"
    "             desktop or mcp; its type, its words redacted, its frames as file:line\n"
    "  refused    a request answered 4xx: the route's pattern, the status, the error's words\n"
    "  slow       one request slower than 2 s to answer: its route's pattern and milliseconds\n"
    '  requests   every request of five minutes in one line: "GET /route 200": [count, total ms, worst ms]\n'
    "  lag        the server's event loop held past 250 ms: how long, what ran (frames), the requests\n"
    "             waiting on it\n"
    "  process    a child process: start, end, crash, failed, restart, interrupt, timeout; its exit code\n"
    "             and seconds\n"
    "  socket     a window's live connection opened or closed (how long it lived, its close code)\n"
    "  window     a window came to the front, popped out or came back\n"
    "  page       what a page saw: error, rejection, dotnet (a .NET exception), error-ui (the page's\n"
    "             'Something went wrong' bar), reload (asked or not), navigation (from, to, ms), socket\n"
    "             (dropped, back), timing (a click to the page's first change and to it settling), boot,\n"
    "             longtask (the page's own thread held past 100 ms: no hover, no click; the last click)\n"
    "  approval   an Allow the agent waited on: what for, how long, the answer\n"
    "  notice     a notice that told the user something failed: its type and words\n"
    "  desktop    the desktop app: a window made (ms), its page process ended (crashed, killed, out of\n"
    "             memory), the page process's memory where Qt gives it\n"
    "  mcp        the MCP server: each tool call (name, ms, outcome: ok, refused, error, timeout,\n"
    "             unreachable; argument names only), the app not reached and reached again\n"
    "  note       a note left with right-click (the user's own words), dropped: events past the rate cap\n"
)


class BetaFiles:
    """The log's folder: a writer thread fed by a queue, rotation, reading back, clearing and the zip."""

    def __init__(
        self,
        folder: Path | None,
        max_bytes: int,
        days: int,
        now: Callable[[], float] = time.time,
        prefix: str = "beta",
        header: dict[str, Any] | None = None,
    ) -> None:
        self.folder = folder
        self.prefix = prefix
        self.header = header  # the first line of each new file: the version, when this process started
        self.max_bytes = max(max_bytes, 64 * 1024)
        self.part_bytes = max(self.max_bytes // 10, 16 * 1024)
        self.days = days
        self._now = now
        self._queue: queue.Queue[str] = queue.Queue(QUEUE_SIZE)
        self._thread: threading.Thread | None = None
        self._start = threading.Lock()
        self._disk = threading.Lock()  # the writer, clear and the zip take turns
        self.dropped = 0

    # ----- writing -----

    def write(self, entry: dict[str, Any]) -> bool:
        """Queue one event; False when the folder is off or the queue is full (the event is dropped)."""
        if self.folder is None:
            return False
        self._ensure_thread()
        try:
            self._queue.put_nowait(json.dumps(entry, ensure_ascii=False, default=str, separators=(",", ":")))
        except queue.Full:
            self.dropped += 1
            return False
        return True

    def _ensure_thread(self) -> None:
        with self._start:
            if self._thread is None or not self._thread.is_alive():
                self._thread = threading.Thread(target=self._run, name="beta-log", daemon=True)
                self._thread.start()

    def _run(self) -> None:
        while True:
            lines = [self._queue.get()]
            while len(lines) < 200:
                try:
                    lines.append(self._queue.get_nowait())
                except queue.Empty:
                    break
            try:
                with self._disk:
                    self._append(lines)
            except OSError:
                pass  # a full or locked disk: the events are lost, the app goes on
            finally:
                for _ in lines:
                    self._queue.task_done()

    def _parts(self, prefix: str | None = None) -> list[Path]:
        """This process's own parts (or another prefix's), oldest first."""
        if self.folder is None or not self.folder.is_dir():
            return []
        return sorted(self.folder.glob(f"{prefix or self.prefix}-*.jsonl"))

    def _every_part(self) -> list[Path]:
        """Every process's parts, oldest first by their day and number (the name), then the prefix."""
        parts = [p for prefix in PREFIXES for p in self._parts(prefix)]
        return sorted(parts, key=lambda p: (p.name.split("-", 1)[1], p.name))

    def _current(self) -> Path:
        if self.folder is None:
            raise ValueError("The beta log has no folder.")
        day = datetime.fromtimestamp(self._now(), UTC).strftime("%Y-%m-%d")
        today = [p for p in self._parts() if p.name.startswith(f"{self.prefix}-{day}-")]
        if today and today[-1].stat().st_size < self.part_bytes:
            return today[-1]
        number = int(today[-1].stem.rsplit("-", 1)[1]) + 1 if today else 1
        return self.folder / f"{self.prefix}-{day}-{number:02d}.jsonl"

    def _append(self, lines: list[str]) -> None:
        if self.folder is None:
            raise ValueError("The beta log has no folder.")
        self.folder.mkdir(parents=True, exist_ok=True)
        path = self._current()
        new = not path.exists()
        if new and self.header is not None:
            lines = [json.dumps({"kind": "file", **self.header}, separators=(",", ":")), *lines]
        with path.open("a", encoding="utf-8") as handle:
            handle.write("\n".join(lines) + "\n")
        if new:
            self._prune()

    def _prune(self) -> None:
        """Parts older than the days kept go; then the oldest, while the whole is over the cap."""
        oldest = self._now() - self.days * 86400
        own = self._parts()[-1:]  # the part this process writes now is never taken
        parts = [p for p in self._every_part() if p not in own]
        for path in list(parts):
            if _mtime(path) < oldest:
                _unlink(path)
                parts.remove(path)
        while parts and sum(_size(p) for p in [*parts, *own]) > self.max_bytes:
            _unlink(parts.pop(0))
        pictures = sorted(self._pictures(), key=lambda p: p.stat().st_mtime)
        while pictures and (
            pictures[0].stat().st_mtime < oldest or sum(p.stat().st_size for p in pictures) > self.max_bytes
        ):
            pictures.pop(0).unlink(missing_ok=True)

    def flush(self, timeout: float = 5.0) -> None:
        """Wait (at most `timeout`) until every queued event is on disk."""
        deadline = time.monotonic() + timeout
        with self._queue.all_tasks_done:
            while self._queue.unfinished_tasks and time.monotonic() < deadline:
                self._queue.all_tasks_done.wait(0.05)

    # ----- pictures -----

    def _pictures(self) -> list[Path]:
        if self.folder is None or not (self.folder / "pictures").is_dir():
            return []
        return sorted((self.folder / "pictures").glob("*.png"))

    def save_picture(self, note_id: str, data: bytes) -> str:
        if self.folder is None:
            raise ValueError("The beta log has no folder.")
        with self._disk:
            folder = self.folder / "pictures"
            folder.mkdir(parents=True, exist_ok=True)
            (folder / f"{note_id}.png").write_bytes(data)
        return f"pictures/{note_id}.png"

    def pictures(self) -> list[str]:
        return [f"pictures/{p.name}" for p in self._pictures()]

    # ----- reading, clearing, the zip -----

    def read(self) -> list[dict[str, Any]]:
        """Every event kept, oldest first."""
        self.flush()
        events: list[dict[str, Any]] = []
        with self._disk:
            for path in self._every_part():
                source = path.name.split("-", 1)[0]
                for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
                    try:
                        event = json.loads(line)
                    except ValueError:
                        continue  # a line cut short by a crash
                    if source != "beta" and isinstance(event, dict):
                        event["source"] = source
                    events.append(event)
        return sorted(events, key=lambda e: str(e.get("time", "")) if isinstance(e, dict) else "")

    def size(self) -> dict[str, int]:
        parts, pictures = self._every_part(), self._pictures()
        return {
            "files": len(parts),
            "bytes": sum(p.stat().st_size for p in parts),
            "pictures": len(pictures),
        }

    def clear(self) -> int:
        """Remove every log file and picture; how many files went."""
        self.flush()
        removed = 0
        with self._disk:
            for path in [*self._every_part(), *self._pictures()]:
                path.unlink(missing_ok=True)
                removed += 1
        return removed

    def zip_to(self, path: str, notes: list[dict[str, Any]], pictures: bool) -> dict[str, Any]:
        """One zip at `path`: the log's files, the notes, and (with `pictures`) their pictures."""
        target = Path(path).expanduser()
        if target.suffix.lower() != ".zip":
            raise ValueError("The beta log is saved as a .zip file.")
        if not target.parent.is_dir():
            raise ValueError("That folder does not exist.")
        self.flush()
        with self._disk, replacing(target) as partial:
            parts = self._every_part()
            shots = self._pictures() if pictures else []
            with zipfile.ZipFile(partial, "w", zipfile.ZIP_DEFLATED) as archive:
                archive.writestr("README.txt", README)
                for part in parts:
                    archive.write(part, f"logs/{part.name}")
                archive.writestr("notes.json", json.dumps(notes, ensure_ascii=False, indent=1, default=str))
                for shot in shots:
                    archive.write(shot, f"pictures/{shot.name}")
        return {"path": str(target), "files": len(parts), "notes": len(notes), "pictures": len(shots)}


def _mtime(path: Path) -> float:
    try:
        return path.stat().st_mtime
    except OSError:
        return 0.0


def _size(path: Path) -> int:
    try:
        return path.stat().st_size
    except OSError:
        return 0


def _unlink(path: Path) -> None:
    """Another process's part may be open on Windows: it goes at a later prune."""
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass


class CrashWatch:
    """A process's own marks in logs/running/: `<process>-<pid>.json` while it runs (removed at a clean stop)
    and `<process>-<pid>.fault`, where Python writes its own fatal error (faulthandler). At the next start of
    the same kind, what an earlier run left behind (its process no longer running) is read and removed."""

    def __init__(self, folder: Path | None, process: str, alive: Callable[[int], bool]) -> None:
        self.folder = folder / "running" if folder is not None else None
        self.process = process
        self._alive = alive
        self._fault: Any = None
        self._mark: Path | None = None

    def left_behind(self) -> list[tuple[dict[str, Any], str]]:
        """Each earlier run of this kind that ended with no clean stop: its mark and its fault text."""
        if self.folder is None or not self.folder.is_dir():
            return []
        found: list[tuple[dict[str, Any], str]] = []
        for mark in sorted(self.folder.glob(f"{self.process}-*.json")):
            try:
                pid = int(mark.stem.rsplit("-", 1)[1])
            except ValueError:
                continue
            if pid == os.getpid() or self._alive(pid):
                continue
            try:
                data = json.loads(mark.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                data = {}
            fault_path = mark.with_suffix(".fault")
            try:
                fault = fault_path.read_text(encoding="utf-8", errors="replace")[:20000]
            except OSError:
                fault = ""
            found.append((data if isinstance(data, dict) else {}, fault))
            _unlink(mark)
            _unlink(fault_path)
        # A fault file whose mark went (a clean stop that could not remove it) is old news.
        for fault_path in self.folder.glob(f"{self.process}-*.fault"):
            if not fault_path.with_suffix(".json").exists():
                _unlink(fault_path)
        return found

    def arm(self, facts: dict[str, Any]) -> None:
        """This process's mark and Python's fatal errors into its fault file (kept open until disarm)."""
        if self.folder is None:
            return
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
            name = f"{self.process}-{os.getpid()}"
            self._mark = self.folder / f"{name}.json"
            self._mark.write_text(
                json.dumps({**facts, "process": self.process, "pid": os.getpid(), "started": time.time()}),
                encoding="utf-8",
            )
            if faulthandler.is_enabled():
                return  # someone else's already (PYTHONFAULTHANDLER, a test runner): it stays theirs
            self._fault = (self.folder / f"{name}.fault").open("w", encoding="utf-8")
            faulthandler.enable(self._fault, all_threads=True)
        except OSError:
            self._fault = None

    def disarm(self) -> None:
        """A clean stop: no mark, no fault file."""
        if self._fault is not None:
            try:
                faulthandler.disable()
                path = Path(self._fault.name)
                self._fault.close()
                _unlink(path)
            except (OSError, ValueError):
                pass
            self._fault = None
        if self._mark is not None:
            _unlink(self._mark)
            self._mark = None


class BetaSwitch:
    """Beta mode as the user last set it: beta.json in the state folder (None: never set)."""

    def __init__(self, path: Path | None) -> None:
        self.path = path

    def read(self) -> bool | None:
        if self.path is None or not self.path.is_file():
            return None
        try:
            on = json.loads(self.path.read_text(encoding="utf-8")).get("on")
        except (OSError, ValueError, AttributeError):
            return None
        return on if isinstance(on, bool) else None

    def write(self, on: bool) -> None:
        if self.path is None:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps({"on": on}) + "\n", encoding="utf-8")


class _Forward(logging.Handler):
    def __init__(self, callback: Callable[[str, BaseException | None, str], None]) -> None:
        super().__init__(logging.ERROR)
        self._callback = callback

    def emit(self, record: logging.LogRecord) -> None:
        try:
            error = record.exc_info[1] if record.exc_info else None
            self._callback(record.getMessage(), error, WHERE.get(record.name, "logger"))
        except Exception:  # noqa: S110 (a log must never break what it watches)
            pass


# The loggers whose errors are the server's own crashes: an exception that escaped a request (uvicorn's), a
# task nobody awaited (asyncio's) and a background job's (services/background.py keep's), each said as where.
WATCHED_LOGGERS = ("uvicorn.error", "asyncio", "swissarmybench.background")
WHERE: dict[str, str] = {"uvicorn.error": "logger", "asyncio": "loop", "swissarmybench.background": "task"}


def listen(callback: Callable[[str, BaseException | None, str], None]) -> Callable[[], None]:
    """Hand the watched loggers' errors to `callback` (its words, its exception, where); the function returned
    stops it."""
    handler = _Forward(callback)
    for name in WATCHED_LOGGERS:
        logging.getLogger(name).addHandler(handler)

    def stop() -> None:
        for name in WATCHED_LOGGERS:
            logging.getLogger(name).removeHandler(handler)

    return stop


class ProcessLog:
    """A process of its own writing its lines beside the server's (the MCP server: it logs exactly when the
    app is not there to log through; the desktop app: it outlives its server's crashes): its own files
    (`<prefix>-<day>-NN.jsonl`), the same switch, redaction, rotation and caps, and its own crash marks."""

    def __init__(
        self,
        state_dir: Path | None,
        prefix: str,
        facts: dict[str, str],
        alive: Callable[[int], bool],
        max_bytes: int = 20 * 1024 * 1024,
        days: int = 7,
        variable: str | None = None,
    ) -> None:
        from swissarmybench.domain import beta_log as rules

        self._rules = rules
        folder = state_dir / "logs" if state_dir is not None else None
        saved = BetaSwitch(state_dir / "beta.json" if state_dir is not None else None).read()
        word = os.environ.get("SWISSARMYBENCH_BETA", "") if variable is None else variable
        self.on = rules.is_on(word, saved) and folder is not None
        self.facts = facts
        self.home = str(Path.home())
        started = datetime.now(UTC).isoformat(timespec="seconds")
        self.files = BetaFiles(folder, max_bytes, days, prefix=prefix, header={**facts, "started": started})
        self.crashes = CrashWatch(folder, prefix, alive)
        self._cap = rules.RateCap()

    def event(self, entry: dict[str, Any], force: bool = False) -> None:
        if not self.on:
            return
        now = time.time()
        if not force and not self._cap.allow(now):
            return
        stamp = datetime.fromtimestamp(now, UTC).isoformat(timespec="milliseconds")
        self.files.write({"time": stamp, "id": "e" + os.urandom(4).hex(), **entry})

    def redact(self, text: str) -> str:
        return self._rules.redact(text, None, self.home)

    def started(self) -> None:
        """Its start, what an earlier run of its kind left behind (a crash), then its own marks set."""
        if not self.on:
            return
        self.event({"kind": "start", **self.facts}, force=True)
        for mark, fault in self.crashes.left_behind():
            found = self._rules.last_run(mark, fault, time.time(), None, self.home)
            if found is not None:
                self.event(found, force=True)
        self.crashes.arm(self.facts)

    def stopped(self) -> None:
        if not self.on:
            return
        self.event({"kind": "stop"}, force=True)
        self.crashes.disarm()
        self.files.flush(2.0)

    def error(self, error: BaseException, where: str) -> None:
        if self.on:
            self.event(self._rules.error_event(error, where, None, self.home))
