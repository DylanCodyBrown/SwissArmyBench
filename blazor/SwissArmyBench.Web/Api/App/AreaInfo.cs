namespace SwissArmyBench.Web.Api.App;

/// <summary>A rail area a built-in feature adds (GET /app/areas): its name, icon, page and footer mark; when it shows,
/// in words; whether the rail draws it now (the backend decides: 2026-11-29, "Show when relevant"); and a way to
/// make it relevant (Home's project card and the palette). Every one stays in the palette.</summary>
public sealed record AreaInfo(
    string Area,
    string Name,
    string Icon,
    string? Panel = null,
    string? Mark = null,
    string? When = null,
    bool Shown = true,
    AreaAction? Action = null)
{
    /// <summary>The area's page in this app.</summary>
    public string Route => $"x-{Area}";
}
