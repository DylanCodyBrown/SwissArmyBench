"""A team folder (the owner, 2026-11-28: "I think we should just let the share live in a file share ... I also
want a detection mechanism to scan the computer for the shared library"; asked, "File share; Git optional"):
any folder everyone can reach (a company file share such as \\\\server\\share\\Team, a mapped drive, a synced
OneDrive or SharePoint folder): the team library at its top, the shared projects in projects/, and one marker
file. The only kind of team since the owner's answer of 2026-11-29 on a team held in GitHub: "Remove it".

  marker     swissarmybench-team.toml at the folder's top: format, the team's name, when and by whom it was
             made (a name only), and the paths teammates joined it at (used_at: how the scan finds it from
             another computer). Never a secret. Byte-stable: the same team, the same bytes
  layout     a new team folder's own files: the marker, README.md (what goes where), .gitignore (for anyone
             who keeps the folder in Git too), projects/README.md
  joined     the library and the shared projects folder pointed straight at it: no local copy, nothing to
             pull or push; then Set up this computer
  moved      an older GitHub team found at a start: put away once, said in one sentence (moved_words)
  offline    the folder cannot be reached (off the network, the VPN down): said in one line, the library
             read from the last copy read, read-only, until the folder answers again (picked up by itself)

Pure rules: no I/O, no clock (the time is passed in).
"""

from __future__ import annotations

import re
import tomllib
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from swissarmybench.domain import team as team_rules

MARKER: str = "swissarmybench-team.toml"
# A team held in a GitHub repository went (the owner, 2026-11-29): what a Join or Start naming one answers.
REPOSITORY_GONE: str = (
    "A team held in a GitHub repository went (2026-11-29): teams live in a team folder on a file share now: "
    "Join a team folder… or Start a team folder… (team_join or team_start with folder); a project's versions "
    "go to GitHub through Releases."
)
FORMAT: int = 1
MOST_PATHS: int = 20  # used_at: the paths teammates joined at, at most
MIRROR_FOLDER: str = "team-folders"  # the state folder's copies of each team folder's library, as last read
REACH_SECONDS: float = 2.0  # how long a look waits for the folder to answer before it is said unreachable
_NAME = re.compile(r"^[^\x00-\x1f\"\\]{1,80}$")

README: str = """# Team folder

Your team's Swiss Army Bench library and shared projects, in one folder everyone can reach (a file share, a
mapped drive or a synced OneDrive or SharePoint folder). Everyone who joins (Swiss Army Bench: Settings, Team,
Join a team folder...) uses the same connections, key vaults, variables, blades and APIs, and the projects
in projects/. Nothing needs Git; anyone who wants history can still keep a project in Git.

    swissarmybench-team.toml  the team's name and format (no secret)
    connections/        each connection (a .blade.py file: its settings and code)
    vaults/             each key vault
    apis/               each API: its client, its blades, its OpenAPI document
    blades/             functions, analyses, snippets
    relationship-sets/  saved sets of relationships
    catalog/            the shared catalog: each connection's tables and keys (names only)
    variables.toml      each variable's name and where its value comes from
    colours.toml        each connection's colour
    projects/           the team's shared projects, one folder each

Nothing here holds a password, a secret, a token or a row of data. Secrets stay in each computer's keyring
or in a key vault; Set up this computer lists what a new computer still needs. Change the projects with
Swiss Army Bench open: it keeps the last versions of every file and says when one was changed outside it.
"""


class TeamFolderError(ValueError):
    """A team folder request that cannot be done as asked (why, in words)."""


@dataclass(frozen=True)
class Marker:
    """swissarmybench-team.toml, read."""

    name: str
    made: str = ""
    made_by: str = ""
    used_at: tuple[str, ...] = field(default_factory=tuple)
    format: int = FORMAT

    def to_json(self) -> dict[str, Any]:
        return {"name": self.name, "made": self.made, "made_by": self.made_by, "used_at": list(self.used_at)}


def check_name(raw: Any) -> str:
    """A team's name, as people read it (Finance team): one line, no quote or backslash, 80 characters."""
    text = " ".join(str(raw or "").split())
    if not _NAME.match(text):
        raise TeamFolderError("Name the team in one line (for example Finance team).")
    return text


def check_folder(raw: Any) -> str:
    """The folder as typed or picked: a whole path (\\\\server\\share\\Team, T:\\Team, /Volumes/Team)."""
    text = str(raw or "").strip().strip('"')
    if not text:
        raise TeamFolderError("Pick or type the team folder (for example \\\\server\\share\\Team).")
    absolute = text.startswith(("/", "\\\\", "~")) or re.match(r"^[A-Za-z]:[\\/]", text)
    if not absolute or "\x00" in text:
        raise TeamFolderError(f"{text[:120]} is not a whole path: start it at a drive, a share or /.")
    return text


def _quoted(text: str) -> str:
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def marker_text(marker: Marker) -> str:
    """The marker's bytes, the same for the same team: fixed keys in a fixed order, used_at sorted, unique."""
    paths = sorted(dict.fromkeys(p for p in marker.used_at if p))[:MOST_PATHS]
    lines = [
        "# A Swiss Army Bench team folder: the team library here, the shared projects in projects/.",
        "# Names only: never a password, a token or a row.",
        f"format = {int(marker.format)}",
        f"name = {_quoted(marker.name)}",
        f"made = {_quoted(marker.made)}",
        f"made_by = {_quoted(marker.made_by)}",
        "used_at = [" + ", ".join(_quoted(p) for p in paths) + "]",
    ]
    return "\n".join(lines) + "\n"


def read_marker(text: str | None, fallback_name: str = "") -> Marker | None:
    """The marker read back (None: no marker, or not one of ours). A newer format is still read for its name;
    a missing name is the folder's."""
    if text is None:
        return None
    try:
        data = tomllib.loads(text)
    except (tomllib.TOMLDecodeError, ValueError):
        return None
    raw_format = data.get("format")
    if not isinstance(raw_format, int) or isinstance(raw_format, bool) or raw_format < 1:
        return None
    name = str(data.get("name") or fallback_name).strip() or fallback_name
    used = data.get("used_at")
    return Marker(
        name=name[:80],
        made=str(data.get("made") or "")[:40],
        made_by=str(data.get("made_by") or "")[:80],
        used_at=tuple(str(p)[:400] for p in used if isinstance(p, str))[:MOST_PATHS]
        if isinstance(used, list)
        else (),
        format=raw_format,
    )


def made(name: str, made_by: str, now_iso: str, path: str) -> Marker:
    return Marker(name=check_name(name), made=now_iso, made_by=made_by[:80], used_at=(path,))


def joined_at(marker: Marker, path: str) -> Marker | None:
    """The marker with this computer's path added to used_at (None: it is there already: nothing to write)."""
    if path in marker.used_at:
        return None
    kept = tuple(sorted({*marker.used_at, path}))[-MOST_PATHS:]
    return Marker(marker.name, marker.made, marker.made_by, kept, marker.format)


def layout(marker: Marker) -> dict[str, bytes]:
    """A new team folder's own files (path -> bytes)."""
    return {
        MARKER: marker_text(marker).encode(),
        "README.md": README.encode(),
        ".gitignore": team_rules.GITIGNORE.encode(),
        f"{team_rules.PROJECTS}/README.md": team_rules.PROJECTS_README.encode(),
    }


def is_older_library(names: Iterable[str]) -> bool:
    """A team library made from a repository before team folders (no marker): README.md and projects/ at its
    top, and a library folder beside them (connections/ or catalog/). Names only: nothing is read."""
    found = set(names)
    return "README.md" in found and team_rules.PROJECTS in found and bool({"connections", "catalog"} & found)


def mirror_parts(folder: str) -> tuple[str, str]:
    """Where the app keeps the last read copy of a team folder's library, under the state folder."""
    tail = re.split(r"[\\/]+", folder.rstrip("\\/"))
    safe = re.sub(r"[^A-Za-z0-9._-]+", "-", "-".join(t for t in tail[-2:] if t)).strip(".-") or "team"
    return MIRROR_FOLDER, safe[:80]


def mirrored(path: str) -> bool:
    """A library file the copy keeps: the items, the catalog and README.md (never projects/ or local/)."""
    top = path.split("/", 1)[0]
    return team_rules.is_item(path) or top == "catalog" or path in ("README.md", MARKER)


# ===== the words =====


def joined_words(name: str, folder: str) -> str:
    return f"Team folder: {name} ({folder})"


def unreachable_words(folder: str) -> str:
    return (
        f"The team folder {folder} cannot be reached (off the network, or the VPN is down). The library "
        "shows as last read and cannot be changed until it is back; it picks up again by itself."
    )


def start_question(name: str, folder: str, items: int) -> dict[str, Any]:
    return {
        "question": f"Start {name} in {folder}? Copy this computer's library into it once "
        f"({items} item{'' if items == 1 else 's'}: connections, vaults, variables, blades; never a secret)?",
        "choices": [
            {"copy": True, "label": "Copy my library"},
            {"copy": False, "label": "Start it empty"},
        ],
    }


def not_a_team_words(folder: str) -> str:
    return (
        f"{folder} is not a team folder (no {MARKER}, nor a team library's README.md and projects/). "
        "Start a team folder there instead, or pick another."
    )


def already_words(folder: str, name: str) -> str:
    return f"{folder} is the team folder {name} already: Join it instead."


def leave_folder_words(name: str, folder: str, copied: int, kept: int) -> str:
    said = f"You left {name}. The team folder stays where it is ({folder})."
    if copied:
        said += f" {copied} item{'' if copied == 1 else 's'} copied into this computer's library"
        said += f" ({kept} of yours kept as they were)." if kept else "."
    return said


def team_record(kind: str, folder: str, name: str, before: Mapping[str, Any], mirror: str) -> dict[str, Any]:
    """team.json's record of a joined team folder."""
    return {"kind": kind, "folder": folder, "name": name, "before": dict(before), "mirror": mirror}


def known(record: Any, joined: Mapping[str, Any] | None) -> list[dict[str, str]]:
    """team.json's team folders joined before (and the one joined now): name and path, for the scan."""
    found = [dict(k) for k in record if isinstance(k, Mapping)] if isinstance(record, list) else []
    if joined and joined.get("kind") == "folder":
        found.append({"name": str(joined.get("name") or ""), "path": str(joined.get("folder") or "")})
    out: dict[str, dict[str, str]] = {}
    for item in found:
        path = str(item.get("path") or "")
        if path:
            out[path] = {"name": str(item.get("name") or ""), "path": path}
    return list(out.values())[-MOST_PATHS:]


def moved_words(copy: str) -> str:
    """Said once after an older GitHub team was put away at a start (its local copy is left where it was)."""
    return (
        f"Teams now live in a team folder on a file share; your GitHub team's copy is left at {copy}. "
        "Start a team folder… or Join a team folder… in Settings, Team."
    )
