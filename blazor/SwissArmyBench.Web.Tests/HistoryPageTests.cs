using Bunit;

using Microsoft.Extensions.DependencyInjection;

using SwissArmyBench.Web.Api.Git;
using SwissArmyBench.Web.Api.History;
using SwissArmyBench.Web.Api.SessionLog;
using SwissArmyBench.Web.Pages.Session;

using Xunit;

namespace SwissArmyBench.Web.Tests;

/// <summary>History (the Session page was; the owner, 2026-12-02): one collapsible tree, release, session, change,
/// comment; Unreleased and the session open now unfolded by default, the rest folded; Expand all and Collapse all;
/// a search unfolds exactly the branches holding a match and marks it; a change's sides labelled, a data file's
/// fingerprints instead. Made-up data.</summary>
public sealed class HistoryPageTests : AppTestContext
{
    private const string Tree = """
        {"project": "/made/up/Orders", "unreleased": 1, "draft": "load.py", "open": ["s2"], "version": "v1",
         "releases": [
           {"version": "Unreleased", "id": "", "changes": 1, "sessions": [
             {"id": "s2", "who": "Avery Lin", "kind": "person", "started": "2026-12-02T10:00:00Z", "open": true, "seconds": 600,
              "title": "load.py: load_orders", "words": "load.py: load_orders", "changes": 1}]},
           {"version": "1.0.0", "id": "r1", "notes": "First cut\nmore", "who": "Avery Lin", "time": "2026-12-01T10:00:00Z", "changes": 2, "sessions": [
             {"id": "s1", "who": "Claude Opus 5.5", "agent": true, "kind": "agent", "started": "2026-12-01T09:00:00Z", "seconds": 300,
              "purpose": "Tidy the loader", "title": "tax.py: vat_rate", "words": "tax.py: vat_rate", "changes": 2}]}]}
        """;

    private const string Unreleased = """
        {"session": {"id": "s2", "who": "Avery Lin", "words": "load.py: load_orders"},
         "changes": [{"id": "c3", "session": "s2", "kind": "file", "action": "edited", "target": "load.py", "words": "Edited load.py: 1 line added, in load_orders()"}],
         "comments": []}
        """;

    private const string Found = """
        {"project": "/made/up/Orders", "mode": "hybrid", "count": 1, "note": "Searching by keywords only: the meaning model is not downloaded yet.",
         "results": [{"version": "1.0.0", "id": "r1", "notes": "First cut", "sessions": [
           {"id": "s1", "who": "Claude Opus 5.5", "agent": true, "words": "tax.py: vat_rate",
            "found": [{"id": "c1", "session": "s1", "kind": "file", "action": "edited", "target": "tax.py", "words": "Edited tax.py: 1 line added, 1 removed, in tax()", "matched": "words", "why": ["difference"]}]}]}]}
        """;

    private readonly CannedServer _server = new();

    public HistoryPageTests()
    {
        _server.Answer("GET /session-log", """{"entries": [], "who": "both", "follow": true, "counts": {"agent": 0, "user": 0}}""")
            .Answer("GET /history", Tree)
            .Answer("GET /history/sessions/s2", Unreleased)
            .Answer("GET /history/sessions/s1", Unreleased.Replace("s2", "s1", StringComparison.Ordinal).Replace("c3", "c1", StringComparison.Ordinal))
            .Answer("GET /history/releases/unreleased", """{"version": "Unreleased", "id": "", "comments": []}""")
            .Answer("GET /history/releases/1.0.0", """{"version": "1.0.0", "id": "r1", "comments": [{"id": "m1", "on": "release", "target": "r1", "words": "Shipped", "author": {"name": "Avery Lin", "login": "avery-lin"}}]}""")
            .Answer("GET /history/search", Found)
            .Answer("GET /git/releases", """{"signed_in": false, "project": {"name": "Orders", "folder": "/made/up/Orders"}, "connected": false, "local": true, "next": {"major": "1.0.0", "minor": "0.1.0"}, "default": "major", "first": true}""");
        Services.AddScoped(_ => new HttpClient(_server) { BaseAddress = new Uri("http://127.0.0.1:9/") });
        Services.AddScoped<SessionLogClient>();
        Services.AddScoped<HistoryClient>();
        Services.AddScoped<GitClient>();
    }

    private static string Expanded(IRenderedComponent<SessionPage> page, string key) =>
        page.Find($".history-tree [data-key='{key}']").GetAttribute("aria-expanded") ?? string.Empty;

    [Fact]
    public void UnreleasedAndTheOpenSessionAreUnfoldedTheRestFolded()
    {
        var page = Render<SessionPage>();

        page.WaitForAssertion(() => Assert.Equal("true", Expanded(page, "r:")));
        Assert.Equal("History · Orders", page.Find(".page-header-title").TextContent);
        Assert.Equal("true", Expanded(page, "s:s2@"));
        Assert.Equal("false", Expanded(page, "r:r1"));
        page.WaitForAssertion(() => Assert.Contains("in load_orders()", page.Find("[data-change='c3'] .history-line").TextContent));
        Assert.Contains("First cut", page.Find("[data-version='1.0.0'] .history-notes").TextContent);
        Assert.DoesNotContain("more", page.Find("[data-version='1.0.0'] .history-notes").TextContent);
        Assert.NotEmpty(page.FindAll(".history-release"));

        page.Find("[data-key='r:r1']").Click();
        page.WaitForAssertion(() => Assert.Equal("true", Expanded(page, "r:r1")));
        Assert.Contains("Tidy the loader", page.Find("[data-session='s1'] .history-purpose").TextContent);
        Assert.Equal("tax.py: vat_rate", page.Find("[data-session='s1'] .history-title").TextContent);
        Assert.Contains("1", page.Find("[data-version='1.0.0'] .history-comment-count").TextContent);
    }

    [Fact]
    public void ExpandAllAndCollapseAll()
    {
        var page = Render<SessionPage>();
        page.WaitForAssertion(() => Assert.Equal("true", Expanded(page, "r:")));

        page.Find(".history-expand").Click();
        page.WaitForAssertion(() => Assert.Equal("true", Expanded(page, "s:s1@r1")));
        Assert.Equal("true", Expanded(page, "r:r1"));

        page.Find(".history-collapse").Click();
        Assert.Equal("false", Expanded(page, "r:"));
        Assert.Equal("false", Expanded(page, "r:r1"));
        Assert.Empty(page.FindAll(".history-session-row"));
    }

    [Fact]
    public void ASearchOpensOnlyTheBranchesHoldingAMatchAndMarksIt()
    {
        var page = Render<SessionPage>();
        page.WaitForAssertion(() => Assert.Equal("true", Expanded(page, "r:")));

        page.Find(".history-search").Input("vat");
        page.Find(".history-search").KeyDown("Enter");

        page.WaitForAssertion(() => Assert.Single(page.FindAll(".history-release-row")));
        Assert.Equal("true", Expanded(page, "r:r1"));
        Assert.Equal("true", Expanded(page, "s:s1@r1"));
        Assert.Single(page.FindAll(".history-change-row.matched"));
        Assert.Equal("by words", page.Find("[data-change='c1'] .history-how").TextContent);
        Assert.Equal("vat", page.Find("[data-session='s1'] mark.history-match").TextContent);
        Assert.Contains("keywords only", page.Find(".history-found").TextContent);

        page.Find(".history-search").KeyDown("Escape");
        page.WaitForAssertion(() => Assert.Equal(2, page.FindAll(".history-release-row").Count));
        Assert.Equal("true", Expanded(page, "r:"));
        Assert.Equal("false", Expanded(page, "r:r1"));
    }

    [Fact]
    public void ADifferencesSidesAreLabelledAndADataFileShowsItsFingerprints()
    {
        var data = System.Text.Json.JsonSerializer.Deserialize<HistoryChangeView>("""
            {"change": {"id": "c9", "kind": "file", "action": "edited", "target": "sales.csv", "words": "Edited sales.csv (a data file: its fingerprint and size kept)", "note": "a data file: its fingerprint and size kept"},
             "sides": {"left": {"label": "Before", "when": "2026-12-02T14:02:00Z", "text": "fingerprint aaaa\nsize 800 bytes"},
                       "right": {"label": "After", "when": "2026-12-02T14:03:00Z", "text": "fingerprint bbbb\nsize 900 bytes"},
                       "file": "sales.csv", "language": "plaintext", "added": 0, "removed": 0, "words": "Edited sales.csv"},
             "session": {"id": "s1", "who": "Claude Opus 5.5", "agent": true}, "release": "Unreleased", "comments": [],
             "fingerprints": {"before": "aaaa", "after": "bbbb", "was_size": 800, "size": 900, "note": "a data file: its fingerprint and size kept"}}
            """, Api.ApiClient.Json)!;
        var labelled = HistoryClient.Labelled(data);
        Assert.StartsWith("Before, ", labelled.Left.Label, StringComparison.Ordinal);
        Assert.EndsWith(", Claude Opus 5.5 · agent", labelled.Right.Label, StringComparison.Ordinal);
        Assert.StartsWith("After, ", labelled.Right.Label, StringComparison.Ordinal);

        var panel = Render<HistoryDiffPanel>(p => p.Add(d => d.View, data));

        Assert.Contains("size 800 bytes", panel.Find(".history-fingerprints .side-left").TextContent);
        Assert.Contains("size 900 bytes", panel.Find(".history-fingerprints .side-right").TextContent);
        Assert.Contains("no text to compare", panel.Find(".history-fingerprints-note").TextContent);
        Assert.Empty(panel.FindAll(".query-diff"));
    }
}
