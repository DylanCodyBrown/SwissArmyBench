using Microsoft.AspNetCore.Components;
using Microsoft.JSInterop;

using SwissArmyBench.Web.Api;

namespace SwissArmyBench.Web.Pages.Connections;

/// <summary>The boxes a connection needs before it is tried (the owner, 2026-11-29: "Check boxes first"): each
/// setting the kind's form data still holds a stand-in for (its placeholder: it needs the person's own value) and
/// each password the code asks for with nothing typed, named nor saved, marked under its box, the focus on the first.
/// A real failure says its first sentence plainly, the rest folded under Details.</summary>
public partial class ConnectionFormView
{
    private Dictionary<string, string> _required = [];

    [Inject]
    private IJSRuntime Js { get; set; } = default!;

    /// <summary>The empty boxes the form needs, in the form's order: (a field's name or a password's secret, the box's words).</summary>
    private List<(string Key, string Words, string Selector)> EmptyBoxes()
    {
        List<(string, string, string)> empty = [];
        foreach (var field in Parts(WherePart).Concat(Parts(WhoPart)))
        {
            if (field.Type != "flag" && field.Placeholder && !PasswordBox.NamesVariable(field.Text ?? string.Empty)
                && _form?.Choices?.GetValueOrDefault(field.Name) is not { Count: > 0 })
            {
                empty.Add((field.Name, ConnectionWords.Words(field.Name), $".connection-form input.connection-field[data-field=\"{field.Name}\"]"));
            }
        }
        foreach (var box in _passwords)
        {
            var saved = _form?.Summary?.Secrets?.GetValueOrDefault(box.Secret) == true;
            if (box.Text.Trim().Length == 0 && !saved)
            {
                empty.Add((box.Secret, ConnectionWords.Words(box.Label), $".connection-form input.connection-secret[data-secret=\"{box.Secret}\"]"));
            }
        }
        return empty;
    }

    /// <summary>True when every needed box holds something; else each empty one marked, the focus on the first.</summary>
    private async Task<bool> FilledAsync()
    {
        await _turn.WaitAsync(); // a box just left is written into the code first
        _turn.Release();
        var empty = EmptyBoxes();
        _required = empty.ToDictionary(e => e.Key, e => $"Fill in {e.Words}.");
        if (empty.Count == 0)
        {
            return true;
        }
        var names = string.Join(" and ", empty.Select(e => e.Words));
        _error = new ApiException(0, new Refusal($"Fill in {names} first."), string.Empty);
        await Js.InvokeVoidAsync("sab.focus", empty[0].Selector);
        return false;
    }

    private string? RequiredWords(string key) => _required.GetValueOrDefault(key);

    /// <summary>A box typed in: its mark goes.</summary>
    private void Typing(string key)
    {
        if (_required.Remove(key) && _required.Count == 0 && _error is ApiException { Status: 0 })
        {
            _error = null;
        }
    }

    /// <summary>The server's failure with its first sentence plain and the rest folded under Details.</summary>
    private static ApiException Plainly(ApiException error)
    {
        var said = error.Refusal.Error.Trim();
        var stop = said.IndexOf(". ", StringComparison.Ordinal);
        if (stop < 0 || stop + 2 >= said.Length)
        {
            return error;
        }
        var details = error.Refusal.Details is { Length: > 0 } given ? $"{said}\n\n{given}" : said;
        return new ApiException(error.Status, error.Refusal with { Error = said[..(stop + 1)], Details = details }, error.Body);
    }
}
