namespace SwissArmyBench.Web.Api.Lakes;

/// <summary>A lake connection's Delta tables made and changed, and its lake browsed (routes_lake_tables.py).</summary>
public sealed class LakesClient
{
    private readonly ApiClient _api;

    public LakesClient(ApiClient api)
    {
        _api = api;
    }

    private static string Path(string name) => $"/connections/{ApiClient.Part(name)}";

    /// <summary>The Delta table at a path as it is now, as a design (none yet: <paramref name="fromTable"/>'s
    /// columns, an open table's, as the design to start from).</summary>
    public Task<DeltaState> StateAsync(string name, string path, string? fromTable = null) =>
        _api.PostAsync<DeltaState>($"{Path(name)}/delta/state", new { path, FromTable = fromTable });

    /// <summary>The dry run: what the design would change, in words. Nothing is written.</summary>
    public Task<DeltaPlan> PlanAsync(string name, string path, DeltaDesign design) =>
        _api.PostAsync<DeltaPlan>($"{Path(name)}/delta/plan", new { path, design });

    /// <summary>The plan made again and written as the log's next version.</summary>
    public Task<DeltaPlan> ApplyAsync(string name, string path, DeltaDesign design) =>
        _api.PostAsync<DeltaPlan>($"{Path(name)}/delta/apply", new { path, design });

    /// <summary>The folders under a path, each saying whether it is a Delta table.</summary>
    public Task<LakeFolders> ListAsync(string name, string path) =>
        _api.PostAsync<LakeFolders>($"{Path(name)}/lake/browse", new { action = "list", path });

    /// <summary>Every Delta table under a path, to a depth.</summary>
    public Task<LakeFound> FindAsync(string name, string path, int depth) =>
        _api.PostAsync<LakeFound>($"{Path(name)}/lake/browse", new { action = "find", path, depth });

    /// <summary>The running look stopped.</summary>
    public Task CancelAsync(string name) => _api.PostAsync($"{Path(name)}/lake/cancel");

    /// <summary>The chosen Delta tables added to the connection's tables.</summary>
    public Task<AddedTables> AddAsync(string name, IReadOnlyList<string> paths) =>
        _api.PostAsync<AddedTables>($"{Path(name)}/lake/add", new { paths });
}
