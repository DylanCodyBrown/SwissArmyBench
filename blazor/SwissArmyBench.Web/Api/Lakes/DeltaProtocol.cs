namespace SwissArmyBench.Web.Api.Lakes;

/// <summary>A Delta table's protocol: the reader and writer versions and the features they name.</summary>
public sealed record DeltaProtocol(int Reader, int Writer, IReadOnlyList<string> Features);
