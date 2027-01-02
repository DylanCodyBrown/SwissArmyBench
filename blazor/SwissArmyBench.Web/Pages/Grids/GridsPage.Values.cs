using System.Text.Json;

using SwissArmyBench.Web.Api;
using SwissArmyBench.Web.Components;

namespace SwissArmyBench.Web.Pages.Grids;

/// <summary>A cell's whole value (the classic valueViewer.ts: a double-click, Enter or F2 on a cell, the menu's View
/// value) and a column's profile (what the grid page sent to the Analyze board went with it, 2027-01-01).</summary>
public partial class GridsPage
{
    private const string ViewValue = "view-value";
    private const string ColumnProfile = "column-profile";

    private (string Title, JsonElement Value)? _viewing;
    private string? _profileColumn;

    private async Task ViewCellAsync(GridPoint at)
    {
        if (_grid is null)
        {
            return;
        }
        var value = await _grid.CellAsync(at.Row, at.Column);
        _viewing = ($"{at.Column}, row {at.Row + 1:N0}", value);
        _dialog = ViewValue;
        StateHasChanged();
    }

    private void OpenProfile(string column)
    {
        _profileColumn = column;
        _dialog = ColumnProfile;
    }

    private async Task FilterFromProfileAsync(object step)
    {
        await AddStepAsync(("filter", step));
        if (_error is null)
        {
            var column = JsonSerializer.SerializeToElement(step, ApiClient.Json).GetProperty("column").GetString();
            _ = Notes.SayAsync($"Added a filter step on {column}.");
        }
    }

    /// <summary>A LIST or STRUCT column unnested: a SQL step the server writes.</summary>
    private Task UnnestAsync(string column) =>
        ChangedAsync(() => Api.PostAsync<Api.Grids.GridInfo>($"/grids/{ApiClient.Part(_active!)}/unnest", new { column }));
}
