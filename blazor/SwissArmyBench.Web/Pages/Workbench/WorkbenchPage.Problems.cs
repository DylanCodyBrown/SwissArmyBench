using Microsoft.AspNetCore.Components.Web;

using SwissArmyBench.Web.Components;

namespace SwissArmyBench.Web.Pages.Workbench;

// The status bar's Problems (the classic workbenchStatusBar.ts): its count, and a click lists every problem of the
// document in front ("cell 3, line 2: ..."), each a click to its place; Check with Ruff too: install ruff… when the
// document's Python has no Ruff.
public partial class WorkbenchPage
{
    private const int ProblemWordsMax = 120;
    private const int MostListed = 15;
    private const int MenuLinePixels = 30;
    private const int MenuEdgePixels = 8;

    private async Task ProblemsMenuAsync(MouseEventArgs at)
    {
        if (Front is not { } doc)
        {
            return;
        }
        List<(string Place, CodeEditor Editor, Func<int, int, Task> Go)> editors = doc.NotebookView is { } nb
            ? nb.Editors().Select(e => (e.Place, e.Editor, (Func<int, int, Task>)((l, c) => nb.RevealAsync(e.Cell, l, c)))).ToList()
            : (doc.ScriptView?.Editor ?? doc.SqlView?.Editor) is { } script ? [(string.Empty, script, (l, c) => script.RevealAsync(l, c))] : [];
        List<MenuEntry> entries = [];
        var ruff = false;
        var style = 0;
        foreach (var (place, editor, go) in editors)
        {
            var problems = await editor.ProblemsAsync();
            entries.AddRange(problems.Select(p => new MenuEntry(
                $"{(place.Length > 0 ? $"{place}, " : string.Empty)}line {p.Line}: {Cut(p.Message.Replace('\n', ' '))}", "problem", () => go(p.Line, p.Col))));
            ruff = ruff || await editor.RuffMissingAsync();
            style += await editor.StyleHintsAsync();
        }
        var listed = entries.Count;
        if (listed > MostListed)
        {
            entries = [.. entries.Take(MostListed), new MenuEntry($"{listed - MostListed} more: each is marked on its line", "info", () => Task.CompletedTask)];
        }
        if (entries.Count == 0)
        {
            entries.Add(new MenuEntry("No problems", "check", () => Task.CompletedTask));
        }
        if (style > 0 && doc.ScriptView is { } shown)
        {
            entries.Add(new MenuEntry($"{style} style hint{(style == 1 ? string.Empty : "s")}: Format the document", "align",
                () => IdeAsync(doc, new IdeMove("format", shown.Text, 1, 1, string.Empty)), Keys: "Shift+Alt+F"));
        }
        if (ruff)
        {
            entries.Add(MenuEntry.Separator);
            entries.Add(new MenuEntry("Check with Ruff too: install ruff…", "plus", InstallRuffAsync));
        }
        // Above the status bar, always inside the window: its whole height (its heading and a note line too) up from
        // the click, never past the window's top (a long list scrolls: workbench.css).
        var tall = (entries.Count + 3) * MenuLinePixels;
        _menu = new ShownMenu("Problems", entries, at.ClientX, Math.Max(MenuEdgePixels, at.ClientY - MenuEdgePixels - tall));
    }

    private static string Cut(string words) => words.Length > ProblemWordsMax ? $"{words[..ProblemWordsMax]}…" : words;

    private Task InstallRuffAsync() => GuardAsync(async () =>
    {
        await EnvironmentApi.InstallAsync("ruff");
        await Notes.SayAsync("Ruff is installed: the code is checked with it too.");
    });

    private void Problems(OpenDocument doc, int count) => _problems[doc.Key] = count;

    private string ProblemWords(OpenDocument doc) => _problems.GetValueOrDefault(doc.Key) switch
    {
        0 => string.Empty,
        1 => "1 problem",
        var n => $"{n} problems",
    };
}
