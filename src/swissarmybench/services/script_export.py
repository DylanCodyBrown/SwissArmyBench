"""The project scaffold's connections.py, made from the connections the project uses (services/scaffold.py;
the rules in domain/script_export.py): each connection, vault and blade as its own code (settings from the
environment, a vault by managed identity), their registry and connection(name); never a saved password's
value. Each connection that leans on this computer is said (`notes`: domain/portability.py).

Export as one Python script or notebook (an exported automation: the route, `workbench_export_script`, the
Workbench's menu entries) went 2027-01-01, data modeling only; the command answers in one sentence.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any, Protocol

from swissarmybench.domain import dataverse, portability, scaffold
from swissarmybench.domain import script_export as rules
from swissarmybench.domain import script_runtime as runtime
from swissarmybench.domain.blades import Blade
from swissarmybench.domain.connections import code_names, connection_kind, opens_in_code
from swissarmybench.domain.script_export import ExportCell, Piece
from swissarmybench.services.workspace import Refused, Workspace


class Blades(Protocol):
    def get(self, name: str) -> Blade: ...

    def all(self) -> list[Blade]: ...

    def saved_secrets(self, blade: Blade) -> dict[str, str]: ...


class ScriptExports:
    def __init__(self, ws: Workspace, blades: Blades) -> None:
        self.ws = ws
        self._blades = blades

    # ===== the connections, vaults and blades =====

    def _piece(self, blade: Blade, everything: list[Blade]) -> tuple[Piece, dict[str, str]]:
        """A blade as the script writes it out, and its saved values (to prove none is written)."""
        saved = self._blades.saved_secrets(blade)
        kind = connection_kind(blade.kind, blade.template)
        if kind == "python":
            secrets = rules.python_sources(blade.name, blade.variables, blade.env_reads)
        else:
            vaults = [(b.name, dict(b.vault_mapping), b.vault_all) for b in everything if b.kind == "vault"]
            vaults = [v for v in vaults if v[0] != blade.name]
            typed = {env: b.name for b in everything if b.kind == "secret" for env in b.env_names}
            secrets = rules.secret_sources(blade.name, blade.secrets, saved, vaults, typed)
        piece = Piece(
            blade.name,
            blade.kind,
            kind,
            blade.code,
            blade.variable or "",
            blade.dialect,
            read=dataverse.READ if dataverse.is_dataverse(blade.dialect) else blade.read_command,
            secrets=tuple(secrets),
            vault_mapping=dict(blade.vault_mapping),
            vault_all=blade.vault_all,
            env_names=tuple(blade.env_names),
        )
        return piece, saved

    def _pieces(self, wanted: list[str]) -> tuple[dict[str, Piece], list[str]]:
        everything = self._blades.all()
        chosen: dict[str, Blade] = {}
        for name in wanted:
            try:
                blade = self._blades.get(name)
            except KeyError:
                continue  # said by the export: not a connection or blade the app has
            chosen[blade.name] = blade
        for blade in everything:  # the vaults and secret blades a password may come from
            if blade.kind in ("vault", "secret"):
                chosen.setdefault(blade.name, blade)
        pieces: dict[str, Piece] = {}
        values: list[str] = []
        for blade in chosen.values():
            piece, saved = self._piece(blade, everything)
            pieces[blade.name] = piece
            values += saved.values()
        return pieces, values

    def local_notes(self, wanted: Iterable[str]) -> list[dict[str, Any]]:
        """Each connection named in `wanted` that will not run on a Function App or a hosted Streamlit
        app, with why (domain/portability.py): its kind, its sign-in, a password saved in this
        computer's keyring and in no vault it reads."""
        everything = self._blades.all()
        vaults = [b for b in everything if b.kind == "vault"]
        found = []
        for name in dict.fromkeys(wanted):
            try:
                blade = self._blades.get(name)
            except KeyError:
                continue
            saved = self._blades.saved_secrets(blade)
            passwords = [
                "keyring"
                for secret in saved
                if not any(v.vault_all or secret in v.vault_mapping for v in vaults)
            ]
            found.append((blade.name, blade.code, blade.template, passwords))
        return portability.export_notes(found)

    def connections_code(self, wanted: list[str]) -> dict[str, Any]:
        """The connections the project scaffold's connections.py holds (services/scaffold.py), each as its
        own code (as a script export writes it: settings from the environment, a vault by managed identity),
        then their registry and connection(name): {text, requirements, variables, notes}. Checked as an
        export is: no saved password's value in it (Refused otherwise)."""
        if not wanted:
            return {
                "text": "",
                "requirements": [],
                "variables": [],
                "settings": [],
                "readers": {},
                "sections": [],
                "notes": [],
            }
        source = "import swissarmybench as sab\n" + "\n".join(
            f"_c{i} = sab.connection({name!r})" for i, name in enumerate(wanted)
        )
        cells = [ExportCell("code", source)]
        names = self._code_names()
        pieces, values = self._pieces(wanted)
        made = rules.plan("connections", "connections.py", cells, pieces, names)
        shared = rules.shared_parts(made)
        # One marked section per connection (and per key vault it reads), in the order asked: the project's
        # connections.py grows and shrinks by them (domain/scaffold.py); names only, never a value.
        sections = [
            scaffold.Section(
                piece.name,
                code,
                tuple(dict.fromkeys(s.variable for s in piece.secrets)),
                "key vault" if piece.kind == "vault" else "connection",
            )
            for piece, code in zip(made.pieces, shared.pieces, strict=True)
        ]
        text = "\n\n".join(
            [
                runtime.IMPORTS,
                'log = logging.getLogger("connections")',
                scaffold.without_values(shared.settings_text),
                shared.helpers,
                scaffold.marked(sections),
                shared.registry,
            ]
        )
        stopped = rules.check(text, values)
        if stopped:
            raise Refused("connections.py was not written: " + "; ".join(dict.fromkeys(stopped)) + ".")
        _, listed = runtime.settings_block(made.settings)
        readers: dict[str, list[str]] = {}
        for section in sections:
            for variable in section.variables:
                readers.setdefault(variable, []).append(f"{section.kind} {section.name}")
        return {
            "text": text,
            "requirements": list(shared.requirements.values()),
            "variables": [str(v.get("variable")) for v in listed],
            "settings": [
                {"variable": str(v.get("variable")), "where": str(v.get("where") or "")} for v in listed
            ],
            "readers": readers,
            "sections": [s.name for s in sections],
            "notes": self.local_notes(wanted),
        }

    def _code_names(self) -> dict[str, str]:
        """Each connection's variable in the Workbench (shop -> Shop), as services/blades.py names them."""
        opened = [b.name for b in self._blades.all() if opens_in_code(connection_kind(b.kind, b.template))]
        return {code: name for name, code in code_names(sorted(opened, key=str.casefold)).items()}
