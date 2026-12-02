"""The composition root: the one place that builds the concrete adapters and hands them to the
service layer (the book's bootstrap script).

`bootstrap()` opens the locked database, starts the worker pool, and builds the stores (datasets,
views, catalogs, blades), the state files (audit log, the model library), the live updates
and the notebook. Each service gets these as its ports; no service or domain file imports an adapter.
The doors (server/app.py and its route modules) are given the services and nothing else.
"""

from __future__ import annotations

import asyncio
import os
import platform
import socket
import sys
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass, fields
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from typing import Any, cast

import duckdb

from swissarmybench import __version__
from swissarmybench import extensions as extension_modules
from swissarmybench.adapters import adapter, api_adapter, blade_run
from swissarmybench.adapters import code_files as code_file_disk
from swissarmybench.adapters import datasets as table_reader
from swissarmybench.adapters import environment as environment_files
from swissarmybench.adapters import export as export_writer
from swissarmybench.adapters import history as history_files
from swissarmybench.adapters import sandbox as sandbox_disk
from swissarmybench.adapters.api_export import ExportFolder
from swissarmybench.adapters.apis import ApiFiles, ApiLibrary, SpecSource
from swissarmybench.adapters.app_registrations import MicrosoftProbe, RegistrationFiles
from swissarmybench.adapters.atomic_files import freeze as freeze_folder
from swissarmybench.adapters.beta_log import BetaFiles, BetaSwitch, CrashWatch
from swissarmybench.adapters.beta_log import listen as listen_for_crashes
from swissarmybench.adapters.blades import BladeStore
from swissarmybench.adapters.call_stats import StatsFiles
from swissarmybench.adapters.catalogs import CatalogStore
from swissarmybench.adapters.claude import ClaudeFiles
from swissarmybench.adapters.codegen import Verifier
from swissarmybench.adapters.collaboration import CollaborationFiles, ProjectObjects, system_name
from swissarmybench.adapters.connection_colours import ColoursFile
from swissarmybench.adapters.database import PriorityWorkers, duckdb_grammar, grammar_later, open_database
from swissarmybench.adapters.datasets import DatasetStore, file_stamp
from swissarmybench.adapters.extensions import FolderExtensions
from swissarmybench.adapters.extensions import built_in as built_in_features
from swissarmybench.adapters.folders import ensure_own as ensure_own_folder
from swissarmybench.adapters.folders import is_folder, make_folder
from swissarmybench.adapters.folders import listing as folder_listing
from swissarmybench.adapters.folders import places as folder_places
from swissarmybench.adapters.found_connections import ConnectionFinder
from swissarmybench.adapters.intellisense import JediWorld, Linters, ProjectModules
from swissarmybench.adapters.library import LibraryFolder
from swissarmybench.adapters.live_updates import LiveUpdates
from swissarmybench.adapters.local_api import LocalApiFiles
from swissarmybench.adapters.pins import PinFiles
from swissarmybench.adapters.presence import PresenceFiles
from swissarmybench.adapters.project_explorer import ExplorerFiles, ExplorerSettings
from swissarmybench.adapters.project_guard import GuardFiles
from swissarmybench.adapters.projects import ProjectFiles
from swissarmybench.adapters.query_history import QueryFiles
from swissarmybench.adapters.sab_files import RecentProjects, SabArchive
from swissarmybench.adapters.scaffold import ScaffoldFiles
from swissarmybench.adapters.script_ide import ScriptCode, python_roots
from swissarmybench.adapters.shared_catalog import CatalogFiles
from swissarmybench.adapters.state_files import (
    AuditLog,
    DashboardFiles,
    JsonFile,
    ModelFiles,
    ThemeFiles,
    info_file_path,
    is_own_file,
)
from swissarmybench.adapters.structure_files import Codecs as StructureCodecs
from swissarmybench.adapters.structure_files import StructureFiles, rows_to_table
from swissarmybench.adapters.team import TeamFiles
from swissarmybench.adapters.team_scan import TeamFinder
from swissarmybench.adapters.tunnels import TunnelFiles
from swissarmybench.adapters.updates import HttpFeed, UpdateSwitchFile, WhatsNewFiles, take_failure_note
from swissarmybench.adapters.variables import (
    ProcessEnvironment,
    VariableFiles,
    VariableKeyring,
    backup_copies,
    publish_api,
)
from swissarmybench.adapters.vault_names import VaultNameFiles
from swissarmybench.adapters.views import ViewEngine
from swissarmybench.adapters.workbench import Documents
from swissarmybench.client import kernel_intel
from swissarmybench.domain import api_patterns as api_pattern_rules
from swissarmybench.domain import api_targets as api_target_rules
from swissarmybench.domain import blade_tables, project_paths
from swissarmybench.domain import connection_slots as slot_rules
from swissarmybench.domain import library as library_rules
from swissarmybench.domain import library_setup as setup_rules
from swissarmybench.domain import local_api as local_api_rules
from swissarmybench.domain import sandbox as sandbox_rules
from swissarmybench.domain import variables as variable_rules
from swissarmybench.domain.grids import GridRegistry
from swissarmybench.domain.project_scope import APP_FOLDER
from swissarmybench.domain.sab_files import APP_GITIGNORE, APP_IGNORE_FILE
from swissarmybench.domain.steps import describe_steps
from swissarmybench.extensions import manifest
from swissarmybench.server import api_runs, api_runtime, blade_runner, dialog_runner, file_manager
from swissarmybench.server.blade_templates import OLD_POWERBI_CATALOGS, TEMPLATES
from swissarmybench.server.claude_finder import Finder as ClaudeFinder
from swissarmybench.server.claude_finder import RecordingStarter, StandinFinder, own_command
from swissarmybench.server.claude_finder import Starter as ClaudeStarter
from swissarmybench.server.desktop import SystemShell, qt_version
from swissarmybench.server.environments import ProjectLibraries, install, make_venv
from swissarmybench.server.kernels import Launcher
from swissarmybench.server.lifecycle import process_alive as lifecycle_process_alive
from swissarmybench.server.script_check import lint as script_lint
from swissarmybench.server.text_process import run_text
from swissarmybench.server.tunnels import DevTunnelProgram
from swissarmybench.server.updater import Helper as UpdateHelper
from swissarmybench.services import explorer as explorer_providers
from swissarmybench.services.actions import Actions
from swissarmybench.services.agent import AgentService, Approvals, ExportTickets
from swissarmybench.services.analysis import Analysis
from swissarmybench.services.analyze import Analyze
from swissarmybench.services.annotations import Annotations
from swissarmybench.services.api_explorer import Explorer as ApiExplorer
from swissarmybench.services.api_export import ApiExport
from swissarmybench.services.apis import Apis
from swissarmybench.services.app_registrations import AppRegistrations
from swissarmybench.services.background import keep
from swissarmybench.services.beta_log import BetaLog
from swissarmybench.services.blade_runs import BladeRuns
from swissarmybench.services.blades import BladeService
from swissarmybench.services.call_stats import CallStats
from swissarmybench.services.catalog_loading import CatalogLoading
from swissarmybench.services.catalogs import CatalogService
from swissarmybench.services.changes import ChangeLog
from swissarmybench.services.charts import Cards
from swissarmybench.services.claude import Claude
from swissarmybench.services.code_files import CodeFiles
from swissarmybench.services.codegen import CodeService
from swissarmybench.services.collaboration import Collaboration
from swissarmybench.services.connection_colours import ConnectionColours
from swissarmybench.services.connection_slots import ConnectionSlots
from swissarmybench.services.connection_swap import ConnectionSwap
from swissarmybench.services.connection_tables import ConnectionTables as ConnectionTablesService
from swissarmybench.services.connection_usage import ConnectionUsage, documents_to_search
from swissarmybench.services.connections import ConnectionService
from swissarmybench.services.context_md import ContextMd, catalog_of
from swissarmybench.services.data_export import DataExport
from swissarmybench.services.datasets import ConnectionTables, DatasetService
from swissarmybench.services.debugger import Debugger, DebugKernel
from swissarmybench.services.desktop import Desktop
from swissarmybench.services.environment import Environment, sources_from
from swissarmybench.services.explorer import BrowseSources, Explorer
from swissarmybench.services.export import Exports
from swissarmybench.services.extensions import Extensions
from swissarmybench.services.file_dialogs import FileDialogs, picker_places
from swissarmybench.services.file_watch import FileWatch
from swissarmybench.services.folders import Folders
from swissarmybench.services.found_connections import FoundConnections
from swissarmybench.services.grids import GridService
from swissarmybench.services.grids import view_rows as grid_view_rows
from swissarmybench.services.history import History, HistoryAlias
from swissarmybench.services.hooks import Hooks, Seams
from swissarmybench.services.inbox import Inbox
from swissarmybench.services.intellisense import Intellisense
from swissarmybench.services.library import Library
from swissarmybench.services.library_setup import LibrarySetup, SharedProjects
from swissarmybench.services.lifecycle import Lifecycle
from swissarmybench.services.lineage import Lineage
from swissarmybench.services.local_api import LocalApi
from swissarmybench.services.modes import Modes
from swissarmybench.services.navigation import Navigation
from swissarmybench.services.pins import Pins
from swissarmybench.services.presence import Presence
from swissarmybench.services.processes import ProcessRegistry, Sessions
from swissarmybench.services.profile import Profiles
from swissarmybench.services.project_explorer import ProjectExplorer
from swissarmybench.services.project_guard import ProjectGuard
from swissarmybench.services.project_outline import CardPortability, ProjectOutline, saved_dashboards
from swissarmybench.services.project_python import NeedSources, ProjectInstalls, ProjectPython
from swissarmybench.services.project_scope import ProjectScope, ProjectUse, UseSources
from swissarmybench.services.projects import Projects
from swissarmybench.services.query_history import QueryHistory
from swissarmybench.services.regression import Regression
from swissarmybench.services.relationship_scope import ProjectTables
from swissarmybench.services.relationships import Compares, Finder, KeyFinder, Models
from swissarmybench.services.sab_projects import SabProjects, save_before_stop
from swissarmybench.services.sandbox import Sandbox, SandboxAlias
from swissarmybench.services.sandbox_sources import AppSources
from swissarmybench.services.scaffold import Scaffold
from swissarmybench.services.scaffold import Sources as ScaffoldSources
from swissarmybench.services.screen import Screens
from swissarmybench.services.script_export import ScriptExports
from swissarmybench.services.script_ide import ScriptIde
from swissarmybench.services.script_runs import ScriptRuns
from swissarmybench.services.session_log import Heard, SessionLog
from swissarmybench.services.shared_catalog import Here, SharedCatalog, connections_here
from swissarmybench.services.sharing import Sharing
from swissarmybench.services.snapshots import Snapshots
from swissarmybench.services.sql import SqlBox
from swissarmybench.services.sql_files import SqlFiles
from swissarmybench.services.structures import Structures
from swissarmybench.services.table_cells import TableCells
from swissarmybench.services.team import Team
from swissarmybench.services.tieout import TieOut
from swissarmybench.services.timeseries import TimeSeries
from swissarmybench.services.updates import Updates, what_is_open
from swissarmybench.services.variables import Variables
from swissarmybench.services.vault_names import KeptVaultNames, VaultNamesAtStart
from swissarmybench.services.workbench import Workbench
from swissarmybench.services.workbench_window import WorkbenchWindow
from swissarmybench.services.workspace import Addresses, Workspace
from swissarmybench.settings import Settings


@dataclass
class Services:
    """What the doors are given: the use cases, one service per feature, and the three adapters the
    entry point drives itself (the sockets of the live updates, the worker pool it closes and the
    sessions' registry it prunes)."""

    settings: Settings
    ws: Workspace
    datasets: DatasetService
    file_watch: FileWatch
    code_files: CodeFiles
    grids: GridService
    profiles: Profiles
    analysis: Analysis
    analyze: Analyze
    regression: Regression
    timeseries: TimeSeries
    sql: SqlBox
    sql_files: SqlFiles
    query_history: QueryHistory
    exports: Exports
    codes: CodeService
    cards: Cards
    agent: AgentService
    inbox: Inbox
    sessions: Sessions
    catalogs: CatalogService
    blades: BladeService
    connections: ConnectionService
    found_connections: FoundConnections
    connection_usage: ConnectionUsage
    connection_slots: ConnectionSlots
    call_stats: CallStats
    changes: ChangeLog
    collaboration: Collaboration
    annotations: Annotations
    history: History
    pins: Pins
    presence: Presence
    project_guard: ProjectGuard
    apis: Apis
    structures: Structures
    api_explorer: ApiExplorer
    actions: Actions
    catalog_loading: CatalogLoading
    vault_names_at_start: VaultNamesAtStart
    connection_tables: ConnectionTablesService
    folders: Folders
    file_dialogs: FileDialogs
    workbench: Workbench
    models: Models
    project_tables: ProjectTables
    finder: Finder
    keys: KeyFinder
    compares: Compares
    tie_out: TieOut
    snapshots: Snapshots
    screen: Screens
    workbench_window: WorkbenchWindow
    intellisense: Intellisense
    script_ide: ScriptIde
    debugger: Debugger
    table_cells: TableCells
    lineage: Lineage
    projects: Projects
    sab_projects: SabProjects
    project_explorer: ProjectExplorer
    project_scope: ProjectScope
    project_use: ProjectUse
    project_outline: ProjectOutline
    script_exports: ScriptExports
    session_log: SessionLog
    variables: Variables
    environment: Environment
    project_python: ProjectPython
    explorer: Explorer
    connection_swap: ConnectionSwap
    navigation: Navigation
    connection_colours: ConnectionColours
    library: Library
    library_setup: LibrarySetup
    team: Team
    sharing: Sharing
    sandbox: Sandbox
    local_api: LocalApi
    api_export: ApiExport
    scaffold: Scaffold
    shared_catalog: SharedCatalog
    app_registrations: AppRegistrations
    script_runs: ScriptRuns
    beta: BetaLog
    updates: Updates
    extensions: Extensions
    lifecycle: Lifecycle
    desktop: Desktop
    claude: Claude
    context_md: ContextMd
    live: LiveUpdates
    workers: PriorityWorkers
    # The project modes and the extensions that are on (extensions.py): their routes beside the base's.
    modes: Modes
    switched_on: list[Any]  # the extensions' own modules, each one switched on here
    # What an extension builds its own services from: the Workbench's documents, files, the writer, events.
    hooks: Hooks
    data_export: DataExport
    documents: Any
    project_files: Any
    export_writer: Any
    process_event: Callable[..., None]
    # What the base offers the extensions, typed (services/hooks.py Seams), and each extension's own services
    # by its id (its routes() puts them there: never an attribute of the base's own).
    seams: Seams
    extension: dict[str, Any]


def usage_documents(b: Built) -> list[str]:
    """The documents a connection's references are looked for in (services/connection_usage.py's rule)."""
    folder = (b.sab_projects.state().get("project") or {}).get("folder")
    return documents_to_search(
        b.hooks.documents(), folder, b.project_files, b.documents.recent, os.path.realpath
    )


def _scaffold_of(project_type: str) -> Any:
    """The scaffold of the extension whose mode is this project type (None: none is on here)."""
    for module in extension_modules.enabled():
        if (extension_modules.manifest(module).MODE or {}).get("type") == project_type:
            return getattr(module, "scaffold", None)
    return None


# ===== bootstrap's parts, by area (each built once, in bootstrap's order) =====


def _blade_store(settings: Settings, library_folder: LibraryFolder, on_extensions: list[Any]) -> BladeStore:
    """The saved blades: the library's files, the blade folders, the built-in and the extensions' starters."""
    state_dir = settings.state_dir
    return BladeStore(
        library_folder.root,
        made=library_folder.ensure,
        folders_file=state_dir / "blade_folders.json",
        pins_file=state_dir / "blade_pins.json",
        # The built-in starter pack ships inside the package, so each version brings its own.
        starters=Path(__file__).resolve().parent / "starters",
        # Each extension that is on: its own starters (its module's STARTERS folder).
        more_starters=lambda: [Path(s) for m in on_extensions if (s := manifest(m).STARTERS)],
        # A connection's tables are always listed: one saved with no listing query gets its starter's.
        listing=lambda b: blade_tables.listing_kept(b, TEMPLATES, OLD_POWERBI_CATALOGS),
    )


def _workspace(
    settings: Settings, port: int, token: str, store: DatasetStore, connection: Any, live: LiveUpdates,
    workers: PriorityWorkers, session_log: SessionLog, state_file: Callable[[str], Path | None],
    changes: ChangeLog,
) -> Workspace:  # fmt: skip
    """The workspace: the ports every use case shares."""
    return Workspace(
        settings=settings,
        addresses=Addresses(port, token),
        store=store,
        # Derived view tables may use a quarter of the data budget; they are evicted freely.
        views=ViewEngine(connection, settings.max_total_bytes // 4),
        grids=GridRegistry(settings.max_grids),
        live=live,
        workers=workers,
        # The audit log, heard by the Session page's log (this session's entries, each naming its object).
        # and by the change log: each change a service raises on its entry (Plans/changes.plan.md).
        audit=Heard(AuditLog(state_file("audit.log")), session_log, changes),
        grammar=grammar_later(),  # read from DuckDB on the first query, not at start
        interrupted=duckdb.InterruptException,
        engine_error=duckdb.Error,
    )


def _beta_log(
    ws: Workspace,
    settings: Settings,
    store: DatasetStore,
    token: str,
    state_file: Callable[[str], Path | None],
) -> BetaLog:
    """The beta log (services/beta_log.py), redacted; written only where the audit log is."""
    return BetaLog(
        ws,
        BetaFiles(state_file("logs"), settings.beta_log_bytes, settings.beta_log_days),
        BetaSwitch(state_file("beta.json")),
        variable=os.environ.get("SWISSARMYBENCH_BETA", ""),
        facts={
            "version": __version__,
            "os": f"{platform.system()} {platform.release()}",
            "python": platform.python_version(),
        },
        home=str(Path.home()),
        names=lambda: {
            "table": [info.name for info in store.all()],
            "column": [c.name for info in store.all() for c in info.columns],
        },
        # Never in a message: the server's token, and any environment variable's value.
        secrets=lambda: (token, *(v for v in os.environ.values() if len(v) >= 8)),
        listen=listen_for_crashes,
        now=time.time,
        crashes=CrashWatch(state_file("logs"), "server", lifecycle_process_alive),  # a crash before this run
    )


# ----- the app's own life: extensions, the Team box, sharing, updates (bootstrap's order) -----


def _extensions(ws: Workspace, live: LiveUpdates, approvals: Approvals, install_packages: Any) -> Extensions:
    """The Extensions page: the library's folder extensions, read live (FolderExtensions): their packages go
    into the app's own Python (the blades' install), their folders to the system's trash on Remove, shown in
    its file manager on Show its folder. The built-in features are told to it as their modules say them."""
    return Extensions(
        current=__version__,
        built_in=built_in_features(),
        approvals=approvals,
        audit=ws.audit,
        live=live,
        folders=FolderExtensions(file_manager.trash, file_manager.show),
        install_packages=install_packages,
    )


def _team(b: Built, file_manager: Any) -> Team:
    """Settings' Team box: a team folder on a share (team.json: the folder joined, what was before); Find team
    folders walks drives, shares and synced folders (SWISSARMYBENCH_FIND_HOME, _SYSTEM: tests)."""
    finder = TeamFinder(
        home=b.settings.find_home, system=b.settings.find_system, dialogs=b.state_file("dialogs.json"),
        projects=lambda: [r["path"] for r in b.recent_projects.all()], known=lambda: b.team.known_folders(),
    )  # fmt: skip
    return Team(
        b.ws, b.library, b.project_explorer, b.library_setup, JsonFile(b.state_file("team.json")),
        TeamFiles(file_manager.show), str(b.state_dir), b.approvals, finder=finder,
        me=lambda: b.collaboration.me().name if b.has("collaboration") else "",
    )  # fmt: skip


def _sharing(ws: Workspace, hooks: Hooks, approvals: Approvals, state_dir: Path, port: int) -> Sharing:
    """Share a running app with your organization (Microsoft Dev Tunnels; the third way data leaves this
    computer, on the user's click): devtunnel in the state folder's devtunnel/, got on the first share."""
    sharing = Sharing(
        ws,
        DevTunnelProgram(TunnelFiles(state_dir / "devtunnel")),
        lambda: hooks.share_targets,
        approvals,
        port,
    )
    hooks.sharing = sharing
    return sharing


def _updates(
    ws: Workspace, live: LiveUpdates, settings: Settings, update_helper: UpdateHelper,
    approvals: Approvals, open_work: Any, failure_note: Path | None, state_file: Callable[[str], Path | None],
    on_shutdown: Callable[[], None] | None,
) -> Updates:  # fmt: skip
    """The update check (the one request that leaves the computer, the owner's call) and Update to X."""
    return Updates(
        current=__version__,
        feeds=settings.update_feeds,
        feed=HttpFeed(),
        switch=UpdateSwitchFile(state_file("update.json")),
        helper=update_helper,
        open_work=open_work,
        approvals=approvals,
        audit=ws.audit,
        live=live,
        stop=on_shutdown or (lambda: None),
        failed=take_failure_note(failure_note),
        whats_new=WhatsNewFiles(state_file("whats_new.json")),
    )


# ----- what context.md reads of the connections -----


def _inside(path: str | None, folder: str) -> bool:
    """Whether a path is inside a project folder (domain/project_paths.py's one rule; links resolved)."""
    return bool(path and folder) and project_paths.inside(str(path), folder, os.path.realpath)


def _explorer(
    ws: Workspace,
    datasets: DatasetService,
    connections: ConnectionService,
    connection_tables: Any,
    catalogs: Any,
    catalog_loading: Any,
    shared_catalog: Any,
    variables: Any,
    blades: Any,
    structures: Any,
) -> Explorer:
    """The Data Explorer: one search over the connections and their catalogs, the open tables, the
    variables and the blades, Structures' documents and paths, APIs' web calls that return a table.
    The Catalog page browses the same sources: each connection's tree (never loaded by a look: Load does)."""
    store = ws.store
    explorer = Explorer(
        ws,
        BrowseSources(
            lambda: connections.listing()["connections"],
            lambda name: connection_tables.tree(name, load=False),
            connection_tables.describe,
        ),
    )
    explorer.register(
        "connections",
        explorer_providers.connections_provider(
            lambda: connections.listing()["connections"], catalogs, catalog_loading.state
        ),
    )
    p = explorer_providers
    explorer.register("grids", p.grids_provider(p.open_tables_of(store.all, ws.grids, datasets.origins.get)))
    shared = p.shared_catalog_provider(
        lambda: list(shared_catalog.tables()), catalogs.loaded_names, shared_catalog.here_names
    )
    explorer.register("shared", shared)
    explorer.register("variables", p.variables_provider(lambda: variables.listing()["variables"]))
    explorer.register("blades", p.blades_provider(lambda: blades.listing()["blades"]))
    explorer.register(
        "structures", p.structures_provider(structures.listing, lambda sid: structures.node(sid))
    )
    explorer.register("apis", p.apis_provider(lambda: blades.listing()["blades"]))
    return explorer


def _app_registrations(
    ws: Workspace,
    connections: ConnectionService,
    blade_store: BladeStore,
    library_folder: LibraryFolder,
    variables: Any,
    tables_of: Callable[[str], Any],
    query_hints: Callable[[], dict[str, str]],
) -> AppRegistrations:
    """The library's app registrations, each one's users being the connections that read its variables; a
    connection's tables from its loaded catalog (Azure SQL's SELECT TOP 0 on them)."""
    return AppRegistrations(
        ws,
        RegistrationFiles(lambda: library_folder.root, library_folder.ensure),
        MicrosoftProbe(),
        variables.values,
        lambda: connections.listing()["connections"],
        blade_store.get,
        tables_of=tables_of,
        query_hints=query_hints,
    )


def _variables_once(state_dir: Path, library: Any, variables: Any) -> None:
    """Once (12.7: a password field holds ${NAME}): each connection's own saved password becomes a keyring
    variable, its connection's file backed up first; then what saved text now reads a variable (once)."""
    today = datetime.now(UTC).date().isoformat()
    passwords_moved = JsonFile(state_dir / "variables_moved.json")  # once: the first start with 12.7
    if passwords_moved.read() is None:
        library.notice(
            "computer",
            variables.migrate_passwords(backup_copies(state_dir / "backup" / f"before-variables-{today}")),
        )
        passwords_moved.write({"moved": today})
    refs_seen = JsonFile(state_dir / "variable_refs.json")
    holding = variables.holding() if refs_seen.read() is None else []
    if holding:  # said once; nothing found writes nothing
        library.notice("computer", variable_rules.holding_words(holding))
        refs_seen.write({"listed": today})


class Built:
    """What bootstrap() has built so far (adapter phase 5, 2026-11-22: the smallest typed record that works).
    Each area's part below reads what it needs from it and adds what it makes, in bootstrap's order; a
    closure reads a later one when it runs (a service made after it: the sandbox, the variables, the
    structures), as the closures inside bootstrap() did. The doors get Services, made from it at the end."""

    # ----- given -----
    port: int
    token: str
    settings: Settings
    on_shutdown: Callable[[], None] | None
    # Does this server write state files (the tests' do not)? Read through state_file() and library_files().
    persist: bool
    state_dir: Path
    export_dir: Path
    on_extensions: list[Any]
    # ----- the adapters, the workspace, the beta log -----
    connection: Any
    workers: PriorityWorkers
    store: DatasetStore
    live: LiveUpdates
    library_folder: LibraryFolder
    kept_vault_names: KeptVaultNames
    blade_store: BladeStore
    verifier: Verifier
    session_log: SessionLog
    ws: Workspace
    beta: BetaLog
    # ----- a connection's runs (each through its slots) -----
    process_event: Callable[..., None]
    blade_runs: BladeRuns
    # ----- the services, in the order they are made -----
    processes: ProcessRegistry
    tickets: ExportTickets
    approvals: Approvals
    connection_slots: ConnectionSlots
    call_stats: CallStats
    changes: ChangeLog
    query_history: QueryHistory
    datasets: DatasetService
    file_watch: FileWatch
    catalogs: CatalogService
    blades: BladeService
    catalog_loading: CatalogLoading
    vault_names_at_start: VaultNamesAtStart
    compares: Compares
    models: Models
    documents: Documents
    script_runs: ScriptRuns
    table_cells: TableCells
    project_files: ProjectFiles
    hooks: Hooks
    data_export: DataExport
    workbench: Workbench
    connection_colours: ConnectionColours
    connections: ConnectionService
    connection_usage: ConnectionUsage
    api_library: ApiLibrary
    apis: Apis
    workbench_window: WorkbenchWindow
    dashboards: DashboardFiles
    cards: Cards
    projects: Projects
    archive: SabArchive
    library: Library
    recent_projects: RecentProjects
    sab_projects: SabProjects
    project_explorer: ProjectExplorer
    structures: Structures
    api_explorer: ApiExplorer
    connection_tables: ConnectionTablesService
    connection_swap: ConnectionSwap
    project_use: ProjectUse
    project_documents: Callable[[], tuple[set[str], list[tuple[str, str]]] | None]
    project_tables: ProjectTables
    connections_here: Callable[[], list[Here]]
    shared_catalog: SharedCatalog
    code_files: CodeFiles
    project_scope: ProjectScope
    variables: Variables
    found_connections: FoundConnections
    app_registrations: AppRegistrations
    shared_projects: SharedProjects
    library_setup: LibrarySetup
    explorer: Explorer
    sandbox: Sandbox
    sandbox_alias: SandboxAlias
    api_targets: api_target_rules.Registry
    local_api: LocalApi
    sessions: Sessions
    environment: Environment
    project_python: ProjectPython
    actions: Actions
    update_helper: UpdateHelper
    extensions: Extensions
    team: Team
    collaboration: Collaboration
    annotations: Annotations
    history: History
    pins: Pins
    presence: Presence
    project_guard: ProjectGuard
    sharing: Sharing
    updates: Updates
    claude_files: ClaudeFiles
    agent: AgentService
    intellisense: Intellisense
    script_ide: ScriptIde
    context_md: ContextMd
    claude: Claude
    modes: Modes
    project_outline: ProjectOutline
    file_dialogs: FileDialogs
    lifecycle: Lifecycle
    grids: GridService
    analysis: Analysis
    keys: KeyFinder
    tie_out: TieOut
    script_exports: ScriptExports
    api_export: ApiExport
    scaffold: Scaffold
    # ----- what only the doors use (_doors) -----
    profiles: Profiles
    analyze: Analyze
    regression: Regression
    timeseries: TimeSeries
    sql: SqlBox
    sql_files: SqlFiles
    exports: Exports
    codes: CodeService
    inbox: Inbox
    folders: Folders
    finder: Finder
    snapshots: Snapshots
    screen: Screens
    debugger: Debugger
    switched_on: list[Any]
    export_writer: Any
    navigation: Navigation
    desktop: Desktop
    lineage: Lineage
    seams: Seams
    extension: dict[str, Any]

    def state_file(self, name: str) -> Path | None:
        """A state file's path in the state folder, or None when this server writes no state files."""
        return self.state_dir / name if self.persist else None

    def library_files(self) -> Callable[[], Path] | None:
        """The library folder's root as its stores read it, or None when this server writes no state files."""
        library_folder = self.library_folder
        return (lambda: library_folder.root) if self.persist else None

    def has(self, name: str) -> bool:
        """Whether that part is built yet (a closure made before it asks, as the ready lists did)."""
        return name in vars(self)


def bootstrap(
    port: int,
    token: str,
    settings: Settings | None = None,
    on_shutdown: Callable[[], None] | None = None,
    audit_log: bool = True,
) -> Services:
    """Build everything for a server listening on 127.0.0.1:`port` that accepts `token`: the adapters, the
    workspace, then each area's services, in this order (each part reads what it needs from what is built)."""
    b = Built()
    # audit_log=False (the tests' servers): no state file is written at all, the audit log among them.
    b.port, b.token, b.on_shutdown, b.persist = port, token, on_shutdown, audit_log
    b.settings = settings or Settings()
    b.state_dir, b.export_dir = b.settings.state_dir, b.settings.export_dir
    # The library's folder extensions (its extensions/<id>/) are this server's library's: pointed at it first.
    extension_modules.use_library(LibraryFolder(b.settings.library_dir, b.state_file("library.json")).root)
    b.on_extensions = extension_modules.enabled()
    for part in (
        _adapters,
        _connection_runs,
        _workspace_and_beta,
        _data,
        _models_and_cells,
        _workbench_part,
        _variables_part,
        _connections,
        _projects,
        _structures_and_apis,
        _shared_catalog_part,
        _found_and_setup,
        _setup_and_explorer,
        _sandbox_part,
        _app_life,
        _editors_and_claude,
        _outline_dialogs_and_life,
        _exports,
        _doors,
    ):
        part(b)
    _check_wired(b)
    return _services(b)


# What a part sets on a service once a later one is built: only true cycles (each names its cycle; what had
# none is its service's constructor argument). Each is checked at the end of bootstrap(), so a part moved
# before what it needs fails at start, not on a click.
LATE_BOUND = (
    "hooks.sharing",  # Hooks <-> Sharing: Sharing reads the hooks' share targets, a target's stop tells it
    "datasets.changed_on_disk",  # DatasetService <-> FileWatch: the watch reads the tables' origins
    "datasets.not_now",  # the same cycle
    "datasets.origins.document_of",  # DatasetService -> Workbench -> BladeService (Open as grid) -> it
    "datasets.connection_sql",  # DatasetService -> ConnectionTables -> ConnectionService (open) -> it
    "datasets.variables",  # DatasetService -> Variables -> BladeService (a vault's save) -> it
    "blades.lint",  # BladeService <-> Intellisense: the lint names the blades, the blade IDE asks the lint
    "sab_projects.shared_folder",  # SabProjects <-> ProjectExplorer: the Explorer opens and lists projects
    "structures.rerun",  # Structures <-> ApiExplorer: an API's answer opens in Structures, Run again asks it
    "library.catalog_info",  # Library -> SharedCatalog -> ProjectUse -> SabProjects (adopt) -> Library
    "kept_vault_names.defined",  # KeptVaultNames -> Variables -> BladeService (kept names) -> it
    "workbench.project",  # Workbench <-> ProjectPython: the session's Python; the project's session ended
    "workbench.moved_environment",  # the same cycle
    "connection_colours.fixed",  # ConnectionColours -> Sandbox -> ConnectionService (a new colour) -> it
    "local_api.learned",  # LocalApi <-> Actions: Try it's form from the shape Actions learned of its calls
)


def _check_wired(b: Any) -> None:
    """Every part built what it names (each Built field set), and every late-bound attribute set by its part:
    not None, and not the stand-in a service's own constructor gave it (a lambda made in its __init__)."""
    problems = [f"{name} was not built" for name in Built.__annotations__ if name not in vars(b)]
    problems += [
        f"Services' {f.name} is not Built's" for f in fields(Services) if f.name not in Built.__annotations__
    ]
    for path in LATE_BOUND:
        owner: Any = b
        try:
            for part in path.split("."):
                owner = getattr(owner, part)
        except AttributeError:
            problems.append(f"{path} is not there")
            continue
        if owner is None or "__init__.<locals>" in str(getattr(owner, "__qualname__", "")):
            problems.append(f"{path} was not set")
    if problems:
        raise RuntimeError("bootstrap's parts are out of order: " + "; ".join(problems) + ".")


# ----- the adapters: DuckDB, the dataset store, the live updates, the library's files -----


def _adapters(b: Built) -> None:
    settings = b.settings
    b.connection = open_database(settings.duckdb_memory_limit)
    b.workers = PriorityWorkers(settings.worker_threads)
    b.store = DatasetStore(
        b.connection, settings.max_dataset_bytes, settings.max_total_bytes, settings.max_datasets
    )
    b.live = LiveUpdates()
    # The library (Plans/library.plan.md): connections, APIs, vaults, blades, sets, variables, colours in one
    # folder made to be a Git repository; Settings points it elsewhere (library.json). README.md on first use.
    b.library_folder = LibraryFolder(settings.library_dir, b.state_file("library.json"))
    library_folder = b.library_folder
    # A key vault's secret names as last read here (the library's local/vault-names/: names only, never a
    # value): a vault that loads every secret gives its variables from the first second after a start.
    b.blade_store = _blade_store(settings, library_folder, b.on_extensions)
    b.kept_vault_names = KeptVaultNames(
        VaultNameFiles(b.library_files(), library_folder.ensure),
        lambda: datetime.now(UTC).isoformat(timespec="seconds"),
        vaults=b.blade_store.all,
    )
    b.verifier = Verifier(settings.duckdb_memory_limit)


# ----- a connection's runs: a blade's child process, through the connection's slots, counted -----


def _connection_runs(b: Built) -> None:
    """A blade's runs (services/blade_runs.py): each in a child process (server/blade_runner.py), a
    connection's through its slots and counted; the vaults read for a kernel and a scheduled script."""
    settings, blade_store = b.settings, b.blade_store

    def process_event(kind: str, *event: Any) -> None:
        b.beta.process(kind, *event)

    b.process_event = process_event
    b.blade_runs = BladeRuns(
        blade_store,
        b.kept_vault_names,
        payload=partial(blade_runner.payload, blade_store),
        load_payload=partial(blade_runner.load_payload, blade_store),
        run=blade_runner.run,
        run_streaming=blade_runner.run_streaming,
        failed=blade_runner.RefreshError,
        gate=lambda *a: b.connection_slots.run_blade(*a),  # built later: read when a run starts
        record=lambda *a, **k: b.connection_usage.record(*a, **k),
        keep_names=lambda vault, names: b.blades.keep_names(vault, names),
        report=process_event,
        run_file=lambda name: os.path.join(tempfile.gettempdir(), "swissarmybench-blades", name),
        blade_seconds=settings.blade_timeout_seconds,
        vault_seconds=settings.vault_timeout_seconds,
        install_missing=blade_runner.install_missing,
        start_warm=blade_runner.Warm.started,  # a connection's catalog a piece at a time, signed in once
    )


def _workspace_and_beta(b: Built) -> None:
    """The workspace (the ports every use case shares) and the beta log (errors, slow requests, processes,
    page errors and notes, redacted; written only where the audit log is; beta mode on or off is beta.json,
    SWISSARMYBENCH_BETA wins; read each time: the Variables page's values join the environment as added)."""
    b.session_log = SessionLog(b.live, JsonFile(b.state_file("follow.json")))

    # Every call's statistics (Plans/stats.plan.md): the slots' finished calls, the adapter's and the API
    # adapter's facts in this process; the running figures in the open project's .sab/stats.json. No value.
    def project() -> str | None:
        return b.sab_projects.current.folder if b.has("sab_projects") and b.sab_projects.current else None

    def stamp() -> str:
        return datetime.now(UTC).isoformat(timespec="seconds")

    b.call_stats = CallStats(StatsFiles(), project, stamp)
    # The change log (Plans/changes.plan.md): each change raised on an audit entry, to the project's history.
    b.changes = ChangeLog(project, stamp)
    b.ws = _workspace(
        b.settings, b.port, b.token, b.store, b.connection, b.live, b.workers, b.session_log, b.state_file,
        b.changes,
    )  # fmt: skip
    b.beta = _beta_log(b.ws, b.settings, b.store, b.token, b.state_file)
    # Every query run (services/query_history.py): the open project's .sab/queries/, else memory.
    b.ws.history = b.query_history = QueryHistory(QueryFiles(), project, b.live)


# ----- the data: the open tables, the catalogs, the blades -----


def _data(b: Built) -> None:
    ws, settings, state_dir, blade_store = b.ws, b.settings, b.state_dir, b.blade_store
    b.processes = ProcessRegistry()  # the Python sessions offering tables to the Open list
    b.tickets = ExportTickets()  # the agent exports the user approved, not yet written
    # The user's Allow the agent's requests wait on (the page's approval prompt), for every use case.
    b.approvals = Approvals(b.live)
    adapter.observe(b.call_stats.adapter)
    api_adapter.observe(b.call_stats.api_observed)
    b.datasets = datasets = DatasetService(
        ws,
        table_reader,
        b.processes,
        own_file=lambda path: is_own_file(path, state_dir, b.export_dir),
        on_shutdown=b.on_shutdown or (lambda: None),
    )
    # A table read from a file is watched: changed on disk, the page says so (Reload, Not now).
    b.file_watch = FileWatch(ws, datasets.origins.get, file_stamp, settings.file_watch_seconds)
    datasets.changed_on_disk = b.file_watch.changed
    datasets.not_now = b.file_watch.not_now
    store = CatalogStore(b.connection, settings.max_catalogs, settings.max_catalog_rows)
    b.catalogs = CatalogService(ws, store, table_reader, PriorityWorkers(1))  # the catalogs' own lane
    b.blades = blades = BladeService(
        ws,
        blade_store,
        b.catalogs,
        TEMPLATES,
        blade_run.needed,
        b.blade_runs.run_blade,
        blade_runner.install_packages,
        python=sys.executable,
        environ=os.environ,
        reveal=lambda path: file_manager.reveal(path),  # Show its file (looked up when clicked)
        kept_names=b.kept_vault_names,
        stream_blade=b.blade_runs.stream_blade,
        # The blade IDE's Open as grid: a run's table in a tab of its own.
        open_table=lambda name, table, who: datasets.store_table(
            datasets.free_name(name), table, "blade", True, who
        ),
    )
    runs, known = b.blade_runs, lambda name: b.shared_catalog.known_rows(name)  # the library's, first
    b.catalog_loading = CatalogLoading(
        ws, blades, b.catalogs, b.live.windows, runs.catalog_piece, known, runs.forget_warm
    )
    # A vault that loads every secret: its names read again once the first window is open (kept meanwhile).
    b.vault_names_at_start = VaultNamesAtStart(
        blades,
        b.kept_vault_names,
        b.live.broadcast,
        settings.auto_read_vaults,
        settings.catalogs_at_once,
        b.live.windows,
    )


def _models_and_cells(b: Built) -> None:
    """Relationships, a script's run settings, every table's read-only cell, what extensions hand back."""
    ws, state_dir, library_folder, blade_store = b.ws, b.state_dir, b.library_folder, b.blade_store
    # Relationship sets come from the blade folders (one team folder carries blades and sets alike).
    b.compares = Compares(ws)
    b.models = Models(
        ws,
        ModelFiles(
            state_dir,
            shared=lambda: [f["path"] for f in blade_store.folders() if f["exists"]],
            library=lambda: library_folder.root,
            made=library_folder.ensure,
        ),
        b.approvals,
    )
    b.datasets.renamed.append(b.models.rename_table)
    b.documents = Documents(state_dir / "recent.json", b.settings.workbench_dir)
    b.script_runs = ScriptRuns(
        ws,
        JsonFile(b.state_file("run_settings.json")),
        b.documents,
        secrets_of=b.blade_runs.secrets_of,
        files_of=b.blade_runs.files_of,
    )
    b.table_cells = TableCells(
        ws,
        b.datasets.origins,
        table_reader.query_to_arrow_stream,  # type: ignore[arg-type]
        table_reader.planned_arrow_stream,  # type: ignore[arg-type]
    )
    b.project_files = ProjectFiles()
    # What the extensions hand back once built (services/hooks.py): documents, a canvas, what stops with what.
    b.hooks = hooks = Hooks()
    b.data_export = DataExport(
        b.project_files,
        b.table_cells.arrange,
        lambda path: hooks.held(path),
        lambda folder: b.project_scope.edited_in(folder),  # data.py edited by hand: kept (Scripts IDE)
    )


def _workbench_part(b: Built) -> None:
    """The Workbench and its kernels: each kernel's queries through its connection's slots."""
    b.workbench = workbench = Workbench(
        b.ws,
        b.documents,
        Launcher(report=lambda *e: b.process_event("kernel", *e)),
        os.environ,
        now=time.time,
        folder_of=lambda path: str(Path(path).expanduser().parent),
        secret_names=b.blades.environment_names,
        vault_environment=b.blade_runs.vault_environment,
        hooks=b.hooks,
        library_item=b.blades.library_item,  # a recent card's library connection or vault: Remove
    )

    # How many queries run at once on each connection, the agent's share and the line (the owner,
    # 2026-11-21): the one gate run_blade passes through; a kernel's slot is leased by its routes, counted
    # as its caller's (the user's or the agent's cell) and interrupted by Cancel.
    blade_store = b.blade_store
    b.connection_slots = slots = ConnectionSlots(
        b.live,
        b.ws.audit,
        limits_of=lambda name: slot_rules.limits_of_header(blade_store.get(name).queries),
        save_limits=lambda name, header: blade_store.set_header(name, {"queries": header}).name,
        approvals=b.approvals,
        on_finished=b.call_stats.finished,
        kernels=workbench,
    )

    async def kernel_ended(kernel: str) -> None:
        slots.kernel_stopped(kernel)  # its slots go back at once

    b.datasets.origins.document_of = workbench.document_of  # a table a kernel sends: the document it ran for
    workbench.set_kernel_stopped(kernel_ended)
    # One Python per project (the owner, 2026-11-21): the project's own .venv, made in the background, and
    # the one session every document of the project runs in (the Workbench's; ended when the project changes).
    b.project_python = project_python = ProjectPython(
        b.ws,
        environment_files,
        make_venv,
        b.settings.project_venv,
        end_session=workbench.end_session,
        session_kernel=workbench.session_kernel,
        forget_environment=b.documents.forget_environment,
        type_requirements=lambda f: extension_modules.requirements_of(b.projects.type_of(f)),
    )
    workbench.project = project_python.session
    workbench.moved_environment = project_python.moved


# ----- connections, APIs, cards and projects -----


def _connections(b: Built) -> None:
    ws, blades, library_folder, state_dir = b.ws, b.blades, b.library_folder, b.state_dir
    # Each connection's colour: the library's colours.toml, in every project; never one of the rail's.
    b.connection_colours = ConnectionColours(
        ws,
        blades,
        ColoursFile(
            (lambda: library_folder.root / library_rules.COLOURS_FILE) if b.persist else None,
            library_folder.ensure,
        ),
    )
    b.connections = connections = ConnectionService(
        blades,
        TEMPLATES,
        on_saved=b.catalog_loading.saved,
        catalog_state=b.catalog_loading.state,
        tables=ConnectionTables(b.datasets),
        models=b.models,
        catalogs=b.catalogs,
        colours=b.connection_colours,
        # sab.write for the agent (connections_write): its Allow, and an open table's grid view as rows.
        approvals=b.approvals,
        open_view=b.table_cells.view,
        variable_check=b.variables,  # a Test's ${NAME} checked first (12.7)
    )
    # The Connections page: each connection's references, configuration and calls this session.
    b.connection_usage = ConnectionUsage(
        ws,
        blades,
        connections,
        documents=partial(usage_documents, b),
        read=b.documents.read,
        origin_of=b.datasets.origins.get,
        environ=os.environ,
        now=time.time,
        figures_of=lambda name: b.call_stats.figures_of("connection", [name]).get(name),
        extra_cards=lambda: b.sandbox.cards(),  # the Sandbox as a connection (the owner, 2026-11-21)
    )
    # Add API: the library's apis/<name>/: API_<name>.py, its API blade and web call blades.
    b.api_library = ApiLibrary(lambda: library_folder.root / library_rules.APIS, library_folder.ensure)
    b.apis = Apis(
        ws,
        ApiFiles(),
        SpecSource(),
        connections,
        b.api_library,
        blades,
        now=lambda: datetime.now(UTC).isoformat(timespec="seconds"),
    )
    b.workbench_window = WorkbenchWindow(ws)
    b.dashboards = DashboardFiles(state_dir / "dashboards")
    b.cards = Cards(ws, b.dashboards, ThemeFiles(state_dir / "themes"))
    b.projects = Projects(
        ws,
        b.project_files,
        b.table_cells.group_cells,
        export_data=b.data_export.export_data,
        project_app=lambda name: b.hooks.project_app(name),
        remember=lambda path: b.documents.remember(path, time.time()),
        approvals=b.approvals,
        scaffold=_scaffold_of,
    )
    # A project is a folder: its .sab/ state written beside its files.
    b.archive = SabArchive(b.settings.max_project_entries, b.settings.max_project_read_bytes)


async def _use_project(b: Built, folder: str | None) -> None:
    """The open project's saved dashboards (its .sab/visualizations), or this computer's with none open.
    Connections, APIs, vaults, blades and variables are the library's, whatever is open."""
    app = Path(folder) / APP_FOLDER if folder else None
    b.dashboards.folder = app / "visualizations" if app else b.state_dir / "dashboards"
    await b.catalog_loading.rescope()
    await b.variables.rescope()
    await b.live.broadcast({"type": "blades_changed"})
    if b.has("structures"):
        await b.structures.project_changed(folder)  # the closed project's structures go with it
    if b.has("project_python"):
        await b.project_python.project_changed(folder)  # its one Python session, and its own .venv


async def _library_moved(b: Built) -> None:
    """Settings' Library folder changed: every store reads the new folder (the pages told)."""
    live = b.live
    b.blade_store.use(b.library_folder.root)
    await b.catalog_loading.rescope(moved=True)
    await b.variables.rescope()
    await live.broadcast({"type": "blades_changed"})
    await live.broadcast({"type": "connection_colours_changed"} | b.connection_colours.get())
    if b.has("shared_catalog"):
        await asyncio.to_thread(b.shared_catalog.load)  # the new folder's catalog/, off the loop
        await live.broadcast({"type": "catalog_changed", "from": "folder", "changed": 0})
    if b.has("library_setup"):
        b.library_setup.forget()
    counts = b.library_folder.counts()
    said = setup_rules.setup_notice(counts["connections"], counts["vaults"])
    if said:  # a team's meta store, pointed at: what this computer needs is on Settings' checklist
        await live.broadcast({"type": "library_notice", "text": said})


def _projects(b: Built) -> None:
    """The library, a project as a folder, and the Project Explorer (the home page)."""
    ws, settings = b.ws, b.settings
    library = b.library
    b.recent_projects = RecentProjects(b.state_file("recent_projects.json"))
    b.sab_projects = sab_projects = SabProjects(
        ws,
        b.archive,
        b.recent_projects,
        b.datasets,
        b.connections,
        b.cards,
        b.models,
        b.projects,
        table_reader,
        b.approvals,
        version=__version__,
        now=time.time,
        kernel_document=b.workbench.document_of,
        ask_workbench=lambda command, args: b.workbench_window.ask(command, args, "app"),
        scope=partial(_use_project, b),
        adopt=library.adopt_project,
        autosave_seconds=settings.autosave_seconds,
        projects_folder=lambda: (
            b.project_explorer.folder() if b.has("project_explorer") else str(settings.projects_dir)
        ),
        freeze=freeze_folder,  # a read-only copy: every write refused while it is open
    )
    # The Project Explorer (the home page): every project in one place, sortable, the types explained.
    b.project_explorer = ProjectExplorer(
        ws,
        ExplorerFiles(file_manager.show, file_manager.trash),
        ExplorerSettings(b.state_file("projects.json")),
        b.recent_projects,
        sab_projects,
        b.approvals,
        default_folder=str(settings.projects_dir),
        modes=extension_modules.modes,
        streamlit=extension_modules.STREAMLIT_KIND,
    )
    sab_projects.shared_folder = b.project_explorer.shared_folder


def _structures_and_apis(b: Built) -> None:
    """Structures, the APIs page, what a connection's tables are, a table's connection swapped, and the
    tables the open project uses."""
    ws, datasets, documents, hooks, sab_projects = b.ws, b.datasets, b.documents, b.hooks, b.sab_projects
    library_folder = b.library_folder
    # Code files that update themselves everywhere (services/code_files.py): the project's and the library's.
    b.code_files = CodeFiles(
        ws,
        lambda: (
            sab_projects.current.folder if sab_projects.current else None,
            str(library_folder.root) if b.persist else None,
        ),
        code_file_disk.stamp,
        code_file_disk.file_hash,
        # The open project's structure files too (a structure's tab follows its file), never the library's.
        lambda folder: code_file_disk.code_files_in(
            folder, structures=bool(sab_projects.current and folder == sab_projects.current.folder)
        ),
        code_file_disk.resolve,
        b.settings.file_watch_seconds,
    )
    # Structures: nested data (JSON, YAML, XML, TOML) as documents; the project's own in structures/.
    b.structures = structures = Structures(
        ws,
        StructureFiles(),
        StructureCodecs(),
        datasets,
        rows_to_table,
        project_folder=lambda: sab_projects.current.folder if sab_projects.current else None,
        default_folder=documents.made_default_folder,
        documents=partial(usage_documents, b),
        read_document=documents.read,
        grid_steps=lambda table: (
            describe_steps(grid.steps) if (grid := ws.grids.first_for(table)) is not None else []
        ),
        variables=b.variables,
        # A structure's tab follows its file as a script does (its hash; its Save said to every window).
        hash_of=b.code_files.hash_now,
        touched=b.code_files.touched,
    )
    # The APIs page: the library's APIs explored; a call sent opens in Structures, its origin the call.
    b.api_explorer = api_explorer = ApiExplorer(
        ws,
        b.apis,
        b.api_library,
        SpecSource(),
        b.blades,
        b.connections,
        b.connection_usage,
        structures,
        b.approvals,
        now=lambda: datetime.now(UTC).isoformat(timespec="seconds"),
        to_thread=asyncio.to_thread,
        reader=table_reader,
        variables=b.variables,
    )
    structures.rerun = api_explorer.run_again
    b.blades.web_call_saved.append(api_explorer.tables_changed)
    sab_projects.manifest_extras.append(lambda: {"structures": {"open": structures.open_paths()}})
    sab_projects.opened.append(structures.project_changed)
    # A table's connection swapped for another (its steps kept), and the code that named the old one.
    # What a connection is: its tables, listed and read one way for every kind; DuckDB SQL names them.
    b.connection_tables = ConnectionTablesService(
        ws,
        b.connections,
        b.catalogs,
        b.catalog_loading,
        table_reader.table_to_arrow_stream,
        aliases=lambda: (
            hooks.dataset_aliases()
            | ({sandbox_rules.NAME: b.sandbox_alias} if b.sandbox.folder() else {})
            | ({HistoryAlias.NAME: HistoryAlias(b.history)} if b.sab_projects.open_folder() else {})
        ),
    )
    datasets.connection_sql = b.connection_tables
    b.connection_swap = ConnectionSwap(
        ws,
        datasets,
        b.connections,
        b.catalogs,
        b.catalog_loading,
        sab_projects,
        b.connection_usage,
        table_reader,
        read_document=documents.read,
        write_document=lambda path, text: documents.write(path, text, True),
        open_documents=lambda: hooks.documents(),
        ask_window=lambda command, args: b.workbench_window.ask(command, args, "app"),
    )
    # What the open project uses, one answer (services/project_scope.py ProjectUse): its tables and documents,
    # the connections it uses and where; the ERD draws only its tables by default (the owner, 2026-11-17).
    b.project_use = ProjectUse(
        UseSources(
            project=lambda: sab_projects.state().get("project"),
            documents=partial(usage_documents, b),
            read=documents.read,
            open_tables=lambda: {i.name for i in b.store.all()},
            connections=b.blade_store.all,
            references=b.connection_usage.references,
            api_text=lambda folder: LocalApiFiles.read(str(Path(folder) / local_api_rules.FILE)),
            inside=_inside,
            code_texts=ProjectFiles.code_texts,
            known=lambda: [h.name for h in b.connections_here()] + list(b.shared_catalog.catalogs()),
        )
    )
    b.project_documents = b.project_use.documents
    # A connection deleted: the relationships its tables held go from the ones in use (saved sets stay).
    b.blades.connection_removed.append(
        lambda name, who: b.models.forget_connection(name, set(b.connection_swap.tables_of(name)), who)
    )


# ----- the shared catalog, code files that follow a change, the project's scope -----


def _shared_catalog_part(b: Built) -> None:
    """The shared catalog (the owner, 2026-11-17): the library's catalog/<connection>.json, kept by what
    happens here and read again when the user's pulls change it. The app never runs git."""
    library_folder, blades, sab_projects, models = b.library_folder, b.blades, b.sab_projects, b.models
    b.connections_here = lambda: connections_here(b.blade_store.all())
    b.shared_catalog = shared_catalog = SharedCatalog(
        b.ws,
        CatalogFiles(b.library_files(), library_folder.ensure),
        b.connections_here,
        b.catalogs.listing_rows,
        lambda: models.model,
        today=lambda: datetime.now(UTC).date().isoformat(),
        now=lambda: datetime.now(UTC).isoformat(timespec="seconds"),
        project=b.project_use.catalog_use,
    )
    b.library.catalog_info = shared_catalog.info
    # The ERD's tables: the open project's by default; All tables draws a teammate's too (the catalog's).
    b.project_tables = ProjectTables(models, b.project_documents, shared=shared_catalog.model)

    blades.blade_saved.append(lambda blade: shared_catalog.saved(blade.name))
    blades.tables_listed.append(shared_catalog.listed)
    blades.connection_removed.append(shared_catalog.removed)
    models.listeners.append(shared_catalog.relationships)
    sab_projects.saved.append(shared_catalog.project_used)

    async def project_opened(folder: str, _extra: Any) -> None:  # neither holds the open (2026-12-01)
        keep(shared_catalog.project_used(folder), "the shared catalog's used_by")
        b.catalog_loading.project_opened(sab_projects.connection_schemas())

    sab_projects.opened.append(project_opened)
    b.project_scope = ProjectScope(
        sab_projects, b.archive, b.library, b.connections, on_saved=b.catalog_loading.saved
    )
    b.code_files.listeners.append(b.project_scope.saw)  # a made file saved by hand is marked so


# ----- the variables, Find connections, app registrations, Set up this computer -----


def _variables_part(b: Built) -> None:
    """The Variables page: this computer's variables (never a project's): the shareable file and the local
    values; their values given to this server's environment, so what it runs and starts reads them."""
    ws, state_dir, library_folder, blade_store, blades = (
        b.ws,
        b.state_dir,
        b.library_folder,
        b.blade_store,
        b.blades,
    )
    b.library = Library(ws, library_folder, blade_store, b.approvals, partial(_library_moved, b))
    variables_file = VariableFiles(b.library_files(), library_folder.ensure)
    if b.persist:
        # Once: this computer's stores from before the library, written as library files (said on the page).
        moved = library_folder.migrate(
            state_dir, blade_store, variables_file, datetime.now(UTC).date().isoformat()
        )
        b.library.notice("computer", library_rules.computer_migration_words(moved["moved"], moved["backup"]))
        # Once: the library's tangs/ (the old name, 2026-11-17) as relationship-sets/ (said on the page).
        sets = library_folder.move_relationship_sets(state_dir, datetime.now(UTC).date().isoformat())
        b.library.notice("computer", library_rules.sets_migration_words(sets["moved"], sets["backup"]))

    async def save_variable_blade(data: dict[str, Any], previous: str, who: str) -> Any:
        saved = await blades.save(data, previous, who)
        b.catalog_loading.saved(str(saved["name"]))
        return saved

    b.variables = variables = Variables(
        ws,
        variables_file,
        VariableKeyring(),
        ProcessEnvironment(),
        blade_store,
        save_variable_blade,
        documents=partial(usage_documents, b),
        read=b.documents.read,
        run_settings=b.script_runs,
        kernels=b.workbench.kernel_count,
        vault_values=b.blade_runs.vault_values,
        remembered=blades.remembered,
        renamed_notes=b.kept_vault_names.notes,
    )
    # One name, one variable: the vaults' names given out around the user's own variables.
    b.kept_vault_names.defined = variables.defined_names
    b.datasets.variables = variables  # a query's ${NAME}: a bound parameter; a path's, read here


def _found_and_setup(b: Built) -> None:
    """Find connections on this computer, the app registrations, the Environment, Set up this computer."""
    ws, state_dir, library_folder = b.ws, b.state_dir, b.library_folder
    blade_store, blades, variables = b.blade_store, b.blades, b.variables
    # Find connections on this computer (the owner, 2026-11-20): the known tools' files and the hint scan of
    # the app settings folders, read-only, on the user's click; never this app's own state folder or library.
    b.found_connections = FoundConnections(
        ws,
        ConnectionFinder(
            home=b.settings.find_home,
            system=b.settings.find_system,
            skip=lambda: (state_dir, library_folder.root),
        ),
        TEMPLATES,
        blades,
        lambda data, who: b.connections.save(data, None, who),
        variables,
        b.approvals,
    )
    b.app_registrations = _app_registrations(
        ws,
        b.connections,
        blade_store,
        library_folder,
        variables,
        b.catalogs.places,
        lambda: b.hooks.query_hints(),
    )
    if b.persist:
        _variables_once(state_dir, b.library, variables)
    # The Environment (the owner, 2026-11-21/22): everything the project holds (services/environment.py).
    b.sessions = Sessions(b.processes, b.store, b.live)
    b.environment = Environment(
        ws,
        sources_from(
            datasets=b.datasets, sab_projects=b.sab_projects, workbench=b.workbench, sessions=b.sessions,
            structures=b.structures, settings=variables, cards=b.cards, models=b.models,
            document_paths=partial(usage_documents, b),
            read=b.documents.read, project_names=b.project_files.names, project_file=b.project_files.read,
            remove_file=environment_files.remove_structure_file, touched=b.code_files.touched,
        ),
        ProjectLibraries(environment_files),
        b.approvals,
        b.project_python,
    )  # fmt: skip
    b.live.listeners.append(b.environment.heard)  # then what the project needs: as it opens, as code is saved
    needs = NeedSources(b.project_use.connections, blade_store.get, b.hooks, b.code_files.touched)
    installs = ProjectInstalls(b.project_python, install, b.approvals, needs, b.environment.changed)
    b.live.listeners.append(installs.heard)
    # Shared projects: each one's connections that do not work here, and one opened that only works here.
    b.shared_projects = SharedProjects(
        b.project_explorer.shared_folder,
        b.project_explorer.where,
        ExplorerFiles.scan,
        b.project_use.named_in,
        lambda: [h.name for h in b.connections_here()],
        blade_store.get,
        blade_store.secret_status,
        partial(_project_notice, b),
    )
    # Set up from the meta store: what this computer needs before the team's connections work.
    b.library_setup = LibrarySetup(
        ws,
        blades,
        blade_store.secret_status,
        lambda: variables.listing()["variables"],
        b.connections,
        b.shared_projects.listing,
    )


# ----- shared projects on the checklist, and the Data Explorer -----


async def _project_notice(b: Built, said: str) -> None:
    """A notice about the open project, said once on the page (the library's notices)."""
    b.library.notice("project", said)
    await b.live.broadcast({"type": "library_notice", "text": said})


def _setup_and_explorer(b: Built) -> None:
    """Shared projects (said once when one's connections only work here, on the checklist when not set up
    here), and the Data Explorer: one search over the connections and their catalogs, the open tables, the
    variables and the blades, Structures' documents and paths, APIs' web calls that return a table."""
    b.sab_projects.opened.append(b.shared_projects.opened)
    b.explorer = _explorer(
        b.ws, b.datasets, b.connections, b.connection_tables, b.catalogs, b.catalog_loading, b.shared_catalog,
        b.variables, b.blades, b.structures,
    )  # fmt: skip


# ----- the project's sandbox and its local sandbox API -----


def _sandbox_part(b: Built) -> None:
    """The project's sandbox (domain/sandbox.py): the data a local sandbox API reads and writes, mocked as the
    client of the connection each table came from; [Sandbox].orders in DuckDB SQL; a Catalog section."""
    ws, datasets, connections, connection_tables = b.ws, b.datasets, b.connections, b.connection_tables

    def sandbox_ignore(folder: str) -> None:
        b.archive.write_state(folder, APP_IGNORE_FILE, APP_GITIGNORE.encode("utf-8"))
        sandbox_disk.gitignore(folder)  # the rows' folder, sandbox/ at the project's top

    b.sandbox = sandbox = Sandbox(
        ws,
        lambda: b.sab_projects.current.folder if b.sab_projects.current is not None else None,
        sandbox_disk.SandboxFiles,
        AppSources(
            datasets,
            connections,
            connection_tables,
            view=b.table_cells.view,
            to_table=lambda body: table_reader.arrow_stream_to_table(body, b.settings.max_dataset_bytes),
            structure_table=b.structures.records_table,
            view_rows=partial(grid_view_rows, ws),
            catalog_table=lambda connection, name: b.shared_catalog.table(connection, name),
        ),
        b.approvals,
        lambda sql: duckdb_grammar().parse(sql),
        ignore=sandbox_ignore,
    )
    b.sandbox_alias = SandboxAlias(sandbox)

    b.live.listeners.append(sandbox.heard)  # a project closed: its sandbox's file let go
    b.connection_colours.fixed = sandbox.colours  # the Sandbox as a connection: its own colour
    # The local sandbox API's framework targets: the base's three, then each extension's that is on.
    b.api_targets = api_targets = api_target_rules.Registry()
    for extension in b.on_extensions:
        declared = extension_modules.manifest(extension)
        for raw in declared.API_TARGETS:
            api_targets.add(api_target_rules.from_extension(raw, declared.ID))
    # The project's local sandbox API (API.py): hosted in a process of its own that gets only the sandbox.
    b.local_api = LocalApi(
        ws,
        sandbox.folder,
        LocalApiFiles(),
        api_runs.start,
        sandbox,
        b.approvals,
        data_url=lambda key: f"http://127.0.0.1:{b.port}/sandbox/data/{key}",
        catalog=b.catalogs,
        publish=publish_api,
        api_uses=lambda: b.hooks.api_uses(),  # the canvases' (an extension's), through the hooks
        target_ids=api_targets.ids,
        targets=api_targets.listing,
    )
    for extension in b.on_extensions:  # the endpoint wizard's patterns an extension adds
        declared = extension_modules.manifest(extension)
        for raw in declared.API_PATTERNS:
            b.local_api.patterns.add(api_pattern_rules.from_extension(raw, declared.ID))
    b.explorer.register("sandbox", explorer_providers.sandbox_provider(sandbox.names_and_columns))
    # Every API's actions through api_adapter (Plans/api-adapter.plan.md): the library's and the local one's.
    b.actions = Actions(
        ws, b.api_explorer, b.local_api, ApiFiles(), sandbox.folder, b.approvals,
        lambda: datetime.now(UTC).date().isoformat(), hooks=b.hooks, api_adapter=api_adapter,
        adapter_text=lambda: Path(api_adapter.__file__).read_text(encoding="utf-8"),
        changed=b.code_files.touched,
        show=lambda path, at: b.workbench_window.ask(
            "file.openCell" if "cell" in at else "file.openAt", {"path": path, **at}, "app"
        ),
        stats=b.call_stats,
    )  # fmt: skip
    b.local_api.learned = b.actions.local_learned  # Try it fills its form from the learned shape


# ----- the app's own life: what is open, extensions, the Team box, sharing, updates -----


def _app_life(b: Built) -> None:
    ws, live, state_dir, state_file, approvals = b.ws, b.live, b.state_dir, b.state_file, b.approvals
    # The update check (the one request that leaves the computer, the owner's call) and Update to X.
    failure_note = state_file("update_failed.json")
    b.update_helper = UpdateHelper(info_file_path(), state_dir / "update_failed.json")
    # The Extensions page: the library's folder extensions (the built-in features have nothing to install).
    b.extensions = _extensions(ws, live, approvals, b.blades.install)
    b.team = _team(b, file_manager)
    b.sharing = _sharing(ws, b.hooks, approvals, state_dir, b.port)
    open_work = partial(
        what_is_open,
        lambda: [{"grid": g.id, "name": g.dataset} for g in ws.grids.all() if b.store.get(g.dataset)],
        live.workbench_open,
        lambda: b.workbench_window.ask("documents", {}, "app"),
        b.hooks.unsaved,
        b.workbench.kernel_count,
    )
    b.updates = _updates(
        ws, live, b.settings, b.update_helper, approvals, open_work, failure_note, state_file,
        b.on_shutdown,
    )  # fmt: skip


# ----- the editors' intelligence, the Scripts IDE, context.md and Launch Claude, the modes -----


def _editors_and_claude(b: Built) -> None:
    ws, state_dir, sab_projects, live = b.ws, b.state_dir, b.sab_projects, b.live
    # Launch Claude: Claude Code in the user's terminal, or Claude Desktop, found wherever it is installed.
    standin = b.settings.claude_standin
    b.claude_files = ClaudeFiles(state_dir / "claude", b.state_file("claude.json"))
    b.agent = AgentService(ws, b.approvals, b.tickets)
    catalog = partial(catalog_of, b.catalogs)
    used_in = b.project_use.places
    # One Jedi world and one set of linters: the editors' intelligence's and the Scripts IDE's.
    jedi_world = JediWorld()
    linters = Linters(run_text)
    b.intellisense = Intellisense(
        ws, kernel_intel.answer, jedi_world, ProjectModules(), linters, kernel_of=b.workbench.kernel_or_none,
        project_folder=lambda: (sab_projects.state().get("project") or {}).get("folder"),
        blades=lambda: b.blades.listing()["blades"], variables=lambda: b.variables.listing()["variables"],
        structures=lambda: sorted({str(f.get("name")) for f in b.structures.files()}),
        dialect_of=lambda name: next(
            (x.dialect for x in b.blade_store.all() if x.name.casefold() == name.casefold()), None
        ),
        read_file=lambda path: b.documents.read(path)[0], sandbox_clients=b.sandbox.mock_names,
        sandbox_tables=b.sandbox.table_columns, sandbox_mocks=b.sandbox.mock_dialects,
    )  # fmt: skip
    b.script_ide = ScriptIde(
        ws,
        ScriptCode(run_text),
        jedi_world,
        linters,
        tree=lambda: b.project_scope.tree("scripts"),
        touched=b.code_files.touched,
        library=lambda: (
            (str(b.library_folder.root), code_file_disk.code_files_in(str(b.library_folder.root)))
            if b.persist
            else (None, [])
        ),
        tables=b.table_cells.listing,
        trash=file_manager.trash,  # Delete: the system's trash, the user's own
        library_roots=python_roots,  # Python's own folders: a library's source, read-only
    )
    b.blades.lint = b.intellisense.lint  # the blade IDE's Problems, for the agent (blades_problems)
    b.modes = Modes(
        extension_modules.modes,
        lambda: sab_projects.current.folder if sab_projects.current is not None else b.projects.opened,
        b.projects.type_of,
        extension_modules.areas, sab_projects.setting, sab_projects.set_setting,
        state=lambda area: (b.hooks.area_state.get(area) or dict)(),  # when it shows (none: always)
    )  # fmt: skip
    # New file's types the open project's type adds, each made by its extension's own "new" path.
    b.script_ide.extra_types = lambda: b.modes.active()["mode"].get("new_files") or []
    b.script_ide.makers = b.hooks.new_file_makers
    b.script_ide.home = (str(b.settings.workbench_dir), b.documents.made_default_folder)
    b.context_md = context_md = ContextMd(
        ws,
        b.claude_files,
        version=__version__,
        project=lambda: sab_projects.state().get("project"),
        connections=lambda: b.connection_usage.overview()["connections"],
        colour_of=b.connection_colours.colour_of,
        catalog=catalog,
        used_in=used_in,
        origin_of=b.datasets.origins.get,
        relationships=b.models.current,
        variables=lambda: b.variables.listing(),
        documents=lambda: b.project_scope.documents(),
        windows=lambda: {
            "home": live.workspace_open(),
            "front": b.agent.active_grid,
            "workbench": live.workbench_open(),
            "kernels": b.workbench.running_documents(),
            "blades": live.catalog_open(),
        },
        changes=lambda: live.changes,
        apis=b.api_explorer.listing,
        structures=b.structures.listing,
        shared=lambda: b.shared_catalog.listing(),
        access=b.app_registrations.access,
        gates=b.modes.gates,
    )
    b.claude = Claude(
        ws,
        StandinFinder(standin) if standin else ClaudeFinder(),
        RecordingStarter(standin.with_suffix(".launches.jsonl")) if standin else ClaudeStarter(),
        b.claude_files,
        version=__version__,
        home=str(Path.home()),
        environ=dict(os.environ),
        commands=own_command,
        project=lambda: sab_projects.state().get("project"),
        connections=lambda: b.connections.listing()["connections"],
        documents=lambda: b.project_scope.documents()["documents"],
        context_md=context_md,
    )


# ----- the project's outline, the file dialogs, the server's life, the analyses -----


def _outline_dialogs_and_life(b: Built) -> None:
    ws, settings, sab_projects = b.ws, b.settings, b.sab_projects
    # The project's outline, ARCHITECTURE.md: its two seams wired to the ERD's tables in the project
    # (services/relationship_scope.py) and the connection cards' portability (domain/portability.py).
    b.project_outline = ProjectOutline(
        ws, b.archive, project=lambda: sab_projects.state().get("project"),
        mode=lambda: b.modes.active()["mode"],
        connections=lambda: b.connection_usage.overview()["connections"],
        usage=b.connection_usage.usage, table_cells=b.table_cells.listing, origin_of=b.datasets.origins.get,
        kernel_document=b.workbench.document_of, relationships=b.models.current,
        dashboards=lambda: saved_dashboards(b.dashboards),
        run_settings=b.script_runs.settings, app_pages=lambda path, text: b.hooks.app_pages(path, text),
        scope_tables=b.project_tables.used,
        portability=CardPortability(lambda: b.connection_usage.overview()["connections"]),
    )  # fmt: skip
    # The system's file dialog on the user's click, the picker's places and recent folders (dialogs.json).
    b.file_dialogs = FileDialogs(
        dialog_runner.DialogRunner(),
        JsonFile(b.state_file("dialogs.json")),
        picker_places(
            folder_places, is_folder, b.project_explorer.folder, lambda: str(b.library_folder.root)
        ),
        is_folder,
    )
    # The server's life follows the app's windows: the open project saved first (Autosave), else it waits.
    b.lifecycle = Lifecycle(
        windows=b.live.windows,
        busy=lambda: ["a VS Code window"] if b.live.openers() else [],
        before_stop=partial(save_before_stop, b.sab_projects),
        stop=b.on_shutdown,
        grace=settings.life_grace_seconds,
        idle=settings.life_idle_seconds,
        start_grace=settings.life_start_grace_seconds,
    )
    b.grids = GridService(ws, b.datasets.origins.get)
    b.analysis = Analysis(ws, b.verifier)
    b.keys = KeyFinder(ws)
    b.tie_out = TieOut(b.compares)


# ----- exports: a document as one script, a local sandbox API for its framework target -----


_CARRIED_FILES = {"sab_excel": "sab_excel.py", "adapter": "adapters/adapter.py"}


def _carried_file(module: str) -> str | None:
    """The text of one of the scaffold's files the app holds (what an exported script carries inline)."""
    place = _CARRIED_FILES.get(module)
    return (Path(__file__).parent / place).read_text(encoding="utf-8") if place else None


def _exports(b: Built) -> None:
    ws, sandbox = b.ws, b.sandbox
    # Export as one Python script: the document's cells, its connections' own code, ruff's check.
    b.script_exports = ScriptExports(
        ws,
        b.blade_store,
        read_document=b.documents.read,
        write_document=b.documents.write,
        arrange=b.table_cells.arrange,
        lint=script_lint,
        folder_of=lambda path: str(Path(path).expanduser().parent),
        join=lambda folder, name: str(Path(folder) / name),
        inline=b.apis.inline,  # an API_<name>.py the document imports travels inside the export
        carried=_carried_file,  # sab_excel.py or adapter.py, for a blade that imports it by that name
    )
    # A local sandbox API exported for its framework target: the real connections' own code.
    b.api_export = ApiExport(
        ws,
        sandbox.folder,
        lambda folder: LocalApiFiles.read(str(Path(folder) / local_api_rules.FILE)),
        lambda: Path(api_runtime.__file__).read_text(encoding="utf-8"),
        b.script_exports,
        ExportFolder(sandbox.copy_now),
        b.project_scope.edited_in,
        b.approvals,
        adapter_text=lambda: Path(adapter.__file__).read_text(encoding="utf-8"),
        api_adapter_text=lambda: Path(api_adapter.__file__).read_text(encoding="utf-8"),
        registry=b.api_targets,
    )
    b.scaffold = _scaffold(b)


# ----- what the doors are given -----


def _scaffold(b: Built) -> Scaffold:
    """The project scaffold kept as the user works (services/scaffold.py): what each made file is made of."""

    def project() -> tuple[str, str] | None:
        current = b.sab_projects.current
        return (current.folder, current.name) if current is not None else None

    def contracts() -> list[dict[str, Any]]:
        """Every on extension's contract.json (packaged or a folder; a broken one is said on its card)."""
        holders = [*extension_modules.enabled(), *(f.module for f in extension_modules.folders().values())]
        found = []
        for module in holders:
            try:
                contract = extension_modules.contract(module) if module is not None else None
            except Exception:  # noqa: S112 (a broken contract.json: said on the Extensions page)
                continue
            if contract is not None:
                found.append(contract)
        return found

    made = Scaffold(
        b.ws,
        project,
        ScaffoldFiles(),
        ScaffoldSources(
            used=b.project_use.connections,
            connections=b.script_exports.connections_code,
            adapter=lambda: Path(adapter.__file__).read_text(encoding="utf-8"),
            variable_uses=b.variables.sources,
            sandbox=b.sandbox.mirror,
            tables=lambda: [(g.dataset, b.datasets.origins.get(g.dataset)) for g in b.ws.grids.all()],
            real=os.path.realpath,
            type_of=b.projects.type_of,
            contracts=contracts,
            edited=b.project_scope.edited_in,
            touched=b.code_files.touched,
        ),
    )
    b.live.listeners.append(made.heard)
    return made


def _doors(b: Built) -> None:
    """The services only the doors use, built last: the analyses' pages, the SQL box, exports, copy as code,
    the file picker, the debugger, navigation, the desktop app and the lineage; the module and the list the
    doors read as they are."""
    ws, workbench = b.ws, b.workbench
    b.profiles = Profiles(ws)
    b.analyze = Analyze(ws, b.grids, b.datasets, b.analysis, b.tie_out, b.keys, b.cards, b.blades)
    b.regression = Regression(ws)
    b.timeseries = TimeSeries(ws)
    b.sql = SqlBox(ws, b.datasets, table_reader)
    b.sql_files = SqlFiles(
        ws, b.datasets, b.connection_swap, b.documents, b.sab_projects, b.code_files, b.connections, b.hooks
    )
    b.query_history.bind(b.datasets, b.connections, b.sql_files, b.workbench, b.sab_projects)
    b.exports = Exports(ws, export_writer, b.tickets, now=lambda: datetime.now(UTC))
    b.codes = CodeService(ws, b.verifier)
    b.inbox = Inbox(ws, b.variables.secret_values)
    b.folders = Folders(
        folder_listing,
        lambda where: ensure_own_folder(where, b.settings.workbench_dir),
        places=b.file_dialogs.places,
        make_folder=make_folder,
    )
    b.finder = Finder(ws, b.models)
    b.snapshots = Snapshots(ws)
    b.screen = Screens(lambda: datetime.now(UTC))  # what each window shows, in memory
    b.debugger = Debugger(
        ws,
        lambda kernel: cast("DebugKernel | None", workbench.kernel_or_none(kernel)),  # server/kernels.py's
        workbench.kernel_for,
        workbench.document_of,
    )
    b.switched_on = b.on_extensions
    b.export_writer = export_writer
    b.navigation = Navigation(ws, JsonFile(b.state_file("rail.json")), lambda: b.modes.areas())
    b.desktop = Desktop(SystemShell(info_file_path()), ws.audit, qt_version())
    b.extension = {}  # each extension's own services, by its id (server/app.py mounts them)
    objects = ProjectObjects(b.store.all, b.connections.listing)  # the Collaboration panel's `@`
    b.collaboration = Collaboration(
        ws, CollaborationFiles(), objects, b.sab_projects.open_folder,
        JsonFile(b.state_file("profile.json")), JsonFile(b.state_file("collaboration_read.json")),
        system_name=system_name(), hooks=b.hooks, explorer=b.project_explorer,
    )  # fmt: skip
    b.sab_projects.opened.append(b.collaboration.opened)
    # Who is here (.sab/presence/); the guard (.sab/guard/, .sab/versions/: every atomic write tells it).
    me, folder = (lambda: b.collaboration.me().name), b.sab_projects.writable_folder  # never a read-only copy
    guard = GuardFiles(folder).watch()  # told of every atomic write from here on
    b.presence = Presence(ws, PresenceFiles(), folder, me, socket.gethostname(), b.screen.read)
    b.project_guard = ProjectGuard(ws, guard, folder, b.approvals, b.presence.saved_by)
    b.code_files.saved_by = b.presence.saved_by
    b.code_files.listeners.append(b.presence.wrote)
    # Annotations, saved and shared (.sab/annotations/), and Home's pinned documents (project.json's pins).
    b.annotations = Annotations(
        ws, CollaborationFiles(), b.sab_projects.open_folder, folder, b.collaboration.me
    )
    b.pins = Pins(ws, b.sab_projects, PinFiles(), b.annotations.counts_now, b.presence.saved_by, me)
    b.code_files.listeners.append(b.pins.wrote)
    b.live.listeners += [b.pins.heard, b.annotations.moved]  # a rename takes its pin and its notes along
    b.workbench_window.annotations = b.annotations  # workbench_window's comments, answered by the server
    # The project's history (.sab/history/; derived data, the meaning's vectors and line maps, in the state
    # folder's models/): the guard's writes and looks, the change log, queries that made a table, renames.
    kept = b.state_dir if b.persist else None
    b.history = h = History(
        ws, CollaborationFiles(), guard, b.sab_projects.open_folder, folder, b.collaboration.me,
        socket.gethostname(), b.approvals, known_secrets=b.variables.secret_values,
        to_table=history_files.table, meaning=history_files.Meaning(kept), lines=history_files.LineCache(kept)
    )  # fmt: skip
    guard.listeners.append(h.wrote)
    b.project_guard.outside_heard.append(h.outside)
    b.live.listeners.append(h.moved)
    b.query_history.listeners.append(h.ran)
    b.sab_projects.opened.append(h.opened)
    b.changes.history, b.context_md.history = h, h.facts
    b.seams = _seams(b)
    b.lineage = Lineage(
        ws, b.hooks, b.datasets.origins, b.documents.read, b.project_files, workbench.lineage_values,
        kernel_for=workbench.kernel_for,
    )  # fmt: skip


def _seams(b: Built) -> Seams:
    """What the base offers an extension's composition root (services/hooks.py Seams), typed."""
    sab_projects, projects = b.sab_projects, b.projects

    def opened_folder() -> str | None:
        return str(projects.opened) if projects.opened else None

    def set_opened(folder: str | None) -> None:
        projects.opened = folder

    def variable_names() -> list[str]:
        found = b.variables.listing().get("variables") or []
        return [str(v.get("name")) for v in found if isinstance(v, dict) and v.get("name")]

    return Seams(
        project_folder=sab_projects.open_folder,
        opened_folder=opened_folder,
        set_opened=set_opened,
        project_private=sab_projects.private,
        project_opened=sab_projects.opened,
        project_saved=sab_projects.saved,
        live_listeners=b.live.listeners,
        variable_names=variable_names,
        connection_tables=b.connection_tables,
        local_api=b.local_api,
        actions=b.actions,
        ws=b.ws,
        settings=b.settings,
        approvals=b.agent.approvals,
        hooks=b.hooks,
        extension=b.extension,
        process_event=b.process_event,
        export_writer=b.export_writer,
        datasets=b.datasets,
        blades=b.blades,
        connections=b.connections,
        variables=b.variables,
        library=b.library,
        project_explorer=b.project_explorer,
        shared_catalog=b.shared_catalog,
        models=b.models,
        compares=b.compares,
        sab_projects=sab_projects,
        app_registrations=b.app_registrations,
        api_document=b.api_explorer.document_of,
        used_tables=b.project_tables.used,
        document_python=b.documents.environment,
        core_files=b.scaffold.export_core,
        project_guard=b.project_guard,
        presence=b.presence,
        history=b.history,
    )


def _services(b: Built) -> Services:
    """What the doors are given: Services, a typed view of Built (each of its fields Built's of that name)."""
    return Services(**{f.name: getattr(b, f.name) for f in fields(Services)})
