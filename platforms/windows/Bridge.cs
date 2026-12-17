using System.Diagnostics;
using System.IO;
using System.Text.Json;
using System.Text.Json.Serialization;

namespace Nebula;

public sealed class GameRecord
{
    [JsonPropertyName("key")] public string Key { get; set; } = "";
    [JsonPropertyName("title")] public string Title { get; set; } = "";
    [JsonPropertyName("product_id")] public int ProductId { get; set; }
    [JsonPropertyName("version")] public string Version { get; set; } = "";
    [JsonPropertyName("category")] public string Category { get; set; } = "";
    [JsonPropertyName("installed")] public bool Installed { get; set; }
    [JsonPropertyName("install_dir")] public string InstallDir { get; set; } = "";
    [JsonPropertyName("rating")] public int Rating { get; set; }
    [JsonPropertyName("hidden")] public bool Hidden { get; set; }
    [JsonPropertyName("playtime_text")] public string PlaytimeText { get; set; } = "";
    [JsonPropertyName("tags")] public List<string> Tags { get; set; } = new();

    public string StatusText => Installed ? "Installed" : "GOG Library";
    public string TagsText => Tags.Count > 0 ? string.Join(", ", Tags) : "—";
    public string RatingText => Rating > 0 ? new string('★', Rating) + new string('☆', 5 - Rating) : "—";
}

public sealed class LibraryResponse
{
    [JsonPropertyName("games")] public List<GameRecord> Games { get; set; } = new();
}

public sealed class AuthStatusResponse
{
    [JsonPropertyName("signed_in")] public bool SignedIn { get; set; }
    [JsonPropertyName("username")] public string Username { get; set; } = "";
}

public sealed class LoginUrlResponse
{
    [JsonPropertyName("url")] public string Url { get; set; } = "";
}

internal sealed class BridgeEnvelope<T>
{
    [JsonPropertyName("ok")] public bool Ok { get; set; }
    [JsonPropertyName("data")] public T? Data { get; set; }
    [JsonPropertyName("error")] public string? Error { get; set; }
}

/// <summary>
/// Calls the shared Python nebula_app.core.cli_bridge so Windows reuses 100% of
/// Nebula's GOG OAuth2, Cloud Saves, Achievements, Tags, and Library logic.
/// </summary>
public static class NebulaBridge
{
    private static string ResolveCorePath()
    {
        var bundled = Path.Combine(AppContext.BaseDirectory, "core");
        if (Directory.Exists(bundled))
            return bundled;
        return Path.GetFullPath(Path.Combine(AppContext.BaseDirectory, "..", "..", "..", "..", ".."));
    }

    public static async Task<T> RunAsync<T>(params string[] args)
    {
        var psi = new ProcessStartInfo
        {
            FileName = "python",
            RedirectStandardOutput = true,
            RedirectStandardError = true,
            UseShellExecute = false,
            CreateNoWindow = true,
        };
        psi.ArgumentList.Add("-m");
        psi.ArgumentList.Add("nebula_app.core.cli_bridge");
        foreach (var a in args)
            psi.ArgumentList.Add(a);
        psi.Environment["PYTHONPATH"] = ResolveCorePath();

        using var proc = Process.Start(psi) ?? throw new InvalidOperationException("Could not start Python bridge.");
        var stdout = await proc.StandardOutput.ReadToEndAsync();
        await proc.WaitForExitAsync();

        var env = JsonSerializer.Deserialize<BridgeEnvelope<T>>(stdout)
            ?? throw new InvalidOperationException("Invalid JSON from Nebula bridge.");
        if (!env.Ok || env.Data is null)
            throw new InvalidOperationException(env.Error ?? "Nebula bridge failed.");
        return env.Data;
    }
}
