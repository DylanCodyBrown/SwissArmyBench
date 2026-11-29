"""What the project guard and presence offer another feature (services/hooks.py GuardSeam and
PresenceSeam; Releases' rebase is the one caller): a file the app takes away (adapters/atomic_files.py
remove_file) kept as a version and let go, never said as deleted outside the app; whether an app write keeps
a version (never a data file, .sab/ or a folder that is not the open project); the looks held while many
files are written; who else is here, never this app's own file. Made-up names and files only."""

from __future__ import annotations

import asyncio
import threading
import time
from pathlib import Path
from typing import Any

import pytest

from swissarmybench.adapters import atomic_files
from swissarmybench.adapters.atomic_files import remove_file, write_atomic
from swissarmybench.adapters.presence import PresenceFiles
from swissarmybench.adapters.project_guard import GuardFiles
from swissarmybench.domain import presence as presence_rules
from swissarmybench.services.presence import Presence
from swissarmybench.services.project_guard import ProjectGuard
from swissarmybench.services.workspace import Conflict


def guarded_project(tmp_path: Path) -> tuple[Path, GuardFiles, ProjectGuard]:
    folder = tmp_path / "Orders"
    (folder / ".sab").mkdir(parents=True)
    (folder / "notes.md").write_text("one\n")
    (folder / "gone.md").write_text("g\n")
    (folder / "orders.csv").write_text("id\n1\n")
    files = GuardFiles(lambda: str(folder))
    guard = ProjectGuard(None, files, lambda: str(folder), None)  # type: ignore[arg-type]
    guard._plan(str(folder), True)  # the first look: every file as it is
    return folder, files, guard


def test_a_removed_file_is_kept_and_let_go(tmp_path: Path) -> None:
    folder, files, guard = guarded_project(tmp_path)
    files.watch()
    try:
        write_atomic(folder / "notes.md", "two\n")
        assert remove_file(folder / "gone.md") is True and not (folder / "gone.md").exists()
        assert remove_file(folder / "gone.md") is False  # nothing there: nothing told
        found, _kept = guard._plan(str(folder), False)
        assert not found.outside  # neither the write nor the removal was outside the app
        assert "gone.md" not in (files.read(str(folder)) or {})
        kept = folder / ".sab" / "versions" / "gone.md"
        assert [p.read_text() for p in kept.iterdir()] == ["g\n"]
        # The same file deleted by hand is said.
        (folder / "notes.md").unlink()
        assert list(guard._plan(str(folder), False)[0].deleted) == ["notes.md"]
    finally:
        files.unwatch()
    assert files not in atomic_files.WATCHERS


def test_what_a_write_keeps(tmp_path: Path) -> None:
    folder, _files, guard = guarded_project(tmp_path)
    assert guard.keeps(str(folder), "notes.md") is True
    assert guard.keeps(str(folder), "orders.csv") is False  # a data file: its rows are never copied
    assert guard.keeps(str(folder), ".sab/project.json") is False  # .sab/ is not guarded
    assert guard.keeps(str(tmp_path / "Other"), "notes.md") is False  # not the open project


def test_the_looks_wait_while_held(tmp_path: Path) -> None:
    folder, _files, guard = guarded_project(tmp_path)
    looked = threading.Event()

    def look() -> None:
        guard._plan(str(folder), False)
        looked.set()

    with guard.held():
        worker = threading.Thread(target=look)
        worker.start()
        assert not looked.wait(0.3)  # waits for the block
    assert looked.wait(5)
    worker.join()


def test_others_here_never_this_app(tmp_path: Path) -> None:
    folder = tmp_path / "Orders"
    files = PresenceFiles()
    presence = Presence(None, files, lambda: None, lambda: "Ana", "made-up-desk")  # type: ignore[arg-type]
    now = time.time()
    record: Any = presence_rules.record
    files.write(
        str(folder),
        presence_rules.file_name("Ana", "made-up-desk"),
        record("Ana", "made-up-desk", now, "", "", []),
    )
    assert presence.others_in(str(folder)) == []  # this app's own file
    files.write(
        str(folder),
        presence_rules.file_name("Ana", "made-up-laptop"),
        record("Ana", "made-up-laptop", now, "", "", []),
    )
    files.write(
        str(folder),
        presence_rules.file_name("Sam", "made-up-pc"),
        record("Sam", "made-up-pc", now - 300, "", "", []),
    )
    assert presence.others_in(str(folder)) == ["Ana"]  # the same person on another computer; Sam is stale


def test_no_project_open_answers_a_plain_empty_status(tmp_path: Path) -> None:
    """With no project open the guard's status is empty, never a refusal every page would log (the visual
    review's finding 30); keep and restore still need a project."""
    guard = ProjectGuard(None, GuardFiles(lambda: None), lambda: None, None)  # type: ignore[arg-type]
    answer = asyncio.run(guard.status())
    assert answer == {"project": None, "files": [], "count": 0, "words": None}
    assert asyncio.run(guard.act({"action": "status"})) == answer
    with pytest.raises(Conflict):
        asyncio.run(guard.act({"action": "keep", "paths": ["notes.md"]}))
