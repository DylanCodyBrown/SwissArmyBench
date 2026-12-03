"""The agent's commands that went with the app builders (the owner, 2026-12-03: "Pull the streamlit and
powerapps canvas out of the app. This is going to be for data analysis and modeling only"; then "You can
actually remove the API sandboxing as well"), each answering in one sentence for one release (cli/commands.py
GONE_NAMES takes them). Standard library only."""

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
    "stays: apis_* (Add API, explore, Try it, web calls as tables) and actions_* (run, discover, build).",
}
