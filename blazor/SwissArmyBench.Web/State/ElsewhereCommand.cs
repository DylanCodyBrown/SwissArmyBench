namespace SwissArmyBench.Web.State;

/// <summary>One command offered on every page (State/EverywhereCommands): run by going to <see cref="Page"/> and
/// running that page's own command <see cref="Runs"/> there.</summary>
public sealed record ElsewhereCommand(
    string Id,
    string Group,
    string Title,
    string Page,
    string Runs,
    string? Keys = null)
{
    /// <summary>The page's own name in an address's terms ("" for Home).</summary>
    public string PageName => EverywhereCommands.PageOf(Page);
}
