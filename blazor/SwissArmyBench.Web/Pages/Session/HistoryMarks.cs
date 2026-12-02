using System.Net;
using System.Text;

using Microsoft.AspNetCore.Components;

namespace SwissArmyBench.Web.Pages.Session;

/// <summary>A search's words marked in a line of text (case ignored, the text escaped): History's match highlight.</summary>
public static class HistoryMarks
{
    /// <summary>The search's words: each at least two characters, in lower case.</summary>
    public static IReadOnlyList<string> Terms(string query) =>
        [.. query.Split([' ', '\t'], StringSplitOptions.RemoveEmptyEntries).Where(w => w.Length > 1).Select(w => w.ToLowerInvariant()).Distinct()];

    public static MarkupString Marked(string text, IReadOnlyList<string> terms)
    {
        if (terms.Count == 0 || text.Length == 0)
        {
            return new MarkupString(WebUtility.HtmlEncode(text));
        }
        var marks = new bool[text.Length];
        var lowered = text.ToLowerInvariant();
        foreach (var term in terms)
        {
            for (var at = lowered.IndexOf(term, StringComparison.Ordinal); at >= 0; at = lowered.IndexOf(term, at + term.Length, StringComparison.Ordinal))
            {
                Array.Fill(marks, true, at, term.Length);
            }
        }
        var marked = new StringBuilder();
        var open = false;
        for (var i = 0; i < text.Length; i++)
        {
            if (marks[i] != open)
            {
                marked.Append(marks[i] ? "<mark class=\"history-match\">" : "</mark>");
                open = marks[i];
            }
            marked.Append(WebUtility.HtmlEncode(text[i].ToString()));
        }
        if (open)
        {
            marked.Append("</mark>");
        }
        return new MarkupString(marked.ToString());
    }
}
