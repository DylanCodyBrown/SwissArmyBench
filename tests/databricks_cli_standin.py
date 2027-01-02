"""A stand-in for the Databricks CLI (SWISSARMYBENCH_DATABRICKS_CLI), run with this Python: it answers
`--version` and `bundle validate | deploy | run | summary | destroy` with made-up output and never reaches
Databricks. Each call's arguments, folder and the NAMES of the sign-in variables it was given are appended as
one JSON line to SWISSARMYBENCH_STANDIN_LOG (never a value). It prints the client secret it was handed in
one line, as a careless tool might, so the tests can see the app take it out. A target named `broken` fails.
"""

from __future__ import annotations

import json
import os
import sys

SIGN_IN = (
    "DATABRICKS_HOST",
    "DATABRICKS_AUTH_TYPE",
    "DATABRICKS_CLIENT_ID",
    "DATABRICKS_CLIENT_SECRET",
    "DATABRICKS_TOKEN",
    "ARM_CLIENT_ID",
    "ARM_TENANT_ID",
    "ARM_CLIENT_SECRET",
    "ARM_USE_MSI",
)


def main(argv: list[str]) -> int:
    if argv[:1] == ["--version"]:
        print("Databricks CLI v1.20.0")
        return 0
    log = os.environ.get("SWISSARMYBENCH_STANDIN_LOG")
    if log:
        with open(log, "a", encoding="utf-8") as out:
            given = {k: os.environ.get(k, "") for k in SIGN_IN if os.environ.get(k)}
            safe = {
                k: (v if k in ("DATABRICKS_HOST", "DATABRICKS_AUTH_TYPE") else "set")
                for k, v in given.items()
            }
            out.write(json.dumps({"argv": argv, "cwd": os.getcwd(), "env": safe}) + "\n")
    if argv[:1] != ["bundle"] or len(argv) < 2:
        print("Error: unknown command", file=sys.stderr)
        return 1
    action = argv[1]
    target = argv[argv.index("--target") + 1] if "--target" in argv else "dev"
    if target == "broken":
        print("Error: cannot resolve bundle target broken: made-up failure")
        return 1
    secret = os.environ.get("DATABRICKS_CLIENT_SECRET")
    if secret:
        print(f"debug: signing in with client secret {secret}")
    host = os.environ.get("DATABRICKS_HOST", "https://adb-0.0.azuredatabricks.net")
    if action == "validate":
        print(json.dumps({"bundle": {"name": "made_up", "target": target}, "workspace": {"host": host}}))
    elif action == "deploy":
        print("Uploading bundle files to /Workspace/Users/someone/.bundle/made_up/" + target + "/files...")
        print("Deploying resources...")
        print("Deployment complete!")
    elif action == "run":
        print(f"Run URL: {host}/jobs/101/runs/202")
    elif action == "summary":
        print(json.dumps({"resources": {"jobs": {"nightly": {"id": "101", "url": f"{host}/jobs/101"}}}}))
    elif action == "destroy":
        print("All files and directories at the following location will be deleted: /Workspace/...")
        print("Destroy complete!")
    else:
        print(f"Error: unknown bundle command {action}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
