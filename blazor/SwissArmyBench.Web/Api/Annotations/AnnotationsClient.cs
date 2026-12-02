namespace SwissArmyBench.Web.Api.Annotations;

/// <summary>
/// Annotations saved with the project and shared (server/routes_annotations.py; the owner, 2026-12-02): a document's
/// notes, a new one, its words, resolve and reopen, delete, and Send to agent's mark. Each write is a small file of
/// its own in the project's .sab/annotations/; the document's own file never changes.
/// </summary>
public sealed class AnnotationsClient
{
    private readonly ApiClient _api;

    public AnnotationsClient(ApiClient api)
    {
        _api = api;
    }

    public Task<AnnotationList> ListAsync(string path) =>
        _api.GetAsync<AnnotationList>($"/annotations?path={ApiClient.Part(path)}&resolved=1");

    public Task<AnnotationNote> AddAsync(string path, int? cell, string words, AnnotationSelection at) =>
        at.Rendered is { } selected
            ? _api.PostAsync<AnnotationNote>("/annotations", new { path, cell, words, rendered = new { source = at.Source, line = at.Line, end = at.End, selected } })
            : _api.PostAsync<AnnotationNote>("/annotations", new { path, cell, words, place = new { source = at.Source, line = at.Line, column = at.Column, end = at.End, end_column = at.EndColumn } });

    public Task EditAsync(string id, string words) => _api.PostAsync("/annotations/edit", new { id, words });

    public Task ResolveAsync(string id, bool reopen) => _api.PostAsync("/annotations/resolve", new { id, reopen });

    public Task DeleteAsync(string id) => _api.PostAsync("/annotations/delete", new { id });

    public Task SentAsync(IReadOnlyList<string> ids) => _api.PostAsync("/annotations/sent", new { ids });
}
