using System.Text.Json;

namespace SwissArmyBench.Web.Api.Workbench;

/// <summary>
/// The Workbench (routes_workbench.py, routes_table_cells.py, routes_script_ide.py, routes_blades.py): documents
/// opened and saved, the kernel a document runs in and its runs (the outputs as they arrive), the Tables group,
/// the Files pane's tree and the Blades pane's list.
/// </summary>
public sealed class WorkbenchClient
{
    private readonly ApiClient _api;

    public WorkbenchClient(ApiClient api)
    {
        _api = api;
    }

    /// <summary>The last closed table opened again (404: none to reopen).</summary>
    public Task ReopenTableAsync() => _api.PostAsync("/grids/reopen");

    /// <summary>Open a file as a table (its name from the file's).</summary>
    public Task LoadFileAsync(string name, string path) => _api.PostAsync($"/datasets/{ApiClient.Part(name)}/load", new { path });

    /// <summary>A cell's table result (the kernel's Out[n]) or a variable by its name opened on the Tables page.</summary>
    public Task<MadeGrid> OpenGridAsync(string kernel, int? output, string? name) => output is { } count
        ? _api.PostAsync<MadeGrid>($"/workbench/kernels/{ApiClient.Part(kernel)}/grid", new { output = count })
        : _api.PostAsync<MadeGrid>($"/workbench/kernels/{ApiClient.Part(kernel)}/grid", new { name });

    /// <summary>A picture or a figure sent to the Analyze board as a card of its own.</summary>
    public Task<SentCard> SendCardAsync(string kind, string body, string title) => _api.PostAsync<SentCard>("/cards", new { kind, body, title });

    /// <summary>The open project's API.py (its local sandbox API).</summary>
    public Task<LocalApiFile> LocalApiAsync() => _api.GetAsync<LocalApiFile>("/local-api");

    /// <summary>Run API: the local sandbox API hosted on 127.0.0.1 (only the sandbox).</summary>
    public Task<LocalApiRun> RunLocalApiAsync() => _api.PostAsync<LocalApiRun>("/local-api/run", new { });

    /// <summary>Fine-tune as a script: a table's transformations as a new script in scripts/.</summary>
    public Task<FineTuned> FineTuneAsync(string table) => _api.PostAsync<FineTuned>("/scripts/fine-tune", new { table });

    /// <summary>A code app's file is there already (the Power Apps extension's project, GET its file).</summary>
    public async Task<bool> CodeFileThereAsync(string path)
    {
        try
        {
            await _api.GetTextAsync($"/powerapps/project/file?path={ApiClient.Part(path)}");
            return true;
        }
        catch (ApiException)
        {
            return false;
        }
    }

    /// <summary>A new, empty code app file (the Power Apps extension's project).</summary>
    public Task NewCodeFileAsync(string path) => _api.PutAsync("/powerapps/project/file", new { path, text = string.Empty });

    public Task<WorkbenchHome> HomeAsync() => _api.GetAsync<WorkbenchHome>("/workbench/home");

    /// <summary>A file taken off the recent list (nothing deleted); the recent files as they are now.</summary>
    public Task<WorkbenchHome> RemoveRecentAsync(string path) => _api.PostAsync<WorkbenchHome>("/workbench/recent/remove", new { path });

    public Task<OpenedNotebook> OpenNotebookAsync(string path) => _api.PostAsync<OpenedNotebook>("/workbench/open", new { path });

    public Task<OpenedScript> OpenScriptAsync(string path) => _api.PostAsync<OpenedScript>("/workbench/open", new { path });

    /// <summary>A notebook's cells saved; `modified` is the file's time when opened (a newer file on disk is refused
    /// unless forced). A project's data.ipynb sends its data dictionary's descriptions too (kept in its metadata).</summary>
    public Task<SavedDocument> SaveNotebookAsync(string path, IReadOnlyList<NotebookCell> cells, int nextCell, double? modified, bool force = false, JsonElement? dictionary = null) =>
        dictionary is { } descriptions
            ? _api.PostAsync<SavedDocument>("/workbench/save", new { path, cells, next_cell = nextCell, modified, force, dictionary = descriptions })
            : _api.PostAsync<SavedDocument>("/workbench/save", new { path, cells, next_cell = nextCell, modified, force });

    public Task<SavedDocument> SaveScriptAsync(string path, string text, double? modified, bool force = false) =>
        _api.PostAsync<SavedDocument>("/workbench/save", new { path, text, modified, force });

    /// <summary>A notebook, a SQL file or a loose script renamed in its folder (a tab's Rename…): its new path.</summary>
    public Task<RenamedDocument> RenameAsync(string path, string to) => _api.PostAsync<RenamedDocument>("/workbench/rename", new { path, to });

    /// <summary>The kernel a document runs in: the open project's one Python session for its documents, else one of
    /// its own (in the folder the document is in).</summary>
    public Task<StartedKernel> StartAsync(string? path, string? python = null) =>
        _api.PostAsync<StartedKernel>("/workbench/kernels", new { path, python, window = ApiClient.ClientId });

    /// <summary>A run's outputs as they arrive (nbformat's records, an input request, the error taken apart), then
    /// {"done": ...}.</summary>
    public IAsyncEnumerable<JsonElement> RunAsync(string kernel, RunRequest run, CancellationToken cancel = default) =>
        _api.PostLinesAsync($"/workbench/kernels/{ApiClient.Part(kernel)}/execute", run, cancel);

    public Task AnswerInputAsync(string kernel, string value) => _api.PostAsync($"/workbench/kernels/{ApiClient.Part(kernel)}/input", new { value });

    public Task InterruptAsync(string kernel) => _api.PostAsync($"/workbench/kernels/{ApiClient.Part(kernel)}/interrupt");

    public Task StopAsync(string kernel) => _api.DeleteAsync($"/workbench/kernels/{ApiClient.Part(kernel)}");

    public Task RestartAsync(string kernel) => _api.PostAsync($"/workbench/kernels/{ApiClient.Part(kernel)}/restart");

    /// <summary>An HTML cell's design: its names filled from its run's values (each as the kernel gave it).</summary>
    /// <summary>A Markdown text's blocks (nothing written: the page's own text).</summary>
    public Task<MarkdownAnswer> MarkdownAsync(string text, CancellationToken cancel = default) =>
        _api.PostAsync<MarkdownAnswer>("/workbench/markdown", new { text }, cancel);

    /// <summary>One block's text replaced: only its characters change (the file's line ends kept).</summary>
    public Task<MarkdownAnswer> EditBlockAsync(string text, int block, string to) =>
        _api.PostAsync<MarkdownAnswer>("/workbench/markdown", new { text, block, to });

    /// <summary>A block's task box ticked or cleared: one character changes.</summary>
    public Task<MarkdownAnswer> TickAsync(string text, int block, int task) =>
        _api.PostAsync<MarkdownAnswer>("/workbench/markdown", new { text, block, task });

    /// <summary>A picture beside a document, for its preview (pictures only; the page's cookie reads it).</summary>
    public static string PictureAddress(string path) => $"/workbench/picture?path={Uri.EscapeDataString(path)}";

    /// <summary>A diagram's drawn picture saved beside its file (svg: its text; png: base64).</summary>
    public Task<SavedPicture> ExportPictureAsync(string path, string format, string data) =>
        _api.PostAsync<SavedPicture>("/workbench/export-picture", new { path, format, data });

    public Task<FilledHtml> FillHtmlAsync(string html, JsonElement values) => _api.PostAsync<FilledHtml>("/workbench/html/fill", new { html, values });

    /// <summary>A notebook's run order and Outline, from its cells as they are on screen.</summary>
    public Task<NotebookFlow> FlowAsync(IReadOnlyList<NotebookCell> cells) => _api.PostAsync<NotebookFlow>("/workbench/notebook/flow", new { cells });

    public Task<TableList> TablesAsync() => _api.GetAsync<TableList>("/workbench/tables");

    /// <summary>The notebook as it should be with its Tables group (the server's rules: domain/table_cells.py).</summary>
    public Task<ArrangedNotebook> ArrangeAsync(IReadOnlyList<NotebookCell> cells, IReadOnlyList<string> tables, int nextCell) =>
        _api.PostAsync<ArrangedNotebook>("/workbench/tables/arrange", new { kind = "notebook", cells, tables, next_cell = nextCell, move = true });

    /// <summary>The Files pane: the Scripts page's tree (the project's code, the library's, Generated) or the
    /// Notebooks page's.</summary>
    public Task<CodeTree> TreeAsync(string page) => _api.GetAsync<CodeTree>(page == "scripts" ? "/scripts/tree" : $"/project/tree?page={ApiClient.Part(page)}");

    public Task<BladeList> BladesAsync() => _api.GetAsync<BladeList>("/blades");

    public Task<StarterPack> StartersAsync() => _api.GetAsync<StarterPack>("/blades/starters");
}
