using System.Text.Json;

using SwissArmyBench.Web.Api.Grids;

namespace SwissArmyBench.Web.Pages.Grids;

/// <summary>The table's one sort step as the headers' arrows (the owner, 2026-11-29: "Edit the one sort"): the last
/// sort step with nothing after it that changes the columns, the one a header click edits (domain/steps.py
/// with_header_sort holds the same rule; the server decides, this only draws it).</summary>
public static class HeaderSort
{
    private static readonly HashSet<string> _sameColumns = ["filter", "sort", "limit", "distinct"];

    /// <summary>The keys ([column, "asc"|"desc"]) of the sort step a header click edits, or none.</summary>
    public static IReadOnlyList<IReadOnlyList<string>> Keys(IReadOnlyList<GridStep> steps)
    {
        for (var at = steps.Count - 1; at >= 0; at--)
        {
            var step = steps[at];
            if (!_sameColumns.Contains(step.Kind))
            {
                return [];
            }
            if (step.Kind == "sort" && step.Enabled)
            {
                return Read(step.Params);
            }
        }
        return [];
    }

    private static List<IReadOnlyList<string>> Read(JsonElement parameters)
    {
        if (parameters.ValueKind != JsonValueKind.Object || !parameters.TryGetProperty("keys", out var keys) || keys.ValueKind != JsonValueKind.Array)
        {
            return [];
        }
        return
        [
            .. keys.EnumerateArray()
                .Where(k => k.ValueKind == JsonValueKind.Array && k.GetArrayLength() == 2)
                .Select(k => (IReadOnlyList<string>)[k[0].GetString() ?? string.Empty, k[1].GetString() ?? "asc"]),
        ];
    }
}
