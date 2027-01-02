using System.Text.Json;

namespace SwissArmyBench.Web.Api.Workbench;

/// <summary>An action the server offers on a file of the Files pane (a generated table's Fine-tune as a script;
/// a bundle's Validate, Deploy or Run, a data model's Open in the ERD). One with <paramref name="Post"/> is run
/// as the server says: that route posted with <paramref name="Body"/>, its answer's words said (the server asks
/// first where it must).</summary>
public sealed record TreeAction(string Id, string Label, string? Post = null, JsonElement? Body = null);
