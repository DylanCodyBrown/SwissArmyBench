namespace SwissArmyBench.Web.Api.Workbench;

/// <summary>
/// What the Notebooks and Scripts pages export (routes_projects.py, routes_workbench.py, routes_sab_projects.py,
/// routes_project_outline.py): data.py from data.ipynb, the project copied to another folder, and its outline.
/// </summary>
public sealed class ExportsClient
{
    private readonly ApiClient _api;

    public ExportsClient(ApiClient api)
    {
        _api = api;
    }

    public Task<DataExport> ExportDataAsync(string folder) => _api.PostAsync<DataExport>("/projects/export-data", new { folder });

    public Task<ProjectCopy> CopyProjectAsync(string path, bool data) => _api.PostAsync<ProjectCopy>("/project/copy", new { path, data });

    public Task<ProjectOutline> OutlineAsync(bool replace = false) => _api.PostAsync<ProjectOutline>("/project/outline", new { replace });
}
