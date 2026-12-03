using SwissArmyBench.Web.Api.Workbench;

namespace SwissArmyBench.Web.Pages.Workbench;

/// <summary>
/// One open document of a Notebooks or Scripts page, a tab (the classic workbenchPage.ts Doc): its file, what was
/// opened, its text, whether it changed since, and its view once drawn. Each stays drawn while another tab is in
/// front, so its editors, cursor, outputs and unsaved text stay as they were.
/// </summary>
public sealed class OpenDocument
{
    public OpenDocument(int key, bool notebook)
    {
        Key = key;
        IsNotebook = notebook;
    }

    /// <summary>Its tab's key in the layout.</summary>
    public int Key { get; }

    public bool IsNotebook { get; }

    /// <summary>A blade's tab (its IDE): the blade's name; null for a notebook or a script.</summary>
    public string? Blade { get; set; }

    public bool IsBlade => Blade is not null;

    /// <summary>A structure's tab beside the code (a JSON, YAML, XML or TOML file).</summary>
    public bool IsStructure { get; init; }

    /// <summary>A structure tab's node to select as it opens ($.orders[3]).</summary>
    public string? StructureAt { get; init; }

    public StructureDoc? StructureDoc { get; set; }

    /// <summary>A workbook's design on the Excel canvas (the Accounting extension's; the classic tab kind workbook).</summary>
    public bool IsWorkbook { get; init; }

    public SwissArmyBench.Web.Pages.Accounting.WorkbookPage? WorkbookView { get; set; }

    /// <summary>A .sql file (the owner, 2026-11-24): SQL run on its connection, its result an open table.</summary>
    public bool IsSql => Path is { } path && path.EndsWith(".sql", StringComparison.OrdinalIgnoreCase);

    public SqlFileView? SqlView { get; set; }

    /// <summary>A Power Query file (.pq, .m; the owner, 2026-11-27): its queries run by the app's own compiler, each
    /// an open table.</summary>
    public bool IsPowerQuery => Path is { } path && (path.EndsWith(".pq", StringComparison.OrdinalIgnoreCase) || path.EndsWith(".m", StringComparison.OrdinalIgnoreCase));

    public PowerQueryFileView? PowerQueryView { get; set; }

    /// <summary>A file of queries (SQL or Power Query): its run builds open tables; no Python session, no export.</summary>
    public bool IsQueryFile => IsSql || IsPowerQuery;

    /// <summary>A text document (the owner, 2026-11-27): Markdown, an HTML page, an SVG picture, a Mermaid diagram,
    /// a chart's spec or plain text (Docs/TextFiles): an editor and, where the app can draw it, its preview. Nothing runs.</summary>
    public bool IsText => TextKind is not null;

    public Docs.TextFileKind? TextKind => Docs.TextFiles.KindOf(Path);

    /// <summary>A text document's view, chosen on its tab's bar (preview, split, source); null until chosen: its
    /// kind's own (Markdown opens read). The tab remembers it while it is open.</summary>
    public string? TextViewChosen { get; set; }

    public string TextViewNow => TextViewChosen ?? TextKind?.First ?? Docs.TextFiles.Source;

    public TextFileView? TextView { get; set; }

    /// <summary>A notebook or a script: code that runs in the session (not a blade, structure, workbook, SQL or text file).</summary>
    public bool IsCode => !IsBlade && !IsStructure && !IsWorkbook && !IsQueryFile && !IsText;

    /// <summary>A project's data.ipynb's view: cells, lineage or dictionary.</summary>
    public string DataView { get; set; } = "cells";

    /// <summary>data.ipynb's data dictionary's descriptions (kept in its metadata, saved with it).</summary>
    public System.Text.Json.JsonElement? Descriptions { get; set; }

    /// <summary>A notebook shown as a document (no code): Present.</summary>
    public bool Presenting { get; set; }

    /// <summary>A script's side panel shown beside it: its Run settings.</summary>
    public bool RunSettingsOpen { get; set; }

    /// <summary>A project's data.ipynb: its Cells, Lineage and Dictionary views.</summary>
    public bool IsData => IsNotebook && Path is { } path && path.Replace('\\', '/').EndsWith("/data.ipynb", StringComparison.OrdinalIgnoreCase);

    /// <summary>Opened just made (New blade): its Properties open.</summary>
    public bool Fresh { get; init; }

    public SwissArmyBench.Web.Pages.Workbench.Blades.BladeIde? BladeIde { get; set; }

    /// <summary>Where it is saved (null until Save as).</summary>
    public string? Path { get; set; }

    /// <summary>The file's time when it was read or saved: a save over a newer file is refused.</summary>
    public double? Modified { get; set; }

    /// <summary>A notebook as opened (null: a new one).</summary>
    public OpenedNotebook? Notebook { get; set; }

    /// <summary>A script's text as the page knows it.</summary>
    public string ScriptText { get; set; } = string.Empty;

    public bool Dirty { get; set; }

    /// <summary>Its review comments (the owner, 2026-11-27): this page's memory only, never part of its file.</summary>
    public SwissArmyBench.Web.Components.ReviewComments Review { get; } = new();

    public SwissArmyBench.Web.Components.ReviewPanel? ReviewPanel { get; set; }

    /// <summary>The document as a review names it to the agent: its path, else its tab's title.</summary>
    public string ReviewPath => Path ?? Title;

    /// <summary>Its editors from the top, as the comments name them (a notebook's cells: "cell 3").</summary>
    public IReadOnlyList<string> ReviewParts() => NotebookView?.Editors().Select(e => e.Place).ToList() ?? [];

    /// <summary>The file's text's hash when read or saved: a file_changed notice with the same one is this page's own.</summary>
    public string? Hash { get; set; }

    /// <summary>Its file changed elsewhere while it was edited here ("changed"), or went away ("gone"); else null.</summary>
    public string? Elsewhere { get; set; }

    /// <summary>Drawn again from the file (a notebook read again in place): its view's key.</summary>
    public int Version { get; set; }

    public NotebookKept Kept { get; } = new();

    /// <summary>A script's console, kept with it.</summary>
    public CellModel Console { get; } = new();

    public NotebookView? NotebookView { get; set; }

    public ScriptView? ScriptView { get; set; }

    // ===== the Workbench's slider (the owner, 2026-12-03: "a slider at the top here and we can switch between the
    // IDE script view and the output"): each tab on its Script or its Output, remembered by the tab =====

    public const string ScriptSide = SwissArmyBench.Web.Components.OutputToggle.ScriptSide;
    public const string OutputSide = SwissArmyBench.Web.Components.OutputToggle.OutputSide;

    /// <summary>The tab's side of the slider: script (its editor) or output (its table, its run, its tables).</summary>
    public string Side { get; set; } = ScriptSide;

    public bool OnOutput => HasOutput && Side == OutputSide;

    /// <summary>Whether the tab has an Output: a SQL or Power Query file (its table), a script (its run), a notebook
    /// (the tables it made). A text document, a structure, a blade or a workbook design has none.</summary>
    public bool HasOutput => IsQueryFile || (IsCode && !IsBlade && !IsWorkbook);

    /// <summary>The open table a query file's Output shows (its grid's id), once known: its run made it, or the
    /// table's tab was opened for it.</summary>
    public string? Grid { get; set; }

    /// <summary>Its Output drawn (a query file's or a notebook's), once on it.</summary>
    public TabOutput? Output { get; set; }

    /// <summary>A second table beside the first on its Output (?split=left,right), as the Tables page had it.</summary>
    public string? Split { get; set; }

    /// <summary>The time its Output was last made here (a run), null when it has not run in this tab.</summary>
    public DateTimeOffset? Ran { get; set; }

    /// <summary>Its text changed since its Output was made: the slider's Output wears the out-of-date ring.</summary>
    public bool OutputStale { get; set; }

    public string KindWord => IsWorkbook ? "workbook" : IsStructure ? "structure" : IsNotebook ? "notebook" : IsSql ? "SQL file" : IsPowerQuery ? "Power Query file" : IsText ? "document" : "script";

    /// <summary>Its tab's words: the blade's name, else its file's (every document is a named file).</summary>
    public string Title => Blade ?? FilePaths.Name(Path ?? KindWord);

    /// <summary>The kind's word on its tab's icon (the classic tab kinds: Notebook, Script).</summary>
    public string KindLabel => IsBlade ? "Blade" : IsWorkbook ? "Workbook" : IsStructure ? "Structure" : IsNotebook ? "Notebook" : IsSql ? "SQL file" : IsPowerQuery ? "Power Query file" : IsText ? "Document" : "Script";

    /// <summary>Renamed from its tab (Rename…): a notebook, a script, a SQL file or a text file; a blade, a
    /// structure and a workbook keep their own ways.</summary>
    public bool CanRename => IsCode || IsQueryFile || IsText;
}
