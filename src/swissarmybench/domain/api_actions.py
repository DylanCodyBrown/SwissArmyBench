"""An API's actions in the app (Plans/api-adapter.plan.md): every API of the library as api_adapter's
actions; Build's code, by the endpoint's learned shape.

  build     what an endpoint builds into, by its shape: a notebook cell or a script function (sab.run's
            text); why one cannot be
  words     the drift note said once ("Orders list_orders: 2 fields new since 2026-11-20")
  allow     Discover's Allow remembered per API (allow_text, allowed_since: its small file)
  insert    Build's cell put at the end of a notebook (with_cell), its function at the end of a script the
            user picks (script_path, with_function)

Standard library only; no I/O.
"""

from __future__ import annotations

import itertools
import json
import keyword
import re
from collections.abc import Mapping
from typing import Any

from swissarmybench.domain import notebooks

BUILDS = ("cell", "function")
SHAPES_FOLDER = "shapes"  # beside an API in the library: apis/<name>/shapes/<action>.json
# Discover's Allow, remembered per API until it is taken back: beside the API in the library
# (apis/<name>/discover.json). Who allowed it is not kept.
ALLOW_FILE = "discover.json"


# The files of a project a built function never goes into: the app makes them, or they are the API itself.
NOT_SCRIPTS = ("data.py", "adapter.py", "api_adapter.py", "connections.py")
DATA_NOTEBOOK = "data.ipynb"  # where a built cell goes: the project's data.ipynb
SAB_IMPORT = "import swissarmybench as sab"


class BuildError(ValueError):
    """What an endpoint cannot be built into, in one sentence."""


def with_cell(text: str, code: str) -> tuple[str, int]:
    """A notebook's text with one more Python cell at its end, and the cell's own number (never reused: the
    notebook's next number moves on). The rest of the file is kept as it is."""
    _cells, number = notebooks.read_document(text)  # a file that is not a notebook is refused here
    raw = json.loads(text)
    cells = raw.setdefault("cells", [])
    used = {c.get("id") for c in cells if isinstance(c, dict)}
    cell_id = next(f"cell-{n}" for n in itertools.count(len(cells) + 1) if f"cell-{n}" not in used)
    cells.append(
        {
            "id": cell_id,
            "metadata": {notebooks.OWN_KEY: {"number": number}},
            "cell_type": "code",
            "source": code.splitlines(keepends=True),
            "outputs": [],
            "execution_count": None,
        }
    )
    own = raw.setdefault("metadata", {}).setdefault(notebooks.OWN_KEY, {})
    own["next_cell"] = number + 1
    return json.dumps(raw, indent=1, ensure_ascii=False) + "\n", number


def script_path(path: Any) -> str:
    """The script a built function goes into, as its path inside the project: a .py of the user's own."""
    text = str(path or "").strip().replace("\\", "/")
    if not text:
        raise BuildError("Name the script it goes into, as scripts/orders.py.")
    if text.startswith("/") or ":" in text or ".." in text.split("/"):
        raise BuildError("The script is a path inside the project, as scripts/orders.py.")
    if not text.endswith(".py"):
        raise BuildError("A function goes into a script: a .py file.")
    name = text.rsplit("/", 1)[-1]
    if name in NOT_SCRIPTS or re.fullmatch(r"API_\w+\.py", name):
        raise BuildError(f"{name} is the app's to write (or the API itself): pick a script of your own.")
    return text


def with_function(text: str | None, code: str, name: str) -> tuple[str, int]:
    """A script's text with the built function at its end, and the line its `def` is on. A new script is the
    function's own text; an existing one keeps every line, takes `import swissarmybench as sab` among its own
    imports when it has none, and refuses a name it already defines."""
    made = code if code.endswith("\n") else code + "\n"
    text = text or ""
    if not text.strip():
        written = made
    else:
        if re.search(rf"^(?:async\s+)?def\s+{re.escape(name)}\b|^{re.escape(name)}\s*=", text, re.M):
            raise BuildError(f"The script has {name} already: rename it there, or pick another script.")
        body = made.split(SAB_IMPORT + "\n", 1)[-1].lstrip("\n")
        left = ""
        if not re.search(rf"^{re.escape(SAB_IMPORT)}\b", text, re.M):
            text, left = _with_import(text, SAB_IMPORT)
        written = text.rstrip("\n") + "\n\n\n" + (left + "\n\n" if left else "") + body
    line = next(
        (i for i, row in enumerate(written.split("\n"), start=1) if row.startswith(f"def {name}(")), 1
    )
    return written, line


def _with_import(text: str, line: str) -> tuple[str, str]:
    """A script with one more import line after its last top-level import before its first function or class,
    so the file reads as one would write it; and what is still to write before the function ("" then). No
    import of its own to stand beside: the line goes before the function, as it is."""
    lines = text.split("\n")
    last = -1
    for i, row in enumerate(lines):
        if re.match(r"(def|class|async def)\b|@", row):
            break
        if re.match(r"(from\s+[\w.]+\s+import|import)\s", row) and not row.rstrip().endswith(("(", "\\")):
            last = i
    if last < 0:
        return text, line + "\n"
    return "\n".join([*lines[: last + 1], line, *lines[last + 1 :]]), ""


def python_name(name: str) -> str:
    """An action's name as a Python name (list_orders; listOrders kept as it is)."""
    found = re.sub(r"\W+", "_", name).strip("_") or "answer"
    found = "_" + found if found[0].isdigit() else found
    return found + "_" if keyword.iskeyword(found) else found


def _literal(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False)


def _inputs_text(inputs: Mapping[str, Any]) -> str:
    return ", ".join(f"{_literal(k)}: {_literal(v)}" for k, v in inputs.items())


def cell(api: str, action: Mapping[str, Any], inputs: Mapping[str, Any], kind: str) -> str:
    """A notebook cell that runs the action through api_adapter (sab.run) and keeps its answer by its kind."""
    name = python_name(str(action["name"]))
    head = f"# {api} · {action['name']}: {action['method']} {action['path']}, through api_adapter (sab.run)"
    call = f"answer = sab.run({_literal(api)}, {_literal(action['name'])}, {{{_inputs_text(inputs)}}})"
    keep = {
        "records": f"{name} = sab.records(answer)  # its records as a table (fields by path: customer.id)",
        "record": f'{name} = answer["record"]  # the one record, whole',
        "value": f'{name} = answer["value"]',
        "file": f'{name} = answer["file"]  # name, type, size and its bytes as base64',
    }.get(kind, f"{name} = answer")
    return "\n".join(
        ["import swissarmybench as sab", "", head, call, 'answer["ok"] or print(answer["error"])', keep]
    )


def function(api: str, action: Mapping[str, Any], kind: str) -> str:
    """A script function over the action: its inputs as arguments, its answer by kind; a refusal raised."""
    name = python_name(str(action["name"]))
    taken = [i for i in action.get("inputs") or [] if i.get("in") != "header"]
    taken += [i for i in action.get("body") or []]
    required = [i for i in taken if i.get("required")]
    optional = [i for i in taken if not i.get("required")]
    params = [python_name(str(i["name"])) for i in required] + [
        f"{python_name(str(i['name']))}=None" for i in optional
    ]
    passed = ", ".join(f"{_literal(i['name'])}: {python_name(str(i['name']))}" for i in taken)
    answer_of = {
        "records": 'answer["records"]',
        "record": 'answer["record"]',
        "value": 'answer["value"]',
        "file": 'answer["file"]',
    }.get(kind, "answer")
    return "\n".join(
        [
            "import swissarmybench as sab",
            "",
            "",
            f"def {name}({', '.join(params)}):",
            f'    """{api}: {action["method"]} {action["path"]}, through api_adapter (sab.run)."""',
            f"    answer = sab.run({_literal(api)}, {_literal(action['name'])}, {{{passed}}})",
            '    if not answer["ok"]:',
            '        raise RuntimeError(answer["error"]["error"])',
            f"    return {answer_of}",
            "",
        ]
    )


def allow_text(since: str) -> str:
    """Discover's Allow as its small file's text: the day it was given (same day, same bytes)."""
    return json.dumps({"allowed": True, "since": since}, indent=2, sort_keys=True) + "\n"


def allowed_since(text: str | None) -> str | None:
    """The day Discover was allowed, read from its file (None: not allowed, or a file that does not read)."""
    try:
        found = json.loads(text) if text else None
    except ValueError:
        return None
    if not isinstance(found, dict) or found.get("allowed") is not True:
        return None
    return str(found.get("since") or "") or "an earlier day"


def drift_said(api: str, action: str, words: str) -> str:
    return f"{api} {action}: {words}"
