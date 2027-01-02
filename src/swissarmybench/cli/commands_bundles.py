"""The agent's bundles_* commands: Databricks Asset Bundles in the open workspace (the owner, 2027-01-01): list,
check, each target's connection, validate, deploy, run, summary and destroy (every action on the user's
Allow), the Databricks CLI and its install.

Registered into cli/commands.py's REGISTRY when it imports this module. Standard library only.
"""

from __future__ import annotations

from typing import Any

from swissarmybench.cli import api
from swissarmybench.cli.command_kit import command, opt, req

PATH = req("path", "The bundle's databricks.yml (or its folder), in the open workspace.")


@command(
    "bundles",
    "The open workspace's Databricks bundles. "
    "Every databricks.yml: targets (mode, host, the connection each signs in with), jobs, pipelines, the files "
    "they use, the app's own problems",
)
def bundles(a: dict[str, Any]) -> Any:
    return api.call("GET", "/bundles")


@command(
    "bundles_check",
    "Check a bundle's databricks.yml (the app's own rules). "
    "Each problem's severity, sentence and line; bundles_do validate asks the Databricks CLI for the whole check",
    PATH,
)
def bundles_check(a: dict[str, Any]) -> Any:
    return api.call("POST", "/bundles/check", {"path": a["path"]})


@command(
    "bundles_targets",
    "A bundle's targets, or the connection one signs in with. "
    "No target: the targets with their connections; target and connection: that saved Databricks connection "
    "chosen (kept by name on this computer, not in the repository); connection empty clears it",
    PATH,
    opt("target", "The target (dev, test, prod...)."),
    opt("connection", "A saved Databricks connection's name; empty clears the choice."),
)
def bundles_targets(a: dict[str, Any]) -> Any:
    if not a.get("target"):
        return api.call("POST", "/bundles/check", {"path": a["path"]})["targets"]
    body = {"path": a["path"], "target": a["target"], "connection": a.get("connection") or None}
    return api.call("POST", "/bundles/choose", body)


@command(
    "bundles_do",
    "Validate, deploy, run, summary or destroy a bundle (on Allow). "
    "action validate, deploy, run (resource: a job or pipeline key; it starts and does not wait), summary, "
    "destroy, on target (its default when none); every one waits for the user's Allow; the CLI's output "
    "(secrets taken out) and the outcome in words. action runs: the last ones; stop with run: stop one",
    opt("path", "The bundle's databricks.yml (or its folder)."),
    req("action", "validate, deploy, run, summary, destroy; runs; stop."),
    opt("target", "The target; none: the bundle's default."),
    opt("resource", "run: the job's or pipeline's resource key."),
    opt("run", "stop: the running action's id."),
)
def bundles_do(a: dict[str, Any]) -> Any:
    if a["action"] == "runs":
        return api.call("GET", "/bundles/runs")
    if a["action"] == "stop":
        return api.call("POST", "/bundles/stop", {"run": a.get("run")})
    body = {k: a[k] for k in ("path", "action", "target", "resource") if a.get(k)}
    return api.call("POST", "/bundles/do", body, timeout=3600)


@command(
    "bundles_cli",
    "The Databricks CLI: found, version; install (on Allow). "
    "Where it is and its version, the pinned release; install true: that release downloaded from Databricks' "
    "GitHub releases, checked against its checksum, into the app's state folder; waits for Allow",
    opt("install", "true: install the pinned release.", "bool"),
)
def bundles_cli(a: dict[str, Any]) -> Any:
    if a.get("install"):
        return api.call("POST", "/bundles/cli/install", {}, timeout=900)
    return api.call("GET", "/bundles/cli")
