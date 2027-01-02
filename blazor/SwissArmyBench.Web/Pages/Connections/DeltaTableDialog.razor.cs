using Microsoft.AspNetCore.Components;

using SwissArmyBench.Web.Api;
using SwissArmyBench.Web.Api.Connections;
using SwissArmyBench.Web.Api.Lakes;
using SwissArmyBench.Web.State;

namespace SwissArmyBench.Web.Pages.Connections;

public partial class DeltaTableDialog
{
    private const string DeltaTablesAction = "delta_tables";

    private static readonly string[] Types =
        ["BIGINT", "INTEGER", "SMALLINT", "TINYINT", "DOUBLE", "FLOAT", "DECIMAL(18,2)", "VARCHAR", "BOOLEAN", "DATE", "TIMESTAMP", "TIMESTAMP WITH TIME ZONE", "BLOB"];

    private readonly List<DeltaColumnRow> _columns = [];
    private readonly List<DeltaConstraintRow> _constraints = [];
    private IReadOnlyList<string> _lakes = [];
    private string _connection = string.Empty;
    private string _path = string.Empty;
    private string _fromTable = string.Empty;
    private bool _mapping;
    private bool _widening;
    private DeltaState? _state;
    private DeltaPlan? _plan;
    private Exception? _error;
    private string? _busyWords;

    [Inject]
    private LakesClient Lakes { get; set; } = default!;

    [Inject]
    private ConnectionsClient Connections { get; set; } = default!;

    [Inject]
    private Notes Notes { get; set; } = default!;

    /// <summary>The lake connection (its detail's button); none: the dialog asks which (the ERD's).</summary>
    [Parameter]
    public string? Connection { get; set; }

    /// <summary>The open tables a new Delta table may start from (the ERD's tables).</summary>
    [Parameter]
    public IReadOnlyList<string>? Tables { get; set; }

    [Parameter]
    public EventCallback OnClose { get; set; }

    private string Chosen => Connection ?? _connection;

    private bool CanLook => Chosen.Length > 0 && _path.Trim().Length > 0;

    private bool CanApply => _plan is { Ready: true } && _busyWords is null;

    protected override async Task OnInitializedAsync()
    {
        if (Connection is not null)
        {
            return;
        }
        try
        {
            _lakes = [.. (await Connections.ListedAsync()).Where(c => c.Offers(DeltaTablesAction)).Select(c => c.Name)];
        }
        catch (ApiException error)
        {
            _error = error;
        }
    }

    private static string StateWords(DeltaState state) => state.Exists
        ? $"{state.Path} is a Delta table at version {state.Version} (Delta reader version {state.Protocol?.Reader}, writer version {state.Protocol?.Writer}). Change it below, then Dry run."
        : state.HasFiles
            ? $"{state.Path} holds files that are not a Delta table: choose an empty folder."
            : $"No Delta table at {state.Path} yet: describe the new one, then Dry run.";

    // Anything edited after a dry run: Apply waits for a new one.
    private void Changed() => _plan = null;

    private async Task LookAsync()
    {
        await GuardAsync("Reading the table…", async () =>
        {
            var state = await Lakes.StateAsync(Chosen, _path.Trim(), _fromTable.Length > 0 ? _fromTable : null);
            _state = state;
            _plan = null;
            _columns.Clear();
            _constraints.Clear();
            var design = state.Design;
            if (design is not null)
            {
                _columns.AddRange(design.Columns.Select(c => DeltaColumnRow.From(c, design.Partitions, state.Exists)));
                _constraints.AddRange(design.Constraints.Select(c => new DeltaConstraintRow { Name = c.Name, Check = c.Check }));
                _mapping = design.ColumnMapping;
                _widening = design.TypeWidening;
            }
            if (_columns.Count == 0)
            {
                _columns.Add(new DeltaColumnRow { Name = "id", Type = "BIGINT", Nullable = false });
            }
        });
    }

    private DeltaDesign Design() => new(
        [.. _columns.Select(r => r.ToColumn())],
        [.. _columns.Where(r => r.Partition).Select(r => r.Name.Trim())],
        [.. _constraints.Where(c => c.Name.Trim().Length > 0).Select(c => new DeltaConstraint(c.Name.Trim(), c.Check.Trim()))],
        _mapping,
        _widening);

    private Task DryRunAsync() => GuardAsync("Dry run: nothing is written…", async () =>
        _plan = await Lakes.PlanAsync(Chosen, _path.Trim(), Design()));

    private Task ApplyAsync() => GuardAsync("Writing the table's next version…", async () =>
    {
        var done = await Lakes.ApplyAsync(Chosen, _path.Trim(), Design());
        _ = Notes.SayAsync(done.Applied == true ? $"{done.Path} is at version {done.Version} now." : done.Summary);
        await LookAsync();
    });

    private void AddColumn()
    {
        _columns.Add(new DeltaColumnRow { Name = $"column_{_columns.Count + 1}" });
        Changed();
    }

    private void RemoveColumn(DeltaColumnRow row)
    {
        _columns.Remove(row);
        Changed();
    }

    private void AddConstraint()
    {
        _constraints.Add(new DeltaConstraintRow());
        Changed();
    }

    private void RemoveConstraint(DeltaConstraintRow row)
    {
        _constraints.Remove(row);
        Changed();
    }

    private async Task GuardAsync(string words, Func<Task> work)
    {
        _busyWords = words;
        _error = null;
        try
        {
            await work();
        }
        catch (ApiException error)
        {
            _error = error;
        }
        _busyWords = null;
    }
}
