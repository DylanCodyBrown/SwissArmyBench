"""The Git feature's agent commands (the golden rule: every action on its pages is one of these but the
GitHub sign-in and sign-out, the user's own): releases_* for the Releases page, github_* for the sign-in's status
and a team library held in a GitHub repository. The base's registry (swissarmybench/cli/commands.py) takes them when
the extension is on, so each is an MCP tool too. What changes files here or on GitHub waits for the user's Allow.
Standard library only.
"""

from __future__ import annotations

from typing import Any

from swissarmybench.cli import api
from swissarmybench.cli.commands import Command, Registrar, opt, req

COMMANDS: dict[str, Command] = {}
LONG = 600.0  # a pull or a push of many files, or the Allow it waits for
WHICH = opt("which", "library (the team library folder, default) or shared (its shared projects folder).")
RELEASES_WAY = (
    'the Git page is Releases now (the owner, 2026-11-28: "bump versions only not track progress"): '
)


command = Registrar(COMMANDS)


def _which(a: dict[str, Any]) -> str:
    return str(a.get("which") or "library")


def _q(a: dict[str, Any], *keys: str) -> dict[str, Any]:
    return {k: a[k] for k in keys if a.get(k) not in (None, "")}


@command(
    "github_status",
    "GitHub: who is signed in, the team folders' status. "
    "GitHub: who is signed in (never the token), the team library's and its shared projects' repository, branch "
    "and words (Up to date, 3 changes to push, 2 behind: Pull, Conflicts: 2)",
    opt("remote", "true: ask GitHub about each head now (at most once a minute).", "bool"),
)
def github_status(a: dict[str, Any]) -> Any:
    return api.call("GET", "/git?remote=1" if a.get("remote") else "/git")


@command(
    "github_repositories",
    "The signed-in user's GitHub repositories. Owner/name, default branch",
)
def github_repositories(a: dict[str, Any]) -> Any:
    return api.call("GET", "/git/repositories")


@command(
    "github_pull",
    "Pull the team library from GitHub (on Allow). "
    "The Team box's Pull of a team library held in GitHub: three-way merges, conflicts as <name>.theirs; "
    "waits for Allow",
    WHICH,
)
def github_pull(a: dict[str, Any]) -> Any:
    return api.call("POST", "/git/pull", {"which": _which(a)}, timeout=LONG)


@command(
    "github_push",
    "Push the team library's changes (on Allow). "
    "The Team box's Push of a team library held in GitHub: one commit, fast-forward only; refused when behind or "
    "a file holds a secret; waits for Allow",
    WHICH,
    opt("message", "The commit message (default: Update from Swiss Army Bench: N files)."),
    opt("path", "A shared project's folder: only its files."),
)
def github_push(a: dict[str, Any]) -> Any:
    return api.call("POST", "/git/push", {"which": _which(a)} | _q(a, "message", "path"), timeout=LONG)


# ===== Releases =====


@command(
    "releases_status",
    "Releases: the project's versions, changes, behind. "
    "The Releases page: the open project's repository, base, releases newest first (each one's notes and files "
    "changed with line counts), unreleased changes, behind (a newer release: rebase needed, what it changed, the "
    "files you changed too), the next numbers, Check for new releases (check: true or false, on Allow)",
    opt("remote", "true: ask GitHub now.", "bool"),
    opt("look", "true: look for new releases now (at most once a minute; a new one said once).", "bool"),
    opt("check", "true or false: the Check for new releases switch (waits for Allow).", "bool"),
)
def releases_status(a: dict[str, Any]) -> Any:
    if a.get("look"):
        api.call("POST", "/git/releases/check", {})
    params: dict[str, Any] = {"remote": "1"} if a.get("remote") else {}
    if a.get("check") is not None:
        params["check"] = "on" if a["check"] else "off"
    return api.call("GET", "/git/releases", params=params, timeout=LONG)


@command(
    "releases_connect",
    "Point the project at a GitHub repository (on Allow). "
    "Point the open project at one of the user's repositories, or a new private one (create), or none "
    "(repository empty); no file moves; waits for Allow",
    opt("repository", "owner/name (empty with no create: disconnect)."),
    opt("create", "A new private repository's name."),
    opt("owner", "One of the account's organisations, for create."),
)
def releases_connect(a: dict[str, Any]) -> Any:
    body = _q(a, "repository", "create", "owner") or {"repository": None}
    return api.call("POST", "/git/releases/connect", body, timeout=LONG)


@command(
    "releases_release",
    "Release a new version to GitHub (on Allow). "
    'Release the open project as it is: one commit "Release 1.3.0: <notes>", the tag v1.3.0, a GitHub '
    "Release; refused while behind (rebase first) or when a file looks like it holds a secret; waits for Allow",
    req("notes", "A line of notes: what this version changes."),
    opt("bump", "patch, minor or major (the first release: major 1.0.0 or minor 0.1.0)."),
)
def releases_release(a: dict[str, Any]) -> Any:
    return api.call("POST", "/git/releases/release", _q(a, "bump", "notes"), timeout=LONG)


@command(
    "releases_rebase",
    "Rebase onto the newer release, or resolve a conflict. "
    "Rebase onto the newer release: its changes into the open project's folder (taken, kept, merged, conflict as "
    "<name>.theirs), every touched file backed up first; dry_run lists each file and writes nothing; path with "
    "keep resolves a conflict",
    opt("dry_run", "true: the plan only, nothing written.", "bool"),
    opt("anyway", "true: rebase though someone else has the project open.", "bool"),
    opt("path", "A conflict's file, with keep."),
    opt("keep", "theirs or mine: how the conflict ends."),
)
def releases_rebase(a: dict[str, Any]) -> Any:
    if a.get("path"):
        return api.call("POST", "/git/releases/resolve", _q(a, "path", "keep"))
    body = {"dry_run": bool(a.get("dry_run")), "anyway": bool(a.get("anyway"))}
    return api.call("POST", "/git/releases/rebase", body, timeout=LONG)


@command(
    "releases_diff",
    "A file's difference as unified text. "
    "A file's difference: in a release (against the one before), since the base (no version), or a conflict's "
    "yours against theirs",
    req("path", "The file's path in the project."),
    opt("version", "A release, as 1.2.3."),
    opt("conflict", "true: a rebase conflict's two sides.", "bool"),
)
def releases_diff(a: dict[str, Any]) -> Any:
    params = {"path": a["path"], "unified": "1"} | _q(a, "version")
    if a.get("conflict"):
        params["conflict"] = "1"
    return api.call("GET", "/git/releases/diff", params=params, timeout=LONG)


@command(
    "releases_open",
    "Open a released version as a read-only copy. "
    "Open a released version as a read-only copy (its own folder in the state folder; the working project is "
    "never written), opened as the project",
    req("version", "The release, as 1.2.3."),
)
def releases_open(a: dict[str, Any]) -> Any:
    return api.call("POST", "/git/releases/open", {"version": a["version"]}, timeout=LONG)


@command(
    "releases_copy",
    "Copy a released version into a new project. "
    "Copy a released version into a new project in the projects folder (default name: <project> <version>), "
    "then opened",
    req("version", "The release, as 1.2.3."),
    opt("name", "The new project's folder name."),
)
def releases_copy(a: dict[str, Any]) -> Any:
    return api.call("POST", "/git/releases/copy", {"version": a["version"]} | _q(a, "name"), timeout=LONG)


# The Source Control page's commands went with it (2026-11-28): each old call says why, for one release.
GONE: dict[str, str] = {
    name: f"{name} went (2026-11-28): {RELEASES_WAY}{way}"
    for name, way in {
        "scm_changes": "releases_status lists the changes since the last release.",
        "scm_stage": "nothing is staged; releases_release takes the whole project.",
        "scm_discard": "a release never discards; releases_diff shows a file's change since the base.",
        "scm_commit": "releases_release makes the one commit, its tag and its Release.",
        "scm_sync": "releases_release publishes; releases_rebase brings a newer release in.",
        "scm_history": "releases_status lists the releases with what each changed.",
        "scm_commit_files": "releases_status lists each release's files.",
        "scm_diff": "releases_diff shows a file's difference.",
        "scm_branches": "releases_status names the repository and branch a project is released on.",
        "scm_checkout": "releases_open opens a released version as a read-only copy.",
        "github_clone": "releases_copy copies a released version into a new project; team_join copies a team.",
        "github_connect": "releases_connect points the project at a repository.",
        "github_disconnect": "releases_connect with no repository disconnects the project.",
    }.items()
}
