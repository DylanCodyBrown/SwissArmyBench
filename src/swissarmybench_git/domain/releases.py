"""Releases, the Git feature's rules (the owner, 2026-11-28: "I think we should approach git as a version release
control. Where you point the app at git and the git page becomes a way to bump versions only not track progress";
chosen: "Releases only", "Snapshot, tag, notes", "Open as a copy"). The app never runs git: GitHub's web API does
the work (adapters/github.py) and these rules decide the numbers, what goes and the words.

  versions    1.2.3 (a tag v1.2.3): patch 1.2.4, minor 1.3.0, major 2.0.0; the first release 1.0.0, or 0.1.0
  what goes   the project folder as it is, minus .gitignore's patterns, the app's own (.sab/data/, local/ ...),
              and these: .sab/versions/, .sab/presence/, .sab/queries/, .sab/history/, sandbox/, .venv/; never
              a file over 50 MB
  a release   one commit "Release 1.3.0: <notes>" holding the whole project, the tag v1.3.0 on it, a GitHub
              Release with the notes; fast-forward only
  changes     between two releases' files (or the last one and here): added, changed, removed, with line counts
  the model   the owner, 2026-11-28: "Essentially we can treat the file share as a checked out branch. And we need
              to know when rebase is needed": the project folder is a checked-out branch, GitHub's releases the
              main line; the project's base is the release it was last released from or rebased onto
  behind      a release newer than the base: "Behind 1.4.0: rebase needed"; releasing then is refused
  rebase      the newer release's changes brought into the folder, file by file: base -> theirs against yours
              (domain/sync.py's pull plan and line merge); a true conflict keeps yours, theirs beside it
  a copy      a released version opened read-only (the state folder's releases/<project>/<version>/<project>/),
              or copied into a new project; the working project is never written over
"""

from __future__ import annotations

import difflib
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from swissarmybench_git.domain import sync as rules

BUMPS: tuple[str, ...] = ("patch", "minor", "major")
FIRST: dict[str, str] = {"major": "1.0.0", "minor": "0.1.0"}  # the first release: 1.0.0, or 0.1.0 offered
MAX_NOTES: int = 2000
MAX_LISTED: int = 30  # the releases the page lists, newest first
MAX_COUNTED: int = 200  # files a release's line counts are worked out for (the rest listed without)
MAX_COUNTED_BYTES: int = 2 * 1024 * 1024  # a file larger than this is listed without its line counts

# What a release leaves out beside .gitignore and the app's own exclusions (domain/sync.py ALWAYS).
# The project guard's and presence's files (also in .sab/.gitignore, named here so they never go without it).
LEFT_OUT_TEXT: str = (
    "/.sab/guard.json\n/.sab/guard/\n/.sab/pinned.json\n/.sab/.gitignore\n/.sab/versions/\n/.sab/presence/\n"
    "/.sab/backup/\n/.sab/queries/\n/.sab/history/\n/sandbox/\n.venv/\n"
)
LEFT_OUT_WORDS: tuple[str, ...] = (
    "what .gitignore leaves out",
    ".sab/data/ (kept rows)",
    ".sab/guard/, .sab/versions/, .sab/pinned.json, .sab/presence/ and .sab/backup/",
    # The query history (2026-11-29): who ran which query here and when, the team's working record on its
    # folder, not part of a version (each run would make every release differ).
    ".sab/queries/ (the query history: the team's working record, not part of a version)",
    # The project's history (2026-12-02): release -> session -> change -> comment, kept on the team folder.
    ".sab/history/ (the project's history: the team's working record, not part of a version)",
    "sandbox/",
    ".venv/",
    "local/",
    "files over 50 MB",
)

_VERSION = re.compile(r"^v?(0|[1-9]\d{0,5})\.(0|[1-9]\d{0,5})\.(0|[1-9]\d{0,5})$")


class ReleaseError(ValueError):
    """A release that cannot be made, in plain words."""


def left_out() -> list[rules.Rule]:
    return rules.rules_of("", LEFT_OUT_TEXT)


@dataclass(frozen=True, order=True)
class Version:
    major: int
    minor: int
    patch: int

    def __str__(self) -> str:
        return f"{self.major}.{self.minor}.{self.patch}"

    @property
    def tag(self) -> str:
        return f"v{self}"

    def bumped(self, bump: str) -> Version:
        if bump == "major":
            return Version(self.major + 1, 0, 0)
        if bump == "minor":
            return Version(self.major, self.minor + 1, 0)
        return Version(self.major, self.minor, self.patch + 1)


def parse(raw: Any) -> Version | None:
    """1.2.3 or v1.2.3 (a tag); None for anything else (a tag that is not a version is not a release)."""
    found = _VERSION.match(str(raw or "").strip())
    return Version(int(found[1]), int(found[2]), int(found[3])) if found else None


def check_version(raw: Any) -> Version:
    found = parse(raw)
    if found is None:
        raise ReleaseError("Name the version as 1.2.3.")
    return found


def next_versions(latest: Version | None) -> dict[str, str]:
    """The next number of each bump: patch, minor and major after the latest; the first release 1.0.0 (major)
    or 0.1.0 (minor)."""
    if latest is None:
        return dict(FIRST)
    return {bump: str(latest.bumped(bump)) for bump in BUMPS}


def default_bump(latest: Version | None) -> str:
    return "major" if latest is None else "patch"


def check_bump(raw: Any, latest: Version | None) -> tuple[str, Version]:
    bump = str(raw or default_bump(latest)).strip().lower()
    offered = next_versions(latest)
    if bump not in offered:
        words = " or ".join(f"{b} ({v})" for b, v in offered.items())
        raise ReleaseError(f"Pick {words}.")
    found = parse(offered[bump])
    if found is None:  # the offered numbers always parse
        raise ReleaseError(f"Pick {', '.join(offered)}.")
    return bump, found


def check_notes(raw: Any) -> str:
    text = " ".join(str(raw or "").split())
    if not text:
        raise ReleaseError("Write a line of notes: what this version changes.")
    if len(text) > MAX_NOTES:
        raise ReleaseError(f"Keep the notes under {MAX_NOTES} characters.")
    return text


def message(version: Version, notes: str) -> str:
    """The release's commit message."""
    return f"Release {version}: {notes}"


def latest(versions: Iterable[Version]) -> Version | None:
    return max(versions, default=None)


def moved_on(seen: str | None, latest_now: Version | None, who: str = "") -> str | None:
    """The sentence when someone released since this page last looked (None: nothing new)."""
    if latest_now is None or (seen is not None and parse(seen) == latest_now):
        return None
    by = f"{who} released" if who else "Someone released"
    after = next_versions(latest_now)
    return (
        f"{by} {latest_now} on GitHub since you last looked: the next version is now {after['patch']} (patch), "
        f"{after['minor']} (minor) or {after['major']} (major). Pick again and release."
    )


# ===== what changed =====


def changed_files(before: Mapping[str, str], after: Mapping[str, str]) -> list[tuple[str, str]]:
    """(path, change) for each file that differs: added, changed, removed; by path."""
    out = []
    for path in sorted({*before, *after}):
        was, now = before.get(path), after.get(path)
        if was == now:
            continue
        out.append((path, "added" if was is None else "removed" if now is None else "changed"))
    return out


def line_counts(before: bytes | None, after: bytes | None) -> tuple[int, int] | None:
    """(lines added, lines removed) between two versions of a file; None when either side is not text."""
    sides: list[list[str]] = []
    for data in (before, after):
        if data is None:
            sides.append([])
            continue
        if not rules.is_text(data):
            return None
        sides.append(data.decode("utf-8").splitlines())
    added = removed = 0
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(
        None, sides[0], sides[1], autojunk=False
    ).get_opcodes():
        if tag in ("replace", "delete"):
            removed += i2 - i1
        if tag in ("replace", "insert"):
            added += j2 - j1
    return added, removed


def change_row(path: str, change: str, counts: tuple[int, int] | None) -> dict[str, Any]:
    row: dict[str, Any] = {
        "path": path,
        "change": change,
        "letter": {"added": "A", "changed": "M"}.get(change, "D"),
    }
    if counts is not None:
        row |= {"added": counts[0], "removed": counts[1]}
    return row


def changes_words(count: int, since: str | None) -> str:
    """4 files changed since 1.2.0; with no release yet: 4 files to release."""
    if since is None:
        return f"{rules.plural(count, 'file')} to release" if count else "Nothing to release yet"
    if not count:
        return f"No changes since {since}"
    return f"{rules.plural(count, 'file')} changed since {since}"


def release_words(version: Version, repository: str, files: int) -> str:
    return f"Released {version} to {repository}: {rules.plural(files, 'file')}, tagged {version.tag}"


# ===== a released version as a copy =====


def copy_words(version: str, project: str) -> str:
    """What the read-only copy says (its .sab/project.json `read_only`, and the page's line)."""
    return (
        f"This is a read-only copy of release {version} of {project}: the working project is not changed. "
        "Copy into a new project to work on it."
    )


_UNSAFE_NAME = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def copy_name(raw: Any, project: str, version: str) -> str:
    """A new project's folder name for a copied release (default: <project> <version>)."""
    text = str(raw or "").strip() or f"{project} {version}"
    if _UNSAFE_NAME.search(text) or text in (".", "..") or text.startswith(".") or len(text) > 120:
        raise ReleaseError(f"{text!r} cannot be a folder's name.")
    return text


def project_name(folder_name: str) -> str:
    """A folder name safe inside the state folder's releases/ (the project's own name, made plain)."""
    cleaned = _UNSAFE_NAME.sub("-", folder_name).strip(" .") or "project"
    return cleaned[:120]


# ===== behind, and the rebase =====


def is_behind(base: str | None, latest: str | None) -> bool:
    """A release newer than the base (or any release while the project has none)."""
    newer = parse(latest)
    return newer is not None and (parse(base) is None or newer > parse(base))  # type: ignore[operator]


def behind_words(latest: str, unreleased: int) -> str:
    yours = f" (your {rules.plural(unreleased, 'unreleased change')} stay on top)" if unreleased else ""
    return f"Behind {latest}: rebase needed{yours}"


REBASE_LINE: str = "Bring in the newer release's changes; yours stay on top."


def behind_refusal(latest: str) -> str:
    return f"Rebase onto {latest} first: a newer release is on GitHub, and a release is made on top of it."


def new_release_words(who: str, version: str, notes: str) -> str:
    said = notes if len(notes) <= 200 else notes[:197] + "..."
    return f"{who or 'Someone'} released {version}: {said}"


ACTIONS: dict[str, str] = {
    "take": "taken",
    "restore": "taken",
    "delete": "deleted",
    "kept": "kept",
}


def rebase_rows(
    steps: Iterable[rules.Step], merged: Mapping[str, bytes | None], yours: Iterable[str]
) -> list[dict[str, Any]]:
    """Each file a rebase touches, in words: taken (only they changed it), deleted (they removed it), kept (only
    you changed it, or they removed what you changed), merged (both, by lines) or conflict (both, the same lines)."""
    rows = []
    stepped = set()
    for step in steps:
        stepped.add(step.path)
        if step.action == "merge":
            action = "merged" if merged.get(step.path) is not None else "conflict"
        else:
            action = ACTIONS[step.action]
        rows.append({"path": step.path, "action": action})
    rows += [{"path": p, "action": "kept"} for p in sorted(yours) if p not in stepped]
    return sorted(rows, key=lambda r: r["path"])


def rebase_words(
    version: str, rows: list[dict[str, Any]], dry: bool, versions: int = 0, backup: str | None = None
) -> str:
    """The rebase's line; once done, where the files it touched are kept as they were: `versions` of them in
    .sab/versions/ (the project guard's), the rest copied into `backup`."""
    counts = {
        a: sum(1 for r in rows if r["action"] == a)
        for a in ("taken", "merged", "deleted", "kept", "conflict")
    }
    parts = [f"{n} {a}" for a, n in counts.items() if n and a != "conflict"]
    head = f"Rebase onto {version} would bring" if dry else f"Rebased onto {version}"
    text = f"{head}: {', '.join(parts) or 'nothing to change'}"
    if counts["conflict"]:
        text += (
            f"; {rules.plural(counts['conflict'], 'conflict')}: yours kept, theirs beside it as <name>.theirs"
        )
    if not dry and (versions or backup):
        where = [".sab/versions/"] if versions else []
        where += [f"{backup}/"] if backup else []
        text += f". The files as they were are kept in {' and '.join(where)}"
    return text


def others_words(others: list[str]) -> str:
    names = ", ".join(others[:3]) + (f" and {len(others) - 3} more" if len(others) > 3 else "")
    return f"{names} {'has' if len(others) == 1 else 'have'} this project open: rebase anyway?"
