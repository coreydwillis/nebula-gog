using System.Text;
using System.Text.RegularExpressions;

namespace Nebula;

internal static class DownloadFilename
{
    private static readonly Regex Reserved = new(@"^(CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³])$", RegexOptions.IgnoreCase | RegexOptions.CultureInvariant);

    internal static string Safe(string? raw, string fallback)
    {
        string name;
        try { name = Uri.UnescapeDataString(raw ?? ""); }
        catch (UriFormatException) { return fallback; }
        name = name.Replace('\\', '/').Split('/').Last().Trim(' ');
        if (name.Length == 0 || name.EndsWith('.') || name.EndsWith(' ') ||
            name.Any(c => char.IsControl(c) || c == (char)34 || "<>:|?*".Contains(c)) ||
            Reserved.IsMatch(name.Split('.')[0].TrimEnd(' ')) || Encoding.UTF8.GetByteCount(name) > 200)
            return fallback;
        return name;
    }
}
