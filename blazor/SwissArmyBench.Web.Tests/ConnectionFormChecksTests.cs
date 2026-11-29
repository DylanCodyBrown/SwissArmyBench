using Bunit;

using Microsoft.Extensions.DependencyInjection;

using SwissArmyBench.Web.Api.Connections;
using SwissArmyBench.Web.Pages.Connections;

using Xunit;

namespace SwissArmyBench.Web.Tests;

/// <summary>Add connection's form and types (the owner, 2026-11-29): Test connection checks the boxes first (each empty
/// one the kind's form data needs marked under it, the focus on the first, nothing sent), a real failure's first
/// sentence plain with the rest under Details (finding 4); a tile's short "Local connection" badge and no back button
/// where the breadcrumb goes back (24). A made-up PostgreSQL form.</summary>
public sealed class ConnectionFormChecksTests : AppTestContext
{
    private const string Types = """
        {"types": [{"id": "postgresql", "label": "PostgreSQL", "group": "Databases", "connection": "database",
          "kind": "connection", "dialect": "postgres", "variable": "conn", "code": "made-up code",
          "fields": [{"id": "1:2", "name": "server", "value": "my-server", "placeholder": true, "text": "my-server"},
                     {"id": "3:4", "name": "database", "value": "shop", "placeholder": false, "text": "shop"}],
          "field_order": {}, "secrets": ["password"], "packages": [],
          "local": [{"key": "keyring", "reason": "r", "instead": "i", "words": "Only works on your machine: made up. On a Function App or hosted Streamlit app use a key vault."}],
          "catalog": {}}]}
        """;

    private readonly CannedServer _server = new CannedServer().Answer("GET /connections/types", Types);

    public ConnectionFormChecksTests()
    {
        Services.AddScoped(_ => new HttpClient(_server) { BaseAddress = new Uri("http://127.0.0.1:9/") });
        Services.AddScoped<ConnectionsClient>();
        Services.AddScoped<QueriesClient>();
        Services.AddScoped<SwissArmyBench.Web.State.ConnectionSlots>();
    }

    private IRenderedComponent<ConnectionFormView> Form()
    {
        var form = Render<ConnectionFormView>(p => p.Add(f => f.Kind, "postgresql"));
        form.WaitForElement(".connection-form");
        return form;
    }

    [Fact]
    public void TestConnectionMarksEachEmptyBoxItNeedsAndSendsNothing()
    {
        var form = Form();

        form.FindAll(".connection-form-foot button").First(b => b.TextContent.Contains("Test connection")).Click();

        var marks = form.FindAll(".field-required").Select(m => m.TextContent).ToList();
        Assert.Equal(["Fill in Server.", "Fill in Password."], marks);
        Assert.Contains("Fill in Server and Password first.", form.Find(".connection-result .error-note").TextContent);
        Assert.Equal("true", form.Find("input.connection-field[data-field=server]").GetAttribute("aria-invalid"));
        Assert.DoesNotContain(_server.Asked, a => a.Route == "POST /connections/test");
        JSInterop.VerifyInvoke("sab.focus");
    }

    [Fact]
    public void ARealFailureSaysItsFirstSentencePlainlyAndFoldsTheRest()
    {
        _server.Refuse("POST /connections/test", """{"error": "Could not reach made-up-server. The server said: connection refused (os error 111)."}""");
        _server.Answer("GET /connections/types", Types.Replace("\"placeholder\": true", "\"placeholder\": false", StringComparison.Ordinal));
        var again = Form();
        again.Find("input.connection-secret").Input("made-up");

        again.FindAll(".connection-form-foot button").First(b => b.TextContent.Contains("Test connection")).Click();

        again.WaitForElement(".connection-result .error-note");
        Assert.Equal("Could not reach made-up-server.", again.Find(".connection-result .error-note-what").TextContent.Trim());
        Assert.Contains("connection refused", again.Find(".connection-result .error-note-details pre").TextContent);
        Assert.Empty(again.FindAll(".field-required"));
    }

    [Fact]
    public void TheFormHasNoBackButtonTheBreadcrumbGoesBack()
    {
        var form = Form();

        Assert.Empty(form.FindAll(".back-btn"));
        Assert.Contains(form.FindAll(".crumbs a"), a => a.TextContent == "Add connection");
    }

    [Fact]
    public void ATypesTileSaysLocalConnectionWithTheWholeSentenceOnHover()
    {
        var types = Render<AddConnection>();
        types.WaitForElement(".connection-type");

        var badge = types.Find(".connection-type .local-only-badge");
        Assert.Equal("Local connection", badge.QuerySelector("[aria-hidden=true]:not(svg)")!.TextContent);
        Assert.StartsWith("Only works on your machine: made up.", badge.GetAttribute("title"));
        Assert.Empty(types.FindAll(".back-btn"));
    }
}
