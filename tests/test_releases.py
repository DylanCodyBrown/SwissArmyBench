"""Releases over HTTP (services/releases.py; the owner, 2026-11-28: "the git page becomes a way to bump
versions only not track progress", "Essentially we can treat the file share as a checked out branch. And
we need to know when rebase is needed", "Web should auto pull to detect changes and releases"), against
GitHub stood in for on 127.0.0.1 (tests/github_standin.py; real GitHub is never reached): connect, the
first release, one commit, one tag and one Release with the right files, the secret refusal, the list with
what changed, unreleased changes, a newer release (behind, release refused, the dry run, the rebase:
taken, kept, merged, a conflict, the backup), the look by itself (on focus, conditional, signed out,
switched off, said once, the project never written), a version opened as a read-only copy and copied into
a new project, and the agent's Allow. Made-up data only."""

from __future__ import annotations

import json
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from starlette.testclient import TestClient

from swissarmybench.adapters.project_guard import GuardFiles
from swissarmybench.domain import presence as presence_rules
from swissarmybench_git import extension as git_extension
from tests.conftest import AGENT, AUTH, make_client
from tests.fake_keyring import MemoryKeyring, memory_keyring
from tests.github_standin import LOGIN, TOKEN, GitHubStandin
from tests.test_scm import answer, every_text, ok, signed_in

REPO = f"{LOGIN}/orders"


@pytest.fixture
def hub(monkeypatch: pytest.MonkeyPatch) -> Iterator[GitHubStandin]:
    with GitHubStandin() as standin:
        monkeypatch.setenv("SWISSARMYBENCH_GITHUB_API", standin.url)
        monkeypatch.setenv("SWISSARMYBENCH_GITHUB_WEB", standin.url)
        monkeypatch.delenv("SWISSARMYBENCH_GITHUB_CLIENT_ID", raising=False)
        monkeypatch.setattr(git_extension, "CLIENT_ID", "")
        standin.repository(REPO, {"README.md": b"# orders\n"})
        yield standin


@pytest.fixture
def vault() -> Iterator[MemoryKeyring]:
    with memory_keyring() as fake:
        yield fake


def releases(client: TestClient) -> Any:
    return client.app.state.ctx.extension["git.releases"]  # type: ignore[attr-defined]


def project(client: TestClient, tmp_path: Path, files: dict[str, str]) -> Path:
    folder = tmp_path / "projects" / "Orders"
    ok(client.post("/project/new", json={"path": str(folder)}, headers=AUTH))
    for rel, text in files.items():
        (folder / rel).parent.mkdir(parents=True, exist_ok=True)
        (folder / rel).write_text(text)
    return folder


def status(client: TestClient, remote: bool = False) -> Any:
    return ok(client.get("/git/releases" + ("?remote=1" if remote else ""), headers=AUTH))


def manifest(folder: Path) -> dict[str, Any]:
    found: dict[str, Any] = json.loads((folder / ".sab" / "project.json").read_text())
    return found


def test_connect_release_the_list_unreleased_and_copies(
    tmp_path: Path, hub: GitHubStandin, vault: MemoryKeyring
) -> None:
    with make_client(tmp_path) as client:
        assert status(client)["project"] is None
        folder = project(
            client,
            tmp_path,
            {
                "notes.md": "one\ntwo\nthree\n",
                "scripts/load.py": "print('load')\n",
                ".gitignore": "scratch/\n",
                "scratch/x.txt": "left out\n",
                ".sab/data/orders.parquet": "made-up rows",
                ".sab/presence/made-up-teammate.json": "{}",
                "sandbox/sandbox.duckdb": "made-up",
                ".venv/bin/python": "x",
            },
        )
        # Not connected, not signed in: connect refused, nothing reaches GitHub.
        first = status(client)
        assert first["connected"] is False and first["signed_in"] is False
        assert (
            client.post("/git/releases/connect", json={"repository": REPO}, headers=AUTH).status_code == 403
        )
        signed_in(client)
        done = ok(client.post("/git/releases/connect", json={"repository": REPO}, headers=AUTH))
        assert done == {"connected": True, "repository": REPO, "made": False, "releases": 0, "base": None}
        page = status(client, remote=True)
        assert page["first"] is True and page["next"] == {"major": "1.0.0", "minor": "0.1.0"}
        assert page["default"] == "major" and page["releases"] == [] and page["behind"] is None
        going = {f["path"] for f in page["unreleased"]["files"]}
        assert {"notes.md", "scripts/load.py", ".gitignore", ".sab/project.json"} <= going
        assert not any(
            p.startswith(("scratch/", ".sab/data/", ".sab/presence/", "sandbox/", ".venv/")) for p in going
        )
        assert page["unreleased"]["words"].endswith("files to release")

        # The guard has looked: its fingerprints, the versions and .sab/.gitignore are there, and none goes.
        settle_guard(client)
        assert all((folder / ".sab" / p).exists() for p in ("guard", "versions", ".gitignore", "presence"))
        going = {f["path"] for f in status(client)["unreleased"]["files"]}
        assert not [p for p in going if p.startswith((".sab/guard", ".sab/versions/", ".sab/.gitignore"))]
        # Notes are required; then the first release.
        empty = client.post("/git/releases/release", json={"bump": "major", "notes": " "}, headers=AUTH)
        assert empty.status_code == 400 and "Write a line of notes" in empty.text
        before = len(hub.commits)
        made = ok(
            client.post("/git/releases/release", json={"bump": "major", "notes": "First cut"}, headers=AUTH)
        )
        assert made["version"] == "1.0.0" and made["tag"] == "v1.0.0" and made["bump"] == "major"
        assert len(hub.commits) == before + 1  # one commit
        head = hub.head(REPO)
        assert hub.commits[head]["message"] == "Release 1.0.0: First cut"
        assert hub.repos[REPO].tags == {"v1.0.0": head}
        assert [r["tag_name"] for r in hub.repos[REPO].releases] == ["v1.0.0"]
        assert hub.repos[REPO].releases[0]["body"] == "First cut"
        there = hub.files(REPO)
        assert there["notes.md"] == b"one\ntwo\nthree\n" and "scripts/load.py" in there
        assert "README.md" in there  # the project's own (New project's scaffold), not the old one
        assert not [p for p in there if p.startswith((".sab/guard", ".sab/versions/", ".sab/presence/"))]
        assert ".sab/.gitignore" not in there
        assert not [
            p
            for p in there
            if p.startswith(("scratch/", ".sab/data/", ".sab/presence/", "sandbox/", ".venv/"))
        ]
        assert json.loads(there[".sab/project.json"])["version"] == "1.0.0"
        assert manifest(folder)["version"] == "1.0.0" and manifest(folder)["base"] == "1.0.0"
        page = status(client)
        assert page["version"] == "1.0.0" and page["base"] == "1.0.0"
        assert page["unreleased"]["count"] == 0 and page["unreleased"]["words"] == "No changes since 1.0.0"
        assert page["next"] == {"patch": "1.0.1", "minor": "1.1.0", "major": "2.0.0"}

        # A change here: unreleased, with its line counts and its difference.
        (folder / "notes.md").write_text("one\ntwo\nthree\nfour\n")
        page = status(client)
        assert page["unreleased"]["words"] == "1 file changed since 1.0.0"
        assert page["unreleased"]["files"] == [
            {"path": "notes.md", "change": "changed", "letter": "M", "added": 1, "removed": 0}
        ]
        diff = ok(client.get("/git/releases/diff?path=notes.md", headers=AUTH))
        assert diff["original"] == "one\ntwo\nthree\n" and diff["modified"].endswith("four\n")
        made = ok(
            client.post("/git/releases/release", json={"bump": "minor", "notes": "Adds four"}, headers=AUTH)
        )
        assert made["version"] == "1.1.0"

        # The list, newest first, with what changed since the one before.
        rows = status(client, remote=True)["releases"]
        assert [r["version"] for r in rows] == ["1.1.0", "1.0.0"]
        assert rows[0]["notes"] == "Adds four" and rows[0]["who"] == LOGIN and rows[0]["since"] == "1.0.0"
        changed = {f["path"]: f for f in rows[0]["files"]}
        assert changed["notes.md"]["added"] == 1 and changed["notes.md"]["letter"] == "M"
        assert ".sab/project.json" in changed  # its version
        assert rows[1]["since"] is None and rows[1]["words"].startswith("The first release")
        one = ok(client.get("/git/releases/diff?path=notes.md&version=1.1.0&unified=1", headers=AUTH))
        assert "+four" in one["diff"]

        # Open 1.0.0 as a read-only copy: its own folder; the working project untouched.
        opened = ok(client.post("/git/releases/open", json={"version": "1.0.0"}, headers=AUTH))
        copy = Path(opened["folder"])
        assert copy == (tmp_path / "state" / "releases" / "Orders" / "1.0.0" / "Orders").resolve()
        assert (copy / "notes.md").read_text() == "one\ntwo\nthree\n"
        assert (folder / "notes.md").read_text() == "one\ntwo\nthree\nfour\n"
        state = ok(client.get("/project", headers=AUTH))["project"]
        assert (
            state["folder"] == str(copy) and "read-only copy of release 1.0.0 of Orders" in state["read_only"]
        )
        assert client.post("/project/save", json={}, headers=AUTH).status_code == 403
        # A read-only copy is never guarded, and nobody's presence is written into it (nor counted there).
        assert ok(client.get("/presence", headers=AUTH))["project"] is None
        # (with no guarded project its status is empty, never a refusal: the visual review's finding 30)
        assert ok(client.get("/project/guard", headers=AUTH))["files"] == []
        guard = client.app.state.ctx.project_guard  # type: ignore[attr-defined]
        assert guard.keeps(str(copy), "notes.md") is False
        from swissarmybench.adapters.atomic_files import write_atomic

        # Every write into the open copy is refused in one sentence (the owner, 2026-11-29: "Block every
        # write"): the app's own, a script's and a notebook's Save, the agent's.
        said = "This is a copy of 1.0.0; Copy into a new project to change it."
        with pytest.raises(PermissionError, match=r"This is a copy of 1\.0\.0"):
            write_atomic(copy / "scratch.md", "an app write in the copy\n")
        script = {"path": str(copy / "load.py"), "text": "print('made-up')\n"}
        notebook = {"path": str(copy / "data.ipynb"), "cells": [{"kind": "code", "source": "x = 1"}]}
        for body, who in ((script, AUTH), (notebook, AUTH), (script, AGENT)):
            refused = client.post("/workbench/save", json=body, headers=who)
            assert refused.status_code == 409 and refused.json()["error"] == said, refused.text
        assert not (copy / "scratch.md").exists() and not (copy / "load.py").exists()
        assert not [p for p in ("guard", "versions", "presence") if (copy / ".sab" / p).exists()]
        page = status(client)
        assert page["copy"]["version"] == "1.0.0" and page["project"]["folder"] == str(folder.resolve())
        refused = client.post("/git/releases/release", json={"bump": "patch", "notes": "x"}, headers=AUTH)
        assert refused.status_code == 403

        # Copy 1.0.0 into a new project: written, opened, never read-only.
        copied = ok(
            client.post("/git/releases/copy", json={"version": "1.0.0", "name": "Orders old"}, headers=AUTH)
        )
        new = Path(copied["folder"])
        assert new.parent == Path(ok(client.get("/projects/folder", headers=AUTH))["local_folder"])
        assert (new / "notes.md").read_text() == "one\ntwo\nthree\n"
        assert manifest(new)["copied_from"] == "Orders 1.0.0" and "read_only" not in manifest(new)
        assert ok(client.get("/project", headers=AUTH))["project"]["read_only"] is None
        # The copy closed: its folder is plain again.
        write_atomic(copy / "scratch.md", "the copy's folder, closed\n")
        # A copy is a project of its own (no releases there); a copy is never written over a folder.
        assert client.get("/git/releases", headers=AUTH).json()["connected"] is False
        ok(client.post("/project/open", json={"path": str(folder)}, headers=AUTH))
        again = client.post(
            "/git/releases/copy", json={"version": "1.0.0", "name": "Orders old"}, headers=AUTH
        )
        assert again.status_code == 409 and "pick another name" in again.text
    assert TOKEN.encode() not in every_text(tmp_path)


def test_a_secret_is_refused_and_the_agent_releases_on_allow(
    tmp_path: Path, hub: GitHubStandin, vault: MemoryKeyring
) -> None:
    with make_client(tmp_path) as client:
        folder = project(client, tmp_path, {"connection.py": 'password = "Pa55word-Zx81!"\n'})
        signed_in(client)
        thread = answer(client, False)
        assert (
            client.post("/git/releases/connect", json={"repository": REPO}, headers=AGENT).status_code == 403
        )
        thread.join()
        thread = answer(client, True)
        ok(client.post("/git/releases/connect", json={"repository": REPO}, headers=AGENT))
        thread.join()
        secret = client.post("/git/releases/release", json={"notes": "First"}, headers=AUTH)
        assert secret.status_code == 400 and "connection.py looks like it holds a password" in secret.text
        assert hub.repos[REPO].tags == {} and "version" not in manifest(folder)
        (folder / "connection.py").write_text('password = secret("WAREHOUSE_PASSWORD")\n')
        thread = answer(client, False)
        assert client.post("/git/releases/release", json={"notes": "First"}, headers=AGENT).status_code == 403
        thread.join()
        thread = answer(client, True)
        made = ok(client.post("/git/releases/release", json={"notes": "First"}, headers=AGENT))
        thread.join()
        assert made["version"] == "1.0.0" and "v1.0.0" in hub.repos[REPO].tags


def seed(client: TestClient, tmp_path: Path, hub: GitHubStandin) -> Path:
    folder = project(
        client,
        tmp_path,
        {
            "notes.md": "one\ntwo\nthree\n",
            "shared.md": "alpha\nbeta\ngamma\n",
            "clash.md": "x\n",
            "mine.md": "m\n",
            "gone.md": "g\n",
        },
    )
    signed_in(client)
    ok(client.post("/git/releases/connect", json={"repository": REPO}, headers=AUTH))
    # Connected: the rail's Releases shows (the owner, 2026-11-29: "Show when relevant").
    rail = {a["area"]: a for a in ok(client.get("/app/areas", headers=AUTH))["areas"]}
    assert rail["scm"]["shown"] is True and "action" not in rail["scm"]
    ok(client.post("/git/releases/release", json={"notes": "First cut"}, headers=AUTH))
    return folder


def theirs_release(hub: GitHubStandin) -> None:
    hub.release(
        REPO,
        "1.1.0",
        {
            "notes.md": b"one\ntwo\nthree\nTHEIRS\n",
            "shared.md": b"ALPHA\nbeta\ngamma\n",
            "clash.md": b"theirs\n",
            "theirs.md": b"new\n",
            "gone.md": None,
        },
        "Adds the Q3 close",
        "sam",
    )


def test_behind_the_dry_run_the_rebase_and_a_conflict(
    tmp_path: Path, hub: GitHubStandin, vault: MemoryKeyring
) -> None:
    with make_client(tmp_path) as client:
        folder = seed(client, tmp_path, hub)
        (folder / "shared.md").write_text("alpha\nbeta\nGAMMA\n")
        (folder / "clash.md").write_text("mine\n")
        (folder / "mine.md").write_text("m2\n")
        theirs_release(hub)
        page = status(client, remote=True)
        behind = page["behind"]
        assert behind["version"] == "1.1.0" and page["base"] == "1.0.0"
        assert page["top"].startswith("Behind 1.1.0: rebase needed (your ")
        assert behind["line"] == "Bring in the newer release's changes; yours stay on top."
        assert {f["path"] for f in behind["files"]} >= {
            "notes.md",
            "shared.md",
            "clash.md",
            "theirs.md",
            "gone.md",
        }
        assert behind["overlap"] == ["clash.md", "shared.md"]
        assert ok(client.get("/git/mark", headers=AUTH))["mark"]["state"] == "behind"
        # Releasing while behind is refused in one sentence.
        refused = client.post("/git/releases/release", json={"notes": "Mine"}, headers=AUTH)
        assert refused.status_code == 409 and "Rebase onto 1.1.0 first" in refused.text

        # The dry run lists each file and writes nothing.
        snapshot = {p: p.read_bytes() for p in folder.rglob("*") if p.is_file() and ".sab" not in p.parts}
        dry = ok(client.post("/git/releases/rebase", json={"dry_run": True}, headers=AUTH))
        actions = {r["path"]: r["action"] for r in dry["files"]}
        assert actions == {
            "notes.md": "taken",
            "shared.md": "merged",
            "clash.md": "conflict",
            "theirs.md": "taken",
            "gone.md": "deleted",
            "mine.md": "kept",
        }
        assert dry["dry_run"] is True and "would bring" in dry["words"]
        assert snapshot == {
            p: p.read_bytes() for p in folder.rglob("*") if p.is_file() and ".sab" not in p.parts
        }

        # The guard has looked (what the test wrote by hand kept as the project's): the rebase is the app's.
        settle_guard(client)
        # This app's own presence file is never someone else; a teammate's fresh one is: asked first.
        here(client, folder, own=True)
        assert ok(client.post("/git/releases/rebase", json={"dry_run": True}, headers=AUTH))["others"] == []
        here(client, folder, own=False)
        asked = client.post("/git/releases/rebase", json={}, headers=AUTH)
        assert asked.status_code == 409 and "Sam has this project open" in asked.text
        done = ok(client.post("/git/releases/rebase", json={"anyway": True}, headers=AUTH))
        assert done["rebased"] is True and done["conflicts"] == ["clash.md"]
        assert (folder / "notes.md").read_text() == "one\ntwo\nthree\nTHEIRS\n"
        assert (folder / "shared.md").read_text() == "ALPHA\nbeta\nGAMMA\n"
        assert (folder / "clash.md").read_text() == "mine\n" and (
            folder / "clash.md.theirs"
        ).read_text() == "theirs\n"
        assert (folder / "theirs.md").read_text() == "new\n" and not (folder / "gone.md").exists()
        assert (folder / "mine.md").read_text() == "m2\n"
        # Every file it touched kept as it was, by the project guard (.sab/versions/): no other backup.
        assert done["backup"] is None and done["versions"] == 4
        assert "The files as they were are kept in .sab/versions/" in done["words"]
        assert not (folder / ".sab" / "backup").exists()
        assert "mine\n" in kept_versions(folder, "clash.md") and "g\n" in kept_versions(folder, "gone.md")
        assert "one\ntwo\nthree\n" in kept_versions(folder, "notes.md")
        # None of the rebase's writes, nor its deleted file, is said as changed outside the app.
        assert guard_files(client) == []
        assert "gone.md" not in (GuardFiles().read(str(folder)) or {})
        assert manifest(folder)["base"] == "1.1.0"
        # The rebase's versions are pinned until the next release: 20 later saves never prune them.
        pins = json.loads((folder / ".sab" / "pinned.json").read_text())
        assert pins["rebase"] == "1.1.0" and {"notes.md", "gone.md"} <= set(pins["files"])
        from swissarmybench.adapters.atomic_files import write_atomic

        for n in range(20):
            write_atomic(folder / "notes.md", f"one\ntwo\nthree\nTHEIRS\nsave {n}\n")
        assert "one\ntwo\nthree\n" in kept_versions(folder, "notes.md")
        assert len(kept_versions(folder, "notes.md")) > 10
        page = status(client)
        assert page["behind"] is None and page["base"] == "1.1.0" and page["conflicts"] == ["clash.md"]
        # A waiting conflict stops a release; Keep mine ends it; then the release goes on top of 1.1.0.
        waiting = client.post("/git/releases/release", json={"notes": "Mine on top"}, headers=AUTH)
        assert waiting.status_code == 409 and "conflict to resolve first" in waiting.text
        conflict = ok(client.get("/git/releases/diff?path=clash.md&conflict=1", headers=AUTH))
        assert (conflict["original"], conflict["modified"]) == ("mine\n", "theirs\n")
        ok(client.post("/git/releases/resolve", json={"path": "clash.md", "keep": "mine"}, headers=AUTH))
        assert not (folder / "clash.md.theirs").exists()
        assert guard_files(client) == []
        made = ok(client.post("/git/releases/release", json={"notes": "Mine on top"}, headers=AUTH))
        assert made["version"] == "1.1.1"
        there = hub.files(REPO)
        assert there["clash.md"] == b"mine\n" and there["shared.md"] == b"ALPHA\nbeta\nGAMMA\n"
        assert ".sab/backup/" not in " ".join(there) and ".sab/pinned.json" not in there
        # The release lifted the pin: the rebase's versions age out like any other.
        assert not (folder / ".sab" / "pinned.json").exists()
        assert len(kept_versions(folder, "notes.md")) == 10
        for n in range(11):
            write_atomic(folder / "notes.md", f"after {n}\n")
        assert "one\ntwo\nthree\n" not in kept_versions(folder, "notes.md")


def guard_files(client: TestClient) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = ok(client.get("/project/guard", headers=AUTH))["files"]
    return found


def settle_guard(client: TestClient) -> None:
    """The guard's look made, and what the test wrote by hand kept (Keep their change)."""
    paths = [f["path"] for f in guard_files(client)]
    if paths:
        ok(client.post("/project/guard", json={"action": "keep", "paths": paths}, headers=AUTH))
    assert guard_files(client) == []


def here(client: TestClient, folder: Path, own: bool) -> None:
    """A fresh presence file: this app's own (its name and computer), or a teammate's on another computer."""
    presence = client.app.state.ctx.presence  # type: ignore[attr-defined]
    name = presence._own() if own else presence_rules.file_name("Sam", "made-up-laptop")
    me = presence._me() if own else "Sam"
    text = presence_rules.record(
        me, "made-up-laptop" if not own else presence._computer, time.time(), "", "", []
    )
    (folder / ".sab" / "presence").mkdir(parents=True, exist_ok=True)
    (folder / ".sab" / "presence" / name).write_text(text)


def kept_versions(folder: Path, rel: str) -> list[str]:
    place = folder / ".sab" / "versions" / rel
    return [p.read_text() for p in sorted(place.iterdir())] if place.is_dir() else []


def test_someone_released_since_the_page_looked(
    tmp_path: Path, hub: GitHubStandin, vault: MemoryKeyring
) -> None:
    with make_client(tmp_path) as client:
        seed(client, tmp_path, hub)
        status(client)  # the page as it was: 1.0.0
        theirs_release(hub)
        moved = client.post("/git/releases/release", json={"bump": "patch", "notes": "Mine"}, headers=AUTH)
        assert moved.status_code == 409 and "Rebase onto 1.1.0 first" in moved.text
        page = status(client)
        assert page["version"] == "1.1.0" and page["next"]["patch"] == "1.1.1"
        assert sorted(hub.repos[REPO].tags) == ["v1.0.0", "v1.1.0"]


def wait_for(found: list[dict[str, Any]], kind: str) -> list[dict[str, Any]]:
    for _ in range(100):
        hits = [m for m in found if m.get("type") == kind]
        if hits:
            return hits
        time.sleep(0.05)
    return []


def test_the_look_by_itself(tmp_path: Path, hub: GitHubStandin, vault: MemoryKeyring) -> None:
    with make_client(tmp_path) as client:
        folder = seed(client, tmp_path, hub)
        heard: list[dict[str, Any]] = []
        client.app.state.ctx.live.listeners.append(heard.append)  # type: ignore[attr-defined]
        service = releases(client)
        assert (
            ok(client.post("/git/releases/check", headers=AUTH))["looked"] is True
        )  # the first: an ETag kept
        service._checked.clear()
        kept = {p: p.read_bytes() for p in folder.rglob("*") if p.is_file()}
        theirs_release(hub)
        # The window came to the front: found by itself, said once.
        ok(client.get("/git/mark?focus=1", headers=AUTH))
        said = wait_for(heard, "action_notice")
        assert [m["text"] for m in said] == ["sam released 1.1.0: Adds the Q3 close"]
        assert [a["label"] for a in said[0]["actions"]] == ["See what changed", "Open as a copy"]
        assert wait_for(heard, "releases_changed")
        assert ok(client.get("/git/mark", headers=AUTH))["mark"]["words"].startswith("● Behind 1.1.0")
        assert status(client)["behind"]["version"] == "1.1.0"
        # The working project is untouched; its recorded version stays.
        assert kept == {p: p.read_bytes() for p in folder.rglob("*") if p.is_file()}
        assert manifest(folder)["version"] == "1.0.0"
        # Not again within the minute; then an unchanged repository costs one conditional request.
        before = len(hub.requests)
        assert ok(client.post("/git/releases/check", headers=AUTH)) == {"looked": False, "recent": True}
        assert len(hub.requests) == before
        service._checked.clear()
        assert ok(client.post("/git/releases/check", headers=AUTH))["changed"] is False
        assert len(hub.requests) == before + 1 and hub.conditional[-1][1] == 304
        assert len([m for m in heard if m.get("type") == "action_notice"]) == 1
        # Switched off: no request (the agent's switch waits for Allow).
        thread = answer(client, True)
        assert ok(client.get("/git/releases?check=off", headers=AGENT))["checking"] is False
        thread.join()
        service._checked.clear()
        before = len(hub.requests)
        assert ok(client.post("/git/releases/check", headers=AUTH)) == {"looked": False}
        assert len(hub.requests) == before
        ok(client.get("/git/releases?check=on", headers=AUTH))
        # Signed out: no request, no error.
        ok(client.post("/git/sign-out", headers=AUTH))
        service._checked.clear()
        before = len(hub.requests)
        assert ok(client.post("/git/releases/check", headers=AUTH)) == {"looked": False}
        assert ok(client.get("/git/mark?focus=1", headers=AUTH))["mark"]["state"] == "behind"
        time.sleep(0.2)
        assert len(hub.requests) == before


def test_the_gone_commands_say_the_releases_way() -> None:
    from swissarmybench.cli import commands

    for name in ("scm_stage", "scm_commit", "scm_history", "scm_branches", "scm_checkout", "github_clone"):
        said = commands.GONE_NAMES[name]
        assert (
            said.startswith(f"{name} went (2026-11-28): the Git page is Releases now") and "releases_" in said
        )
        assert name not in commands.REGISTRY
    assert {
        "releases_status",
        "releases_release",
        "releases_rebase",
        "releases_open",
        "releases_copy",
    } <= set(commands.REGISTRY)
