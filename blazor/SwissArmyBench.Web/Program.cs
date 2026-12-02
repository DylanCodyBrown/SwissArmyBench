using Microsoft.AspNetCore.Components.Web;
using Microsoft.AspNetCore.Components.WebAssembly.Hosting;
using Microsoft.FluentUI.AspNetCore.Components;

using SwissArmyBench.Web.Api;
using SwissArmyBench.Web.Api.Accounting;
using SwissArmyBench.Web.Api.Analyze;
using SwissArmyBench.Web.Api.Apis;
using SwissArmyBench.Web.Api.App;
using SwissArmyBench.Web.Api.Canvas;
using SwissArmyBench.Web.Api.Catalog;
using SwissArmyBench.Web.Api.Collaboration;
using SwissArmyBench.Web.Api.Connections;
using SwissArmyBench.Web.Api.Environment;
using SwissArmyBench.Web.Api.Extensions;
using SwissArmyBench.Web.Api.Files;
using SwissArmyBench.Web.Api.Git;
using SwissArmyBench.Web.Api.Grids;
using SwissArmyBench.Web.Api.Panels;
using SwissArmyBench.Web.Api.PowerApps;
using SwissArmyBench.Web.Api.PowerBi;
using SwissArmyBench.Web.Api.Projects;
using SwissArmyBench.Web.Api.Relationships;
using SwissArmyBench.Web.Api.Sandbox;
using SwissArmyBench.Web.Api.SessionLog;
using SwissArmyBench.Web.Api.Settings;
using SwissArmyBench.Web.Api.Sharing;
using SwissArmyBench.Web.Api.Structures;
using SwissArmyBench.Web.Api.Variables;
using SwissArmyBench.Web.Api.Widgets;
using SwissArmyBench.Web.Api.Workbench;
using SwissArmyBench.Web.Components;
using SwissArmyBench.Web.State;

namespace SwissArmyBench.Web;

/// <summary>
/// The composition root: the one ApiClient, a typed client per area of the server (server/routes_*.py), and the
/// small state services the pages share (each raising one Changed event).
/// </summary>
public static class Program
{
    public static async Task Main(string[] args)
    {
        var builder = WebAssemblyHostBuilder.CreateDefault(args);
        builder.RootComponents.Add<App>("#app");
        builder.RootComponents.Add<HeadOutlet>("head::after");

        // The server is this page's own origin (the app's 127.0.0.1 port): the browser adds the page's cookie.
        var origin = new Uri(new Uri(builder.HostEnvironment.BaseAddress), "/");
        builder.Services.AddScoped(_ => new HttpClient { BaseAddress = origin });
        builder.Services.AddScoped<ApiClient>();
        AddClients(builder.Services);
        AddState(builder.Services);
        builder.Services.AddFluentUIComponents();

        await builder.Build().RunAsync();
    }

    private static void AddClients(IServiceCollection services)
    {
        services.AddScoped<AppClient>();
        services.AddScoped<ProjectsClient>();
        services.AddScoped<SessionLogClient>();
        services.AddScoped<SwissArmyBench.Web.Api.History.HistoryClient>();
        services.AddScoped<LineHistory>();
        services.AddScoped<FileChooser>();
        services.AddScoped<RelationshipsClient>();
        services.AddScoped<CatalogClient>();
        services.AddScoped<EnvironmentClient>();
        services.AddScoped<SettingsClient>();
        services.AddScoped<ConnectionsClient>();
        services.AddScoped<QueriesClient>();
        services.AddScoped<SwissArmyBench.Web.Api.QueryHistory.QueryHistoryClient>();
        services.AddScoped<SandboxClient>();
        services.AddScoped<SwissArmyBench.Web.Api.LocalApi.LocalApiClient>();
        services.AddScoped<GridsClient>();
        services.AddScoped<ComparesClient>();
        services.AddScoped<WorkbenchClient>();
        services.AddScoped<RoutedCellsClient>();
        services.AddScoped<LineageClient>();
        services.AddScoped<DocumentModesClient>();
        services.AddScoped<PythonsClient>();
        services.AddScoped<StructureTabClient>();
        services.AddScoped<ExportsClient>();
        services.AddScoped<AgentInboxClient>();
        services.AddScoped<ScriptIdeClient>();
        services.AddScoped<BoardClient>();
        services.AddScoped<DebugClient>();
        services.AddScoped<SwissArmyBench.Web.Api.Blades.BladesClient>();
        services.AddScoped<AnalyzeClient>();
        services.AddScoped<StructuresClient>();
        services.AddScoped<ApisClient>();
        services.AddScoped<ExtensionsClient>();
        // The extensions' pages (the Canvas, Widgets, Share…).
        services.AddScoped<CanvasClient>();
        services.AddScoped<WidgetsClient>();
        services.AddScoped<SharingClient>();
        services.AddScoped<GitClient>();
        services.AddScoped<PowerBiClient>();
        services.AddScoped<PanelClient>();
        services.AddScoped<CodeAppClient>();
        services.AddScoped<AccountingClient>();
        services.AddScoped<VariablesClient>();
        services.AddScoped<CollaborationClient>();
        services.AddScoped<SwissArmyBench.Web.Api.Annotations.AnnotationsClient>();
        services.AddScoped<PinsClient>();
    }

    private static void AddState(IServiceCollection services)
    {
        services.AddScoped<ThemeState>();
        services.AddScoped<LiveUpdates>();
        services.AddScoped<AppLock>();
        services.AddScoped<ProjectState>();
        services.AddScoped<ProjectSave>();
        services.AddScoped<RailState>();
        services.AddScoped<Notes>();
        services.AddScoped<Dialogs>();
        services.AddScoped<Commands>();
        services.AddScoped<GridStatus>();
        services.AddScoped<PythonSession>();
        services.AddScoped<ConnectionColours>();
        services.AddScoped<ConnectionSlots>();
        services.AddScoped<ProjectSetup>();
        services.AddScoped<BetaState>();
        // The page plug-ins: an extension's page (Power BI export, Source Control, Code App) registered under the id its
        // PAGE_ACTIONS names (Components/PagePlugins.cs).
        services.AddSingleton(ExtensionPlugins.RegisterIn(new PagePlugins()));
        services.AddScoped<PackagePrompts>();
        services.AddScoped<VariableAsks>();
        services.AddScoped<FilePicks>();
        services.AddScoped<TourState>();
        services.AddScoped<WhatsNewState>();
        services.AddScoped<PageObjects>();
        services.AddScoped<ScreenState>();
        services.AddScoped<PopOuts>();
        services.AddScoped<CollaborationState>();
        services.AddScoped<PinnedDocs>();
        services.AddScoped<EmojiCatalog>();
    }
}
