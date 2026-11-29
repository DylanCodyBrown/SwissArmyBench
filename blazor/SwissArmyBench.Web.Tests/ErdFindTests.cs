using Bunit;

using Microsoft.Extensions.DependencyInjection;

using SwissArmyBench.Web.Api.Relationships;
using SwissArmyBench.Web.Pages.Erd.Relationships;

using Xunit;

namespace SwissArmyBench.Web.Tests;

/// <summary>Find relationships (the owner, 2026-11-29, finding 23): a join the server holds (a date, a number that is
/// no identifier, free text) is offered unticked with its reason and never added by itself; the sure joins on
/// identifiers are. Made-up tables.</summary>
public sealed class ErdFindTests : AppTestContext
{
    private const string Found = """
        {"tables": ["orders", "customers", "top_customers"], "seconds": 0.1, "keys": {},
         "suggestions": [
           {"from": "orders", "from_columns": ["customer_id"], "to": "customers", "to_columns": ["customer_id"], "kind": "many-to-one",
            "confidence": 1.0, "reasons": [], "held": null},
           {"from": "top_customers", "from_columns": ["joined"], "to": "customers", "to_columns": ["joined"], "kind": "one-to-one",
            "confidence": 1.0, "reasons": [], "held": "joined is a date: dates repeat by chance, so check it before you use it."}]}
        """;

    private readonly CannedServer _server = new CannedServer()
        .Answer("POST /relationships/find", Found)
        .Answer("POST /relationships", "{}")
        .Answer("GET /relationships/erd", """{"tables": [], "mermaid": ""}""");

    public ErdFindTests()
    {
        Services.AddScoped(_ => new HttpClient(_server) { BaseAddress = new Uri("http://127.0.0.1:9/") });
        Services.AddScoped<RelationshipsClient>();
    }

    [Fact]
    public void AHeldJoinIsOfferedUntickedWithItsReasonAndNeverAddedByItself()
    {
        var find = Render<FindRelationships>(p => p.Add(f => f.StartFinding, true));
        find.WaitForElement(".rel-found-list");

        var added = _server.Asked.Single(a => a.Route == "POST /relationships").Body;
        Assert.Contains("customer_id", added);
        Assert.DoesNotContain("joined", added);
        var held = find.FindAll(".suggestion").Single(s => s.TextContent.Contains("top_customers"));
        Assert.False(held.QuerySelector("input[type=checkbox]")!.HasAttribute("checked"));
        Assert.Contains("Not added by itself: joined is a date", held.QuerySelector(".rel-held")!.TextContent);
        Assert.True(find.FindAll(".suggestion").Single(s => s.TextContent.Contains("orders")).QuerySelector("input")!.HasAttribute("checked"));
    }
}
