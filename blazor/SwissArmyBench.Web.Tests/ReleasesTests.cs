using Bunit;

using Microsoft.Extensions.DependencyInjection;

using SwissArmyBench.Web.Api.Git;
using SwissArmyBench.Web.Layout;
using SwissArmyBench.Web.Pages.Scm;
using SwissArmyBench.Web.State;

using Xunit;

namespace SwissArmyBench.Web.Tests;

/// <summary>The Releases page and its dialog, over a made-up server: the versions with what changed, the unreleased
/// changes, behind with its rebase, a copy's line, the dialog's numbers and its required notes; and a server's notice
/// with two actions in the corner.</summary>
public sealed class ReleasesTests : AppTestContext
{
    private const string Connected = """
        {"signed_in": true, "account": "made-up-analyst", "device": false, "token_steps": [], "left_out": [".sab/data/ (kept rows)"],
         "checking": true, "project": {"name": "Orders", "folder": "/made/up/Orders"}, "copy": null, "connected": true,
         "repository": "made-up-analyst/orders", "url": "https://github.com/made-up-analyst/orders", "version": "1.1.0", "base": "1.1.0",
         "next": {"patch": "1.1.1", "minor": "1.2.0", "major": "2.0.0"}, "default": "patch", "first": false,
         "releases": [
           {"version": "1.1.0", "tag": "v1.1.0", "date": "2026-11-28T10:00:00Z", "who": "made-up-analyst", "notes": "Adds four",
            "url": "", "since": "1.0.0", "words": "1 file changed since 1.0.0",
            "files": [{"path": "notes.md", "change": "changed", "letter": "M", "added": 1, "removed": 0}]},
           {"version": "1.0.0", "tag": "v1.0.0", "date": "2026-11-27T10:00:00Z", "who": "made-up-analyst", "notes": "First cut",
            "url": "", "since": null, "words": "The first release: 2 files", "files": []}],
         "unreleased": {"count": 1, "words": "1 file changed since 1.1.0", "going": 5, "large": [],
                        "files": [{"path": "notes.md", "change": "changed", "letter": "M", "added": 2, "removed": 1}]},
         "behind": null, "conflicts": [], "top": "1 file changed since 1.1.0", "error": ""}
        """;

    private readonly CannedServer _server = new();

    public ReleasesTests()
    {
        Services.AddScoped(_ => new HttpClient(_server) { BaseAddress = new Uri("http://127.0.0.1:9/") });
        Services.AddScoped<GitClient>();
    }

    [Fact]
    public void TheVersionsTheirChangesAndTheUnreleasedOnesAreDrawn()
    {
        _server.Answer("GET /git/releases", Connected);
        var page = Render<ReleasesPage>();

        page.WaitForAssertion(() => Assert.Equal(2, page.FindAll(".release-card").Count));
        Assert.Equal("1.1.0", page.Find(".release-card .release-version").TextContent);
        Assert.Contains("Adds four", page.Find(".release-card .release-notes").TextContent);
        Assert.Equal("1 file changed since 1.1.0", page.Find(".releases-unreleased-words").TextContent);
        Assert.Contains("+2", page.Find(".releases-unreleased .release-counts").TextContent);
        Assert.Equal("yours", page.Find(".release-card .release-base").TextContent);
        page.Find(".release-card .release-files-toggle").Click();
        Assert.Equal("notes.md", page.Find(".release-card .release-path").TextContent);
        Assert.Empty(page.FindAll(".releases-new")); // History's Release a new version is the one (2026-12-02)
        Assert.Equal("history", page.Find(".releases-history").GetAttribute("href"));
        Assert.Contains("History's page", page.Find(".releases-where").TextContent);
    }

    [Fact]
    public void BehindSaysRebaseNeededAndTheReleaseWaits()
    {
        var behind = Connected
            .Replace("\"behind\": null", """ "behind": {"version": "1.2.0", "base": "1.1.0", "words": "Behind 1.2.0: rebase needed (your 1 unreleased change stay on top)", "line": "Bring in the newer release's changes; yours stay on top.", "files": [{"path": "notes.md", "change": "changed", "letter": "M", "added": 1, "removed": 0}], "overlap": ["notes.md"]}""", StringComparison.Ordinal)
            .Replace("\"top\": \"1 file changed since 1.1.0\"", "\"top\": \"Behind 1.2.0: rebase needed (your 1 unreleased change stay on top)\"", StringComparison.Ordinal);
        _server.Answer("GET /git/releases", behind);
        var page = Render<ReleasesPage>();

        page.WaitForAssertion(() => Assert.Contains("rebase needed", page.Find(".releases-behind h2").TextContent));
        Assert.Contains("Rebase onto 1.2.0", page.Find(".releases-rebase").TextContent);
        Assert.Contains("you changed it too", page.Find(".releases-behind .release-marked").TextContent);
        Assert.Contains("Rebase onto 1.2.0 first", page.Find(".releases-history").GetAttribute("title"));
        Assert.Contains("behind", page.Find(".releases-top").ClassList);
    }

    [Fact]
    public void ACopySaysSoAndOffersANewProject()
    {
        var copy = Connected.Replace("\"copy\": null", """ "copy": {"version": "1.0.0", "project": "/made/up/Orders", "repository": "made-up-analyst/orders", "words": "This is a read-only copy of release 1.0.0 of Orders: the working project is not changed. Copy into a new project to work on it."}""", StringComparison.Ordinal);
        _server.Answer("GET /git/releases", copy);
        var page = Render<ReleasesPage>();

        page.WaitForAssertion(() => Assert.Contains("read-only copy of release 1.0.0", page.Find(".releases-copy").TextContent));
        Assert.Empty(page.FindAll(".releases-history"));
        Assert.Single(page.FindAll(".releases-copy-new"));
    }

    [Fact]
    public void TheDialogShowsEachNumberAndNeedsNotes()
    {
        var status = System.Text.Json.JsonSerializer.Deserialize<ReleasesStatus>(Connected, Api.ApiClient.Json)!;
        var dialog = Render<ReleaseDialog>(p => p.Add(d => d.Status, status));

        var numbers = dialog.FindAll(".release-bump-number").Select(n => n.TextContent).ToList();
        Assert.Equal(["1.1.1", "1.2.0", "2.0.0"], numbers);
        Assert.True(dialog.Find(".release-go").HasAttribute("disabled"));
        Assert.Contains("Release 1.1.1", dialog.Find(".release-go").TextContent);
        dialog.Find(".release-bump[data-bump=minor] input").Change("minor");
        dialog.Find(".release-notes-input").Input("Adds the Q3 close");
        Assert.False(dialog.Find(".release-go").HasAttribute("disabled"));
        Assert.Contains("Release 1.2.0: Adds the Q3 close", dialog.Find(".release-going").TextContent);
    }

    [Fact]
    public void TheFirstReleaseOffers100And010()
    {
        var first = System.Text.Json.JsonSerializer.Deserialize<ReleasesStatus>(Connected, Api.ApiClient.Json)! with
        {
            First = true,
            Default = "major",
            Next = new Dictionary<string, string> { ["major"] = "1.0.0", ["minor"] = "0.1.0" },
        };
        var dialog = Render<ReleaseDialog>(p => p.Add(d => d.Status, first));

        Assert.Equal(["1.0.0", "0.1.0"], dialog.FindAll(".release-bump-number").Select(n => n.TextContent).ToList());
        Assert.Contains("Release 1.0.0", dialog.Find(".release-go").TextContent);
    }

    [Fact]
    public void AServersNoticeCarriesItsTwoActions()
    {
        JSInterop.Setup<string?>("sab.windowName").SetResult(WhatsNewState.MainWindow);
        var notes = Get<Notes>();
        Render<ActionNotices>();
        Get<LiveUpdates>().Notice("""{"type": "action_notice", "text": "sam released 1.3.0: Adds the Q3 close", "actions": [{"label": "See what changed", "to": "x-scm?version=1.3.0"}, {"label": "Open as a copy", "to": "x-scm?open=1.3.0"}, {"label": "Elsewhere", "to": "https://example.com"}]}""");

        var note = Assert.Single(notes.Shown);
        Assert.Equal("sam released 1.3.0: Adds the Q3 close", note.Words);
        Assert.Equal(["See what changed", "Open as a copy"], note.Actions!.Select(a => a.Label).ToList());
    }
}
