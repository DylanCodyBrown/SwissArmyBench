namespace SwissArmyBench.Web.Api.Projects;

/// <summary>Home's pinned documents (server/routes_annotations.py /project/pins): the cards, and pin, unpin or move
/// one; each answers the cards as they are then.</summary>
public sealed class PinsClient
{
    private readonly ApiClient _api;

    public PinsClient(ApiClient api)
    {
        _api = api;
    }

    public Task<PinList> ListAsync() => _api.GetAsync<PinList>("/project/pins");

    public Task<PinList> PinAsync(string path) => _api.PostAsync<PinList>("/project/pins", new { action = "pin", path });

    public Task<PinList> UnpinAsync(string path) => _api.PostAsync<PinList>("/project/pins", new { action = "unpin", path });

    /// <summary>One place to the left or right: "left" or "right".</summary>
    public Task<PinList> MoveAsync(string path, string to) => _api.PostAsync<PinList>("/project/pins", new { action = "move", path, to });
}
