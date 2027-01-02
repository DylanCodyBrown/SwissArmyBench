using SwissArmyBench.Web.Api.Lakes;

namespace SwissArmyBench.Web.Pages.Connections;

/// <summary>A column of the Delta tables dialog as the user edits it: its name (and the name it had in the table,
/// so a change of name is a rename), type, whether it may be empty, comment, and whether it is a partition
/// column.</summary>
public sealed class DeltaColumnRow
{
    public string Name { get; set; } = string.Empty;

    public string Type { get; set; } = "VARCHAR";

    public bool Nullable { get; set; } = true;

    public string Comment { get; set; } = string.Empty;

    public bool Partition { get; set; }

    /// <summary>Its name in the table as it is now (empty for a column the design adds).</summary>
    public string Original { get; init; } = string.Empty;

    public DeltaColumn ToColumn() =>
        new(Name.Trim(), Type.Trim(), Nullable, Comment.Trim(), Original.Length > 0 && Original != Name.Trim() ? Original : null);

    public static DeltaColumnRow From(DeltaColumn column, IReadOnlyList<string> partitions, bool inTable) => new()
    {
        Name = column.Name,
        Type = column.Type,
        Nullable = column.Nullable,
        Comment = column.Comment,
        Partition = partitions.Contains(column.Name),
        Original = inTable ? column.Name : string.Empty,
    };
}
