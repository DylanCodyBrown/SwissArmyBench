using Bunit;

using Microsoft.Extensions.DependencyInjection;

using SwissArmyBench.Web.Api.Projects;
using SwissArmyBench.Web.Components;
using SwissArmyBench.Web.Layout;
using SwissArmyBench.Web.Pages.Home;
using SwissArmyBench.Web.Pages.Settings;
using SwissArmyBench.Web.State;

using Xunit;

namespace SwissArmyBench.Web.Tests;

/// <summary>A team on a file share (the owner, 2026-11-28): the Team box's team folder choices and a joined folder's
/// line (and the one said while it cannot be reached), the Join dialog's Find team folders and Start's question, the
/// guard's notice (Review, Keep their change, Put mine back, Show the difference), who is here, and the card's
/// "Changed outside the app". Made-up teams, folders and people.</summary>
public sealed class TeamFolderTests : AppTestContext
{
    private const string Share = @"\\made-up-files\share\Team";

    private const string NoTeam = """
        {"state": "none", "local_projects": "/home/made-up/Projects", "local_projects_default": true,
         "library_folder": "/home/made-up/.swissarmybench/library", "library_default": true, "shared_folder": null}
        """;

    private const string Found = """
        {"folders": [
          {"path": "\\\\made-up-files\\share\\Team", "name": "Finance team", "kind": "marker", "reachable": true,
           "projects": 3, "why": "a mapped network drive", "joined": false},
          {"path": "T:\\Old", "name": "Old team", "kind": "marker", "reachable": false, "projects": 0,
           "why": "a team folder joined before", "joined": false}],
         "words": "1 team folder found.", "stopped": null, "roots": 4}
        """;

    private const string Guarded = """
        {"project": "/made-up/Close", "count": 2, "words": "2 files were changed outside Swiss Army Bench: orders.sql, README.md",
         "files": [
           {"path": "scripts/orders.sql", "state": "changed", "keep": true, "restore": true, "diff": true, "by": "Sam"},
           {"path": "README.md", "state": "deleted", "keep": true, "restore": true, "diff": false}]}
        """;

    private readonly CannedServer _server = new CannedServer()
        .Answer("GET /team", NoTeam)
        .Answer("POST /team/find", Found)
        .Answer("POST /team/join", """{"joined": "Finance team", "folder": "\\\\made-up-files\\share\\Team"}""")
        .Answer("GET /project", """{"project": {"name": "Close", "path": "/made-up/Close", "type": "bi", "dirty": false, "autosave": true}, "loose": false}""")
        .Answer("GET /project/guard", Guarded)
        .Answer("POST /project/guard", """{"project": "/made-up/Close", "files": [], "count": 0, "words": null}""")
        .Answer("GET /presence", """{"here": [{"name": "Sam", "computer": "LAPTOP-7", "page": "scripts", "file": "scripts/orders.sql", "seconds_ago": 4}], "words": "Sam is in this project: orders.sql"}""");

    public TeamFolderTests()
    {
        Services.AddScoped(_ => new HttpClient(_server) { BaseAddress = new Uri("http://127.0.0.1:9/") });
    }

    [Fact]
    public void WithNoTeamTheBoxOffersTeamFoldersOnly()
    {
        var box = Render<TeamBox>();

        box.WaitForAssertion(() => Assert.NotNull(box.Find(".team-folder-join-open")));
        Assert.Contains("Join a team folder…", box.Find(".team-folder-join-open").TextContent);
        Assert.Contains("Start a team folder…", box.Find(".team-folder-start-open").TextContent);
        Assert.Contains("Find team folders", box.Find(".team-folder-find").TextContent);
        Assert.Empty(box.FindAll(".team-join, .team-start, .team-pull, .team-push")); // a team held in GitHub went
        Assert.DoesNotContain("GitHub", box.Markup, StringComparison.Ordinal);
    }

    [Fact]
    public void AnOlderGitHubTeamPutAwayIsSaidOnce()
    {
        _server.Answer("GET /team", NoTeam.Replace("\"shared_folder\": null", """
            "shared_folder": null, "moved": "Teams now live in a team folder on a file share; your GitHub team's copy is left at /made-up/state/team/acme-library. Start a team folder… or Join a team folder… in Settings, Team."
            """));
        var box = Render<TeamBox>();

        box.WaitForAssertion(() => Assert.Contains("your GitHub team's copy is left at /made-up/state/team/acme-library", box.Find(".team-moved").TextContent));
        Assert.NotNull(box.Find(".team-folder-start-open"));
    }

    [Fact]
    public void AJoinedTeamFolderSaysItsNameAndPathAndWhenItCannotBeReached()
    {
        _server.Answer("GET /team", NoTeam.Replace("\"state\": \"none\"", "\"state\": \"joined\"").Replace("\"shared_folder\": null", """
            "shared_folder": null, "team": {"kind": "folder", "name": "Finance team", "folder": "\\\\made-up-files\\share\\Team",
             "reachable": false, "words": "Team folder: Finance team (\\\\made-up-files\\share\\Team)",
             "offline": "The team folder cannot be reached (off the network, or the VPN is down)."}
            """));
        var box = Render<TeamBox>();

        box.WaitForAssertion(() => Assert.Equal($"Team folder: Finance team ({Share})", box.Find(".team-name-words").TextContent));
        Assert.Contains("cannot be reached", box.Find(".team-offline").TextContent);
        Assert.Empty(box.FindAll(".team-pull"));
    }

    [Fact]
    public void FindTeamFoldersListsEachWithItsFactsAndJoinsOne()
    {
        var dialog = Render<TeamFolderDialog>(p => p.Add(d => d.Action, "join").Add(d => d.FindAtOnce, true));

        dialog.WaitForAssertion(() => Assert.Equal(2, dialog.FindAll(".team-found-item").Count));
        var items = dialog.FindAll(".team-found-item");
        Assert.Contains("3 projects · a mapped network drive", items[0].TextContent);
        Assert.Contains("Can't be reached now", items[1].TextContent);
        Assert.True(items[1].QuerySelector(".team-found-join")!.HasAttribute("disabled"));

        dialog.Find(".team-found-join").Click();

        dialog.WaitForAssertion(() => Assert.Contains("Team folder: Finance team", dialog.Find(".team-joined-title").TextContent));
        Assert.Contains(_server.Asked, a => a.Route == "POST /team/join" && a.Body.Contains("made-up-files", StringComparison.Ordinal));
    }

    [Fact]
    public void StartAsksOnceWhetherTheLibraryGoesIn()
    {
        _server.Answer("POST /team/start", """{"ask": {"question": "Start Ops in /made-up/share? Copy this computer's library into it once (2 items)?", "choices": []}}""");
        var dialog = Render<TeamFolderDialog>(p => p.Add(d => d.Action, "start"));

        dialog.Find(".team-folder-name").Input("Ops");
        dialog.Find(".team-folder-path").Input("/made-up/share");
        dialog.Find(".team-folder-start").Click();

        dialog.WaitForAssertion(() => Assert.Contains("Copy this computer's library", dialog.Find(".team-folder-question").TextContent));
        _server.Answer("POST /team/start", """{"started": "Ops", "folder": "/made-up/share"}""");
        dialog.Find(".team-folder-copy").Click();

        dialog.WaitForAssertion(() => Assert.Contains("Team folder: Ops", dialog.Find(".team-joined-title").TextContent));
        Assert.Contains(_server.Asked, a => a.Route == "POST /team/start" && a.Body.Contains("\"copy\":true", StringComparison.Ordinal));
    }

    [Fact]
    public async Task TheGuardIsAskedOnlyWithAProjectOpenAsync()
    {
        var bar = Render<GuardBar>();

        Assert.DoesNotContain(_server.Asked, a => a.Route == "GET /project/guard");
        Assert.Empty(bar.FindAll(".guard-bar"));
        await Get<ProjectState>().RefreshAsync();
        bar.WaitForAssertion(() => Assert.Contains(_server.Asked, a => a.Route == "GET /project/guard"));
    }

    [Fact]
    public async Task TheGuardSaysWhatChangedOutsideAndPutsMineBackAsync()
    {
        await Get<ProjectState>().RefreshAsync();
        var bar = Render<GuardBar>();

        bar.WaitForAssertion(() => Assert.StartsWith("2 files were changed outside Swiss Army Bench", bar.Find(".guard-bar-words").TextContent, StringComparison.Ordinal));
        bar.Find(".guard-bar-review").Click();
        var files = bar.FindAll(".guard-file");
        Assert.Equal(2, files.Count);
        Assert.Contains("Changed by Sam", files[0].TextContent);
        Assert.Contains("Deleted", files[1].TextContent);
        Assert.NotNull(files[0].QuerySelector(".guard-diff"));
        Assert.Null(files[1].QuerySelector(".guard-diff"));

        files[1].QuerySelector(".guard-restore")!.Click();

        bar.WaitForAssertion(() => Assert.Empty(bar.FindAll(".guard-bar")));
        Assert.Contains(_server.Asked, a => a.Route == "POST /project/guard" && a.Body.Contains("\"restore\"", StringComparison.Ordinal) && a.Body.Contains("README.md", StringComparison.Ordinal));
        Get<LiveUpdates>().Notice($$"""{"type": "project_guard", "words": "1 file was changed outside Swiss Army Bench: data.ipynb", "files": [{"path": "data.ipynb", "state": "changed", "restore": true, "diff": true}]}""");
        bar.WaitForAssertion(() => Assert.Contains("data.ipynb", bar.Find(".guard-bar-words").TextContent));
    }

    [Fact]
    public void WhoIsHereAndTheCardSayingChangedOutside()
    {
        var line = Render<PresenceLine>();
        line.WaitForAssertion(() => Assert.Equal("Sam is in this project: orders.sql", line.Find(".presence-words").TextContent));
        Assert.Contains("Sam (LAPTOP-7): scripts/orders.sql", line.Find(".presence-line").GetAttribute("title"));
        Get<LiveUpdates>().Notice("""{"type": "presence", "here": [], "words": null}""");
        line.WaitForAssertion(() => Assert.Empty(line.FindAll(".presence-line")));

        var card = new ProjectCard(
            "/made-up/Close", "Close", null, false, "shared", false, "bi", "BI", null, null, new ProjectCounts(1, 1, 1, 1), [], Outside: true);
        var view = Render<ProjectCardView>(p => p.Add(c => c.Card, card));
        Assert.Equal("Changed outside the app", view.Find("[data-fact=outside]").TextContent);
    }
}
