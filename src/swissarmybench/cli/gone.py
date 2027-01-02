"""The agent's commands that went with the app builders (the owner, 2026-12-03: "Pull the streamlit and
powerapps canvas out of the app. This is going to be for data analysis and modeling only"; then "You can
actually remove the API sandboxing as well"), and those that went when it became for data modeling only
(the owner, 2027-01-01: "I want to make swiss army bench about data modeling only"), each answering in one
sentence for one release (cli/commands.py GONE_NAMES takes them). Standard library only."""

from __future__ import annotations

_STREAMLIT = (
    "app_launch canvas_add_container canvas_builds canvas_delete canvas_export canvas_full_screen "
    "canvas_insert_widget canvas_move canvas_open canvas_page canvas_perf canvas_play canvas_replace_widget "
    "canvas_set canvas_set_container canvas_set_values canvas_state canvas_undo canvas_wire "
    "widgets_copy widgets_delete widgets_get widgets_header widgets_list widgets_new widgets_preview "
    "widgets_properties widgets_run widgets_save widgets_set_property widgets_upgrade"
)
_POWERAPPS = (
    "powerapps_add_source powerapps_auth powerapps_connections powerapps_connector powerapps_connectors "
    "powerapps_custom_connector powerapps_data_ts powerapps_dataverse_grid powerapps_environments "
    "powerapps_files powerapps_lint powerapps_new powerapps_notebook powerapps_open powerapps_pages "
    "powerapps_profiles powerapps_project powerapps_push powerapps_remove_source powerapps_run_live "
    "powerapps_runs powerapps_scaffold powerapps_state powerapps_tools powerapps_ts_grid powerapps_ts_run "
    "powerapps_tsx_preview powerapps_versions"
)
_FOR = "Swiss Army Bench is for data analysis and modeling only"

APP_BUILDERS: dict[str, str] = {
    **{
        name: f"{name} went (2026-12-03): {_FOR}; it no longer builds Streamlit apps (the Canvas, widgets)."
        for name in _STREAMLIT.split()
    },
    **{
        name: f"{name} went (2026-12-03): {_FOR}; it no longer builds Power Apps code apps."
        for name in _POWERAPPS.split()
    },
    **{
        name: f"{name} went (2026-12-03): {_FOR}; Share a running app went with the apps it shared."
        for name in ("sharing_start", "sharing_status", "sharing_stop")
    },
    "api": "api went (2026-12-03): the project's local sandbox API (API.py) went; every other API feature "
    "stays: apis_* (Add API, explore, Try it, web calls as tables) and actions_* (list, run, shape).",
}

_ACCOUNTING = (
    "statements_build statements_register template_bind template_import template_show workbook_block "
    "workbook_design workbook_export workbook_open workbook_play workbook_save workbook_set_design "
    "workbook_sheet"
)
_POWERBI = (
    "powerbi_app_registration powerbi_edit_apply powerbi_edit_files powerbi_edit_model powerbi_edit_plan "
    "powerbi_export powerbi_file powerbi_import_project powerbi_setup_status powerbi_source"
)
_ANALYZE = (
    "analyze_add analyze_all analyze_cancel analyze_chart_code analyze_check analyze_code analyze_column "
    "analyze_contracts analyze_dashboard analyze_dashboards analyze_delete analyze_fix analyze_forecast "
    "analyze_formats analyze_list analyze_odds analyze_plan analyze_predict analyze_predictors analyze_proof "
    "analyze_regression analyze_run analyze_runs analyze_sample analyze_select analyze_tables analyze_theme "
    "analyze_theme_remove analyze_time_series analyze_update blades_analyses blades_run_analysis "
    "column_fit_test column_outliers compare_tie_out compare_tie_out_show erd_draw"
)
_MODELING = "Swiss Army Bench is for data modeling only"
_SANDBOX = (
    "sandbox went (2027-01-01): {m}; the project's data sandbox (mocked connections, [Sandbox] in SQL, "
    "variants, Reset, checkpoints) went. An older project's sandbox/ folder and its sandbox_data.py and "
    "sandbox_connections.py are left as they are."
)

MODELING_ONLY: dict[str, str] = {
    "sandbox": _SANDBOX.format(m=_MODELING),
    **{
        name: f"{name} went (2027-01-01): {_MODELING}; HTML cells went with the app-page starters. A %%html "
        "cell runs as the Python cell it is (IPython draws its HTML)."
        for name in (
            "workbench_html_add",
            "workbench_html_cells",
            "workbench_html_run",
            "workbench_html_resize",
            "workbench_html_fill",
            "workbench_html_marks",
        )
    },
    "workbench_export_script": f"workbench_export_script went (2027-01-01): {_MODELING}; a notebook or "
    "script is no longer exported as one automation. The project's own connections.py, adapter.py and "
    "data.py stay, and run without the app.",
    **{
        name: f"{name} went (2027-01-01): {_MODELING}; the Analyze page went with its analyses, board, "
        "dashboards and themes. Compare, the Profile, the Key Finder and relationships stay."
        for name in _ANALYZE.split()
    },
    **{
        name: f"{name} went (2027-01-01): {_MODELING}; it no longer builds Accounting workbooks (the Excel "
        "canvas, templates, statements)."
        for name in _ACCOUNTING.split()
    },
    **{
        name: f"{name} went (2027-01-01): {_MODELING}; the Power BI feature went (Power BI projects, Export "
        "to Power BI, Edit in Power BI Desktop). A Power BI workspace stays a connection: connections_* and "
        "the %%dax cell read its datasets."
        for name in _POWERBI.split()
    },
}
