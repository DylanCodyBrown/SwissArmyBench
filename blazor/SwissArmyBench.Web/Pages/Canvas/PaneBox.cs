namespace SwissArmyBench.Web.Pages.Canvas;

/// <summary>An element's box on the screen, as canvas.js rect gives it (the Widgets pane's edges).</summary>
public sealed record PaneBox(double Left, double Top, double Width, double Height);
