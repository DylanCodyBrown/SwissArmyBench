namespace SwissArmyBench.Web.Api.Git;

/// <summary>The Releases page (the Git feature's /git routes over GitHub's web API): the open project's releases,
/// connect, release, rebase and its conflicts, a file's difference, a version opened as a copy or copied into a new
/// project, the look for new releases; the sign-in (a token, or GitHub's device flow).</summary>
public sealed class GitClient
{
    private readonly ApiClient _api;

    public GitClient(ApiClient api)
    {
        _api = api;
    }

    /// <summary>The page's whole picture; remote: GitHub asked now (the server keeps to once a minute).</summary>
    public Task<ReleasesStatus> ReleasesAsync(bool remote = false) => _api.GetAsync<ReleasesStatus>(remote ? "/git/releases?remote=1" : "/git/releases");

    /// <summary>Check for new releases on or off.</summary>
    public Task<ReleasesStatus> SetCheckingAsync(bool on) => _api.GetAsync<ReleasesStatus>($"/git/releases?check={(on ? "on" : "off")}");

    public Task<ScmRepositories> RepositoriesAsync() => _api.GetAsync<ScmRepositories>("/git/repositories");

    public Task ConnectAsync(string repository) => _api.PostAsync("/git/releases/connect", new { repository });

    public Task CreateAndConnectAsync(string name) => _api.PostAsync("/git/releases/connect", new { create = name, @private = true });

    public Task DisconnectAsync() => _api.PostAsync("/git/releases/connect", new { repository = (string?)null });

    public Task<ReleaseMade> ReleaseAsync(string bump, string notes) => _api.PostAsync<ReleaseMade>("/git/releases/release", new { bump, notes });

    public Task<RebaseAnswer> RebaseAsync(bool dryRun, bool anyway = false) => _api.PostAsync<RebaseAnswer>("/git/releases/rebase", new { dry_run = dryRun, anyway });

    public Task ResolveAsync(string path, string keep) => _api.PostAsync("/git/releases/resolve", new { path, keep });

    /// <summary>A file's two sides: a release against the one before, the base against here (no version), or a
    /// conflict's yours against theirs.</summary>
    public Task<ScmDiff> DiffAsync(string path, string? version, bool conflict = false)
    {
        var query = $"path={ApiClient.Part(path)}{(version is null ? string.Empty : $"&version={ApiClient.Part(version)}")}{(conflict ? "&conflict=1" : string.Empty)}";
        return _api.GetAsync<ScmDiff>($"/git/releases/diff?{query}");
    }

    public Task<ReleaseOpened> OpenCopyAsync(string version) => _api.PostAsync<ReleaseOpened>("/git/releases/open", new { version });

    public Task<ReleaseOpened> CopyAsync(string version, string? name) => _api.PostAsync<ReleaseOpened>("/git/releases/copy", new { version, name });

    public Task SignInWithTokenAsync(string token) => _api.PostAsync("/git/sign-in/token", new { token });

    public Task<DeviceFlow> StartDeviceFlowAsync() => _api.PostAsync<DeviceFlow>("/git/sign-in/device");

    public Task<DevicePoll> PollDeviceFlowAsync() => _api.PostAsync<DevicePoll>("/git/sign-in/device/poll");
}
