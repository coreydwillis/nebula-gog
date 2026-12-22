using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Text.Json;
using System.Text.Json.Serialization;

namespace Nebula;

public sealed class CompanionRecord
{
    [JsonPropertyName("id")] public string Id { get; set; } = "";
    [JsonPropertyName("name")] public string Name { get; set; } = "";
    [JsonPropertyName("description")] public string Description { get; set; } = "";
    [JsonPropertyName("badge")] public string Badge { get; set; } = "";
    [JsonPropertyName("is_gog_mod")] public bool IsGogMod { get; set; }
    [JsonPropertyName("gog_product_id")] public int GogProductId { get; set; }
    [JsonPropertyName("repo_url")] public string RepoUrl { get; set; } = "";
    [JsonPropertyName("installed")] public bool Installed { get; set; }
    [JsonPropertyName("installed_version")] public string InstalledVersion { get; set; } = "";
    [JsonPropertyName("can_install")] public bool CanInstall { get; set; }
    [JsonPropertyName("use_on_play")] public bool UseOnPlay { get; set; }
}

public sealed class CompanionInstallResponse
{
    [JsonPropertyName("ok")] public bool Ok { get; set; }
    [JsonPropertyName("id")] public string Id { get; set; } = "";
    [JsonPropertyName("name")] public string Name { get; set; } = "";
    [JsonPropertyName("version")] public string Version { get; set; } = "";
    [JsonPropertyName("installed")] public bool Installed { get; set; }
    [JsonPropertyName("message")] public string Message { get; set; } = "";
}

public sealed class CompanionUpdateResponse
{
    [JsonPropertyName("update_available")] public bool UpdateAvailable { get; set; }
    [JsonPropertyName("installed_version")] public string InstalledVersion { get; set; } = "";
    [JsonPropertyName("latest_tag")] public string LatestTag { get; set; } = "";
}

public sealed class GameRecord
{
    [JsonPropertyName("key")] public string Key { get; set; } = "";
    [JsonPropertyName("title")] public string Title { get; set; } = "";
    [JsonPropertyName("product_id")] public int ProductId { get; set; }
    [JsonPropertyName("version")] public string Version { get; set; } = "";
    [JsonPropertyName("category")] public string Category { get; set; } = "";
    [JsonPropertyName("works_on_windows")] public bool WorksOnWindows { get; set; }
    [JsonPropertyName("works_on_linux")] public bool WorksOnLinux { get; set; }
    [JsonPropertyName("works_on_mac")] public bool WorksOnMac { get; set; }
    [JsonPropertyName("installed")] public bool Installed { get; set; }
    [JsonPropertyName("install_dir")] public string InstallDir { get; set; } = "";
    [JsonPropertyName("cover_url")] public string CoverUrl { get; set; } = "";
    [JsonPropertyName("rating")] public int Rating { get; set; }
    [JsonPropertyName("notes")] public string Notes { get; set; } = "";
    [JsonPropertyName("hidden")] public bool Hidden { get; set; }
    [JsonPropertyName("launch_args")] public string LaunchArgs { get; set; } = "";
    [JsonPropertyName("env_vars")] public string EnvVars { get; set; } = "";
    [JsonPropertyName("last_played")] public double LastPlayed { get; set; }
    [JsonPropertyName("playtime_text")] public string PlaytimeText { get; set; } = "";
    [JsonPropertyName("tags")] public List<string> Tags { get; set; } = new();
    [JsonPropertyName("companions")] public List<CompanionRecord> Companions { get; set; } = new();

    public string StatusText => Installed ? "Installed" : "GOG Library";
    public string TagsText => Tags.Count > 0 ? string.Join(", ", Tags) : "-";
    public string RatingText => Rating > 0 ? new string('★', Rating) + new string('☆', 5 - Rating) : "-";
    public System.Windows.Visibility InstalledBadgeVisibility => Installed ? System.Windows.Visibility.Visible : System.Windows.Visibility.Collapsed;
    public System.Windows.Visibility LibraryBadgeVisibility => Installed ? System.Windows.Visibility.Collapsed : System.Windows.Visibility.Visible;
    public System.Windows.Visibility PlayButtonVisibility => (Installed && !string.IsNullOrEmpty(InstallDir)) ? System.Windows.Visibility.Visible : System.Windows.Visibility.Collapsed;
    public string SubtitleText
    {
        get
        {
            var parts = new List<string>();
            if (!string.IsNullOrEmpty(Category)) parts.Add(Category);
            if (!string.IsNullOrEmpty(PlaytimeText)) parts.Add(PlaytimeText);
            if (Rating > 0) parts.Add(new string('★', Rating));
            if (Installed && !string.IsNullOrEmpty(Version)) parts.Add("v" + Version);
            if (Tags.Count > 0) parts.Add(string.Join(", ", Tags.Take(2)));
            return parts.Count > 0 ? string.Join(" • ", parts) : "GOG Library";
        }
    }
    public string PlatformText
    {
        get
        {
            var parts = new List<string>();
            if (WorksOnWindows) parts.Add("Windows");
            if (WorksOnLinux) parts.Add("Linux");
            if (WorksOnMac) parts.Add("macOS");
            return parts.Count > 0 ? string.Join(", ", parts) : "-";
        }
    }
}

public sealed class SavedViewRecord
{
    [JsonPropertyName("id")] public string Id { get; set; } = "";
    [JsonPropertyName("name")] public string Name { get; set; } = "";
    [JsonPropertyName("base_filter")] public string BaseFilter { get; set; } = "all";
    [JsonPropertyName("tags")] public List<string> Tags { get; set; } = new();
    [JsonPropertyName("view_mode")] public string ViewMode { get; set; } = "grid";
    [JsonPropertyName("sort_by")] public string SortBy { get; set; } = "installed";
    [JsonPropertyName("search_text")] public string SearchText { get; set; } = "";
    [JsonPropertyName("match_all_tags")] public bool MatchAllTags { get; set; }
}

public sealed class ConfigRecord
{
    [JsonPropertyName("auto_fetch_bonus_content")] public bool AutoFetchBonusContent { get; set; }
    [JsonPropertyName("auto_cloud_sync")] public bool AutoCloudSync { get; set; } = true;
    [JsonPropertyName("enable_notifications")] public bool EnableNotifications { get; set; } = true;
    [JsonPropertyName("thumbnail_size")] public int GridThumbSize { get; set; } = 220;
    [JsonPropertyName("view_mode")] public string ViewMode { get; set; } = "grid";
    [JsonPropertyName("sort_by")] public string SortBy { get; set; } = "installed";
    [JsonPropertyName("details_columns")] public List<string>? DetailsColumns { get; set; }
    [JsonPropertyName("theme")] public string Theme { get; set; } = "system";
}

public sealed class LibraryResponse
{
    [JsonPropertyName("games")] public List<GameRecord> Games { get; set; } = new();
    [JsonPropertyName("known_tags")] public List<string> KnownTags { get; set; } = new();
    [JsonPropertyName("saved_views")] public List<SavedViewRecord> SavedViews { get; set; } = new();
    [JsonPropertyName("config")] public ConfigRecord? Config { get; set; }
}

public sealed class AccountRecord
{
    [JsonPropertyName("user_id")] public string UserId { get; set; } = "";
    [JsonPropertyName("username")] public string Username { get; set; } = "";
    [JsonPropertyName("active")] public bool Active { get; set; }
}

public sealed class AuthStatusResponse
{
    [JsonPropertyName("user_id")] public string UserId { get; set; } = "";
    [JsonPropertyName("signed_in")] public bool SignedIn { get; set; }
    [JsonPropertyName("username")] public string Username { get; set; } = "";
    [JsonPropertyName("accounts")] public List<AccountRecord> Accounts { get; set; } = new();
}

public sealed class LoginUrlResponse
{
    [JsonPropertyName("url")] public string Url { get; set; } = "";
    [JsonPropertyName("success_prefix")] public string SuccessPrefix { get; set; } = "https://embed.gog.com/on_login_success";
}

public sealed class StoreVideoRecord
{
    [JsonPropertyName("video_url")] public string VideoUrl { get; set; } = "";
    [JsonPropertyName("watch_url")] public string WatchUrl { get; set; } = "";
    [JsonPropertyName("thumbnail_url")] public string ThumbnailUrl { get; set; } = "";
    [JsonPropertyName("provider")] public string Provider { get; set; } = "youtube";
    [JsonPropertyName("title")] public string Title { get; set; } = "Trailer";
}

public sealed class StoreMetaRecord
{
    [JsonPropertyName("summary")] public string Summary { get; set; } = "";
    [JsonPropertyName("description")] public string Description { get; set; } = "";
    [JsonPropertyName("developer")] public string Developer { get; set; } = "";
    [JsonPropertyName("publisher")] public string Publisher { get; set; } = "";
    [JsonPropertyName("background_url")] public string BackgroundUrl { get; set; } = "";
    [JsonPropertyName("icon_url")] public string IconUrl { get; set; } = "";
    [JsonPropertyName("logo_url")] public string LogoUrl { get; set; } = "";
    [JsonPropertyName("screenshot_urls")] public List<string> ScreenshotUrls { get; set; } = new();
    [JsonPropertyName("videos")] public List<StoreVideoRecord> Videos { get; set; } = new();
}

public sealed class AccountDetailsRecord
{
    [JsonPropertyName("cd_key")] public string CdKey { get; set; } = "";
    [JsonPropertyName("dlcs")] public List<Dictionary<string, object>> Dlcs { get; set; } = new();
    [JsonPropertyName("extras")] public List<Dictionary<string, object>> Extras { get; set; } = new();
}

public sealed class AchievementRecord
{
    [JsonPropertyName("key")] public string Key { get; set; } = "";
    [JsonPropertyName("name")] public string Name { get; set; } = "";
    [JsonPropertyName("description")] public string Description { get; set; } = "";
    [JsonPropertyName("unlocked")] public bool Unlocked { get; set; }
}

public sealed class GameStatRecord
{
    [JsonPropertyName("name")] public string Name { get; set; } = "";
    [JsonPropertyName("value")] public string Value { get; set; } = "";
}

public sealed class LeaderboardEntryRecord
{
    [JsonPropertyName("rank")] public int Rank { get; set; }
    [JsonPropertyName("username")] public string Username { get; set; } = "";
    [JsonPropertyName("score")] public int Score { get; set; }
}

public sealed class LeaderboardRecord
{
    [JsonPropertyName("leaderboard_id")] public string LeaderboardId { get; set; } = "";
    [JsonPropertyName("name")] public string Name { get; set; } = "";
    [JsonPropertyName("entries")] public List<LeaderboardEntryRecord> Entries { get; set; } = new();
}

public sealed class GameReviewRecord
{
    [JsonPropertyName("author")] public string Author { get; set; } = "";
    [JsonPropertyName("rating")] public double Rating { get; set; }
    [JsonPropertyName("title")] public string Title { get; set; } = "";
    [JsonPropertyName("body")] public string Body { get; set; } = "";
    [JsonPropertyName("verified_owner")] public bool VerifiedOwner { get; set; }
}

public sealed class ReviewsSummaryRecord
{
    [JsonPropertyName("average_rating")] public double AverageRating { get; set; }
    [JsonPropertyName("review_count")] public int ReviewCount { get; set; }
    [JsonPropertyName("reviews")] public List<GameReviewRecord> Reviews { get; set; } = new();
}

public sealed class FriendRecord
{
    [JsonPropertyName("user_id")] public string UserId { get; set; } = "";
    [JsonPropertyName("username")] public string Username { get; set; } = "";
    [JsonPropertyName("status")] public string Status { get; set; } = "offline";
    [JsonPropertyName("game_title")] public string GameTitle { get; set; } = "";
}

public sealed class FriendsResponse
{
    [JsonPropertyName("friends")] public List<FriendRecord> Friends { get; set; } = new();
}

public sealed class GalaxyBuildRecord
{
    [JsonPropertyName("build_id")] public string BuildId { get; set; } = "";
    [JsonPropertyName("version_name")] public string VersionName { get; set; } = "";
    [JsonPropertyName("branch")] public string Branch { get; set; } = "";
    [JsonPropertyName("date_published")] public string DatePublished { get; set; } = "";
    [JsonPropertyName("display_label")] public string DisplayLabel { get; set; } = "";
}

public sealed class PinnedBuildRecord
{
    [JsonPropertyName("build_id")] public string BuildId { get; set; } = "";
    [JsonPropertyName("version_name")] public string VersionName { get; set; } = "";
}

public sealed class CometStatusResponse
{
    [JsonPropertyName("installed")] public bool Installed { get; set; }
    [JsonPropertyName("version")] public string Version { get; set; } = "";
    [JsonPropertyName("enabled")] public bool Enabled { get; set; }
    [JsonPropertyName("running")] public bool Running { get; set; }
}

public sealed class GameDetailsResponse
{
    [JsonPropertyName("store")] public StoreMetaRecord? Store { get; set; }
    [JsonPropertyName("account")] public AccountDetailsRecord? Account { get; set; }
    [JsonPropertyName("achievements")] public List<AchievementRecord> Achievements { get; set; } = new();
    [JsonPropertyName("stats")] public List<GameStatRecord> Stats { get; set; } = new();
    [JsonPropertyName("leaderboards")] public List<LeaderboardRecord> Leaderboards { get; set; } = new();
    [JsonPropertyName("reviews")] public ReviewsSummaryRecord? Reviews { get; set; }
    [JsonPropertyName("builds")] public List<GalaxyBuildRecord> Builds { get; set; } = new();
    [JsonPropertyName("pinned_build")] public PinnedBuildRecord? PinnedBuild { get; set; }
}

public sealed class CloudSyncResponse
{
    [JsonPropertyName("uploaded")] public int Uploaded { get; set; }
    [JsonPropertyName("downloaded")] public int Downloaded { get; set; }
}

public sealed class CloudConflictRecord
{
    [JsonPropertyName("location")] public string Location { get; set; } = "";
    [JsonPropertyName("rel_path")] public string RelPath { get; set; } = "";
    [JsonPropertyName("recommended")] public string Recommended { get; set; } = "";
}

public sealed class CloudConflictsResponse
{
    [JsonPropertyName("conflicts")] public List<CloudConflictRecord> Conflicts { get; set; } = new();
}

public sealed class CloudQuotaResponse
{
    [JsonPropertyName("used_bytes")] public long UsedBytes { get; set; }
    [JsonPropertyName("quota_bytes")] public long QuotaBytes { get; set; }
    [JsonPropertyName("file_count")] public int FileCount { get; set; }
}

public sealed class LeaderboardEntriesResponse
{
    [JsonPropertyName("entries")] public List<LeaderboardEntryRecord> Entries { get; set; } = new();
}

public sealed class VerifyResponse
{
    [JsonPropertyName("ok")] public bool Ok { get; set; }
    [JsonPropertyName("summary")] public string Summary { get; set; } = "";
}

public sealed class DownloadResponse
{
    [JsonPropertyName("path")] public string Path { get; set; } = "";
    [JsonPropertyName("installer_name")] public string InstallerName { get; set; } = "";
}

public sealed class BackupResponse
{
    [JsonPropertyName("files")] public int Files { get; set; }
    [JsonPropertyName("covers")] public int Covers { get; set; }
    [JsonPropertyName("path")] public string Path { get; set; } = "";
}

public sealed class UpdateCheckResponse
{
    [JsonPropertyName("update_available")] public bool UpdateAvailable { get; set; }
    [JsonPropertyName("latest")] public string Latest { get; set; } = "";
    [JsonPropertyName("release_url")] public string ReleaseUrl { get; set; } = "";
    [JsonPropertyName("can_self_install")] public bool CanSelfInstall { get; set; }
}

public sealed class ApplyUpdateResponse
{
    [JsonPropertyName("updated")] public bool Updated { get; set; }
    [JsonPropertyName("message")] public string Message { get; set; } = "";
}

public sealed class FriendInvitationRecord
{
    [JsonPropertyName("invitation_id")] public string InvitationId { get; set; } = "";
    [JsonPropertyName("user_id")] public string UserId { get; set; } = "";
    [JsonPropertyName("username")] public string Username { get; set; } = "";
    [JsonPropertyName("direction")] public string Direction { get; set; } = "incoming";
    [JsonPropertyName("date_created")] public string DateCreated { get; set; } = "";
}

public sealed class FriendInvitationsResponse
{
    [JsonPropertyName("invitations")] public List<FriendInvitationRecord> Invitations { get; set; } = new();
}

public sealed class UserProfileRecord
{
    [JsonPropertyName("user_id")] public string UserId { get; set; } = "";
    [JsonPropertyName("username")] public string Username { get; set; } = "";
    [JsonPropertyName("avatar_url")] public string AvatarUrl { get; set; } = "";
}

public sealed class UserSearchResponse
{
    [JsonPropertyName("users")] public List<UserProfileRecord> Users { get; set; } = new();
}

public sealed class ActionResultResponse
{
    [JsonPropertyName("ok")] public bool Ok { get; set; }
    [JsonPropertyName("message")] public string Message { get; set; } = "";
}

public sealed class ChatMessageRecord
{
    [JsonPropertyName("sender_name")] public string SenderName { get; set; } = "";
    [JsonPropertyName("body")] public string Body { get; set; } = "";
    [JsonPropertyName("is_mine")] public bool IsMine { get; set; }
}

public sealed class ChatHistoryResponse
{
    [JsonPropertyName("messages")] public List<ChatMessageRecord> Messages { get; set; } = new();
}

public sealed class GameDlcRecord
{
    [JsonPropertyName("title")] public string Title { get; set; } = "";
    [JsonPropertyName("installed")] public bool Installed { get; set; }
    [JsonPropertyName("size_text")] public string SizeText { get; set; } = "";
    [JsonPropertyName("downlink")] public string Downlink { get; set; } = "";
}

public sealed class GameDlcsResponse
{
    [JsonPropertyName("current_language")] public string CurrentLanguage { get; set; } = "English";
    [JsonPropertyName("available_languages")] public List<string> AvailableLanguages { get; set; } = new();
    [JsonPropertyName("dlcs")] public List<GameDlcRecord> Dlcs { get; set; } = new();
}

public sealed class CompareAchievementsResponse
{
    [JsonPropertyName("total")] public int Total { get; set; }
    [JsonPropertyName("mine_unlocked")] public int MineUnlocked { get; set; }
    [JsonPropertyName("friend_unlocked")] public int FriendUnlocked { get; set; }
}

public sealed class GalaxyBuildApplyResponse
{
    [JsonPropertyName("ok")] public bool Ok { get; set; }
    [JsonPropertyName("files_updated")] public int FilesUpdated { get; set; }
    [JsonPropertyName("files_skipped")] public int FilesSkipped { get; set; }
    [JsonPropertyName("version")] public string Version { get; set; } = "";
    [JsonPropertyName("error")] public string Error { get; set; } = "";
}

public sealed class CompanionPartRecord
{
    [JsonPropertyName("title")] public string Title { get; set; } = "";
    [JsonPropertyName("url")] public string Url { get; set; } = "";
    [JsonPropertyName("auth_header")] public string AuthHeader { get; set; } = "";
}

public sealed class ResolveDownloadResponse
{
    [JsonPropertyName("title")] public string Title { get; set; } = "";
    [JsonPropertyName("url")] public string Url { get; set; } = "";
    [JsonPropertyName("auth_header")] public string AuthHeader { get; set; } = "";
    [JsonPropertyName("dest_dir")] public string DestDir { get; set; } = "";
    [JsonPropertyName("product_id")] public int ProductId { get; set; }
    [JsonPropertyName("companion_parts")] public List<CompanionPartRecord> CompanionParts { get; set; } = new();
}

public sealed class BulkBackupItemRecord
{
    [JsonPropertyName("id")] public string Id { get; set; } = "";
    [JsonPropertyName("product_id")] public int ProductId { get; set; }
    [JsonPropertyName("game_title")] public string GameTitle { get; set; } = "";
    [JsonPropertyName("item_name")] public string ItemName { get; set; } = "";
    [JsonPropertyName("kind")] public string Kind { get; set; } = "installer";
    [JsonPropertyName("os_name")] public string OsName { get; set; } = "";
    [JsonPropertyName("size_text")] public string SizeText { get; set; } = "";
    [JsonPropertyName("size_bytes")] public long SizeBytes { get; set; }
    [JsonPropertyName("downlink")] public string Downlink { get; set; } = "";
}

public sealed class BulkBackupSpaceRecord
{
    [JsonPropertyName("count")] public int Count { get; set; }
    [JsonPropertyName("total_bytes")] public long TotalBytes { get; set; }
    [JsonPropertyName("free_bytes")] public long FreeBytes { get; set; }
    [JsonPropertyName("total_human")] public string TotalHuman { get; set; } = "";
    [JsonPropertyName("free_human")] public string FreeHuman { get; set; } = "";
    [JsonPropertyName("fits")] public bool Fits { get; set; } = true;
}

public sealed class BulkScanResponse
{
    [JsonPropertyName("items")] public List<BulkBackupItemRecord> Items { get; set; } = new();
    [JsonPropertyName("space")] public BulkBackupSpaceRecord Space { get; set; } = new();
    [JsonPropertyName("dest_dir")] public string DestDir { get; set; } = "";
}

public sealed class SyncFolderResponse
{
    [JsonPropertyName("ok")] public bool Ok { get; set; }
    [JsonPropertyName("games_with_tags")] public int GamesWithTags { get; set; }
    [JsonPropertyName("saved_views")] public int SavedViews { get; set; }
    [JsonPropertyName("error")] public string Error { get; set; } = "";
}

internal sealed class BridgeEnvelope<T>
{
    [JsonPropertyName("ok")] public bool Ok { get; set; }
    [JsonPropertyName("data")] public T? Data { get; set; }
    [JsonPropertyName("error")] public string? Error { get; set; }
}

/// <summary>
/// Calls the shared Python nebula_app.core.cli_bridge so Windows reuses 100% of
/// Nebula's GOG OAuth2, Cloud Saves, Achievements, Tags, Mods, Backup, and Library logic.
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

    private static string ResolvePythonExe()
    {
        var bundled = Path.Combine(AppContext.BaseDirectory, "python", "python.exe");
        if (File.Exists(bundled))
            return bundled;
        return "python";
    }

    public static async Task<T> RunAsync<T>(params string[] args)
    {
        var psi = new ProcessStartInfo
        {
            FileName = ResolvePythonExe(),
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
        psi.Environment["PYTHONDONTWRITEBYTECODE"] = "1";
        psi.Environment["NEBULA_APP_DIR"] = AppContext.BaseDirectory;
        psi.Environment["NEBULA_PID"] = Environment.ProcessId.ToString();

        using var proc = Process.Start(psi) ?? throw new InvalidOperationException("Could not start Python bridge.");
        var stdoutTask = proc.StandardOutput.ReadToEndAsync();
        var stderrTask = proc.StandardError.ReadToEndAsync();
        await Task.WhenAll(stdoutTask, stderrTask);
        await proc.WaitForExitAsync();

        var stdout = stdoutTask.Result;
        var stderr = stderrTask.Result;
        if (string.IsNullOrWhiteSpace(stdout))
            throw new InvalidOperationException(string.IsNullOrWhiteSpace(stderr)
                ? $"Nebula bridge exited with code {proc.ExitCode}."
                : stderr.Trim());

        var env = JsonSerializer.Deserialize<BridgeEnvelope<T>>(stdout)
            ?? throw new InvalidOperationException("Invalid JSON from Nebula bridge.");
        if (!env.Ok || env.Data is null)
            throw new InvalidOperationException(env.Error ?? "Nebula bridge failed.");
        return env.Data;
    }
}
