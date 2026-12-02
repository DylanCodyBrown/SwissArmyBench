using System.Text.Json;

using Bunit;

using Microsoft.Extensions.DependencyInjection;

using SwissArmyBench.Web.Api.Annotations;
using SwissArmyBench.Web.Components;
using SwissArmyBench.Web.Pages.Home;
using SwissArmyBench.Web.State;

using Xunit;

namespace SwissArmyBench.Web.Tests;

/// <summary>Annotations saved with the project and shared (the owner, 2026-12-02: "One kind, saved"): read from the
/// server and drawn (a resolved one listed only with Show resolved), a new one anchored on the editor's text, the
/// hover with who, when and what (the agent's signed with its model's name), and Home's pinned cards. Made-up
/// documents only.</summary>
public sealed class AnnotationsTests : AppTestContext
{
    private const string Plan = "# Month-end plan\n\nCheck the totals for the north region.\n\n- [ ] Tie out the ledger\n";

    private const string Notes = """
        {"path": "docs/plan.md", "open": 1, "kept": true, "notes": [
          {"id": "a1", "path": "docs/plan.md", "words": "These do not add up.", "quote": "totals for the north",
           "author": {"name": "Claude Opus 5.5", "login": "agent-claude-opus-5-5", "agent": true},
           "time": "2026-12-02T10:15:00.000000Z", "status": "open", "gone": false, "mine": false, "agent": true,
           "line": 3, "column": 11, "end": 3, "end_column": 31},
          {"id": "b2", "path": "docs/plan.md", "words": "Done.", "quote": "Tie out the ledger",
           "author": {"name": "Sam Ortiz", "login": "sam-ortiz"}, "time": "2026-12-02T09:00:00.000000Z",
           "status": "resolved", "resolved_by": "Avery Lin", "gone": false, "mine": false, "line": 5, "column": 7,
           "end": 5, "end_column": 25}
        ]}
        """;

    private readonly CannedServer _server = new();

    public AnnotationsTests()
    {
        Services.AddScoped(_ => new HttpClient(_server) { BaseAddress = new Uri("http://127.0.0.1:9/") });
    }

    private async Task<(ReviewComments Review, ReviewSurfaceStandIn Editor)> BoundAsync()
    {
        _server.Answer("GET /annotations", Notes);
        var review = new ReviewComments();
        var editor = new ReviewSurfaceStandIn(Plan);
        review.Attach(string.Empty, editor);
        await review.BindAsync(Get<AnnotationsClient>(), "/projects/shop/docs/plan.md");
        return (review, editor);
    }

    [Fact]
    public async Task The_projects_notes_are_read_and_only_the_open_ones_drawn_Async()
    {
        var (review, editor) = await BoundAsync();

        Assert.True(review.Kept);
        Assert.Equal((1, 1), (review.Count, review.ResolvedCount));
        var drawn = Assert.Single(editor.Drawn.Values);
        Assert.Equal(("These do not add up.", "Claude Opus 5.5 · agent", 3, 11), (drawn.Text, drawn.Byline, drawn.Line, drawn.Column));
        Assert.Single(review.Ordered());
        review.ShowResolved = true;
        Assert.Equal(2, review.Ordered().Count);
        Assert.True(drawn.Deletable); // an agent's note: any person may take it away
        Assert.False(review.Ordered()[1].Deletable); // a teammate's: theirs
    }

    [Fact]
    public async Task A_new_note_is_anchored_on_the_editors_text_by_the_server_Async()
    {
        var (review, editor) = await BoundAsync();
        _server.Answer("POST /annotations", """
            {"id": "c3", "path": "docs/plan.md", "words": "Who owns this?", "quote": "Tie out the ledger",
             "author": {"name": "Avery Lin", "login": "avery-lin"}, "time": "2026-12-02T11:00:00.000000Z",
             "status": "open", "gone": false, "mine": true, "line": 5, "column": 7, "end": 5, "end_column": 25}
            """);

        var made = await review.AddAsync(string.Empty, new ReviewPlace(0, 5, 7, 5, 25, string.Empty), "Who owns this?");

        Assert.NotNull(made);
        Assert.Equal(("Avery Lin", true), (made.Byline, made.Mine));
        Assert.Equal(2, editor.Drawn.Count);
        var sent = JsonDocument.Parse(_server.Asked.Last(a => a.Route == "POST /annotations").Body).RootElement;
        Assert.Equal(Plan, sent.GetProperty("place").GetProperty("source").GetString());
        Assert.Equal(25, sent.GetProperty("place").GetProperty("end_column").GetInt32());
    }

    [Fact]
    public async Task The_hover_shows_who_when_and_what_and_resolve_hides_the_note_Async()
    {
        var (review, editor) = await BoundAsync();
        _server.Answer("POST /annotations/resolve", "{}");
        var note = review.Ordered()[0];
        review.Hover([note.Id], 40, 60);

        var hover = Render<AnnotationHover>(p => p.Add(h => h.Review, review));

        Assert.Equal("Claude Opus 5.5 · agent", hover.Find(".annotation-author").TextContent);
        Assert.Equal("These do not add up.", hover.Find(".annotation-words").TextContent);
        Assert.NotEmpty(hover.Find(".annotation-when").TextContent);
        Assert.Single(hover.FindAll(".annotation-delete"));

        hover.Find(".annotation-resolve").Click();

        hover.WaitForAssertion(() => Assert.Empty(editor.Drawn));
        Assert.Equal(0, review.Count);
        Assert.Contains(_server.Asked, a => a.Route == "POST /annotations/resolve" && a.Body.Contains("\"a1\"", StringComparison.Ordinal));
        hover.Render();
        Assert.Empty(hover.FindAll(".annotation-hover"));
    }

    [Fact]
    public async Task The_bar_says_the_notes_are_the_projects_and_lists_a_resolved_one_on_asking_Async()
    {
        var (review, _) = await BoundAsync();
        var panel = Render<ReviewPanel>(p => p.Add(r => r.Review, review).Add(r => r.Path, "/projects/shop/docs/plan.md"));

        panel.WaitForAssertion(() => Assert.Contains("Saved with the project", panel.Find(".review-hint").TextContent));
        Assert.Empty(panel.FindAll(".review-clear")); // nothing to throw away: they are the project's
        Assert.Single(panel.FindAll(".review-item"));
        panel.Find(".review-show-resolved input").Change(true);
        panel.WaitForAssertion(() => Assert.Equal(2, panel.FindAll(".review-item").Count));
        Assert.Contains("Resolved by Avery Lin", panel.FindAll(".review-state")[^1].TextContent);
    }

    [Fact]
    public void Home_draws_a_card_for_each_pinned_document_in_order()
    {
        _server.Answer("GET /project/pins", """
            {"project": "/projects/shop", "how": "", "pins": [
              {"path": "docs/plan.md", "title": "Month-end plan", "gone": false, "excerpt": "Check the totals.",
               "annotations": 2, "tasks": {"done": 4, "all": 9, "words": "4 of 9 done"}, "changed": 1764670000,
               "by": "Claude Opus 5.5", "words": ""},
              {"path": "todo.md", "title": "todo.md", "gone": true, "excerpt": "", "annotations": 0, "tasks": null,
               "changed": null, "by": null, "words": "todo.md is not in the project any more."}
            ]}
            """);

        var cards = Render<PinnedDocuments>();

        cards.WaitForAssertion(() => Assert.Equal(2, cards.FindAll(".pin-card").Count));
        Assert.Equal(["Month-end plan", "todo.md"], cards.FindAll(".pin-card-title").Select(t => t.TextContent));
        Assert.Equal("4 of 9 done", cards.Find(".pin-card-tasks").TextContent.Trim());
        Assert.Equal("2", cards.Find(".pin-card-notes").TextContent.Trim());
        Assert.EndsWith("by Claude Opus 5.5", cards.Find(".pin-card-changed").TextContent);
        Assert.Contains("not in the project", cards.Find(".pin-card.gone").TextContent);
        Assert.Single(cards.FindAll(".pin-card.gone .pin-unpin"));
        Assert.True(Get<PinnedDocs>().IsPinned("/projects/shop/docs/plan.md"));
    }

    [Fact]
    public void With_nothing_pinned_home_says_how_in_words()
    {
        _server.Answer("GET /project/pins", """{"project": "/projects/shop", "how": "Nothing pinned yet: pin a Markdown file from its right click.", "pins": []}""");

        var cards = Render<PinnedDocuments>();

        cards.WaitForAssertion(() => Assert.Contains("Nothing pinned yet", cards.Find(".summary-pins-how").TextContent));
        Assert.Empty(cards.FindAll("button"));
    }
}
