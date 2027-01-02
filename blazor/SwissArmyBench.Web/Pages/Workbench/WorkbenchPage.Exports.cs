using System.Text;

using Microsoft.JSInterop;

using SwissArmyBench.Web.Api.Workbench;
using SwissArmyBench.Web.State;

namespace SwissArmyBench.Web.Pages.Workbench;

// What the page exports (the classic workbenchExport.ts and projectFile.ts): data.py from data.ipynb, the project
// copied to another folder, and its outline (ARCHITECTURE.md). Export as one Python script or notebook (an
// exported automation) went, 2027-01-01: data modeling only.
public partial class WorkbenchPage
{
    private async Task ExportDataAsync()
    {
        var data = _documents.FirstOrDefault(d => d.Path is not null && FilePaths.Name(d.Path) == "data.ipynb");
        var folder = data?.Path is { } path ? FilePaths.Folder(path) : Project.Current?.Path;
        if (folder is null)
        {
            throw new InvalidOperationException("No project is open (a folder with a data.ipynb).");
        }
        var done = await Exports.ExportDataAsync(folder);
        foreach (var said in done.Skipped)
        {
            await Notes.SayAsync(said);
        }
        if (done.FillIn.Count > 0)
        {
            throw new InvalidOperationException($"data.py cannot read {string.Join(", ", done.FillIn)} again: add the code that reads it to data.ipynb.");
        }
    }

    private async Task CopyProjectAsync()
    {
        if (Project.Current is not { } project)
        {
            return;
        }
        var name = FilePaths.Name(project.Path);
        if (await Files.ChooseAsync("save", $"Copy {name} to", FilePaths.Folder(project.Path), "project") is not { } target)
        {
            return;
        }
        var rows = await Dialogs.AskYesNoAsync("Copy its rows too?", "Copy the rows kept in .sab/data too?\n\nData is sensitive: without them, only the project's own files are copied.", "With the rows");
        var done = await Exports.CopyProjectAsync(target, rows);
        await Notes.SayAsync($"Copied to {done.Copied}");
    }

    /// <summary>ARCHITECTURE.md written at the project's top (only when its bytes change), then downloaded.</summary>
    private async Task ExportOutlineAsync()
    {
        var (done, words) = await OutlineExport.RunAsync(Exports, Dialogs);
        await Notes.SayAsync(words);
        var data = $"data:text/markdown;base64,{Convert.ToBase64String(Encoding.UTF8.GetBytes(done.Text))}";
        await Js.InvokeVoidAsync("sab.download", data);
    }
}
