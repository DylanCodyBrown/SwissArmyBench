using Microsoft.AspNetCore.Components;

namespace SwissArmyBench.Web.Tests;

/// <summary>A NavigationManager for logic tests that draw no page: it moves where it is told, at once.</summary>
public sealed class StandInNavigation : NavigationManager
{
    public const string Base = "http://127.0.0.1:9/blazor/";

    public StandInNavigation(string at = "")
    {
        Initialize(Base, Base + at);
    }

    protected override void NavigateToCore(string uri, NavigationOptions options) => Uri = ToAbsoluteUri(uri).ToString();
}
