using Bunit;

using SwissArmyBench.Web.Api.Workbench;
using SwissArmyBench.Web.Pages.Workbench;

using Xunit;

namespace SwissArmyBench.Web.Tests;

/// <summary>The Scripts page with no document open (the owner, 2026-12-01): no New script button (the top bar's
/// New file is the one), and each card's button as the server said what its file may do: Delete to the trash,
/// Remove from the library (a connection or a key vault), or Remove from Recent.</summary>
public sealed class ScriptCardsTests : AppTestContext
{
    private static readonly RecentFile _own = new() { Path = "/made/up/shop/scripts/tidy.py", Exists = true, Delete = LandingCard.Trash };
    private static readonly RecentFile _connection = new() { Path = "/made/up/library/connections/edp.blade.py", Exists = true, Delete = LandingCard.Library, LibraryName = "edp", LibraryKind = "connection" };
    private static readonly RecentFile _vault = new() { Path = "/made/up/library/vaults/team_vault.blade.py", Exists = true, Delete = LandingCard.Library, LibraryName = "team_vault", LibraryKind = "vault" };
    private static readonly RecentFile _other = new() { Path = "/made/up/elsewhere/API.py", Exists = true };

    private IRenderedComponent<WorkbenchLanding> Landing(string page, params RecentFile[] recent) =>
        Render<WorkbenchLanding>(p => p.Add(l => l.Page, page).Add(l => l.Recent, recent));

    [Fact]
    public void The_scripts_page_has_no_new_script_button_with_cards_or_without()
    {
        Assert.DoesNotContain(Landing("scripts").FindAll("button"), b => b.TextContent.Contains("New script", StringComparison.Ordinal));
        Assert.DoesNotContain(Landing("scripts", _other).FindAll("button"), b => b.TextContent.Contains("New", StringComparison.Ordinal));
        Assert.Contains("New file", Landing("scripts").Find(".empty-state").TextContent, StringComparison.Ordinal);
        // The Notebooks page shares the component and keeps its New notebook (the owner's word was the Scripts page's).
        Assert.Contains(Landing("notebooks").FindAll("button"), b => b.TextContent.Contains("New notebook", StringComparison.Ordinal));
    }

    [Fact]
    public void Each_card_has_its_button_named_by_what_it_does()
    {
        var landing = Landing("scripts", _own, _connection, _vault, _other);
        var names = landing.FindAll(".wb-doc-card-action").Select(b => b.GetAttribute("aria-label"));
        Assert.Equal(["Delete tidy.py", "Remove edp from your library", "Remove team_vault from your library", "Remove API.py from Recent"], names);
        // A button beside the card's link, never inside it: a click on it never opens the card.
        Assert.Empty(landing.FindAll("a .wb-doc-card-action"));
        Assert.Empty(Landing("notebooks", new RecentFile { Path = "/made/up/a.ipynb", Exists = true }).FindAll(".wb-doc-card-action"));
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
            ("Remove the edp connection?", "It is removed from your library, for every project, with its saved passwords. This cannot be undone.", "Remove"),
            LandingCard.Of(_connection).Question);
        var vault = LandingCard.Of(_vault).Question;
        Assert.Equal("Remove the team_vault key vault?", vault?.Title);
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
