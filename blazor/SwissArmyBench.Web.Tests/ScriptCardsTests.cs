using Bunit;

using SwissArmyBench.Web.Api.Workbench;
using SwissArmyBench.Web.Pages.Workbench;

using Xunit;

namespace SwissArmyBench.Web.Tests;

/// <summary>The Scripts and Notebooks pages with no document open (the owner, 2026-12-01, 2026-12-02): no New or Open…
/// button (the top bar's are the ones), and each card's button, on both pages, as the server said what its file may
/// do: Delete to the trash, Delete from the library (a connection or a key vault), or Remove from Recent.</summary>
public sealed class ScriptCardsTests : AppTestContext
{
    private static readonly RecentFile _own = new() { Path = "/made/up/shop/scripts/tidy.py", Exists = true, Delete = LandingCard.Trash };
    private static readonly RecentFile _connection = new() { Path = "/made/up/library/connections/edp.blade.py", Exists = true, Delete = LandingCard.Library, LibraryName = "edp", LibraryKind = "connection" };
    private static readonly RecentFile _vault = new() { Path = "/made/up/library/vaults/team_vault.blade.py", Exists = true, Delete = LandingCard.Library, LibraryName = "team_vault", LibraryKind = "vault" };
    private static readonly RecentFile _other = new() { Path = "/made/up/elsewhere/API.py", Exists = true };

    private IRenderedComponent<WorkbenchLanding> Landing(string page, params RecentFile[] recent) =>
        Render<WorkbenchLanding>(p => p.Add(l => l.Page, page).Add(l => l.Recent, recent));

    [Fact]
    public void Neither_page_draws_new_or_open_with_cards_or_without()
    {
        foreach (var page in new[] { "scripts", "notebooks" })
        {
            Assert.Empty(Landing(page).FindAll("button"));
            Assert.DoesNotContain(Landing(page, _other).FindAll("button"), b => b.TextContent.Contains("New", StringComparison.Ordinal));
        }
        // The empty state says in words where they are: the top bar's New (its words as the page names them) and Open….
        Assert.Contains("New file", Landing("scripts").Find(".empty-state").TextContent, StringComparison.Ordinal);
        var notebooks = Render<WorkbenchLanding>(p => p.Add(l => l.Page, "notebooks").Add(l => l.NewWords, "New notebook"));
        Assert.Contains("New notebook, or open one from this computer with Open…, both above", notebooks.Find(".empty-state").TextContent, StringComparison.Ordinal);
    }

    [Fact]
    public void Each_card_has_its_button_named_by_what_it_does()
    {
        var landing = Landing("scripts", _own, _connection, _vault, _other);
        var names = landing.FindAll(".wb-doc-card-action").Select(b => b.GetAttribute("aria-label"));
        Assert.Equal(["Delete tidy.py", "Delete edp from your library", "Delete team_vault from your library", "Remove API.py from Recent"], names);
        // A button beside the card's link, never inside it: a click on it never opens the card.
        Assert.Empty(landing.FindAll("a .wb-doc-card-action"));
        // The Notebooks page's cards have the same button (2026-12-02).
        var notebook = new RecentFile { Path = "/made/up/shop/sums.ipynb", Exists = true, Delete = LandingCard.Trash };
        var other = new RecentFile { Path = "/made/up/elsewhere/a.ipynb", Exists = true };
        Assert.Equal(["Delete sums.ipynb", "Remove a.ipynb from Recent"], Landing("notebooks", notebook, other).FindAll(".wb-doc-card-action").Select(b => b.GetAttribute("aria-label")));
    }

    [Fact]
    public void A_button_hands_its_card_to_the_page()
    {
        LandingCard? pressed = null;
        var landing = Render<WorkbenchLanding>(p => p.Add(l => l.Page, "scripts").Add(l => l.Recent, [_connection]).Add(l => l.OnCardAction, c => pressed = c));
        landing.Find(".wb-doc-card-action").Click();
        Assert.Equal(("edp", LandingCard.Library), (pressed?.LibraryName, pressed?.Delete));
    }

    [Fact]
    public void The_question_says_what_each_kind_does()
    {
        Assert.Equal(("Delete tidy.py?", "tidy.py goes to the trash.", "Move to the trash"), LandingCard.Of(_own).Question);
        Assert.Equal(
            ("Delete the edp connection?", "It is deleted from your library, for every project, with its saved passwords. This cannot be undone.", "Delete"),
            LandingCard.Of(_connection).Question);
        var vault = LandingCard.Of(_vault).Question;
        Assert.Equal("Delete the team_vault key vault?", vault?.Title);
        Assert.Contains("Its variables stop being set.", vault?.Words, StringComparison.Ordinal);
        Assert.Null(LandingCard.Of(_other).Question); // Remove from Recent deletes nothing: no question
    }

    [Fact]
    public void A_project_card_is_deleted_as_the_files_pane_deletes_it()
    {
        var own = new TreeFile("scripts/load.py", "load.py", "/made/up/shop/scripts/load.py", "load", null, ReadOnly: false);
        var made = own with { MadeFrom = "data.ipynb" };
        Assert.Equal(LandingCard.Trash, LandingCard.Of(own, "shop").Delete);
        Assert.False(LandingCard.Of(made, "shop").HasAction); // not a recent entry, nothing to delete
    }
}
