namespace SwissArmyBench.Web.State;

/// <summary>"Show who changed each line" (the owner, 2026-12-02, per-line history): off by default to keep the screen
/// clean; on, every Notebooks and Scripts editor tints each line by the session that last changed it. The gutter's
/// hover says who, when and why either way. One switch for the window, from a document's "…" menu.</summary>
public sealed class LineHistory
{
    public event Action? Changed;

    public bool Show { get; private set; }

    public void Toggle()
    {
        Show = !Show;
        Changed?.Invoke();
    }
}
