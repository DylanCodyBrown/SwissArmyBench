"""The agent's repository_* commands: a repository opened as a workspace (the owner, 2027-01-01): what the
look found (bundles, .sql files, the data model's JSON), a .sql file's connection proposed and accepted, the
data model opened in the ERD or saved into the repository.

Registered into cli/commands.py's REGISTRY when it imports this module. Standard library only.
"""

from __future__ import annotations

from typing import Any

from swissarmybench.cli import api
from swissarmybench.cli.command_kit import command, opt, req


@command(
    "repository_scan",
    "What the open repository holds: bundles, .sql files, data model. "
    "Its branch (.git/HEAD), every Databricks bundle, .sql file, saved workspace (.sab/project.json) and data model file "
    "(.sab/model.json, *.relationships.json) at any depth; cut: a cap was reached",
)
def repository_scan(a: dict[str, Any]) -> Any:
    return api.call("GET", "/repository")


@command(
    "repository_sql",
    "Propose or set the connection a .sql file runs on. "
    "No connection: the proposal (ranked, each with why: the bundle that uses the file, the tables it names in "
    "a connection's catalog); connection: its -- connection: line written",
    req("path", "The .sql file, in the open workspace."),
    opt("connection", "A saved connection's name: accept it."),
)
def repository_sql(a: dict[str, Any]) -> Any:
    if a.get("connection"):
        return api.call("POST", "/repository/sql/accept", {"path": a["path"], "connection": a["connection"]})
    return api.call("POST", "/repository/sql/propose", {"path": a["path"]})


@command(
    "repository_model",
    "Open a data model file in the ERD, a nested workspace, or save. "
    "action open: a workspace's model.json or a *.relationships.json merged into the ERD; project: that folder "
    "opened as the workspace; "
    "save: the ERD's model written as a relationship set at path",
    req("action", "open, project or save."),
    req("path", "The file, relative to the repository."),
)
def repository_model(a: dict[str, Any]) -> Any:
    return api.call("POST", "/repository/model", {"action": a["action"], "path": a["path"]}, timeout=600)
