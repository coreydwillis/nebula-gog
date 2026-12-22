import Foundation

struct CompanionItem: Identifiable, Decodable, Hashable {
    let id: String
    let name: String
    let description: String
    let badge: String
    let is_gog_mod: Bool
    let gog_product_id: Int
    let repo_url: String
    let installed: Bool
    let installed_version: String
    let can_install: Bool
    let use_on_play: Bool

    enum CodingKeys: String, CodingKey {
        case id, name, description, badge, is_gog_mod, gog_product_id, repo_url
        case installed, installed_version, can_install, use_on_play
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        id = try c.decode(String.self, forKey: .id)
        name = try c.decode(String.self, forKey: .name)
        description = try c.decodeIfPresent(String.self, forKey: .description) ?? ""
        badge = try c.decodeIfPresent(String.self, forKey: .badge) ?? ""
        is_gog_mod = try c.decodeIfPresent(Bool.self, forKey: .is_gog_mod) ?? false
        gog_product_id = try c.decodeIfPresent(Int.self, forKey: .gog_product_id) ?? 0
        repo_url = try c.decodeIfPresent(String.self, forKey: .repo_url) ?? ""
        installed = try c.decodeIfPresent(Bool.self, forKey: .installed) ?? false
        installed_version = try c.decodeIfPresent(String.self, forKey: .installed_version) ?? ""
        can_install = try c.decodeIfPresent(Bool.self, forKey: .can_install) ?? false
        use_on_play = try c.decodeIfPresent(Bool.self, forKey: .use_on_play) ?? false
    }
}

struct CompanionInstallPayload: Decodable {
    let ok: Bool
    let id: String
    let name: String
    let version: String
    let installed: Bool
    let message: String
}

struct CompanionUpdatePayload: Decodable {
    let update_available: Bool
    let installed_version: String
    let latest_tag: String
}

struct GameItem: Identifiable, Decodable, Hashable {
    var id: String { key }
    let key: String
    let title: String
    let product_id: Int
    let version: String
    let category: String
    let works_on_linux: Bool
    let works_on_windows: Bool
    let works_on_mac: Bool
    let installed: Bool
    let install_dir: String
    let cover_url: String
    let tags: [String]
    let rating: Int
    let notes: String
    let hidden: Bool
    let launch_args: String
    let env_vars: String
    let last_played: Double
    let playtime_text: String
    let companions: [CompanionItem]
    let mac_arch: String
    let mac_compat_warning: String
    let is_dosbox: Bool

    enum CodingKeys: String, CodingKey {
        case key, title, product_id, version, category
        case works_on_linux, works_on_windows, works_on_mac
        case installed, install_dir, cover_url, tags, rating, notes
        case hidden, launch_args, env_vars, last_played, playtime_text, companions
        case mac_arch, mac_compat_warning, is_dosbox
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        key = try c.decode(String.self, forKey: .key)
        title = try c.decode(String.self, forKey: .title)
        product_id = try c.decodeIfPresent(Int.self, forKey: .product_id) ?? 0
        version = try c.decodeIfPresent(String.self, forKey: .version) ?? ""
        category = try c.decodeIfPresent(String.self, forKey: .category) ?? ""
        works_on_linux = try c.decodeIfPresent(Bool.self, forKey: .works_on_linux) ?? false
        works_on_windows = try c.decodeIfPresent(Bool.self, forKey: .works_on_windows) ?? false
        works_on_mac = try c.decodeIfPresent(Bool.self, forKey: .works_on_mac) ?? false
        installed = try c.decodeIfPresent(Bool.self, forKey: .installed) ?? false
        install_dir = try c.decodeIfPresent(String.self, forKey: .install_dir) ?? ""
        cover_url = try c.decodeIfPresent(String.self, forKey: .cover_url) ?? ""
        tags = try c.decodeIfPresent([String].self, forKey: .tags) ?? []
        rating = try c.decodeIfPresent(Int.self, forKey: .rating) ?? 0
        notes = try c.decodeIfPresent(String.self, forKey: .notes) ?? ""
        hidden = try c.decodeIfPresent(Bool.self, forKey: .hidden) ?? false
        launch_args = try c.decodeIfPresent(String.self, forKey: .launch_args) ?? ""
        env_vars = try c.decodeIfPresent(String.self, forKey: .env_vars) ?? ""
        last_played = try c.decodeIfPresent(Double.self, forKey: .last_played) ?? 0.0
        playtime_text = try c.decodeIfPresent(String.self, forKey: .playtime_text) ?? ""
        companions = try c.decodeIfPresent([CompanionItem].self, forKey: .companions) ?? []
        mac_arch = try c.decodeIfPresent(String.self, forKey: .mac_arch) ?? ""
        mac_compat_warning = try c.decodeIfPresent(String.self, forKey: .mac_compat_warning) ?? ""
        is_dosbox = try c.decodeIfPresent(Bool.self, forKey: .is_dosbox) ?? false
    }

    var platformText: String {
        var parts: [String] = []
        if works_on_mac { parts.append("macOS") }
        if works_on_windows { parts.append("Windows") }
        if works_on_linux { parts.append("Linux") }
        return parts.isEmpty ? "-" : parts.joined(separator: ", ")
    }
    var statusText: String { installed ? "Installed" : "GOG Library" }
    var ratingText: String { rating > 0 ? String(repeating: "★", count: rating) : "-" }
    var tagsText: String { tags.isEmpty ? "-" : tags.joined(separator: ", ") }
}

struct SavedViewItem: Identifiable, Decodable, Hashable {
    let id: String
    let name: String
    let base_filter: String
    let tags: [String]
    let view_mode: String
    let sort_by: String
    let match_all_tags: Bool?
    let search_text: String?
}

struct ConfigPayload: Decodable {
    let auto_fetch_bonus_content: Bool?
    let thumbnail_size: Int?
    let details_columns: [String]?
    let theme: String?
    let install_root: String?
    let default_backup_filename: String?
}

struct LibraryPayload: Decodable {
    let games: [GameItem]
    let known_tags: [String]
    let saved_views: [SavedViewItem]
    let config: ConfigPayload?
}

struct AccountItem: Identifiable, Decodable, Hashable {
    var id: String { user_id }
    let user_id: String
    let username: String
    let active: Bool
}

struct AuthStatusPayload: Decodable {
    let signed_in: Bool
    let username: String
    let accounts: [AccountItem]?
}

struct LoginUrlPayload: Decodable {
    let url: String
    let success_prefix: String
}

struct StoreVideoItem: Identifiable, Decodable {
    var id: String { video_url }
    let video_url: String
    let watch_url: String?
    let thumbnail_url: String?
    let provider: String?
    let title: String?
}

struct StoreMeta: Decodable {
    let summary: String?
    let description: String?
    let developer: String?
    let publisher: String?
    let release_date: String?
    let background_url: String?
    let icon_url: String?
    let logo_url: String?
    let screenshot_urls: [String]?
    let videos: [StoreVideoItem]?
}

struct RemoteInstallerItem: Identifiable, Decodable {
    var id: String { downlink + name }
    let os_name: String
    let name: String
    let version: String
    let language: String
    let size_text: String
    let downlink: String
}

struct RemoteDlcItem: Identifiable, Decodable {
    var id: String { title }
    let title: String
}

struct RemoteExtraItem: Identifiable, Decodable {
    var id: String { downlink + name }
    let name: String
    let extra_type: String
    let size_text: String
    let downlink: String
}

struct AccountDetails: Decodable {
    let installers: [RemoteInstallerItem]
    let extras: [RemoteExtraItem]
    let dlcs: [RemoteDlcItem]
    let cd_key: String
    let changelog: String
}

struct AchievementItem: Identifiable, Decodable {
    var id: String { (key ?? achievement_id ?? "") + name }
    let key: String?
    let achievement_id: String?
    let name: String
    let description: String
    let unlocked: Bool
    let rarity: Double?
    var achKey: String { key ?? achievement_id ?? "" }
}

struct GameStatItem: Identifiable, Decodable {
    var id: String { name }
    let name: String
    let value: String
}

struct LeaderboardEntryItem: Identifiable, Decodable {
    var id: String { "\(rank)-\(username)" }
    let rank: Int
    let username: String
    let score: Int
}

struct LeaderboardItem: Identifiable, Decodable {
    var id: String { leaderboard_id + name }
    let leaderboard_id: String
    let name: String
    let entries: [LeaderboardEntryItem]
}

struct GameReviewItem: Identifiable, Decodable {
    var id: String { author + date + title }
    let author: String
    let rating: Double
    let title: String
    let body: String
    let verified_owner: Bool
    let date: String
}

struct ReviewsSummaryPayload: Decodable {
    let average_rating: Double
    let review_count: Int
    let reviews: [GameReviewItem]
}

struct FriendItem: Identifiable, Decodable {
    var id: String { user_id }
    let user_id: String
    let username: String
    let avatar_url: String
    let status: String
    let game_title: String
    let presence_text: String?

    enum CodingKeys: String, CodingKey {
        case user_id, username, avatar_url, status, game_title, presence_text
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        user_id = try c.decode(String.self, forKey: .user_id)
        username = try c.decodeIfPresent(String.self, forKey: .username) ?? user_id
        avatar_url = try c.decodeIfPresent(String.self, forKey: .avatar_url) ?? ""
        status = try c.decodeIfPresent(String.self, forKey: .status) ?? "offline"
        game_title = try c.decodeIfPresent(String.self, forKey: .game_title) ?? ""
        presence_text = try c.decodeIfPresent(String.self, forKey: .presence_text)
    }
}

struct FriendsPayload: Decodable {
    let friends: [FriendItem]
    let user_status: String?
}

struct FriendInvitationItem: Identifiable, Decodable {
    var id: String { "\(direction)-\(user_id)" }
    let invitation_id: String
    let user_id: String
    let username: String
    let direction: String
    let date_created: String
}

struct FriendInvitationsPayload: Decodable {
    let invitations: [FriendInvitationItem]
}

struct UserProfilePayload: Identifiable, Decodable {
    var id: String { user_id }
    let user_id: String
    let username: String
    let avatar_url: String
}

struct UserSearchPayload: Decodable {
    let users: [UserProfilePayload]
}

struct ActionResultPayload: Decodable {
    let ok: Bool
    let message: String?
}

struct ChatMessageItem: Identifiable, Decodable {
    var id: String { message_id.isEmpty ? "\(sender_id)-\(timestamp)-\(body.prefix(12))" : message_id }
    let message_id: String
    let sender_id: String
    let sender_name: String
    let body: String
    let timestamp: String
    let is_mine: Bool
}

struct ChatHistoryPayload: Decodable {
    let messages: [ChatMessageItem]
}

struct GameDlcItem: Identifiable, Decodable {
    var id: String { title }
    let title: String
    let installed: Bool
    let installer_name: String
    let os_name: String
    let language: String
    let size_text: String
    let downlink: String
}

struct GameDlcsPayload: Decodable {
    let product_id: Int
    let current_language: String
    let available_languages: [String]
    let dlcs: [GameDlcItem]
}

struct AchievementComparisonItem: Identifiable, Decodable {
    var id: String { key }
    let key: String
    let name: String
    let description: String
    let rarity: Double
    let mine_unlocked: Bool
    let friend_unlocked: Bool
}

struct CompareAchievementsPayload: Decodable {
    let total: Int
    let mine_unlocked: Int
    let friend_unlocked: Int
    let items: [AchievementComparisonItem]
}

struct GalaxyBuildApplyPayload: Decodable {
    let ok: Bool
    let files_updated: Int?
    let files_skipped: Int?
    let version: String?
    let error: String?
}

struct DownloadPartItem: Decodable {
    let title: String
    let url: String
    let auth_header: String?
}

struct ResolveDownloadPayload: Decodable {
    let title: String
    let url: String
    let auth_header: String
    let dest_dir: String
    let product_id: Int
    let companion_parts: [DownloadPartItem]?
}

struct WindowsInstallResult: Decodable {
    let installed: Bool
    let install_dir: String
    let runner: String
    let exe_relpath: String?
    let message: String?
}

struct CometInstallResult: Decodable {
    let version: String?
    let binary_path: String?
    let installed: Bool
}

struct AccountSwitchResult: Decodable {
    let username: String?
    let user_id: String?
}

struct EmptyBridgePayload: Decodable {}

struct BulkBackupItem: Identifiable, Decodable {
    let id: String
    let product_id: Int
    let game_title: String
    let item_name: String
    let kind: String
    let os_name: String
    let size_text: String
    let size_bytes: Int
    let downlink: String
}

struct BulkBackupSpace: Decodable {
    let count: Int
    let total_bytes: Int
    let free_bytes: Int
    let total_human: String
    let free_human: String
    let fits: Bool
}

struct BulkScanPayload: Decodable {
    let items: [BulkBackupItem]
    let space: BulkBackupSpace
    let dest_dir: String
}

struct SyncFolderPayload: Decodable {
    let ok: Bool
    let games_with_tags: Int?
    let saved_views: Int?
    let error: String?
}

struct GalaxyBuildItem: Identifiable, Decodable {
    var id: String { build_id }
    let build_id: String
    let os_name: String
    let version_name: String
    let branch: String
    let date_published: String
    let display_label: String
}

struct PinnedBuildItem: Decodable {
    let build_id: String?
    let version_name: String?
}

struct CometStatusPayload: Decodable {
    let installed: Bool
    let version: String
    let enabled: Bool
    let running: Bool
}

struct MacWineRunnerItem: Decodable, Identifiable {
    let kind: String
    let name: String
    let bin_path: String
    var id: String { bin_path }
}

struct MetalCompatStatusPayload: Decodable {
    let supported: Bool
    let wine_installed: Bool
    let wine_runners: [MacWineRunnerItem]
    let dxvk_installed: Bool
    let dxvk_version: String
    let dxmt_installed: Bool
    let dxmt_version: String
    let moltenvk_installed: Bool
    let moltenvk_icd: String
    let metal_compat_enabled: Bool
    let metal_hud_enabled: Bool
}

struct DosboxStatusPayload: Decodable {
    let installed: Bool
    let version: String
    let bin_path: String
    let enabled: Bool
}

struct LeaderboardEntriesPayload: Decodable {
    let entries: [LeaderboardEntryItem]
}

struct CloudConflictItem: Decodable {
    let location: String
    let rel_path: String
    let recommended: String
}

struct CloudConflictsPayload: Decodable {
    let conflicts: [CloudConflictItem]
}

struct CloudQuotaPayload: Decodable {
    let used_bytes: Int
    let quota_bytes: Int
    let file_count: Int
}

struct GameDetailsPayload: Decodable {
    let store: StoreMeta?
    let account: AccountDetails?
    let achievements: [AchievementItem]
    let stats: [GameStatItem]?
    let leaderboards: [LeaderboardItem]?
    let reviews: ReviewsSummaryPayload?
    let builds: [GalaxyBuildItem]?
    let pinned_build: PinnedBuildItem?
}

struct CloudSyncResult: Decodable {
    let uploaded: Int
    let downloaded: Int
}

struct VerifyResult: Decodable {
    let ok: Bool
    let summary: String
    let checked: Int
    let repaired: Int
}

struct DownloadResult: Decodable {
    let path: String
    let installer_name: String
    let extras_downloaded: [String]
}

struct BackupResult: Decodable {
    let files: Int
    let covers: Int
    let path: String
}

struct UpdateCheckPayload: Decodable {
    let update_available: Bool
    let current: String?
    let latest: String?
    let release_url: String?
    let can_self_install: Bool?
}

struct ApplyUpdatePayload: Decodable {
    let updated: Bool
    let tag: String?
    let message: String
}

private struct BridgeEnvelope<T: Decodable>: Decodable {
    let ok: Bool
    let data: T?
    let error: String?
}

/// Calls the shared Python `nebula_app.core.cli_bridge` so macOS reuses 100% of
/// Nebula's GOG OAuth2, Cloud Saves, Achievements, Tags, Mods, Backup, and Library logic.
final class NebulaBridge {
    static let shared = NebulaBridge()

    private var corePythonPath: String {
        if let res = Bundle.main.resourcePath {
            let bundled = (res as NSString).appendingPathComponent("core")
            if FileManager.default.fileExists(atPath: bundled) {
                return bundled
            }
        }
        return URL(fileURLWithPath: FileManager.default.currentDirectoryPath)
            .deletingLastPathComponent()
            .deletingLastPathComponent()
            .path
    }

    func run<T: Decodable>(_ args: [String], as type: T.Type) throws -> T {
        let proc = Process()
        proc.executableURL = URL(fileURLWithPath: "/usr/bin/env")
        proc.arguments = ["python3", "-m", "nebula_app.core.cli_bridge"] + args
        var env = ProcessInfo.processInfo.environment
        env["PYTHONPATH"] = corePythonPath
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        if Bundle.main.bundlePath.hasSuffix(".app") {
            env["NEBULA_APP_BUNDLE"] = Bundle.main.bundlePath
        }
        proc.environment = env

        let outPipe = Pipe()
        let errPipe = Pipe()
        proc.standardOutput = outPipe
        proc.standardError = errPipe
        try proc.run()

        // Drain stdout and stderr concurrently before waitUntilExit() to prevent a 64 KB
        // pipe buffer deadlock when either stream produces large output.
        var errData = Data()
        let errGroup = DispatchGroup()
        errGroup.enter()
        DispatchQueue.global(qos: .userInitiated).async {
            errData = errPipe.fileHandleForReading.readDataToEndOfFile()
            errGroup.leave()
        }
        let data = outPipe.fileHandleForReading.readDataToEndOfFile()
        errGroup.wait()
        proc.waitUntilExit()

        if data.isEmpty {
            let errText = String(data: errData, encoding: .utf8)?.trimmingCharacters(in: .whitespacesAndNewlines)
            throw NSError(
                domain: "NebulaBridge",
                code: Int(proc.terminationStatus),
                userInfo: [NSLocalizedDescriptionKey: (errText?.isEmpty == false ? errText! : "Empty response from Nebula bridge")]
            )
        }
        let decoded = try JSONDecoder().decode(BridgeEnvelope<T>.self, from: data)
        if decoded.ok, let value = decoded.data {
            return value
        }
        throw NSError(
            domain: "NebulaBridge",
            code: Int(proc.terminationStatus),
            userInfo: [NSLocalizedDescriptionKey: decoded.error ?? "Unknown bridge error"]
        )
    }
}
