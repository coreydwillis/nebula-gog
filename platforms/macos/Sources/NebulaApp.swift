import AppKit
import SwiftUI
import UniformTypeIdentifiers

enum SidebarSection: Hashable {
    case all
    case recent
    case installed
    case mac
    case linux
    case windows
    case hidden
    case savedView(SavedViewItem)
}

extension SidebarSection {
    static func catalogSection(_ id: String) -> SidebarSection? {
        switch id {
        case "all": return .all
        case "recent": return .recent
        case "installed": return .installed
        case "linux": return .linux
        case "mac": return .mac
        case "windows": return .windows
        case "hidden": return .hidden
        default: return nil
        }
    }

    var symbol: String {
        switch self {
        case .all: return "square.grid.2x2"
        case .recent: return "clock"
        case .installed: return "checkmark.circle"
        case .linux, .mac: return "desktopcomputer"
        case .windows: return "window.ceiling"
        case .hidden: return "eye.slash"
        case .savedView: return "star"
        }
    }
}

@MainActor
final class NebulaViewModel: ObservableObject {
    @Published var games: [GameItem] = []
    @Published var knownTags: [String] = []
    @Published var savedViews: [SavedViewItem] = []
    @Published var signedIn = false
    @Published var username = ""
    @Published var accounts: [AccountItem] = []
    @Published var selectedSection: SidebarSection = .all
    @Published var selectedGame: GameItem?
    @Published var selectedTagFilter: String? = nil
    @Published var viewMode: ViewMode = .grid
    @Published var thumbSize: Double = 220
    @Published var detailsColumns: Set<String> = ["genre", "platform", "status"]
    @Published var detailsSortKey: String = "title"
    @Published var detailsSortAscending: Bool = true
    @Published var searchText = ""
    @Published var statusMessage = ""
    @Published var showLoginSheet = false
    @Published var showPrefsSheet = false
    @Published var showResetConfirm = false
    @Published var showFriendsSheet = false
    @Published var showDownloadsSheet = false
    @Published var showBulkBackupSheet = false
    @Published var downloads: [ResumableDownloadEntry] = []
    @Published var bulkItems: [BulkBackupItem] = []
    @Published var bulkSelectedIds: Set<String> = []
    @Published var bulkSpaceSummary: String = ""
    @Published var bulkSearch: String = ""
    @Published var bulkSort: String = "name"

    var filteredBulkItems: [BulkBackupItem] {
        let q = bulkSearch.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        let base = q.isEmpty
            ? bulkItems
            : bulkItems.filter { $0.game_title.lowercased().contains(q) || $0.item_name.lowercased().contains(q) }
        switch bulkSort {
        case "largest":
            return base.sorted { ($0.size_bytes, $1.game_title.lowercased()) > ($1.size_bytes, $0.game_title.lowercased()) }
        case "smallest":
            return base.sorted { ($0.size_bytes, $0.game_title.lowercased()) < ($1.size_bytes, $1.game_title.lowercased()) }
        default:
            return base.sorted { $0.game_title.localizedCaseInsensitiveCompare($1.game_title) == .orderedAscending }
        }
    }
    @Published var syncFolderPath: String = ""

    final class ResumableDownloadEntry: Identifiable, ObservableObject {
        let id = UUID().uuidString
        @Published var title: String
        var destDir: String
        var url: URL?
        var authHeader: String
        @Published var status: String = "Downloadingâ€¦"
        @Published var progress: Double = 0.0
        @Published var bytesDownloaded: Int64 = 0
        @Published var totalBytes: Int64 = 0
        @Published var speedBytesPerSec: Double = 0.0
        @Published var isPaused: Bool = false
        @Published var isCancelled: Bool = false
        @Published var isDone: Bool = false
        let attemptGate = DownloadAttemptGate()
        var resumeRequested = false
        var task: URLSessionDownloadTask? = nil
        var resumeData: Data? = nil
        var observation: NSKeyValueObservation? = nil
        var lastSampleTime: Date? = nil
        var lastSampleBytes: Int64 = 0
        var openWhenDone: Bool = false
        var productId: Int = 0
        var gameTitle: String = ""
        var batchGroupId: String = ""
        @Published var savedFileURL: URL? = nil
        @Published var didFail: Bool = false

        init(title: String, destDir: String = "", url: URL? = nil, authHeader: String = "", status: String = "Downloadingâ€¦") {
            self.title = title
            self.destDir = destDir
            self.url = url
            self.authHeader = authHeader
            self.status = status
        }
    }
    @Published var friends: [FriendItem] = []
    @Published var showFriendsPopover: Bool = false
    @Published var friendsError: String = ""
    @Published var friendInvitations: [FriendInvitationItem] = []
    @Published var blockedUsers: [UserProfilePayload] = []
    @Published var userStatus: String = "online"
    @Published var friendSearchQuery: String = ""
    @Published var friendSearchResults: [UserProfilePayload] = []
    @Published var activeChatFriend: FriendItem? = nil
    @Published var chatMessages: [ChatMessageItem] = []
    @Published var chatDraft: String = ""
    @Published var chatPanelWidth: CGFloat = 300
    @Published var dlcPayload: GameDlcsPayload? = nil
    @Published var compareAchievements: CompareAchievementsPayload? = nil
    @Published var enableNotifications: Bool = true
    @Published var autoCloudSync: Bool = true
    @Published var showSaveViewSheet = false
    @Published var newViewName = ""
    @Published var loginRedirectInput = ""
    @Published var loginURL: URL? = nil
    @Published var loginSuccessPrefix = "https://embed.gog.com/on_login_success"
    @Published var isExchangingCode = false
    @Published var hasLoaded = false
    @Published var dismissedOnboarding = false
    @Published var autoFetchBonusContent = false
    @Published var theme: String = "system"
    @Published var cometStatus: CometStatusPayload? = nil
    @Published var metalCompat: MetalCompatStatusPayload? = nil
    @Published var isInstallingMetalCompat = false
    @Published var metalCompatError = ""
    @Published var dosboxStatus: DosboxStatusPayload? = nil
    @Published var isInstallingDosbox = false
    @Published var pendingInstallerRefresh = false

    var preferredColorScheme: ColorScheme? {
        switch theme {
        case "light": return .light
        case "dark": return .dark
        default: return nil
        }
    }
    @Published var updateInfo: UpdateCheckPayload? = nil
    @Published var isUpdating = false

    // Selected game detail state
    @Published var detailLoading = false
    @Published var detailPayload: GameDetailsPayload? = nil
    @Published var detailStatus = ""
    @Published var installingCompanionIds: Set<String> = []
    @Published var companionUpdates: [String: CompanionUpdatePayload] = [:]
    @Published var leaderboardScopes: [String: String] = [:]
    @Published var leaderboardOverrides: [String: [LeaderboardEntryItem]] = [:]
    @Published var pendingCloudConflictGame: GameItem? = nil
    @Published var pendingCloudConflictFiles: [String] = []
    private var detailCache: [Int: GameDetailsPayload] = [:]
    private var accountRevision = 0
    private var loadRevision = 0
    private var dlcCache: [Int: GameDlcsPayload] = [:]
    private var loadingDetailPid: Int? = nil
    private var loadingDlcPid: Int? = nil

    var filteredGames: [GameItem] {
        games.filter { g in
            switch selectedSection {
            case .hidden:
                if !g.hidden { return false }
            case .recent:
                if g.hidden || g.last_played <= 0 { return false }
            case .installed:
                if g.hidden || !g.installed { return false }
            case .linux:
                if g.hidden || !g.works_on_linux { return false }
            case .mac:
                if g.hidden || !g.works_on_mac { return false }
            case .windows:
                if g.hidden || !g.works_on_windows { return false }
            case .all:
                if g.hidden { return false }
            case .savedView(let sv):
                if g.hidden { return false }
                if sv.base_filter == "installed" && !g.installed { return false }
                if !sv.tags.isEmpty {
                    let low = Set(g.tags.map { $0.lowercased() })
                    let matching = sv.tags.filter { low.contains($0.lowercased()) }
                    if matching.isEmpty || (sv.match_all_tags == true && matching.count != sv.tags.count) {
                        return false
                    }
                }
            }
            if let tag = selectedTagFilter {
                let low = Set(g.tags.map { $0.lowercased() })
                if !low.contains(tag.lowercased()) { return false }
            }
            if !searchText.isEmpty {
                let hay = ([g.title, g.category] + g.tags).joined(separator: " ").lowercased()
                return hay.contains(searchText.lowercased())
            }
            return true
        }
    }

    var emptyTitle: String {
        if !searchText.isEmpty || selectedTagFilter != nil { return "No Matching Games" }
        switch selectedSection {
        case .hidden: return "No Hidden Games"
        case .recent: return "No Recently Played Games"
        case .installed: return "No Installed Games"
        case .savedView(let sv): return "No Games in \(sv.name)"
        default: return signedIn ? "No Games Here" : "No Games Yet"
        }
    }

    var emptyDescription: String {
        if !searchText.isEmpty || selectedTagFilter != nil { return "Try clearing your search or tag filter." }
        switch selectedSection {
        case .hidden: return "Games you hide from their detail page will appear here."
        case .recent: return "Games you launch in Nebula will appear here."
        case .installed: return "Install a game from your GOG library to see it here."
        case .savedView: return "No games match this saved view's filters yet."
        default: return signedIn ? "Click Sync GOG to refresh your library." : "Sign in with GOG to browse your library."
        }
    }

    func load(sync: Bool = false) {
        if sync { statusMessage = "Syncing GOG libraryâ€¦" }
        loadRevision += 1
        let revision = loadRevision
        Task.detached {
            var loadError = ""
            var auth: AuthStatusPayload? = nil
            var lib: LibraryPayload? = nil
            do {
                auth = try NebulaBridge.shared.run(["auth-status"], as: AuthStatusPayload.self)
            } catch {
                loadError = error.localizedDescription
            }
            do {
                lib = try NebulaBridge.shared.run(sync ? ["library", "--sync"] : ["library"], as: LibraryPayload.self)
            } catch {
                if loadError.isEmpty { loadError = error.localizedDescription }
            }
            await MainActor.run {
                guard self.loadRevision == revision else { return }
                if let auth {
                    self.signedIn = auth.signed_in
                    self.username = auth.username
                    self.accounts = auth.accounts ?? []
                    if auth.signed_in {
                        self.dismissedOnboarding = true
                    }
                }
                if let lib {
                    self.games = lib.games
                    self.knownTags = lib.known_tags
                    self.savedViews = lib.saved_views
                    if let cfg = lib.config {
                        self.autoFetchBonusContent = cfg.auto_fetch_bonus_content ?? false
                        if let sz = cfg.thumbnail_size { self.thumbSize = Double(sz) }
                        if let cols = cfg.details_columns { self.detailsColumns = Set(cols) }
                        if let th = cfg.theme { self.theme = th }
                    }
                    if let sel = self.selectedGame,
                       let updated = lib.games.first(where: { $0.key == sel.key }) {
                        self.selectedGame = updated
                    }
                }
                if !loadError.isEmpty {
                    self.statusMessage = loadError
                } else if sync {
                    self.statusMessage = ""
                }
                self.hasLoaded = true
                if self.signedIn {
                    self.loadFriends()
                }
            }
        }
    }

    func loadCometStatus() {
        Task.detached {
            let st = try? NebulaBridge.shared.run(["comet-status"], as: CometStatusPayload.self)
            await MainActor.run {
                self.cometStatus = st
                if let st, st.enabled, !st.installed {
                    self.installComet()
                }
            }
        }
    }

    func setCometEnabled(_ enabled: Bool) {
        _ = try? NebulaBridge.shared.run(
            ["config-set", "--enable-comet", enabled ? "true" : "false"],
            as: ConfigPayload.self
        )
        loadCometStatus()
    }

    func installComet() {
        statusMessage = "Downloading Comet Galaxy SDK daemonâ€¦"
        Task.detached {
            do {
                let res = try NebulaBridge.shared.run(["comet-install"], as: CometInstallResult.self)
                await MainActor.run {
                    let ver = res.version ?? ""
                    self.statusMessage = ver.isEmpty ? "Installed Comet." : "Installed Comet \(ver)."
                    self.loadCometStatus()
                }
            } catch {
                await MainActor.run { self.statusMessage = error.localizedDescription }
            }
        }
    }

    func loadMetalCompatStatus() {
        Task.detached {
            let st = try? NebulaBridge.shared.run(["metal-compat-status"], as: MetalCompatStatusPayload.self)
            await MainActor.run { self.metalCompat = st }
        }
    }

    func setMetalCompatEnabled(_ enabled: Bool) {
        _ = try? NebulaBridge.shared.run(
            ["config-set", "--macos-metal-compat", enabled ? "true" : "false"],
            as: ConfigPayload.self
        )
        loadMetalCompatStatus()
    }

    func setMetalHudEnabled(_ enabled: Bool) {
        _ = try? NebulaBridge.shared.run(
            ["config-set", "--macos-metal-hud", enabled ? "true" : "false"],
            as: ConfigPayload.self
        )
        loadMetalCompatStatus()
    }

    func installMetalCompat(component: String = "all") {
        isInstallingMetalCompat = true
        metalCompatError = ""
        let msg = component == "all"
            ? "Installing open-source Metal compatibility tools (DXVK, DXMT, Wine)â€¦"
            : "Installing \(component.uppercased())â€¦"
        statusMessage = msg
        detailStatus = msg
        Task.detached {
            do {
                let st = try NebulaBridge.shared.run(
                    ["install-metal-compat", "--component", component],
                    as: MetalCompatStatusPayload.self
                )
                await MainActor.run {
                    self.metalCompat = st
                    self.isInstallingMetalCompat = false
                    self.metalCompatError = ""
                    let doneMsg = "Metal compatibility tools ready (Wine + DXVK + DXMT)."
                    self.statusMessage = doneMsg
                    self.detailStatus = doneMsg
                }
            } catch {
                await MainActor.run {
                    self.isInstallingMetalCompat = false
                    self.metalCompatError = error.localizedDescription
                    self.statusMessage = error.localizedDescription
                    self.detailStatus = error.localizedDescription
                }
            }
        }
    }

    func loadDosboxStatus() {
        Task.detached {
            let st = try? NebulaBridge.shared.run(["dosbox-status"], as: DosboxStatusPayload.self)
            await MainActor.run { self.dosboxStatus = st }
        }
    }

    func setUseModernDosbox(_ enabled: Bool) {
        _ = try? NebulaBridge.shared.run(
            ["config-set", "--use-modern-dosbox", enabled ? "true" : "false"],
            as: ConfigPayload.self
        )
        loadDosboxStatus()
    }

    func installDosboxStaging() {
        isInstallingDosbox = true
        statusMessage = "Downloading DOSBox Staging (Apple Silicon Universal)â€¦"
        detailStatus = "Downloading DOSBox Staging (Apple Silicon Universal)â€¦"
        Task.detached {
            do {
                let st = try NebulaBridge.shared.run(["install-dosbox-staging"], as: DosboxStatusPayload.self)
                await MainActor.run {
                    self.dosboxStatus = st
                    self.isInstallingDosbox = false
                    let msg = "DOSBox Staging \(st.version) ready."
                    self.statusMessage = msg
                    self.detailStatus = msg
                }
            } catch {
                await MainActor.run {
                    self.isInstallingDosbox = false
                    self.statusMessage = error.localizedDescription
                    self.detailStatus = error.localizedDescription
                }
            }
        }
    }

    func installWindowsExeInteractive(for game: GameItem) {
        let panel = NSOpenPanel()
        panel.canChooseFiles = true
        panel.canChooseDirectories = false
        panel.allowsMultipleSelection = false
        panel.prompt = "Run Windows Installer via Wine + Metal"
        guard panel.runModal() == .OK, let url = panel.url else { return }
        let destDir = game.install_dir.isEmpty
            ? FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent("Games/GOG/\(game.title.replacingOccurrences(of: "/", with: "-"))").path
            : game.install_dir
        runMacWindowsInstaller(exeURL: url, installDest: destDir, gameKey: game.key, productId: game.product_id, gameTitle: game.title)
    }

    private func runMacWindowsInstaller(exeURL: URL, installDest: String, gameKey: String, productId: Int, gameTitle: String) {
        detailStatus = "Running \(exeURL.lastPathComponent) via Wine + Metal compatibilityâ€¦"
        Task.detached {
            do {
                var args = ["install-windows-game", exeURL.path, installDest]
                if !gameKey.isEmpty { args += ["--game-key", gameKey] }
                if productId > 0 { args += ["--product-id", "\(productId)"] }
                if !gameTitle.isEmpty { args += ["--title", gameTitle] }
                let res = try NebulaBridge.shared.run(args, as: WindowsInstallResult.self)
                await MainActor.run {
                    self.detailStatus = res.message ?? "Installed \(gameTitle) into \(res.install_dir)."
                    self.load(sync: false)
                }
            } catch {
                await MainActor.run { self.detailStatus = error.localizedDescription }
            }
        }
    }

    func pinBuild(_ game: GameItem, build: GalaxyBuildItem?) {
        var args = ["pin-build", game.key, "\(game.product_id)"]
        if let build {
            args += ["--build-id", build.build_id, "--version-name", build.version_name]
        } else {
            args += ["--clear"]
        }
        _ = try? NebulaBridge.shared.run(args, as: [String: PinnedBuildItem?].self)
        detailStatus = build == nil ? "Tracking latest build." : "Pinned to \(build?.version_name ?? build?.build_id ?? "")."
        loadGameDetails(game)
    }

    func loadFriends() {
        let revision = accountRevision
        Task.detached {
            var errMsg = ""
            var res: FriendsPayload? = nil
            var inv: FriendInvitationsPayload? = nil
            do {
                res = try NebulaBridge.shared.run(["friends"], as: FriendsPayload.self)
            } catch {
                errMsg = error.localizedDescription
            }
            inv = try? NebulaBridge.shared.run(["friend-invitations"], as: FriendInvitationsPayload.self)
            let blk = try? NebulaBridge.shared.run(["blocked-users"], as: UserSearchPayload.self)
            await MainActor.run {
                guard self.accountRevision == revision else { return }
                if let res {
                    self.friends = res.friends
                    self.userStatus = res.user_status ?? "online"
                    self.friendsError = ""
                } else if !errMsg.isEmpty {
                    self.friendsError = errMsg
                }
                if let inv {
                    self.friendInvitations = inv.invitations
                }
                if let blk {
                    self.blockedUsers = blk.users
                }
            }
        }
    }

    func setStatus(_ status: String) {
        userStatus = status
        Task.detached {
            _ = try? NebulaBridge.shared.run(["set-status", status], as: ActionResultPayload.self)
        }
    }

    func searchUsers() {
        let q = friendSearchQuery.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !q.isEmpty else { return }
        Task.detached {
            let res = try? NebulaBridge.shared.run(["friend-search", q], as: UserSearchPayload.self)
            await MainActor.run { self.friendSearchResults = res?.users ?? [] }
        }
    }

    func friendAction(_ action: String, userId: String) {
        Task.detached {
            let res = try? NebulaBridge.shared.run(["friend-action", action, userId], as: ActionResultPayload.self)
            await MainActor.run {
                self.statusMessage = res?.message ?? "Updated."
                self.loadFriends()
            }
        }
    }

    func openChat(with friend: FriendItem) {
        let revision = accountRevision
        activeChatFriend = friend
        chatMessages = []
        Task.detached {
            let res = try? NebulaBridge.shared.run(
                ["chat-history", friend.user_id, "--friend-name", friend.username],
                as: ChatHistoryPayload.self
            )
            await MainActor.run {
                guard self.accountRevision == revision, self.activeChatFriend?.user_id == friend.user_id else { return }
                self.chatMessages = res?.messages ?? []
            }
        }
    }

    func blockUser(_ friend: FriendItem) {
        Task.detached {
            let res = try? NebulaBridge.shared.run(["block-user", friend.user_id], as: ActionResultPayload.self)
            await MainActor.run {
                self.statusMessage = res?.message ?? "User blocked."
                if res?.ok == true {
                    if self.activeChatFriend?.user_id == friend.user_id {
                        self.activeChatFriend = nil
                    }
                    self.loadFriends()
                }
            }
        }
    }

    func unblockUser(_ user: UserProfilePayload) {
        Task.detached {
            let res = try? NebulaBridge.shared.run(["unblock-user", user.user_id], as: ActionResultPayload.self)
            await MainActor.run {
                self.statusMessage = res?.message ?? "User unblocked."
                if res?.ok == true {
                    self.loadFriends()
                }
            }
        }
    }

    func sendGameInvite(to friend: FriendItem, game: GameItem) {
        guard game.product_id > 0 else { return }
        Task.detached {
            let res = try? NebulaBridge.shared.run(
                ["send-game-invite", friend.user_id, "\(game.product_id)"],
                as: ActionResultPayload.self
            )
            await MainActor.run {
                self.statusMessage = res?.ok == true ? "Invited \(friend.username) to \(game.title)." : (res?.message ?? "Invite failed.")
                if res?.ok == true {
                    self.openChat(with: friend)
                }
            }
        }
    }

    func sendChat() {
        guard let friend = activeChatFriend else { return }
        let revision = accountRevision
        let msg = chatDraft.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !msg.isEmpty else { return }
        chatDraft = ""
        Task.detached {
            _ = try? NebulaBridge.shared.run(["chat-send", friend.user_id, msg], as: ActionResultPayload.self)
            let res = try? NebulaBridge.shared.run(
                ["chat-history", friend.user_id, "--friend-name", friend.username],
                as: ChatHistoryPayload.self
            )
            await MainActor.run {
                guard self.accountRevision == revision, self.activeChatFriend?.user_id == friend.user_id else { return }
                self.chatMessages = res?.messages ?? []
            }
        }
    }

    func loadDlcs(for game: GameItem) {
        let revision = accountRevision
        guard game.product_id > 0 else { dlcPayload = nil; return }
        let pid = game.product_id
        if let cached = dlcCache[pid] {
            dlcPayload = cached
            return
        }
        if loadingDlcPid == pid { return }
        loadingDlcPid = pid
        dlcPayload = nil
        Task.detached {
            let res = try? NebulaBridge.shared.run(
                ["game-dlcs", "\(pid)", "--install-dir", game.install_dir],
                as: GameDlcsPayload.self
            )
            await MainActor.run {
                guard self.accountRevision == revision else { return }
                if self.loadingDlcPid == pid { self.loadingDlcPid = nil }
                if let res { self.dlcCache[pid] = res }
                if self.selectedGame?.product_id == pid {
                    self.dlcPayload = res
                }
            }
        }
    }

    func setGameLanguage(_ game: GameItem, language: String) {
        Task.detached {
            let res = try? NebulaBridge.shared.run(
                ["set-game-language", "\(game.product_id)", language, "--install-dir", game.install_dir],
                as: ActionResultPayload.self
            )
            await MainActor.run {
                self.detailStatus = res?.message ?? "Updated language."
                self.loadDlcs(for: game)
            }
        }
    }

    func downloadDlc(_ game: GameItem, dlc: GameDlcItem) {
        detailStatus = "Downloading DLC \(dlc.title)â€¦"
        Task.detached {
            let _ = try? NebulaBridge.shared.run(
                ["download-dlc", "\(game.product_id)", dlc.downlink, "--title", dlc.title],
                as: [String: String].self
            )
            await MainActor.run {
                self.detailStatus = "Downloaded \(dlc.title)."
                self.loadDlcs(for: game)
            }
        }
    }

    func compareAchievementsWithFriend(_ game: GameItem, friendUserId: String) {
        Task.detached {
            let res = try? NebulaBridge.shared.run(
                ["compare-achievements", "\(game.product_id)", friendUserId],
                as: CompareAchievementsPayload.self
            )
            await MainActor.run { self.compareAchievements = res }
        }
    }

    func clearAchievement(_ game: GameItem, achievementKey: String) {
        guard game.product_id > 0, !achievementKey.isEmpty else { return }
        Task.detached {
            let res = try? NebulaBridge.shared.run(
                ["clear-achievement", "\(game.product_id)", achievementKey],
                as: ActionResultPayload.self
            )
            await MainActor.run {
                self.detailStatus = res?.message ?? "Updated achievement."
                if res?.ok == true {
                    self.detailCache.removeValue(forKey: game.product_id)
                    self.loadGameDetails(game)
                }
            }
        }
    }

    func installGalaxyBuild(_ game: GameItem, build: GalaxyBuildItem, pin: Bool) {
        guard game.installed, !game.install_dir.isEmpty else {
            detailStatus = "Install the game first to apply Galaxy delta updates or rollbacks."
            return
        }
        detailStatus = "Syncing Galaxy build \(build.version_name)â€¦"
        Task.detached {
            var args = ["install-galaxy-build", "\(game.product_id)", build.build_id, game.install_dir, "--game-key", game.key]
            if pin { args.append("--pin") }
            let res = try? NebulaBridge.shared.run(args, as: GalaxyBuildApplyPayload.self)
            await MainActor.run {
                if res?.ok == true {
                    self.detailStatus = "Updated \(res?.files_updated ?? 0) files (\(res?.files_skipped ?? 0) unchanged)."
                    self.loadGameDetails(game)
                } else {
                    self.detailStatus = res?.error ?? "Build update failed."
                }
            }
        }
    }

    func setNotificationsEnabled(_ enabled: Bool) {
        enableNotifications = enabled
        _ = try? NebulaBridge.shared.run(
            ["config-set", "--enable-notifications", enabled ? "true" : "false"],
            as: ConfigPayload.self
        )
    }

    func setAutoCloudSync(_ enabled: Bool) {
        autoCloudSync = enabled
        _ = try? NebulaBridge.shared.run(
            ["config-set", "--auto-cloud-sync", enabled ? "true" : "false"],
            as: ConfigPayload.self
        )
    }

    func checkForUpdate(silent: Bool = true) {
        Task.detached {
            let upd = try? NebulaBridge.shared.run(["check-update"], as: UpdateCheckPayload.self)
            await MainActor.run {
                if let upd, upd.update_available {
                    self.updateInfo = upd
                    if !silent { self.statusMessage = "Nebula \(upd.latest ?? "") is available." }
                } else if !silent {
                    self.statusMessage = "Nebula is up to date."
                }
            }
        }
    }

    func installUpdate() {
        isUpdating = true
        statusMessage = "Downloading and installing updateâ€¦"
        Task.detached {
            do {
                let res = try NebulaBridge.shared.run(["apply-update"], as: ApplyUpdatePayload.self)
                await MainActor.run {
                    self.isUpdating = false
                    self.statusMessage = res.message
                    if res.updated {
                        self.updateInfo = nil
                        // Relaunch the updated .app bundle cleanly
                        let appPath = Bundle.main.bundlePath
                        if appPath.hasSuffix(".app") {
                            let proc = Process()
                            proc.executableURL = URL(fileURLWithPath: "/usr/bin/open")
                            proc.arguments = ["-n", appPath]
                            try? proc.run()
                            NSApp.terminate(nil)
                        }
                    }
                }
            } catch {
                await MainActor.run {
                    self.isUpdating = false
                    self.statusMessage = error.localizedDescription
                }
            }
        }
    }

    func loadGameDetails(_ game: GameItem, includeAccount: Bool = false) {
        let revision = accountRevision
        guard game.product_id > 0 else {
            detailPayload = nil
            dlcPayload = nil
            compareAchievements = nil
            leaderboardScopes = [:]
            leaderboardOverrides = [:]
            return
        }
        compareAchievements = nil
        if loadingDetailPid != game.product_id && !includeAccount {
            leaderboardScopes = [:]
            leaderboardOverrides = [:]
        }
        loadDlcs(for: game)
        let pid = game.product_id
        if !includeAccount, let cached = detailCache[pid] {
            detailPayload = cached
            detailLoading = false
            detailStatus = ""
            return
        }
        if !includeAccount && loadingDetailPid == pid {
            return
        }
        if !includeAccount {
            loadingDetailPid = pid
            detailPayload = nil
        }
        detailLoading = true
        detailStatus = ""
        if !includeAccount {
            // Stage 1: fetch store metadata + pinned build immediately so description & screenshots render right away.
            Task.detached {
                let fastRes = try? NebulaBridge.shared.run(["game-details", "\(pid)", "--store-only"], as: GameDetailsPayload.self)
                await MainActor.run {
                guard self.accountRevision == revision else { return }
                    if self.selectedGame?.product_id == pid {
                        if let fastRes, self.detailPayload == nil {
                            self.detailPayload = fastRes
                        }
                        self.detailLoading = false
                    }
                }
            }
        }
        // Stage 2: fetch full details (achievements, stats, reviews, builds, optional account files) in background.
        let args = includeAccount ? ["game-details", "\(pid)", "--include-account"] : ["game-details", "\(pid)"]
        Task.detached {
            let res = try? NebulaBridge.shared.run(args, as: GameDetailsPayload.self)
            await MainActor.run {
                guard self.accountRevision == revision else { return }
                if self.loadingDetailPid == pid { self.loadingDetailPid = nil }
                if let res {
                    self.detailCache[pid] = res
                }
                if self.selectedGame?.product_id == pid {
                    self.detailPayload = res
                    self.detailLoading = false
                }
            }
        }
    }

    /// Fetches the login URL + success prefix from the shared core (same values Linux uses).
    func prepareLogin() {
        statusMessage = ""
        isExchangingCode = false
        loginRedirectInput = ""
        if let res = try? NebulaBridge.shared.run(["login-url"], as: LoginUrlPayload.self) {
            loginURL = URL(string: res.url)
            loginSuccessPrefix = res.success_prefix
        } else {
            statusMessage = "Could not reach Nebula's core. Make sure Python 3 is installed."
        }
    }

    /// Hands the captured redirect URL to the shared core's `exchange-code`,
    /// exactly like Linux's LoginDialog does with `exchange_code()`.
    func completeLogin(redirect: String) {
        let input = redirect.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !input.isEmpty else { return }
        isExchangingCode = true
        statusMessage = ""
        Task.detached {
            do {
                _ = try NebulaBridge.shared.run(["exchange-code", input], as: [String: String].self)
                await MainActor.run {
                    self.invalidateAccountRequests()
                    self.isExchangingCode = false
                    self.showLoginSheet = false
                    self.loginRedirectInput = ""
                    self.signedIn = true
                    self.dismissedOnboarding = true
                    self.hasLoaded = true
                    self.load(sync: true)
                }
            } catch {
                await MainActor.run {
                    self.isExchangingCode = false
                    self.statusMessage = error.localizedDescription
                }
            }
        }
    }

    private func invalidateAccountRequests() {
        accountRevision += 1
        selectedGame = nil
        detailPayload = nil
        dlcPayload = nil
        loadingDetailPid = nil
        loadingDlcPid = nil
        detailCache.removeAll()
        dlcCache.removeAll()
        friends = []
        friendInvitations = []
        blockedUsers = []
        friendSearchResults = []
        activeChatFriend = nil
        chatMessages = []
        chatDraft = ""
        leaderboardScopes = [:]
        leaderboardOverrides = [:]
    }

    func signOut() {
        _ = try? NebulaBridge.shared.run(["sign-out"], as: [String: Bool].self)
        invalidateAccountRequests()
        selectedGame = nil
        detailPayload = nil
        detailCache.removeAll()
        dlcCache.removeAll()
        leaderboardScopes = [:]
        leaderboardOverrides = [:]
        load(sync: false)
    }

    func resetEverything() {
        Task.detached {
            _ = try? NebulaBridge.shared.run(["reset-all"], as: [String: Bool].self)
            await MainActor.run {
                self.invalidateAccountRequests()
                self.signedIn = false
                self.username = ""
                self.accounts = []
                self.games = []
                self.knownTags = []
                self.savedViews = []
                self.friends = []
                self.friendInvitations = []
                self.selectedGame = nil
                self.detailPayload = nil
                self.detailCache.removeAll()
                self.dlcCache.removeAll()
                self.leaderboardScopes = [:]
                self.leaderboardOverrides = [:]
                self.activeChatFriend = nil
                self.chatMessages = []
                self.selectedTagFilter = nil
                self.theme = "system"
                self.thumbSize = 220
                self.detailsColumns = ["genre", "platform", "status"]
                self.dismissedOnboarding = false
                self.showPrefsSheet = false
                self.statusMessage = ""
                self.load(sync: false)
            }
        }
    }

    func switchAccount(_ userId: String) {
        _ = try? NebulaBridge.shared.run(["account-switch", userId], as: AccountSwitchResult.self)
        invalidateAccountRequests()
        selectedGame = nil
        detailPayload = nil
        detailCache.removeAll()
        dlcCache.removeAll()
        leaderboardScopes = [:]
        leaderboardOverrides = [:]
        load(sync: true)
    }

    func removeAccount(_ userId: String) {
        _ = try? NebulaBridge.shared.run(["account-remove", userId], as: AuthStatusPayload.self)
        invalidateAccountRequests()
        selectedGame = nil
        detailPayload = nil
        detailCache.removeAll()
        dlcCache.removeAll()
        leaderboardScopes = [:]
        leaderboardOverrides = [:]
        load(sync: false)
    }

    func launch(_ game: GameItem) {
        guard game.installed, !game.install_dir.isEmpty else { return }
        detailStatus = "Syncing cloud saves and launching \(game.title)â€¦"
        Task.detached {
            let res = try? NebulaBridge.shared.run(
                ["launch", game.key, game.install_dir, "--product-id", "\(game.product_id)", "--game-title", game.title, "--wait"],
                as: [String: Int].self
            )
            await MainActor.run {
                let up = res?["cloud_uploaded"] ?? 0
                let down = res?["cloud_downloaded"] ?? 0
                if up > 0 || down > 0 {
                    self.detailStatus = "Cloud saves synced for \(game.title) (â†‘\(up) â†“\(down))."
                }
                self.load(sync: false)
            }
        }
    }

    func downloadAndInstall(_ productId: Int, label: String, downlink: String = "", destDirOverride: String = "") {
        let entry = ResumableDownloadEntry(title: label, status: "Resolvingâ€¦")
        downloads.insert(entry, at: 0)
        detailStatus = "Resolving download for \(label)â€¦"
        Task.detached {
            await self.resolveAndStartEntry(entry, productId: productId, label: label, downlink: downlink, destDirOverride: destDirOverride, openWhenDone: downlink.isEmpty)
        }
    }

    func installCompanion(_ comp: CompanionItem, game: GameItem) {
        guard !installingCompanionIds.contains(comp.id) else { return }
        installingCompanionIds.insert(comp.id)
        detailStatus = "Downloading and installing \(comp.name)â€¦"
        let compId = comp.id
        let compName = comp.name
        let installDir = game.install_dir
        Task.detached {
            do {
                let res = try NebulaBridge.shared.run(
                    ["install-companion", compId, "--game-dir", installDir],
                    as: CompanionInstallPayload.self
                )
                await MainActor.run {
                    self.installingCompanionIds.remove(compId)
                    self.companionUpdates.removeValue(forKey: compId)
                    self.detailStatus = res.message
                    self.load(sync: false)
                }
            } catch {
                await MainActor.run {
                    self.installingCompanionIds.remove(compId)
                    self.detailStatus = "Could not install \(compName): \(error.localizedDescription)"
                }
            }
        }
    }

    func launchCompanion(_ comp: CompanionItem, game: GameItem) {
        detailStatus = "Launching \(comp.name)â€¦"
        let compId = comp.id
        let compName = comp.name
        let installDir = game.install_dir
        let gameKey = game.key
        Task.detached {
            do {
                let res = try NebulaBridge.shared.run(
                    ["launch-companion", compId, "--game-dir", installDir, "--game-key", gameKey],
                    as: ActionResultPayload.self
                )
                await MainActor.run {
                    self.detailStatus = res.message ?? "Launched \(compName)."
                }
            } catch {
                await MainActor.run {
                    self.detailStatus = "Could not launch \(compName): \(error.localizedDescription)"
                }
            }
        }
    }

    func setCompanionPref(_ comp: CompanionItem, game: GameItem, enabled: Bool) {
        let gameKey = game.key
        let compId = comp.id
        let flag = enabled ? "true" : "false"
        Task.detached {
            _ = try? NebulaBridge.shared.run(
                ["set-companion-pref", gameKey, compId, flag],
                as: ActionResultPayload.self
            )
            await MainActor.run {
                self.load(sync: false)
            }
        }
    }

    func checkCompanionUpdate(_ comp: CompanionItem, game: GameItem) {
        guard comp.installed, companionUpdates[comp.id] == nil else { return }
        let compId = comp.id
        let installDir = game.install_dir
        Task.detached {
            if let upd = try? NebulaBridge.shared.run(
                ["check-companion-update", compId, "--game-dir", installDir],
                as: CompanionUpdatePayload.self
            ) {
                await MainActor.run {
                    self.companionUpdates[compId] = upd
                }
            }
        }
    }

    func startBulkDownloads(_ items: [BulkBackupItem]) {
        guard !items.isEmpty else { return }
        var pairs: [(ResumableDownloadEntry, BulkBackupItem)] = []
        for it in items {
            let label = "\(it.game_title) - \(it.item_name)"
            let entry = ResumableDownloadEntry(title: label, status: "Queued")
            downloads.insert(entry, at: 0)
            pairs.append((entry, it))
        }
        showBulkBackupSheet = false
        statusMessage = "Queued \(items.count) offline backup download(s). Open Downloads in the toolbar to view progress."
        Task.detached {
            for (entry, it) in pairs {
                if entry.isDone { continue }
                await MainActor.run {
                    entry.status = "Resolvingâ€¦"
                    self.objectWillChange.send()
                }
                await self.resolveAndStartEntry(
                    entry,
                    productId: it.product_id,
                    label: "\(it.game_title) - \(it.item_name)",
                    downlink: it.downlink,
                    destDirOverride: "",
                    openWhenDone: false
                )
            }
        }
    }

    private func resolveAndStartEntry(
        _ entry: ResumableDownloadEntry,
        productId: Int,
        label: String,
        downlink: String,
        destDirOverride: String,
        openWhenDone: Bool
    ) async {
        do {
            var args = ["resolve-download", "\(productId)"]
            if !downlink.isEmpty { args += ["--downlink", downlink, "--title", label] }
            if !destDirOverride.isEmpty { args += ["--dest-dir", destDirOverride] }
            let resolved = try NebulaBridge.shared.run(args, as: ResolveDownloadPayload.self)
            guard let url = URL(string: resolved.url) else {
                await MainActor.run {
                    guard !entry.isDone else { return }
                    entry.status = "Failed: Invalid download URL"
                    entry.isDone = true
                    self.objectWillChange.send()
                }
                return
            }
            await MainActor.run {
                if entry.isDone { return }
                entry.title = resolved.title
                entry.destDir = resolved.dest_dir
                entry.url = url
                entry.authHeader = resolved.auth_header
                entry.productId = resolved.product_id
                entry.gameTitle = label
                entry.status = "Downloadingâ€¦"

                let parts = resolved.companion_parts ?? []
                if openWhenDone && !parts.isEmpty {
                    let groupId = UUID().uuidString
                    entry.batchGroupId = groupId
                    for part in parts {
                        guard let partUrl = URL(string: part.url) else { continue }
                        let partEntry = ResumableDownloadEntry(
                            title: part.title,
                            destDir: resolved.dest_dir,
                            url: partUrl,
                            authHeader: part.auth_header ?? "",
                            status: "Downloadingâ€¦"
                        )
                        partEntry.productId = resolved.product_id
                        partEntry.gameTitle = label
                        partEntry.batchGroupId = groupId
                        self.downloads.insert(partEntry, at: 0)
                        self.startResumableDownload(partEntry, openWhenDone: true)
                    }
                }

                self.startResumableDownload(entry, openWhenDone: openWhenDone)
                self.detailStatus = parts.isEmpty
                    ? "Downloading \(resolved.title)â€¦"
                    : "Downloading \(resolved.title) + \(parts.count) part(s)â€¦"
                self.objectWillChange.send()
            }
        } catch {
            await MainActor.run {
                guard !entry.isDone else { return }
                entry.status = "Failed: \(error.localizedDescription)"
                entry.isDone = true
                self.detailStatus = error.localizedDescription
                self.objectWillChange.send()
            }
        }
    }

    func startResumableDownload(_ entry: ResumableDownloadEntry, openWhenDone: Bool = false) {
        guard let url = entry.url else {
            entry.status = "Failed: Missing download URL"
            entry.isDone = true
            objectWillChange.send()
            return
        }
        let attempt = entry.attemptGate.begin()
        entry.observation?.invalidate()
        entry.resumeRequested = false
        var req = URLRequest(url: url)
        req.setValue(entry.authHeader, forHTTPHeaderField: "Authorization")
        let task: URLSessionDownloadTask
        if let rdata = entry.resumeData {
            task = URLSession.shared.downloadTask(withResumeData: rdata) { [weak self] tmpUrl, resp, err in
                self?.finishResumableDownload(entry, attempt: attempt, tmpUrl: tmpUrl, resp: resp, err: err, openWhenDone: openWhenDone)
            }
            entry.resumeData = nil
        } else {
            task = URLSession.shared.downloadTask(with: req) { [weak self] tmpUrl, resp, err in
                self?.finishResumableDownload(entry, attempt: attempt, tmpUrl: tmpUrl, resp: resp, err: err, openWhenDone: openWhenDone)
            }
        }
        entry.task = task
        entry.openWhenDone = openWhenDone
        entry.isPaused = false
        entry.isCancelled = false
        entry.isDone = false
        entry.didFail = false
        entry.lastSampleTime = Date()
        entry.lastSampleBytes = entry.bytesDownloaded
        entry.status = "Downloadingâ€¦"
        entry.observation = task.progress.observe(\.fractionCompleted) { [weak self] prog, _ in
            DispatchQueue.main.async {
                guard entry.attemptGate.isActive(attempt) else { return }
                let now = Date()
                let done = prog.completedUnitCount
                let total = prog.totalUnitCount
                entry.progress = prog.fractionCompleted
                if done >= 0 { entry.bytesDownloaded = done }
                if total > 0 { entry.totalBytes = total }
                if let prevT = entry.lastSampleTime {
                    let dt = now.timeIntervalSince(prevT)
                    if dt >= 0.35 {
                        let delta = max(0, done - entry.lastSampleBytes)
                        let instant = Double(delta) / dt
                        entry.speedBytesPerSec = entry.speedBytesPerSec > 0
                            ? (entry.speedBytesPerSec * 0.65 + instant * 0.35)
                            : instant
                        entry.lastSampleTime = now
                        entry.lastSampleBytes = done
                    }
                }
                entry.status = "Downloading (\(Int(prog.fractionCompleted * 100))%)"
                self?.objectWillChange.send()
            }
        }
        task.resume()
        objectWillChange.send()
    }

    private func finishResumableDownload(_ entry: ResumableDownloadEntry, attempt: UInt64, tmpUrl: URL?, resp: URLResponse?, err: Error?, openWhenDone: Bool) {
        // A cancelled attempt must never move a file or clear a newer task.
        guard entry.attemptGate.claim(attempt) else { return }
        // Move tmpUrl synchronously BEFORE returning from URLSession's completion handler,
        // otherwise CFNetwork deletes the .tmp file before DispatchQueue.main.async runs.
        var movedDest: URL? = nil
        var movedName: String = ""
        var moveError: Error? = err
        if moveError == nil,
           let httpResp = resp as? HTTPURLResponse,
           !(200...299).contains(httpResp.statusCode) {
            moveError = NSError(
                domain: "NebulaDownload",
                code: httpResp.statusCode,
                userInfo: [NSLocalizedDescriptionKey: "HTTP \(httpResp.statusCode)"]
            )
        }
        if moveError == nil, let tmpUrl {
            let fname = safeDownloadFilename(resp?.suggestedFilename, fallback: "\(entry.id).bin")
            let dir = URL(fileURLWithPath: entry.destDir)
            let dest = dir.appendingPathComponent(fname)
            do {
                try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
                if FileManager.default.fileExists(atPath: dest.path) {
                    _ = try FileManager.default.replaceItemAt(dest, withItemAt: tmpUrl)
                } else {
                    try FileManager.default.moveItem(at: tmpUrl, to: dest)
                }
                movedDest = dest
                movedName = fname
            } catch {
                moveError = error
            }
        }

        DispatchQueue.main.async {
            guard entry.attemptGate.isCurrent(attempt) else { return }
            entry.observation?.invalidate()
            entry.observation = nil
            entry.task = nil
            if entry.isPaused || entry.isCancelled || entry.status == "Cancelled" { return }
            if let moveError {
                entry.status = "Failed: \(moveError.localizedDescription)"
                entry.didFail = true
                entry.isDone = true
                self.objectWillChange.send()
                return
            }
            guard let dest = movedDest else { return }
            entry.progress = 1.0
            entry.speedBytesPerSec = 0
            if entry.totalBytes <= 0,
               let attrs = try? FileManager.default.attributesOfItem(atPath: dest.path),
               let sz = attrs[.size] as? NSNumber {
                entry.totalBytes = sz.int64Value
                entry.bytesDownloaded = sz.int64Value
            }
            entry.savedFileURL = dest
            entry.status = "Completed (\(movedName))"
            entry.isDone = true
            self.detailStatus = "Downloaded \(movedName)"
            if openWhenDone {
                if !entry.batchGroupId.isEmpty {
                    let siblings = self.downloads.filter { $0.batchGroupId == entry.batchGroupId }
                    if siblings.allSatisfy({ $0.isDone }) && !siblings.contains(where: { $0.didFail }) {
                        if let exeEntry = siblings.first(where: { $0.savedFileURL?.pathExtension.lowercased() == "exe" }),
                           let exeURL = exeEntry.savedFileURL {
                            let cleanTitle = (exeEntry.gameTitle.isEmpty ? exeEntry.title : exeEntry.gameTitle)
                                .replacingOccurrences(of: "/", with: "-")
                                .trimmingCharacters(in: .whitespacesAndNewlines)
                            let installDest = FileManager.default.homeDirectoryForCurrentUser
                                .appendingPathComponent("Games/GOG/\(cleanTitle.isEmpty ? "Game" : cleanTitle)").path
                            let gKey = exeEntry.productId > 0 ? "gog-\(exeEntry.productId)" : ""
                            self.runMacWindowsInstaller(
                                exeURL: exeURL,
                                installDest: installDest,
                                gameKey: gKey,
                                productId: exeEntry.productId,
                                gameTitle: cleanTitle
                            )
                        }
                    } else if !siblings.allSatisfy({ $0.isDone }) {
                        self.detailStatus = "Downloaded \(movedName) - waiting for remaining installer partsâ€¦"
                    }
                } else {
                    let ext = dest.pathExtension.lowercased()
                    if ext == "exe" {
                        let cleanTitle = (entry.gameTitle.isEmpty ? entry.title : entry.gameTitle)
                            .replacingOccurrences(of: "/", with: "-")
                            .trimmingCharacters(in: .whitespacesAndNewlines)
                        let installDest = FileManager.default.homeDirectoryForCurrentUser
                            .appendingPathComponent("Games/GOG/\(cleanTitle.isEmpty ? "Game" : cleanTitle)").path
                        let gKey = entry.productId > 0 ? "gog-\(entry.productId)" : ""
                        self.runMacWindowsInstaller(
                            exeURL: dest,
                            installDest: installDest,
                            gameKey: gKey,
                            productId: entry.productId,
                            gameTitle: cleanTitle
                        )
                    } else if ext == "dmg" || ext == "pkg" || ext == "app" {
                        self.pendingInstallerRefresh = true
                        NSWorkspace.shared.open(dest)
                    }
                }
            }
            self.objectWillChange.send()
        }
    }

    func pauseDownload(_ entry: ResumableDownloadEntry) {
        guard let task = entry.task, !entry.isPaused,
              let stopped = entry.attemptGate.stop() else { return }
        entry.observation?.invalidate()
        entry.observation = nil
        entry.isPaused = true
        entry.speedBytesPerSec = 0
        entry.status = "Paused (\(Int(entry.progress * 100))%)"
        task.cancel { [weak self] data in
            DispatchQueue.main.async {
                guard entry.attemptGate.isCurrent(stopped), entry.isPaused, !entry.isCancelled else { return }
                entry.task = nil
                entry.resumeData = data
                if entry.resumeRequested {
                    self?.resumeDownload(entry)
                }
                self?.objectWillChange.send()
            }
        }
        objectWillChange.send()
    }

    func resumeDownload(_ entry: ResumableDownloadEntry) {
        guard entry.isPaused, !entry.isDone else { return }
        if entry.task != nil {
            entry.resumeRequested = true
            entry.status = "Resuming…"
            objectWillChange.send()
            return
        }
        startResumableDownload(entry, openWhenDone: entry.openWhenDone)
    }

    func pauseAllDownloads() {
        for d in downloads where !d.isDone && !d.isPaused {
            pauseDownload(d)
        }
    }

    func resumeAllDownloads() {
        for d in downloads where !d.isDone && d.isPaused {
            resumeDownload(d)
        }
    }

    func retryDownload(_ entry: ResumableDownloadEntry) {
        entry.resumeData = nil
        entry.bytesDownloaded = 0
        entry.progress = 0
        entry.speedBytesPerSec = 0
        entry.didFail = false
        entry.isDone = false
        entry.isPaused = false
        entry.isCancelled = false
        startResumableDownload(entry, openWhenDone: entry.openWhenDone)
    }

    func openDownloadedEntry(_ entry: ResumableDownloadEntry) {
        guard let url = entry.savedFileURL else { return }
        let ext = url.pathExtension.lowercased()
        if ext == "exe" {
            let cleanTitle = (entry.gameTitle.isEmpty ? entry.title : entry.gameTitle)
                .replacingOccurrences(of: "/", with: "-")
                .trimmingCharacters(in: .whitespacesAndNewlines)
            let installDest = FileManager.default.homeDirectoryForCurrentUser
                .appendingPathComponent("Games/GOG/\(cleanTitle.isEmpty ? "Game" : cleanTitle)").path
            let gKey = entry.productId > 0 ? "gog-\(entry.productId)" : ""
            runMacWindowsInstaller(
                exeURL: url,
                installDest: installDest,
                gameKey: gKey,
                productId: entry.productId,
                gameTitle: cleanTitle
            )
        } else {
            if ext == "dmg" || ext == "pkg" || ext == "app" {
                pendingInstallerRefresh = true
            }
            NSWorkspace.shared.open(url)
        }
    }

    func revealDownloadedEntry(_ entry: ResumableDownloadEntry) {
        if let url = entry.savedFileURL, FileManager.default.fileExists(atPath: url.path) {
            NSWorkspace.shared.activateFileViewerSelecting([url])
        } else {
            openDownloadsFolder()
        }
    }

    func openDownloadsFolder() {
        let dir = downloads.first(where: { !$0.destDir.isEmpty })?.destDir
            ?? FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent("Games/Nebula Downloads").path
        let url = URL(fileURLWithPath: dir)
        try? FileManager.default.createDirectory(at: url, withIntermediateDirectories: true)
        NSWorkspace.shared.open(url)
    }

    func cancelDownload(_ entry: ResumableDownloadEntry) {
        guard entry.attemptGate.stop() != nil else { return }
        entry.observation?.invalidate()
        entry.observation = nil
        entry.resumeRequested = false
        entry.isPaused = false
        entry.isCancelled = true
        entry.isDone = true
        entry.speedBytesPerSec = 0
        entry.status = "Cancelled"
        entry.task?.cancel()
        entry.task = nil
        entry.resumeData = nil
        objectWillChange.send()
    }

    func scanBulkInstallers(osFilter: String = "current") {
        bulkSpaceSummary = "Scanning owned GOG gamesâ€¦"
        Task.detached {
            let res = try? NebulaBridge.shared.run(["bulk-scan-installers", "--os", osFilter], as: BulkScanPayload.self)
            await MainActor.run {
                self.bulkItems = res?.items ?? []
                self.bulkSelectedIds = Set(self.bulkItems.map { $0.id })
                if let sp = res?.space {
                    self.bulkSpaceSummary = "\(sp.count) files â€¢ \(sp.total_human) required â€¢ \(sp.free_human) free"
                } else {
                    self.bulkSpaceSummary = "No offline installers found."
                }
            }
        }
    }

    func syncLibraryFolderNow() {
        Task.detached {
            let res = try? NebulaBridge.shared.run(["sync-folder"], as: SyncFolderPayload.self)
            await MainActor.run {
                self.statusMessage = res?.ok == true ? "Synced library metadata." : (res?.error ?? "Sync failed.")
                self.load(sync: false)
            }
        }
    }

    func syncGogAccountTags() {
        Task.detached {
            _ = try? NebulaBridge.shared.run(["sync-gog-tags"], as: [String: Int].self)
            await MainActor.run {
                self.statusMessage = "Synced GOG account tags and hidden games."
                self.load(sync: false)
            }
        }
    }

    func loadLeaderboardEntries(productId: Int, leaderboardId: String, scope: String) {
        leaderboardScopes[leaderboardId] = scope
        Task.detached {
            let res = try? NebulaBridge.shared.run(
                ["leaderboard-entries", "\(productId)", leaderboardId, "--scope", scope, "--count", "10"],
                as: LeaderboardEntriesPayload.self
            )
            await MainActor.run {
                self.leaderboardOverrides[leaderboardId] = res?.entries ?? []
            }
        }
    }

    func cloudSync(_ game: GameItem, mode: String, force: Bool = false) {
        guard game.product_id > 0 else { return }
        detailStatus = "Syncing GOG Cloud Saves (\(mode))â€¦"
        Task.detached {
            do {
                if mode == "sync" && !force {
                    var cArgs = ["cloud-conflicts", "\(game.product_id)", game.key]
                    if !game.install_dir.isEmpty { cArgs += ["--install-dir", game.install_dir] }
                    if let cRes = try? NebulaBridge.shared.run(cArgs, as: CloudConflictsPayload.self), !cRes.conflicts.isEmpty {
                        let names = cRes.conflicts.prefix(4).map { $0.rel_path }
                        await MainActor.run {
                            self.pendingCloudConflictFiles = names
                            self.pendingCloudConflictGame = game
                            self.detailStatus = "Cloud save conflict detected. Choose which version to keep."
                        }
                        return
                    }
                }
                var args = ["cloud-sync", "\(game.product_id)", game.key, "--mode", mode]
                if !game.install_dir.isEmpty { args += ["--install-dir", game.install_dir] }
                let res = try NebulaBridge.shared.run(args, as: CloudSyncResult.self)
                var qSuffix = ""
                var qArgs = ["cloud-quota", "\(game.product_id)", game.key]
                if !game.install_dir.isEmpty { qArgs += ["--install-dir", game.install_dir] }
                if let q = try? NebulaBridge.shared.run(qArgs, as: CloudQuotaPayload.self) {
                    let used = q.used_bytes
                    let totalQ = q.quota_bytes
                    let files = q.file_count
                    if used > 0 || files > 0 {
                        let usedStr = used >= 1024 * 1024
                            ? String(format: "%.2f MB", Double(used) / 1048576.0)
                            : "\(max(1, used / 1024)) KB"
                        if totalQ > 0 {
                            let totalStr = String(format: "%.0f MB", Double(totalQ) / 1048576.0)
                            qSuffix = " â€¢ \(usedStr) / \(totalStr) (\(files) files)"
                        } else {
                            qSuffix = " â€¢ \(usedStr) used (\(files) files)"
                        }
                    }
                }
                let finalSuffix = qSuffix
                await MainActor.run {
                    self.detailStatus = "Cloud sync complete: â†‘\(res.uploaded) uploaded, â†“\(res.downloaded) downloaded\(finalSuffix)."
                }
            } catch {
                await MainActor.run { self.detailStatus = error.localizedDescription }
            }
        }
    }

    func verifyGame(_ game: GameItem) {
        guard !game.install_dir.isEmpty else { return }
        detailStatus = "Verifying filesâ€¦"
        Task.detached {
            do {
                let res = try NebulaBridge.shared.run(["verify", game.install_dir], as: VerifyResult.self)
                await MainActor.run { self.detailStatus = res.summary }
            } catch {
                await MainActor.run { self.detailStatus = error.localizedDescription }
            }
        }
    }

    func toggleSteamShortcut(_ game: GameItem, remove: Bool = false) {
        guard !game.install_dir.isEmpty else { return }
        Task.detached {
            var args = ["steam-shortcut", game.key, game.title, game.install_dir, "--product-id", "\(game.product_id)"]
            if remove { args.append("--remove") }
            let res = try? NebulaBridge.shared.run(args, as: ActionResultPayload.self)
            await MainActor.run {
                self.detailStatus = res?.message ?? (remove ? "Removed Steam shortcut." : "Added Steam shortcut.")
            }
        }
    }

    func addTag(_ game: GameItem, tag: String) {
        let clean = tag.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !clean.isEmpty else { return }
        _ = try? NebulaBridge.shared.run(["tag", game.key, clean], as: [String: [String]].self)
        load(sync: false)
    }

    func removeTag(_ game: GameItem, tag: String) {
        _ = try? NebulaBridge.shared.run(["tag", game.key, tag, "--remove"], as: [String: [String]].self)
        load(sync: false)
    }

    func updateMeta(_ game: GameItem, rating: Int? = nil, notes: String? = nil, hidden: Bool? = nil, launchArgs: String? = nil, envVars: String? = nil) {
        var args = ["set-meta", game.key]
        if let rating { args += ["--rating", "\(rating)"] }
        if let notes { args += ["--notes", notes] }
        if let hidden { args += ["--hidden", hidden ? "true" : "false"] }
        if let launchArgs { args += ["--launch-args", launchArgs] }
        if let envVars { args += ["--env-vars", envVars] }
        _ = try? NebulaBridge.shared.run(args, as: EmptyBridgePayload.self)
        load(sync: false)
    }

    func saveCurrentView() {
        let name = newViewName.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !name.isEmpty else { return }
        let tags = selectedTagFilter ?? ""
        _ = try? NebulaBridge.shared.run(
            ["saved-view", "--name", name, "--tags", tags, "--search-text", searchText, "--view-mode", viewMode.rawValue.lowercased()],
            as: [String: [SavedViewItem]].self
        )
        newViewName = ""
        showSaveViewSheet = false
        load(sync: false)
    }

    func deleteSavedView(_ sv: SavedViewItem) {
        _ = try? NebulaBridge.shared.run(["saved-view", "--delete", sv.id], as: [String: [SavedViewItem]].self)
        if case .savedView(let cur) = selectedSection, cur.id == sv.id {
            selectedSection = .all
        }
        load(sync: false)
    }

    func saveAutoFetchBonus(_ enabled: Bool) {
        autoFetchBonusContent = enabled
        _ = try? NebulaBridge.shared.run(
            ["config-set", "--auto-fetch-bonus-content", enabled ? "true" : "false"],
            as: ConfigPayload.self
        )
    }

    func setTheme(_ newTheme: String) {
        theme = newTheme
        Task.detached {
            _ = try? NebulaBridge.shared.run(
                ["config-set", "--theme", newTheme],
                as: ConfigPayload.self
            )
        }
    }

    func saveThumbSize(_ size: Double) {
        _ = try? NebulaBridge.shared.run(
            ["config-set", "--grid-thumb-size", "\(Int(size))"],
            as: ConfigPayload.self
        )
    }

    func toggleDetailsColumn(_ key: String) {
        if detailsColumns.contains(key) {
            detailsColumns.remove(key)
        } else {
            detailsColumns.insert(key)
        }
        let ordered = ["genre", "platform", "status", "rating", "playtime", "tags", "version", "location"]
            .filter { detailsColumns.contains($0) }
        _ = try? NebulaBridge.shared.run(
            ["config-set", "--details-columns", ordered.joined(separator: ",")],
            as: ConfigPayload.self
        )
    }

    var sortedDetailsGames: [GameItem] {
        filteredGames.sorted { a, b in
            let lhs: String
            let rhs: String
            switch detailsSortKey {
            case "genre": lhs = a.category; rhs = b.category
            case "platform": lhs = a.platformText; rhs = b.platformText
            case "status": lhs = a.statusText; rhs = b.statusText
            case "rating": lhs = "\(a.rating)"; rhs = "\(b.rating)"
            case "playtime": lhs = a.playtime_text; rhs = b.playtime_text
            case "tags": lhs = a.tagsText; rhs = b.tagsText
            case "version": lhs = a.version; rhs = b.version
            default: lhs = a.title; rhs = b.title
            }
            let cmp = lhs.localizedCaseInsensitiveCompare(rhs)
            return detailsSortAscending ? (cmp == .orderedAscending) : (cmp == .orderedDescending)
        }
    }

    func exportBackupInteractive() {
        let panel = NSSavePanel()
        panel.allowedContentTypes = [.zip]
        panel.nameFieldStringValue = "nebula-backup.zip"
        if panel.runModal() == .OK, let url = panel.url {
            do {
                let res = try NebulaBridge.shared.run(["backup-export", url.path], as: BackupResult.self)
                statusMessage = "Exported \(res.files) database files and \(res.covers) covers."
            } catch {
                statusMessage = error.localizedDescription
            }
        }
    }

    func importBackupInteractive() {
        let panel = NSOpenPanel()
        panel.allowedContentTypes = [.zip]
        panel.allowsMultipleSelection = false
        if panel.runModal() == .OK, let url = panel.url {
            do {
                let res = try NebulaBridge.shared.run(["backup-import", url.path], as: BackupResult.self)
                statusMessage = "Restored \(res.files) database files and \(res.covers) covers."
                load(sync: false)
            } catch {
                statusMessage = error.localizedDescription
            }
        }
    }
}

struct WelcomeOnboardingView: View {
    @ObservedObject var vm: NebulaViewModel

    var body: some View {
        VStack(spacing: 22) {
            Spacer()
            Image(nsImage: NSApp.applicationIconImage)
                .resizable()
                .frame(width: 96, height: 96)
                .shadow(radius: 8, y: 4)

            VStack(spacing: 8) {
                Text("Welcome to Nebula")
                    .font(.largeTitle.bold())
                Text("Sign in with your GOG account to browse your game library, sync cloud saves, track achievements, and organize games with tags and saved views.")
                    .font(.body)
                    .foregroundStyle(.secondary)
                    .multilineTextAlignment(.center)
                    .frame(maxWidth: 460)
            }

            VStack(alignment: .leading, spacing: 10) {
                Label("Browse your full GOG library in Grid, List, or sortable Details view", systemImage: "square.grid.2x2")
                Label("Sync official GOG Galaxy Cloud Saves with automatic local backups", systemImage: "icloud.and.arrow.up")
                Label("Organize games with custom tags, ratings, notes, and saved views", systemImage: "tag")
            }
            .font(.callout)
            .foregroundStyle(.secondary)
            .padding(.vertical, 6)

            VStack(spacing: 10) {
                Button {
                    vm.statusMessage = ""
                    vm.showLoginSheet = true
                } label: {
                    Label("Sign In with GOG", systemImage: "person.crop.circle.badge.checkmark")
                        .frame(minWidth: 200)
                }
                .buttonStyle(.borderedProminent)
                .controlSize(.large)

                Button("Continue Without Signing In") {
                    vm.dismissedOnboarding = true
                }
                .buttonStyle(.borderless)
                .foregroundStyle(.secondary)
            }
            Spacer()
        }
        .padding(32)
        .frame(maxWidth: .infinity, maxHeight: .infinity)
    }
}

struct GameDetailPane: View {
    @ObservedObject var vm: NebulaViewModel
    let game: GameItem
    @State private var newTag = ""
    @State private var notesDraft = ""
    @State private var launchArgsDraft = ""
    @State private var envVarsDraft = ""
    @State private var lightboxIndex: Int? = nil
    @State private var activeTrailer: StoreVideoItem? = nil
    var loadsRemoteData = true

    @ViewBuilder
    private func detailSection(_ id: String) -> some View {
        switch id {
        case "hero":
                // Hero header with optional full-res GOG key-art backdrop
                VStack(alignment: .leading, spacing: 20) {
                    if let bg = vm.detailPayload?.store?.background_url, !bg.isEmpty {
                        CachedCoverImage(urlString: bg, contentMode: .fill)
                            .frame(maxWidth: .infinity, minHeight: CGFloat(UiCatalog.heroHeight), maxHeight: CGFloat(UiCatalog.heroHeight))
                            .clipped()
                            .overlay(
                                LinearGradient(
                                    colors: [.clear, Color(nsColor: .windowBackgroundColor).opacity(0.92)],
                                    startPoint: .top,
                                    endPoint: .bottom
                                )
                            )
                            .clipShape(RoundedRectangle(cornerRadius: 12))
                    }
                    HStack(alignment: .top, spacing: 16) {
                        CachedCoverImage(urlString: game.cover_url, contentMode: .fill)
                            .frame(width: 96, height: 96)
                            .overlay {
                                if game.cover_url.isEmpty {
                                    Image(systemName: "gamecontroller").font(.system(size: 40)).foregroundStyle(.secondary)
                                }
                            }
                            .clipped()
                            .clipShape(RoundedRectangle(cornerRadius: 10))
                            .shadow(radius: 6)

                        VStack(alignment: .leading, spacing: 8) {
                            Text(game.title).font(.system(size: 24, weight: .bold))
                            HStack(spacing: 8) {
                                if game.works_on_mac {
                                    Text("macOS").font(.caption).padding(.horizontal, 8).padding(.vertical, 3).background(.quaternary, in: Capsule())
                                }
                                if !game.mac_compat_warning.isEmpty {
                                    Text(game.mac_arch == "32bit" ? "32-bit âš " : "Intel (macOS 28 âš )")
                                        .font(.caption.weight(.semibold))
                                        .padding(.horizontal, 8).padding(.vertical, 3)
                                        .background((game.mac_arch == "32bit" ? Color.red : Color.orange).opacity(0.2), in: Capsule())
                                        .foregroundStyle(game.mac_arch == "32bit" ? .red : .orange)
                                }
                                if game.works_on_windows {
                                    Text("Windows").font(.caption).padding(.horizontal, 8).padding(.vertical, 3).background(.quaternary, in: Capsule())
                                }
                                if !game.category.isEmpty {
                                    Text(game.category).font(.caption).padding(.horizontal, 8).padding(.vertical, 3).background(.quaternary, in: Capsule())
                                }
                                Text("Playtime: \(game.playtime_text)").font(.caption).foregroundStyle(.secondary)
                            }
                            HStack(spacing: 10) {
                                ForEach(UiCatalog.heroActions.filter {
                                    $0.visible(installed: game.installed, hasFolder: !game.install_dir.isEmpty, canInstall: game.product_id > 0)
                                }, id: \.id) { action in
                                    switch action.id {
                                    case "play":
                                        Button { vm.launch(game) } label: { Label(action.label, systemImage: "play.fill") }
                                            .buttonStyle(.borderedProminent)
                                    case "folder":
                                        Button(action.label) {
                                            let u = URL(fileURLWithPath: game.install_dir)
                                            if game.install_dir.lowercased().hasSuffix(".app") {
                                                NSWorkspace.shared.activateFileViewerSelecting([u])
                                            } else {
                                                NSWorkspace.shared.open(u)
                                            }
                                        }
                                    case "install":
                                        Button { vm.downloadAndInstall(game.product_id, label: game.title) } label: {
                                            Label(action.label, systemImage: "arrow.down.circle")
                                        }
                                        .buttonStyle(.borderedProminent)
                                    default:
                                        EmptyView()
                                    }
                                }
                                Button(game.hidden ? "Unhide" : "Hide") {
                                    vm.updateMeta(game, hidden: !game.hidden)
                                }
                            }
                        }
                    }
                }

                if !vm.detailStatus.isEmpty {
                    Text(vm.detailStatus)
                        .font(.callout)
                        .foregroundStyle(.secondary)
                        .padding(10)
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .background(.quaternary, in: RoundedRectangle(cornerRadius: 8))
                }

        case "compatibility":
                if !game.mac_compat_warning.isEmpty {
                    GroupBox(game.mac_arch == "32bit" ? "32-bit macOS Compatibility Warning" : "macOS 28 Compatibility Warning") {
                        HStack(spacing: 10) {
                            Image(systemName: "exclamationmark.triangle.fill")
                                .foregroundStyle(game.mac_arch == "32bit" ? .red : .orange)
                            Text(game.mac_compat_warning)
                                .font(.caption)
                            Spacer()
                        }
                        .padding(4)
                    }
                }

                if game.is_dosbox {
                    let db = vm.dosboxStatus
                    GroupBox("DOSBox Compatibility (Apple Silicon)") {
                        HStack(spacing: 10) {
                            Image(systemName: db?.installed == true ? "checkmark.seal.fill" : "cpu")
                                .foregroundStyle(db?.installed == true ? .green : .blue)
                            VStack(alignment: .leading, spacing: 2) {
                                Text(db?.installed == true
                                     ? "DOSBox Staging \(db?.version ?? "") ready (Apple Silicon native)"
                                     : "Upgrade to modern DOSBox Staging for native Apple Silicon performance")
                                    .font(.caption.weight(.medium))
                            }
                            Spacer()
                            Button(vm.isInstallingDosbox ? "Installingâ€¦" : (db?.installed == true ? "Update DOSBox" : "Install DOSBox Staging")) {
                                vm.installDosboxStaging()
                            }
                            .buttonStyle(.borderedProminent)
                            .controlSize(.small)
                            .disabled(vm.isInstallingDosbox)
                        }
                        .padding(4)
                    }
                }

                if game.works_on_windows && !game.works_on_mac {
                    let mc = vm.metalCompat
                    let ready = (mc?.wine_installed == true) && (mc?.dxvk_installed == true || mc?.dxmt_installed == true)
                    GroupBox("Windows Compatibility (Metal)") {
                        VStack(alignment: .leading, spacing: 6) {
                            HStack(spacing: 10) {
                                Image(systemName: ready ? "checkmark.seal.fill" : "wrench.and.screwdriver")
                                    .foregroundStyle(ready ? .green : .orange)
                                VStack(alignment: .leading, spacing: 2) {
                                    Text(ready
                                         ? "Wine + DXVK/DXMT Metal translation ready"
                                         : "Set up Wine + DXVK (DX9â†’Metal) & DXMT (DX11â†’Metal) to run this Windows game")
                                        .font(.caption.weight(.medium))
                                    if let runner = mc?.wine_runners.first {
                                        Text("Runner: \(runner.name) â€¢ DXVK \(mc?.dxvk_version ?? "-") â€¢ DXMT \(mc?.dxmt_version ?? "-")")
                                            .font(.caption2).foregroundStyle(.secondary)
                                    }
                                }
                                Spacer()
                                if !ready {
                                    Button(vm.isInstallingMetalCompat ? "Installingâ€¦" : "Set Up Metal Tools") {
                                        vm.installMetalCompat(component: "all")
                                    }
                                    .buttonStyle(.borderedProminent)
                                    .controlSize(.small)
                                    .disabled(vm.isInstallingMetalCompat)
                                } else if !game.installed {
                                    Button("Run .exe Installerâ€¦") {
                                        vm.installWindowsExeInteractive(for: game)
                                    }
                                    .controlSize(.small)
                                }
                            }
                            if !vm.metalCompatError.isEmpty {
                                Text(vm.metalCompatError)
                                    .font(.caption2)
                                    .foregroundStyle(.red)
                            }
                        }
                        .padding(4)
                    }
                }

        case "about":
                // Store metadata + clickable trailers & screenshots lightbox
                if let store = vm.detailPayload?.store {
                    let bodyText = (store.summary?.isEmpty == false ? store.summary : store.description) ?? ""
                    let shots = store.screenshot_urls ?? []
                    let vids = store.videos ?? []
                    if !bodyText.isEmpty || !shots.isEmpty || !vids.isEmpty {
                        GroupBox("About This Game") {
                            VStack(alignment: .leading, spacing: 10) {
                                if let dev = store.developer, let pub = store.publisher, (!dev.isEmpty || !pub.isEmpty) {
                                    Text("Developer: \(dev) â€¢ Publisher: \(pub)")
                                        .font(.caption).foregroundStyle(.secondary)
                                }
                                if !bodyText.isEmpty {
                                    Text(bodyText).font(.body).lineLimit(8)
                                }
                                if !vids.isEmpty {
                                    VStack(alignment: .leading, spacing: 6) {
                                        Text(vids.count > 1 ? "Trailers" : "Trailer")
                                            .font(.caption.weight(.semibold))
                                            .foregroundStyle(.secondary)
                                        ScrollView(.horizontal, showsIndicators: false) {
                                            HStack(spacing: 12) {
                                                ForEach(vids.prefix(6)) { vid in
                                                    Button { activeTrailer = vid } label: {
                                                        VStack(alignment: .leading, spacing: 4) {
                                                            ZStack {
                                                                CachedCoverImage(urlString: vid.thumbnail_url ?? "", contentMode: .fill)
                                                                    .frame(width: CGFloat(UiCatalog.mediaWidth), height: CGFloat(UiCatalog.mediaHeight))
                                                                    .clipped()
                                                                    .clipShape(RoundedRectangle(cornerRadius: 8))
                                                                Circle()
                                                                    .fill(.ultraThinMaterial)
                                                                    .frame(width: 44, height: 44)
                                                                    .overlay(
                                                                        Image(systemName: "play.fill")
                                                                            .font(.system(size: 16, weight: .bold))
                                                                            .foregroundStyle(.white)
                                                                            .offset(x: 1.5)
                                                                    )
                                                                    .shadow(radius: 4)
                                                            }
                                                            Text(vid.title ?? "Trailer")
                                                                .font(.caption)
                                                                .foregroundStyle(.secondary)
                                                                .lineLimit(1)
                                                        }
                                                    }
                                                    .buttonStyle(.plain)
                                                    .help("Watch \(vid.title ?? "Trailer")")
                                                }
                                            }
                                        }
                                    }
                                }
                                if !shots.isEmpty {
                                    ScrollView(.horizontal, showsIndicators: false) {
                                        HStack(spacing: 10) {
                                            ForEach(Array(shots.prefix(6).enumerated()), id: \.offset) { idx, shotURL in
                                                Button { lightboxIndex = idx } label: {
                                                    CachedCoverImage(urlString: shotURL, contentMode: .fill)
                                                        .frame(width: CGFloat(UiCatalog.mediaWidth), height: CGFloat(UiCatalog.mediaHeight))
                                                        .clipped()
                                                        .clipShape(RoundedRectangle(cornerRadius: 8))
                                                }
                                                .buttonStyle(.plain)
                                                .help("Click to view larger screenshot")
                                            }
                                        }
                                    }
                                }
                            }
                            .frame(maxWidth: .infinity, alignment: .leading)
                            .padding(4)
                        }
                    }
                }

        case "enhancements":
                // Recommended Enhancements & Official GOG Mods
                if !game.companions.isEmpty {
                    GroupBox(game.companions.count > 1 ? "Recommended Enhancements" : "Recommended Enhancement") {
                        VStack(alignment: .leading, spacing: 12) {
                            ForEach(game.companions) { comp in
                                let isInstalling = vm.installingCompanionIds.contains(comp.id)
                                let upd = vm.companionUpdates[comp.id]
                                let hasUpdate = (upd?.update_available == true) && !(upd?.latest_tag.isEmpty ?? true)
                                VStack(alignment: .leading, spacing: 6) {
                                    HStack {
                                        Text(comp.name).font(.headline)
                                        if !comp.badge.isEmpty {
                                            Text(comp.badge)
                                                .font(.caption2.bold())
                                                .padding(.horizontal, 8).padding(.vertical, 2)
                                                .background(Color.orange.opacity(0.2), in: Capsule())
                                                .foregroundStyle(.orange)
                                        }
                                        if hasUpdate, let latest = upd?.latest_tag {
                                            Text("Update \(latest)")
                                                .font(.caption2.bold())
                                                .padding(.horizontal, 8).padding(.vertical, 2)
                                                .background(Color.accentColor.opacity(0.2), in: Capsule())
                                                .foregroundStyle(Color.accentColor)
                                        }
                                        Spacer()
                                    }
                                    if comp.installed {
                                        let verNote = comp.installed_version.isEmpty
                                            ? "Installed"
                                            : "Installed (\(comp.installed_version))"
                                        Text("\(verNote) â€¢ \(comp.description)").font(.caption).foregroundStyle(.secondary)
                                    } else {
                                        Text(comp.description).font(.caption).foregroundStyle(.secondary)
                                    }
                                    HStack(spacing: 8) {
                                        if comp.is_gog_mod && comp.gog_product_id > 0 {
                                            Button("Download & Install") {
                                                vm.downloadAndInstall(comp.gog_product_id, label: comp.name)
                                            }
                                            .buttonStyle(.borderedProminent)
                                            .controlSize(.small)
                                            Button("Get on GOG") {
                                                if let u = URL(string: comp.repo_url) { NSWorkspace.shared.open(u) }
                                            }
                                            .controlSize(.small)
                                        } else if comp.installed {
                                            Button("Open") {
                                                vm.launchCompanion(comp, game: game)
                                            }
                                            .buttonStyle(.borderedProminent)
                                            .controlSize(.small)
                                            .disabled(isInstalling)
                                            Button(isInstalling ? "Installingâ€¦" : (hasUpdate ? "Update" : "Reinstall / Update")) {
                                                vm.installCompanion(comp, game: game)
                                            }
                                            .controlSize(.small)
                                            .disabled(isInstalling)
                                            Button("GitHub") {
                                                if let u = URL(string: comp.repo_url) { NSWorkspace.shared.open(u) }
                                            }
                                            .controlSize(.small)
                                        } else {
                                            if comp.can_install {
                                                Button(isInstalling ? "Installingâ€¦" : "Install") {
                                                    vm.installCompanion(comp, game: game)
                                                }
                                                .buttonStyle(.borderedProminent)
                                                .controlSize(.small)
                                                .disabled(isInstalling)
                                            }
                                            Button("GitHub") {
                                                if let u = URL(string: comp.repo_url) { NSWorkspace.shared.open(u) }
                                            }
                                            .controlSize(.small)
                                        }
                                    }
                                    if comp.installed && !comp.is_gog_mod {
                                        Toggle(
                                            "Launch \(comp.name) when pressing Play",
                                            isOn: Binding(
                                                get: { comp.use_on_play },
                                                set: { vm.setCompanionPref(comp, game: game, enabled: $0) }
                                            )
                                        )
                                        .font(.caption)
                                        .onAppear { vm.checkCompanionUpdate(comp, game: game) }
                                    }
                                }
                                if comp.id != game.companions.last?.id { Divider() }
                            }
                        }
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .padding(4)
                    }
                }

        case "dlc":
                // DLCs & Language
                if let dlcInfo = vm.dlcPayload, (!dlcInfo.dlcs.isEmpty || dlcInfo.available_languages.count > 1) {
                    GroupBox("DLCs & Language") {
                        VStack(alignment: .leading, spacing: 6) {
                            if dlcInfo.available_languages.count > 1 {
                                Picker("Language", selection: Binding(
                                    get: { dlcInfo.current_language },
                                    set: { vm.setGameLanguage(game, language: $0) }
                                )) {
                                    ForEach(dlcInfo.available_languages, id: \.self) { Text($0).tag($0) }
                                }
                                .pickerStyle(.menu)
                            }
                            ForEach(dlcInfo.dlcs) { d in
                                HStack {
                                    Text(d.title).font(.caption)
                                    Spacer()
                                    Text(d.installed ? "Installed" : d.size_text).font(.caption2).foregroundStyle(.secondary)
                                    Button(d.installed ? "Reinstall" : "Install") { vm.downloadDlc(game, dlc: d) }
                                        .controlSize(.small)
                                }
                            }
                        }
                        .padding(4)
                    }
                }

        case "achievements":
                // Achievements
                if let achs = vm.detailPayload?.achievements, !achs.isEmpty {
                    let unlocked = achs.filter { $0.unlocked }.count
                    GroupBox("Achievements (\(unlocked)/\(achs.count))") {
                        VStack(alignment: .leading, spacing: 6) {
                            ProgressView(value: Double(unlocked), total: Double(max(1, achs.count)))
                            if let firstFriend = vm.friends.first {
                                Button("Compare with \(firstFriend.username)") {
                                    vm.compareAchievementsWithFriend(game, friendUserId: firstFriend.user_id)
                                }
                                .controlSize(.small)
                            }
                            if let cmp = vm.compareAchievements {
                                Text("You: \(cmp.mine_unlocked)/\(cmp.total) â€¢ Friend: \(cmp.friend_unlocked)/\(cmp.total)")
                                    .font(.caption.bold())
                            }
                            ForEach(achs.prefix(8)) { a in
                                HStack {
                                    Image(systemName: a.unlocked ? "trophy.fill" : "trophy")
                                        .foregroundStyle(a.unlocked ? .yellow : .secondary)
                                    VStack(alignment: .leading) {
                                        Text(a.name).font(.callout.bold())
                                        if let r = a.rarity, r > 0 {
                                            Text(String(format: "%.1f%% of players", r)).font(.caption2).foregroundStyle(.secondary)
                                        }
                                        if !a.description.isEmpty {
                                            Text(a.description).font(.caption).foregroundStyle(.secondary)
                                        }
                                    }
                                    Spacer()
                                    if a.unlocked && !a.achKey.isEmpty && game.product_id > 0 {
                                        Button("Reset") { vm.clearAchievement(game, achievementKey: a.achKey) }
                                            .buttonStyle(.borderless)
                                            .controlSize(.mini)
                                            .foregroundStyle(.secondary)
                                    }
                                }
                            }
                        }
                        .padding(4)
                    }
                }

        case "stats":
                // Game Stats & Leaderboards
                if vm.detailPayload?.stats?.isEmpty == false || vm.detailPayload?.leaderboards?.isEmpty == false {
                    GroupBox("Stats & Leaderboards") {
                        VStack(alignment: .leading, spacing: 12) {
                if let stats = vm.detailPayload?.stats, !stats.isEmpty {
                    VStack(alignment: .leading, spacing: 8) {
                        Text("Game Stats").font(.callout.bold())
                        VStack(alignment: .leading, spacing: 4) {
                            ForEach(stats.prefix(10)) { st in
                                HStack {
                                    Text(st.name).font(.caption)
                                    Spacer()
                                    Text(st.value).font(.caption.bold())
                                }
                            }
                        }
                        .padding(4)
                    }
                }
                if let lbs = vm.detailPayload?.leaderboards, !lbs.isEmpty {
                    VStack(alignment: .leading, spacing: 8) {
                        Text("Leaderboards").font(.callout.bold())
                        VStack(alignment: .leading, spacing: 8) {
                            ForEach(lbs.prefix(3)) { lb in
                                HStack {
                                    Text(lb.name).font(.callout.bold())
                                    Spacer()
                                    if !lb.leaderboard_id.isEmpty && game.product_id > 0 {
                                        Picker("", selection: Binding(
                                            get: { vm.leaderboardScopes[lb.leaderboard_id] ?? "global" },
                                            set: { vm.loadLeaderboardEntries(productId: game.product_id, leaderboardId: lb.leaderboard_id, scope: $0) }
                                        )) {
                                            Text("Global").tag("global")
                                            Text("Around Me").tag("around_user")
                                            Text("Friends").tag("friends")
                                        }
                                        .pickerStyle(.segmented)
                                        .frame(width: CGFloat(UiCatalog.mediaWidth))
                                    }
                                }
                                let rows = vm.leaderboardOverrides[lb.leaderboard_id] ?? lb.entries
                                if rows.isEmpty {
                                    Text("No entries found for this scope.").font(.caption).foregroundStyle(.secondary)
                                } else {
                                    ForEach(rows.prefix(10)) { e in
                                        HStack {
                                            Text("#\(e.rank) \(e.username)").font(.caption)
                                            Spacer()
                                            Text("\(e.score)").font(.caption.monospaced())
                                        }
                                    }
                                }
                            }
                        }
                        .padding(4)
                    }
                }

                        }
                    }
                }

        case "reviews":
                // GOG Community Reviews
                if let revSum = vm.detailPayload?.reviews {
                    GroupBox("GOG Community Reviews") {
                        VStack(alignment: .leading, spacing: 8) {
                            Text(String(format: "%.1f / 5.0 â˜… (%d reviews)", revSum.average_rating, revSum.review_count)).font(.callout.bold())
                            ForEach(revSum.reviews.prefix(4)) { r in
                                VStack(alignment: .leading, spacing: 2) {
                                    Text("\(r.title.isEmpty ? r.author : r.title) â€¢ \(String(format: "%.1f", r.rating))â˜…\(r.verified_owner ? " â€¢ Verified Owner" : "")")
                                        .font(.caption.bold())
                                    Text(r.body).font(.caption).foregroundStyle(.secondary).lineLimit(3)
                                }
                            }
                        }
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .padding(4)
                    }
                }

        case "cloud":
                // GOG Cloud Saves
                if game.product_id > 0 {
                    GroupBox("GOG Cloud Saves") {
                        HStack(spacing: 10) {
                            ForEach(UiCatalog.cloudActions, id: \.id) { action in
                                if action.primary {
                                    Button(action.label) { vm.cloudSync(game, mode: action.id) }
                                        .buttonStyle(.borderedProminent)
                                } else {
                                    Button(action.label) { vm.cloudSync(game, mode: action.id) }
                                }
                            }
                            Spacer()
                        }
                        .padding(4)
                    }
                }

        case "installation":
                // Verify & Repair
                if game.installed {
                    GroupBox("Installation") {
                        HStack {
                            Text(game.install_dir).font(.caption).foregroundStyle(.secondary).lineLimit(1)
                            Spacer()
                            Button("Add to Steam") { vm.toggleSteamShortcut(game, remove: false) }
                            Button("Verify & Repair") { vm.verifyGame(game) }
                        }
                        .padding(4)
                    }
                }

        case "builds":
                // GOG Galaxy Builds & Rollback
                if let builds = vm.detailPayload?.builds, !builds.isEmpty {
                    GroupBox("Versions & Rollback") {
                        VStack(alignment: .leading, spacing: 6) {
                            if let pinned = vm.detailPayload?.pinned_build, let pver = pinned.version_name ?? pinned.build_id {
                                HStack {
                                    Text("Pinned to \(pver)").font(.caption.bold())
                                    Spacer()
                                    Button("Use Latest") { vm.pinBuild(game, build: nil) }.controlSize(.small)
                                }
                            }
                            ForEach(builds.prefix(6)) { b in
                                HStack {
                                    Text(b.display_label).font(.caption).lineLimit(1)
                                    Spacer()
                                    if game.installed {
                                        Button("Install / Rollback") {
                                            vm.installGalaxyBuild(game, build: b, pin: true)
                                        }
                                        .controlSize(.small)
                                    }
                                    Button(vm.detailPayload?.pinned_build?.build_id == b.build_id ? "Pinned" : "Pin") {
                                        vm.pinBuild(game, build: b)
                                    }
                                    .controlSize(.small)
                                }
                            }
                        }
                        .padding(4)
                    }
                }

        case "tags":
                // Tags
                GroupBox("Tags") {
                    VStack(alignment: .leading, spacing: 8) {
                        if !game.tags.isEmpty {
                            HStack {
                                ForEach(game.tags, id: \.self) { t in
                                    HStack(spacing: 4) {
                                        Text(t).font(.caption)
                                        Button { vm.removeTag(game, tag: t) } label: {
                                            Image(systemName: "xmark.circle.fill").font(.caption2)
                                        }.buttonStyle(.plain)
                                    }
                                    .padding(.horizontal, 8).padding(.vertical, 4)
                                    .background(.quaternary, in: Capsule())
                                }
                            }
                        }
                        HStack {
                            TextField("Add a tagâ€¦", text: $newTag)
                                .textFieldStyle(.roundedBorder)
                                .onSubmit { vm.addTag(game, tag: newTag); newTag = "" }
                            Button("Add") { vm.addTag(game, tag: newTag); newTag = "" }
                        }
                    }
                    .padding(4)
                }

        case "personal":
                // Personal Rating, Notes & Launch Parameters
                GroupBox("Personal") {
                    VStack(alignment: .leading, spacing: 10) {
                        HStack {
                            Text("Rating:")
                            ForEach(1...5, id: \.self) { star in
                                Button {
                                    vm.updateMeta(game, rating: game.rating == star ? 0 : star)
                                } label: {
                                    Image(systemName: star <= game.rating ? "star.fill" : "star")
                                        .foregroundStyle(star <= game.rating ? .yellow : .secondary)
                                }
                                .buttonStyle(.plain)
                            }
                        }
                        TextField("Personal notesâ€¦", text: $notesDraft)
                            .textFieldStyle(.roundedBorder)
                        TextField("Extra launch argumentsâ€¦", text: $launchArgsDraft)
                            .textFieldStyle(.roundedBorder)
                        TextField("Environment variables (KEY=VAL)â€¦", text: $envVarsDraft)
                            .textFieldStyle(.roundedBorder)
                        Button("Save Notes & Launch Options") {
                            vm.updateMeta(game, notes: notesDraft, launchArgs: launchArgsDraft, envVars: envVarsDraft)
                            vm.detailStatus = "Saved personal metadata."
                        }
                        .controlSize(.small)
                    }
                    .padding(4)
                }

        case "downloads":
                // Other Downloads (CD Key, DLCs, Bonus Extras)
                if game.product_id > 0 {
                    GroupBox("Other Downloads") {
                        VStack(alignment: .leading, spacing: 8) {
                            if let acct = vm.detailPayload?.account {
                                if !acct.cd_key.isEmpty {
                                    HStack {
                                        Text("CD Key: \(acct.cd_key)").font(.caption.monospaced())
                                        Spacer()
                                        Button("Copy") {
                                            NSPasteboard.general.clearContents()
                                            NSPasteboard.general.setString(acct.cd_key, forType: .string)
                                            vm.detailStatus = "Copied CD key."
                                        }.controlSize(.small)
                                    }
                                }
                                if !acct.dlcs.isEmpty {
                                    Text("Owned DLCs: \(acct.dlcs.map(\.title).joined(separator: ", "))")
                                        .font(.caption).foregroundStyle(.secondary)
                                }
                                if !acct.extras.isEmpty {
                                    Text("Bonus Content: \(acct.extras.count) extras available")
                                        .font(.caption).foregroundStyle(.secondary)
                                }
                            } else {
                                HStack {
                                    Text("Load offline installers, DLCs, bonus extras, and serial keys from GOG.")
                                        .font(.caption).foregroundStyle(.secondary)
                                    Spacer()
                                    Button("Browse GOG Files") { vm.loadGameDetails(game, includeAccount: true) }
                                }
                            }
                        }
                        .padding(4)
                    }
                }
        default: EmptyView()
        }
    }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: CGFloat(UiCatalog.sectionSpacing)) {
                ForEach(UiCatalog.gameDetailSections, id: \.self) { id in
                    detailSection(id)
                }
            }
            .frame(maxWidth: CGFloat(UiCatalog.contentWidth))
            .padding(CGFloat(UiCatalog.pagePadding))
            .frame(maxWidth: .infinity)
        }
        .groupBoxStyle(GameDetailCardStyle())
        .onAppear { syncDrafts(); if loadsRemoteData { vm.loadGameDetails(game) } }
        .onChange(of: game.key) { _, _ in syncDrafts(); if loadsRemoteData { vm.loadGameDetails(game) } }
        .confirmationDialog(
            "Cloud Save Conflict Detected",
            isPresented: Binding(
                get: { vm.pendingCloudConflictGame != nil },
                set: { if !$0 { vm.pendingCloudConflictGame = nil } }
            ),
            titleVisibility: .visible
        ) {
            if let cg = vm.pendingCloudConflictGame {
                Button("Keep Local (Upload)") {
                    vm.pendingCloudConflictGame = nil
                    vm.cloudSync(cg, mode: "upload", force: true)
                }
                Button("Keep Cloud (Download)") {
                    vm.pendingCloudConflictGame = nil
                    vm.cloudSync(cg, mode: "download", force: true)
                }
                Button("Cancel", role: .cancel) { vm.pendingCloudConflictGame = nil }
            }
        } message: {
            Text("Local and GOG Cloud copies both changed recently for: \(vm.pendingCloudConflictFiles.joined(separator: ", ")).")
        }
        .sheet(item: $activeTrailer) { vid in
            TrailerPlayerSheet(gameTitle: game.title, video: vid) {
                activeTrailer = nil
            }
        }
        .sheet(isPresented: Binding(
            get: { lightboxIndex != nil },
            set: { if !$0 { lightboxIndex = nil } }
        )) {
            let shots = vm.detailPayload?.store?.screenshot_urls ?? []
            let idx = min(max(0, lightboxIndex ?? 0), max(0, shots.count - 1))
            VStack(spacing: 0) {
                HStack {
                    Text("Screenshot \(idx + 1) of \(shots.count)").font(.headline)
                    Spacer()
                    if shots.count > 1 {
                        Button { lightboxIndex = (idx - 1 + shots.count) % shots.count } label: { Image(systemName: "chevron.left") }
                        Button { lightboxIndex = (idx + 1) % shots.count } label: { Image(systemName: "chevron.right") }
                    }
                    Button("Close") { lightboxIndex = nil }.buttonStyle(.borderedProminent)
                }
                .padding(12)
                Divider()
                if idx < shots.count, let url = URL(string: shots[idx]) {
                    AsyncImage(url: url) { img in
                        img.resizable().scaledToFit()
                    } placeholder: {
                        ProgressView()
                    }
                    .frame(maxWidth: .infinity, maxHeight: .infinity)
                    .padding(12)
                }
            }
            .frame(width: 860, height: 560)
        }
    }

    private func syncDrafts() {
        notesDraft = game.notes
        launchArgsDraft = game.launch_args
        envVarsDraft = game.env_vars
    }
}

struct ContentView: View {
    @StateObject private var vm = NebulaViewModel()

    @ViewBuilder
    private func preferenceSection(_ id: String) -> some View {
        switch id {
        case "accounts":
            Section(UiCatalog.preferenceTitle("accounts")) {
                ForEach(vm.accounts) { acc in
                    HStack {
                        Text(acc.active ? "\(acc.username) (Active)" : acc.username)
                        Spacer()
                        if !acc.active {
                            Button("Switch") { vm.switchAccount(acc.user_id) }.controlSize(.small)
                        }
                        Button(acc.active ? "Sign Out" : "Remove") { vm.removeAccount(acc.user_id) }
                            .controlSize(.small)
                    }
                }
                Button(vm.accounts.isEmpty ? "Sign In to GOGâ€¦" : "Add Another GOG Accountâ€¦") {
                    vm.showPrefsSheet = false
                    vm.showLoginSheet = true
                }
            }
        case "appearance":
            Section(UiCatalog.preferenceTitle("appearance")) {
                Picker("Theme", selection: Binding(
                    get: { vm.theme },
                    set: { vm.setTheme($0) }
                )) {
                    ForEach(UiCatalog.themeOptions, id: \.id) { option in
                        Text(option.label).tag(option.id)
                    }
                }
                .pickerStyle(.segmented)
            }
        case "downloads":
            Section(UiCatalog.preferenceTitle("downloads")) {
                Toggle("Always Download Bonus Content", isOn: Binding(
                    get: { vm.autoFetchBonusContent },
                    set: { vm.saveAutoFetchBonus($0) }
                ))
            }
        case "galaxy":
            Section(UiCatalog.preferenceTitle("galaxy")) {
                Toggle("Enable Comet Galaxy SDK Bridge", isOn: Binding(
                    get: { vm.cometStatus?.enabled ?? false },
                    set: { vm.setCometEnabled($0) }
                ))
                Toggle("Automatic Cloud Save Sync", isOn: Binding(
                    get: { vm.autoCloudSync },
                    set: { vm.setAutoCloudSync($0) }
                ))
                Toggle("Desktop Notifications", isOn: Binding(
                    get: { vm.enableNotifications },
                    set: { vm.setNotificationsEnabled($0) }
                ))
                HStack {
                    Text(vm.cometStatus?.installed == true ? "Comet \(vm.cometStatus?.version ?? "") installed" : "Comet not installed")
                        .font(.caption).foregroundStyle(.secondary)
                    Spacer()
                    Button(vm.cometStatus?.installed == true ? "Update Comet" : "Download Comet") {
                        vm.installComet()
                    }
                    .controlSize(.small)
                }
            }
        case "compatibility":
            Section(UiCatalog.preferenceTitle("compatibility")) {
                Toggle("Enable Metal Translation (DXVK & DXMT)", isOn: Binding(
                    get: { vm.metalCompat?.metal_compat_enabled ?? true },
                    set: { vm.setMetalCompatEnabled($0) }
                ))
                Toggle("Show Metal Performance HUD", isOn: Binding(
                    get: { vm.metalCompat?.metal_hud_enabled ?? false },
                    set: { vm.setMetalHudEnabled($0) }
                ))
                VStack(alignment: .leading, spacing: 6) {
                    HStack {
                        Text("Wine Engine: \(vm.metalCompat?.wine_runners.first?.name ?? "Not installed")")
                            .font(.caption).foregroundStyle(.secondary)
                        Spacer()
                        Button(vm.metalCompat?.wine_installed == true ? "Reinstall Wine" : "Install Wine") {
                            vm.installMetalCompat(component: "wine")
                        }
                        .controlSize(.small)
                        .disabled(vm.isInstallingMetalCompat)
                    }
                    HStack {
                        Text("DXVK (DX8/9 â†’ Metal): \(vm.metalCompat?.dxvk_installed == true ? vm.metalCompat?.dxvk_version ?? "Installed" : "Not installed")")
                            .font(.caption).foregroundStyle(.secondary)
                        Spacer()
                        Button(vm.metalCompat?.dxvk_installed == true ? "Update DXVK" : "Install DXVK") {
                            vm.installMetalCompat(component: "dxvk")
                        }
                        .controlSize(.small)
                        .disabled(vm.isInstallingMetalCompat)
                    }
                    HStack {
                        Text("DXMT (DX10/11 â†’ Metal): \(vm.metalCompat?.dxmt_installed == true ? vm.metalCompat?.dxmt_version ?? "Installed" : "Not installed")")
                            .font(.caption).foregroundStyle(.secondary)
                        Spacer()
                        Button(vm.metalCompat?.dxmt_installed == true ? "Update DXMT" : "Install DXMT") {
                            vm.installMetalCompat(component: "dxmt")
                        }
                        .controlSize(.small)
                        .disabled(vm.isInstallingMetalCompat)
                    }
                    HStack {
                        Text("MoltenVK: \(vm.metalCompat?.moltenvk_installed == true ? "Detected" : "Not detected")")
                            .font(.caption).foregroundStyle(.secondary)
                        Spacer()
                        Button(vm.isInstallingMetalCompat ? "Installingâ€¦" : "Install All Open-Source Tools") {
                            vm.installMetalCompat(component: "all")
                        }
                        .buttonStyle(.borderedProminent)
                        .controlSize(.small)
                        .disabled(vm.isInstallingMetalCompat)
                    }
                }
            }
        case "dosbox":
            Section(UiCatalog.preferenceTitle("dosbox")) {
                Toggle("Use Modern DOSBox Staging", isOn: Binding(
                    get: { vm.dosboxStatus?.enabled ?? true },
                    set: { vm.setUseModernDosbox($0) }
                ))
                HStack {
                    Text(vm.dosboxStatus?.installed == true
                         ? "DOSBox Staging \(vm.dosboxStatus?.version ?? "") installed"
                         : "DOSBox Staging not installed")
                        .font(.caption).foregroundStyle(.secondary)
                    Spacer()
                    Button(vm.isInstallingDosbox ? "Installingâ€¦" : (vm.dosboxStatus?.installed == true ? "Update DOSBox" : "Install DOSBox Staging")) {
                        vm.installDosboxStaging()
                    }
                    .controlSize(.small)
                    .disabled(vm.isInstallingDosbox)
                }
            }
        case "backup":
            Section(UiCatalog.preferenceTitle("backup")) {
                HStack {
                    Button("Export Backup (.zip)â€¦") { vm.exportBackupInteractive() }
                    Button("Restore Backupâ€¦") { vm.importBackupInteractive() }
                }
                HStack {
                    Button("Sync GOG Tags & Hidden") { vm.syncGogAccountTags() }
                    Button("Sync Folder Now") { vm.syncLibraryFolderNow() }
                    Button("Bulk Offline Backupâ€¦") {
                        vm.showPrefsSheet = false
                        vm.showBulkBackupSheet = true
                        vm.scanBulkInstallers()
                    }
                }
            }
        case "updates":
            Section(UiCatalog.preferenceTitle("updates")) {
                HStack {
                    Button("Check for Updates") { vm.checkForUpdate(silent: false) }
                    if vm.updateInfo?.update_available == true {
                        Button("Install \(vm.updateInfo?.latest ?? "Update")") { vm.installUpdate() }
                            .buttonStyle(.borderedProminent)
                            .disabled(vm.isUpdating)
                    }
                }
            }
        case "reset":
            Section(UiCatalog.preferenceTitle("reset")) {
                Button("Reset Everything to Defaultâ€¦", role: .destructive) {
                    vm.showResetConfirm = true
                }
            }
        default:
            EmptyView()
        }
    }

    var body: some View {
        VStack(spacing: 0) {
            if let upd = vm.updateInfo, upd.update_available {
                HStack {
                    Image(systemName: "arrow.down.circle.fill")
                    Text("Nebula \(upd.latest ?? "") is available")
                    Spacer()
                    if vm.isUpdating {
                        ProgressView().controlSize(.small)
                    } else if upd.can_self_install == true {
                        Button("Install Update") { vm.installUpdate() }
                            .buttonStyle(.borderedProminent)
                            .controlSize(.small)
                    }
                    Button("View Release") {
                        if let u = URL(string: upd.release_url ?? "") { NSWorkspace.shared.open(u) }
                    }
                    .controlSize(.small)
                    Button { vm.updateInfo = nil } label: { Image(systemName: "xmark") }.buttonStyle(.plain)
                }
                .padding(.horizontal, 14).padding(.vertical, 8)
                .background(Color.accentColor.opacity(0.15))
            }

            Group {
                if !vm.hasLoaded {
                    ProgressView("Loading Nebulaâ€¦")
                        .frame(maxWidth: .infinity, maxHeight: .infinity)
                } else if !vm.signedIn && vm.games.isEmpty && !vm.dismissedOnboarding {
                    WelcomeOnboardingView(vm: vm)
                } else {
                    librarySplitView
                }
            }
        }
        .sheet(isPresented: $vm.showLoginSheet) {
            GogLoginSheet(vm: vm)
        }
        .sheet(isPresented: $vm.showPrefsSheet) {
            VStack(alignment: .leading, spacing: 16) {
                Text("Preferences").font(.title2.bold())
                Form {
                    ForEach(UiCatalog.preferenceSections, id: \.id) { section in
                        preferenceSection(section.id)
                    }
                }
                .formStyle(.grouped)
                .alert("Reset Everything to Default?", isPresented: $vm.showResetConfirm) {
                    Button("Cancel", role: .cancel) {}
                    Button("Reset Everything", role: .destructive) { vm.resetEverything() }
                } message: {
                    Text("This signs out of all GOG accounts and clears settings, tags, saved views, playtime, and caches. Installed game files on disk are kept.")
                }
                if !vm.statusMessage.isEmpty {
                    Text(vm.statusMessage).font(.caption).foregroundStyle(.secondary)
                }
                HStack {
                    Spacer()
                    Button("Done") { vm.showPrefsSheet = false }.buttonStyle(.borderedProminent)
                }
            }
            .padding(20)
            .frame(width: 480, height: 420)
        }
        .sheet(isPresented: $vm.showFriendsSheet) {
            VStack(alignment: .leading, spacing: 12) {
                HStack {
                    Text("GOG Friends & Chat").font(.title2.bold())
                    Spacer()
                    Picker("Status", selection: Binding(get: { vm.userStatus }, set: { vm.setStatus($0) })) {
                        Text("Online").tag("online")
                        Text("Away").tag("away")
                        Text("Invisible").tag("invisible")
                    }
                    .frame(width: 110)
                    Button("Refresh") { vm.loadFriends() }
                    Button("Done") { vm.showFriendsSheet = false }.buttonStyle(.borderedProminent)
                }
                HStack {
                    TextField("Search GOG username to addâ€¦", text: $vm.friendSearchQuery)
                        .textFieldStyle(.roundedBorder)
                    Button("Search") { vm.searchUsers() }
                }
                if !vm.friendSearchResults.isEmpty {
                    ForEach(vm.friendSearchResults.prefix(3), id: \.user_id) { u in
                        HStack {
                            Text(u.username).font(.callout)
                            Spacer()
                            Button("Add Friend") { vm.friendAction("send", userId: u.user_id) }.controlSize(.small)
                        }
                    }
                }
                if !vm.friendInvitations.isEmpty {
                    Text("Friend Requests").font(.headline)
                    ForEach(vm.friendInvitations) { inv in
                        HStack {
                            Text("\(inv.username) (\(inv.direction))").font(.callout)
                            Spacer()
                            if inv.direction == "incoming" {
                                Button("Accept") { vm.friendAction("accept", userId: inv.user_id) }.controlSize(.small)
                                Button("Decline") { vm.friendAction("decline", userId: inv.user_id) }.controlSize(.small)
                            }
                        }
                    }
                }
                if vm.friends.isEmpty {
                    ContentUnavailableView("No Friends Found", systemImage: "person.2")
                } else {
                    List(vm.friends) { f in
                        HStack {
                            Circle()
                                .fill(!f.game_title.isEmpty ? Color.blue : (f.status == "online" ? Color.green : Color.gray))
                                .frame(width: 8, height: 8)
                            VStack(alignment: .leading) {
                                Text(f.username).font(.headline)
                                let detail = !f.game_title.isEmpty ? "Playing \(f.game_title)" : (f.presence_text ?? f.status.capitalized)
                                Text(detail).font(.caption).foregroundStyle(.secondary)
                            }
                            Spacer()
                            Button("Chat") { vm.openChat(with: f) }.controlSize(.small)
                            Button("Remove") { vm.friendAction("remove", userId: f.user_id) }.controlSize(.small)
                        }
                    }
                }
                if let chatFriend = vm.activeChatFriend {
                    Divider()
                    Text("Chat with \(chatFriend.username)").font(.headline)
                    ScrollView {
                        VStack(alignment: .leading, spacing: 4) {
                            ForEach(vm.chatMessages) { m in
                                Text("\(m.sender_name): \(m.body)").font(.caption)
                            }
                        }
                        .frame(maxWidth: .infinity, alignment: .leading)
                    }
                    .frame(height: 110)
                    HStack {
                        TextField("Messageâ€¦", text: $vm.chatDraft).textFieldStyle(.roundedBorder)
                        Button("Send") { vm.sendChat() }.buttonStyle(.borderedProminent)
                    }
                }
                if !vm.blockedUsers.isEmpty {
                    Divider()
                    Text("Blocked Users").font(.headline)
                    ForEach(vm.blockedUsers) { bu in
                        HStack {
                            Text(bu.username).font(.callout)
                            Spacer()
                            Button("Unblock") { vm.unblockUser(bu) }.controlSize(.small)
                        }
                    }
                }
            }
            .padding(20)
            .frame(width: 500, height: 600)
            .onAppear { vm.loadFriends() }
        }
        .sheet(isPresented: $vm.showDownloadsSheet) {
            DownloadsSheetView(vm: vm)
        }
        .sheet(isPresented: $vm.showBulkBackupSheet) {
            VStack(alignment: .leading, spacing: 12) {
                HStack {
                    Text("Bulk Offline Installer Backup").font(.title2.bold())
                    Spacer()
                    Button("Rescan") { vm.scanBulkInstallers() }
                    Button("Done") { vm.showBulkBackupSheet = false }
                }
                Text(vm.bulkSpaceSummary).font(.caption).foregroundStyle(.secondary)
                HStack(spacing: 8) {
                    TextField("Filter gamesâ€¦", text: $vm.bulkSearch)
                        .textFieldStyle(.roundedBorder)
                    Picker("Sort", selection: $vm.bulkSort) {
                        Text("Name (Aâ€“Z)").tag("name")
                        Text("Largest First").tag("largest")
                        Text("Smallest First").tag("smallest")
                    }
                    .frame(width: 150)
                }
                List(vm.filteredBulkItems) { item in
                    HStack {
                        Toggle(isOn: Binding(
                            get: { vm.bulkSelectedIds.contains(item.id) },
                            set: { on in if on { vm.bulkSelectedIds.insert(item.id) } else { vm.bulkSelectedIds.remove(item.id) } }
                        )) {
                            VStack(alignment: .leading) {
                                Text(item.game_title).font(.callout.bold())
                                Text("\(item.item_name) â€¢ \(item.size_text)").font(.caption).foregroundStyle(.secondary)
                            }
                        }
                    }
                }
                HStack {
                    Button("Select All") { vm.bulkSelectedIds = Set(vm.bulkItems.map { $0.id }) }
                    Button("Select None") { vm.bulkSelectedIds.removeAll() }
                    Spacer()
                    Button("Download Selected (\(vm.bulkSelectedIds.count))") {
                        let chosen = vm.bulkItems.filter { vm.bulkSelectedIds.contains($0.id) }
                        vm.startBulkDownloads(chosen)
                    }
                    .buttonStyle(.borderedProminent)
                    .disabled(vm.bulkSelectedIds.isEmpty)
                }
            }
            .padding(20)
            .frame(width: 560, height: 500)
        }
        .sheet(isPresented: $vm.showSaveViewSheet) {
            VStack(alignment: .leading, spacing: 12) {
                Text("Save Current View").font(.headline)
                TextField("View name (e.g. Cozy RPGs)", text: $vm.newViewName)
                    .textFieldStyle(.roundedBorder)
                HStack {
                    Button("Cancel") { vm.showSaveViewSheet = false }
                    Spacer()
                    Button("Save") { vm.saveCurrentView() }.buttonStyle(.borderedProminent)
                }
            }
            .padding(20)
            .frame(width: 340)
        }
        .onAppear { vm.load(sync: false); vm.checkForUpdate(silent: true); vm.loadCometStatus(); vm.loadMetalCompatStatus(); vm.loadDosboxStatus() }
        .onReceive(NotificationCenter.default.publisher(for: NSApplication.didBecomeActiveNotification)) { _ in
            if vm.pendingInstallerRefresh {
                vm.pendingInstallerRefresh = false
                vm.load(sync: false)
            }
        }
        .preferredColorScheme(vm.preferredColorScheme)
    }

    private var librarySplitView: some View {
        HStack(spacing: 0) {
        NavigationSplitView {
            VStack(spacing: 0) {
                List(selection: $vm.selectedSection) {
                    Section("Library") {
                        ForEach(UiCatalog.libraryNavigation, id: \.id) { item in
                            if let section = SidebarSection.catalogSection(item.id) {
                                Label(item.label, systemImage: section.symbol).tag(section)
                            }
                        }
                    }
                    Section("Saved Views") {
                        ForEach(vm.savedViews) { sv in
                            Label(sv.name, systemImage: "star")
                                .tag(SidebarSection.savedView(sv))
                                .contextMenu {
                                    Button("Delete View", role: .destructive) { vm.deleteSavedView(sv) }
                                }
                        }
                        Button { vm.showSaveViewSheet = true } label: {
                            Label("Save Current Viewâ€¦", systemImage: "plus")
                        }
                        .buttonStyle(.plain)
                        .foregroundStyle(.secondary)
                    }
                }
                .onChange(of: vm.selectedSection) { previous, section in
                    vm.selectedGame = nil
                    if case .savedView(let view) = section {
                        vm.selectedTagFilter = nil
                        vm.searchText = view.search_text ?? ""
                        if let mode = ViewMode.allCases.first(where: { $0.rawValue.lowercased() == view.view_mode.lowercased() }) {
                            vm.viewMode = mode
                        }
                    } else if case .savedView = previous {
                        vm.searchText = ""
                    }
                }
                .simultaneousGesture(
                    TapGesture().onEnded {
                        if vm.selectedGame != nil {
                            vm.selectedGame = nil
                        }
                    }
                )

                if vm.signedIn {
                    let onlineCount = vm.friends.filter { $0.status == "online" || !$0.game_title.isEmpty }.count
                    VStack(spacing: 0) {
                        Divider()
                        if vm.showFriendsPopover {
                            VStack(alignment: .leading, spacing: 8) {
                                HStack {
                                    Text("GOG Friends").font(.caption.weight(.semibold)).foregroundStyle(.secondary)
                                    Spacer()
                                    Button { vm.showFriendsSheet = true } label: {
                                        Image(systemName: "person.badge.plus").font(.caption)
                                    }
                                    .buttonStyle(.plain)
                                    .help("Add Friend & Manage Requests")
                                    Button { vm.loadFriends() } label: {
                                        Image(systemName: "arrow.clockwise").font(.caption)
                                    }
                                    .buttonStyle(.plain)
                                    .help("Refresh Friends")
                                }
                                Picker("Status", selection: Binding(get: { vm.userStatus }, set: { vm.setStatus($0) })) {
                                    Text("Online").tag("online")
                                    Text("Away").tag("away")
                                    Text("Invisible").tag("invisible")
                                }
                                .pickerStyle(.segmented)
                                .controlSize(.small)

                                ForEach(vm.friendInvitations.filter { $0.direction == "incoming" }) { inv in
                                    HStack(spacing: 6) {
                                        Text("Request: \(inv.username)").font(.caption).lineLimit(1)
                                        Spacer()
                                        Button("âœ“") { vm.friendAction("accept", userId: inv.user_id) }.controlSize(.mini)
                                        Button("âœ•") { vm.friendAction("decline", userId: inv.user_id) }.controlSize(.mini)
                                    }
                                }

                                if !vm.friendsError.isEmpty {
                                    Text(vm.friendsError)
                                        .font(.caption2)
                                        .foregroundStyle(.red)
                                        .lineLimit(3)
                                } else if vm.friends.isEmpty {
                                    Text("No friends yet.").font(.caption).foregroundStyle(.secondary)
                                        .frame(maxWidth: .infinity, alignment: .center)
                                        .padding(.vertical, 8)
                                } else {
                                    ScrollView {
                                        VStack(alignment: .leading, spacing: 4) {
                                            ForEach(vm.friends.prefix(30)) { f in
                                                Button {
                                                    vm.openChat(with: f)
                                                } label: {
                                                    HStack(spacing: 8) {
                                                        Circle()
                                                            .fill(!f.game_title.isEmpty ? Color.blue : (f.status == "online" ? Color.green : (f.status == "away" ? Color.orange : Color.gray)))
                                                            .frame(width: 7, height: 7)
                                                        VStack(alignment: .leading, spacing: 1) {
                                                            Text(f.username).font(.caption.weight(.medium)).lineLimit(1)
                                                            Text(!f.game_title.isEmpty ? "Playing \(f.game_title)" : (f.presence_text ?? f.status.capitalized))
                                                                .font(.caption2).foregroundStyle(.secondary).lineLimit(1)
                                                        }
                                                        Spacer()
                                                    }
                                                    .padding(.horizontal, 4)
                                                    .padding(.vertical, 3)
                                                    .contentShape(Rectangle())
                                                }
                                                .buttonStyle(.plain)
                                            }
                                        }
                                    }
                                    .frame(height: min(220, CGFloat(max(1, vm.friends.count)) * 38))
                                }
                            }
                            .padding(.horizontal, 12)
                            .padding(.vertical, 10)
                            Divider()
                        }
                        Button {
                            withAnimation(.easeInOut(duration: 0.16)) {
                                vm.showFriendsPopover.toggle()
                            }
                            if vm.showFriendsPopover {
                                vm.loadFriends()
                            }
                        } label: {
                            HStack(spacing: 8) {
                                Image(systemName: "person.2.fill")
                                Text(vm.friends.isEmpty ? "Friends" : "Friends (\(onlineCount) online)")
                                    .font(.callout.weight(.semibold))
                                Spacer()
                                Image(systemName: vm.showFriendsPopover ? "chevron.down" : "chevron.up")
                                    .font(.caption)
                                    .foregroundStyle(.secondary)
                            }
                            .padding(.horizontal, 14)
                            .padding(.vertical, 10)
                            .contentShape(Rectangle())
                        }
                        .buttonStyle(.plain)
                    }
                    .background(.bar)
                }
            }
            .navigationTitle("Nebula")
            .navigationSplitViewColumnWidth(min: 220, ideal: 245, max: 290)
        } detail: {
            if let game = vm.selectedGame {
                VStack(spacing: 0) {
                    HStack {
                        Button { vm.selectedGame = nil } label: {
                            Label("Back to Library", systemImage: "chevron.left")
                        }
                        .keyboardShortcut("[", modifiers: .command)
                        .buttonStyle(.borderless)
                        Spacer()
                        Text(game.title).font(.headline).lineLimit(1)
                        Spacer()
                    }
                    .padding(.horizontal, 16)
                    .padding(.vertical, 8)
                    Divider()
                    GameDetailPane(vm: vm, game: game)
                        .frame(maxWidth: 860)
                        .frame(maxWidth: .infinity)
                }
            } else {
            VStack(spacing: 0) {
                // Tag filter chips + Grid Thumbnail Size slider
                if !vm.knownTags.isEmpty || vm.viewMode == .grid || vm.viewMode == .mosaic || vm.viewMode == .details {
                    HStack(spacing: 8) {
                        if !vm.knownTags.isEmpty {
                            ScrollView(.horizontal, showsIndicators: false) {
                                HStack(spacing: 6) {
                                    Button("All Tags") { vm.selectedTagFilter = nil }
                                        .buttonStyle(.bordered)
                                        .tint(vm.selectedTagFilter == nil ? .accentColor : .secondary)
                                        .controlSize(.small)
                                    ForEach(vm.knownTags, id: \.self) { t in
                                        Button(t) { vm.selectedTagFilter = (vm.selectedTagFilter == t ? nil : t) }
                                            .buttonStyle(.bordered)
                                            .tint(vm.selectedTagFilter == t ? .accentColor : .secondary)
                                            .controlSize(.small)
                                    }
                                }
                            }
                        }
                        Spacer()
                        if vm.viewMode == .grid || vm.viewMode == .mosaic {
                            HStack(spacing: 6) {
                                Image(systemName: "photo").font(.caption).foregroundStyle(.secondary)
                                Slider(value: $vm.thumbSize, in: 120...360, step: 4) { editing in
                                    if !editing { vm.saveThumbSize(vm.thumbSize) }
                                }
                                .frame(width: 130)
                                Text("\(Int(vm.thumbSize)) px").font(.caption.monospacedDigit()).foregroundStyle(.secondary)
                            }
                        } else if vm.viewMode == .details {
                            Menu {
                                ForEach([
                                    ("genre", "Genre"),
                                    ("platform", "Platform"),
                                    ("status", "Status"),
                                    ("rating", "Rating"),
                                    ("playtime", "Playtime"),
                                    ("tags", "Tags"),
                                    ("version", "Version"),
                                    ("location", "Location"),
                                ], id: \.0) { colKey, colTitle in
                                    Button {
                                        vm.toggleDetailsColumn(colKey)
                                    } label: {
                                        Label(colTitle, systemImage: vm.detailsColumns.contains(colKey) ? "checkmark" : "")
                                    }
                                }
                            } label: {
                                Label("Columns", systemImage: "line.3.horizontal.decrease.circle")
                                    .font(.caption)
                            }
                            .menuStyle(.borderlessButton)
                            .fixedSize()
                        }
                    }
                    .frame(minHeight: 34, alignment: .center)
                    .padding(.horizontal, 14).padding(.vertical, 6)
                    Divider()
                }

                if vm.filteredGames.isEmpty {
                    ContentUnavailableView(vm.emptyTitle, systemImage: "gamecontroller", description: Text(vm.emptyDescription))
                } else {
                    switch vm.viewMode {
                    case .mosaic:
                        ScrollView {
                            LazyVGrid(
                                columns: [GridItem(.adaptive(minimum: vm.thumbSize, maximum: vm.thumbSize + 36), spacing: 6)],
                                spacing: 6
                            ) {
                                ForEach(vm.filteredGames) { game in
                                    Button { vm.selectedGame = game } label: {
                                        Color.clear
                                            .aspectRatio(16.0 / 9.0, contentMode: .fit)
                                            .overlay(
                                                CachedCoverImage(urlString: game.cover_url, contentMode: .fill)
                                            )
                                            .overlay(alignment: .bottomLeading) {
                                                LinearGradient(
                                                    colors: [.clear, .black.opacity(0.55), .black.opacity(0.88)],
                                                    startPoint: .top,
                                                    endPoint: .bottom
                                                )
                                                .frame(height: 54)
                                                .overlay(alignment: .bottomLeading) {
                                                    Text(game.title)
                                                        .font(.system(size: 13, weight: .bold))
                                                        .foregroundStyle(.white)
                                                        .shadow(color: .black.opacity(0.9), radius: 3, x: 0, y: 1)
                                                        .lineLimit(2)
                                                        .multilineTextAlignment(.leading)
                                                        .padding(.horizontal, 8)
                                                        .padding(.bottom, 7)
                                                }
                                            }
                                            .overlay(alignment: .topTrailing) {
                                                if game.installed {
                                                    Text("Installed")
                                                        .font(.system(size: 9, weight: .bold))
                                                        .foregroundStyle(.white)
                                                        .padding(.horizontal, 6)
                                                        .padding(.vertical, 2)
                                                        .background(Capsule().fill(.green.opacity(0.9)))
                                                        .shadow(color: .black.opacity(0.45), radius: 2, x: 0, y: 1)
                                                        .padding(6)
                                                }
                                            }
                                            .clipped()
                                            .clipShape(RoundedRectangle(cornerRadius: 10))
                                            .overlay(
                                                RoundedRectangle(cornerRadius: 10)
                                                    .strokeBorder(vm.selectedGame?.id == game.id ? Color.accentColor : Color.white.opacity(0.10), lineWidth: vm.selectedGame?.id == game.id ? 2 : 1)
                                            )
                                    }
                                    .buttonStyle(.plain)
                                }
                            }
                            .padding(10)
                        }
                    case .grid:
                        ScrollView {
                            LazyVGrid(
                                columns: [GridItem(.adaptive(minimum: vm.thumbSize, maximum: vm.thumbSize + 36), spacing: 16)],
                                spacing: 16
                            ) {
                                ForEach(vm.filteredGames) { game in
                                    Button { vm.selectedGame = game } label: {
                                        VStack(alignment: .leading, spacing: 6) {
                                            Color.clear
                                                .aspectRatio(16.0 / 9.0, contentMode: .fit)
                                                .overlay(
                                                    CachedCoverImage(urlString: game.cover_url, contentMode: .fill)
                                                )
                                                .clipped()
                                                .clipShape(RoundedRectangle(cornerRadius: 8))
                                            Text(game.title).font(.headline).lineLimit(1)
                                            let metaParts = [
                                                game.category,
                                                game.playtime_text.isEmpty ? "" : game.playtime_text,
                                                game.rating > 0 ? String(repeating: "â˜…", count: game.rating) : "",
                                            ].filter { !$0.isEmpty }
                                            Text(metaParts.isEmpty ? "GOG Library" : metaParts.joined(separator: " â€¢ "))
                                                .font(.caption)
                                                .foregroundStyle(.secondary)
                                                .lineLimit(1)
                                            HStack(spacing: 5) {
                                                if game.installed {
                                                    Text("Installed")
                                                        .font(.caption2.bold())
                                                        .padding(.horizontal, 6).padding(.vertical, 2)
                                                        .background(Color.green.opacity(0.2))
                                                        .foregroundStyle(.green)
                                                        .clipShape(Capsule())
                                                }
                                                if game.works_on_mac {
                                                    Text("macOS")
                                                        .font(.caption2)
                                                        .padding(.horizontal, 6).padding(.vertical, 2)
                                                        .background(Color.secondary.opacity(0.15))
                                                        .clipShape(Capsule())
                                                }
                                                ForEach(game.tags.prefix(2), id: \.self) { t in
                                                    Text(t)
                                                        .font(.caption2)
                                                        .padding(.horizontal, 6).padding(.vertical, 2)
                                                        .background(Color.accentColor.opacity(0.16))
                                                        .foregroundStyle(Color.accentColor)
                                                        .clipShape(Capsule())
                                                }
                                                Spacer(minLength: 0)
                                                if game.installed {
                                                    Button { vm.launch(game) } label: {
                                                        Image(systemName: "play.circle.fill")
                                                            .font(.title3)
                                                            .foregroundStyle(Color.accentColor)
                                                    }
                                                    .buttonStyle(.plain)
                                                    .help("Play \(game.title)")
                                                }
                                            }
                                        }
                                        .padding(8)
                                        .background(Color.primary.opacity(0.04))
                                        .overlay(
                                            RoundedRectangle(cornerRadius: 10)
                                                .strokeBorder(Color.primary.opacity(0.08), lineWidth: 1)
                                        )
                                        .clipShape(RoundedRectangle(cornerRadius: 10))
                                    }
                                    .buttonStyle(.plain)
                                }
                            }
                            .padding(16)
                        }
                    case .list:
                        List(vm.filteredGames) { game in
                            HStack(spacing: 12) {
                                Color.clear
                                    .frame(width: 64, height: 36)
                                    .overlay(
                                        CachedCoverImage(urlString: game.cover_url, contentMode: .fill)
                                    )
                                    .clipped()
                                    .clipShape(RoundedRectangle(cornerRadius: 6))
                                VStack(alignment: .leading, spacing: 2) {
                                    Text(game.title).font(.headline).lineLimit(1)
                                    Text(game.category).font(.caption).foregroundStyle(.secondary)
                                }
                                Spacer()
                                if game.installed {
                                    Button("Play") { vm.launch(game) }
                                        .buttonStyle(.borderedProminent)
                                        .controlSize(.small)
                                }
                                Button("Details") { vm.selectedGame = game }
                                    .controlSize(.small)
                            }
                            .padding(.vertical, 2)
                            .contentShape(Rectangle())
                            .onTapGesture { vm.selectedGame = game }
                        }
                    case .details:
                        VStack(spacing: 0) {
                            HStack(spacing: 12) {
                                detailsHeaderButton("Title", key: "title")
                                    .frame(minWidth: 220, maxWidth: .infinity, alignment: .leading)
                                if vm.detailsColumns.contains("genre") {
                                    detailsHeaderButton("Genre", key: "genre").frame(width: 110, alignment: .leading)
                                }
                                if vm.detailsColumns.contains("platform") {
                                    detailsHeaderButton("Platform", key: "platform").frame(width: 105, alignment: .leading)
                                }
                                if vm.detailsColumns.contains("status") {
                                    detailsHeaderButton("Status", key: "status").frame(width: 95, alignment: .leading)
                                }
                                if vm.detailsColumns.contains("rating") {
                                    detailsHeaderButton("Rating", key: "rating").frame(width: 85, alignment: .leading)
                                }
                                if vm.detailsColumns.contains("playtime") {
                                    detailsHeaderButton("Playtime", key: "playtime").frame(width: 85, alignment: .leading)
                                }
                                if vm.detailsColumns.contains("tags") {
                                    detailsHeaderButton("Tags", key: "tags").frame(width: 120, alignment: .leading)
                                }
                                if vm.detailsColumns.contains("version") {
                                    detailsHeaderButton("Version", key: "version").frame(width: 85, alignment: .leading)
                                }
                                if vm.detailsColumns.contains("location") {
                                    detailsHeaderButton("Location", key: "location").frame(width: 160, alignment: .leading)
                                }
                            }
                            .padding(.horizontal, 14).padding(.vertical, 8)
                            .background(.bar)
                            Divider()
                            List(vm.sortedDetailsGames) { game in
                                HStack(spacing: 12) {
                                    Text(game.title)
                                        .font(.headline)
                                        .lineLimit(1)
                                        .frame(minWidth: 220, maxWidth: .infinity, alignment: .leading)
                                    if vm.detailsColumns.contains("genre") {
                                        Text(game.category.isEmpty ? "-" : game.category).lineLimit(1).frame(width: 110, alignment: .leading)
                                    }
                                    if vm.detailsColumns.contains("platform") {
                                        Text(game.platformText).lineLimit(1).frame(width: 105, alignment: .leading)
                                    }
                                    if vm.detailsColumns.contains("status") {
                                        Text(game.statusText).lineLimit(1).frame(width: 95, alignment: .leading)
                                    }
                                    if vm.detailsColumns.contains("rating") {
                                        Text(game.ratingText).lineLimit(1).frame(width: 85, alignment: .leading)
                                    }
                                    if vm.detailsColumns.contains("playtime") {
                                        Text(game.playtime_text.isEmpty ? "-" : game.playtime_text).foregroundStyle(.secondary).lineLimit(1).frame(width: 85, alignment: .leading)
                                    }
                                    if vm.detailsColumns.contains("tags") {
                                        Text(game.tagsText).lineLimit(1).frame(width: 120, alignment: .leading)
                                    }
                                    if vm.detailsColumns.contains("version") {
                                        Text(game.version.isEmpty ? "-" : game.version).foregroundStyle(.secondary).lineLimit(1).frame(width: 85, alignment: .leading)
                                    }
                                    if vm.detailsColumns.contains("location") {
                                        Text(game.install_dir.isEmpty ? "-" : game.install_dir).foregroundStyle(.secondary).lineLimit(1).frame(width: 160, alignment: .leading)
                                    }
                                }
                                .padding(.vertical, 2)
                                .contentShape(Rectangle())
                                .onTapGesture { vm.selectedGame = game }
                            }
                        }
                    }
                }
            }
            .searchable(text: $vm.searchText, prompt: "Search games or tagsâ€¦")
            }
        }
        .toolbar {
            ToolbarItem(placement: .principal) {
                Picker("View", selection: $vm.viewMode) {
                    ForEach(ViewMode.allCases, id: \.self) { Text($0.rawValue).tag($0) }
                }
                .pickerStyle(.segmented)
                .frame(width: 245)
            }

            ToolbarItemGroup(placement: .primaryAction) {
                Button { vm.showDownloadsSheet = true } label: {
                    let active = vm.downloads.filter { !$0.isDone }.count
                    Label(active > 0 ? "Downloads (\(active))" : "Downloads", systemImage: "arrow.down.circle")
                }
                .help("Downloads Manager")

                Button { vm.load(sync: true) } label: {
                    Label("Sync GOG", systemImage: "arrow.triangle.2.circlepath")
                }
                .keyboardShortcut("r", modifiers: .command)
                .help("Sync GOG Library (âŒ˜R)")

                Menu {
                    if vm.signedIn {
                        Section("Signed in as \(vm.username.isEmpty ? "GOG User" : vm.username)") {
                            if vm.accounts.count > 1 {
                                Menu("Switch Account") {
                                    ForEach(vm.accounts) { acc in
                                        Button(acc.active ? "âœ“ \(acc.username)" : acc.username) {
                                            if !acc.active { vm.switchAccount(acc.user_id) }
                                        }
                                    }
                                }
                            }
                            Button("Add Another GOG Accountâ€¦") { vm.showLoginSheet = true }
                            Button("Sign Out", role: .destructive) { vm.signOut() }
                        }
                        Divider()
                        Button("Bulk Offline Backupâ€¦") {
                            vm.showBulkBackupSheet = true
                            vm.scanBulkInstallers()
                        }
                    } else {
                        Button("Sign In to GOGâ€¦") { vm.showLoginSheet = true }
                    }
                    Divider()
                    Button("Preferencesâ€¦") { vm.showPrefsSheet = true }
                        .keyboardShortcut(",", modifiers: .command)
                    Button("Check for Updates") { vm.checkForUpdate(silent: false) }
                } label: {
                    Label("Menu", systemImage: "ellipsis.circle")
                }
                .help("Account, Backup & Preferences")
            }
        }
        if let chatFriend = vm.activeChatFriend {
            Rectangle()
                .fill(Color.secondary.opacity(0.25))
                .frame(width: 4)
                .gesture(
                    DragGesture(minimumDistance: 1)
                        .onChanged { value in
                            let next = vm.chatPanelWidth - value.translation.width
                            vm.chatPanelWidth = min(520, max(240, next))
                        }
                )
            VStack(spacing: 0) {
                HStack {
                    VStack(alignment: .leading, spacing: 1) {
                        Text(chatFriend.username).font(.headline).lineLimit(1)
                        Text(!chatFriend.game_title.isEmpty ? "Playing \(chatFriend.game_title)" : chatFriend.status.capitalized)
                            .font(.caption).foregroundStyle(.secondary).lineLimit(1)
                    }
                    Spacer()
                    Button { vm.openChat(with: chatFriend) } label: {
                        Image(systemName: "arrow.clockwise")
                    }
                    .buttonStyle(.plain)
                    Menu {
                        if let g = vm.selectedGame, g.product_id > 0 {
                            Button("Invite to \(g.title)") { vm.sendGameInvite(to: chatFriend, game: g) }
                        }
                        Button("Block User", role: .destructive) { vm.blockUser(chatFriend) }
                    } label: {
                        Image(systemName: "ellipsis.circle")
                    }
                    .menuStyle(.borderlessButton)
                    .fixedSize()
                    Button { vm.activeChatFriend = nil } label: {
                        Image(systemName: "xmark")
                    }
                    .buttonStyle(.plain)
                }
                .padding(12)
                Divider()
                ScrollView {
                    VStack(alignment: .leading, spacing: 8) {
                        if vm.chatMessages.isEmpty {
                            VStack(spacing: 8) {
                                Image(systemName: "bubble.left.and.bubble.right")
                                    .font(.title2)
                                    .foregroundStyle(.secondary)
                                Text("No messages yet. Say hello!")
                                    .font(.caption)
                                    .foregroundStyle(.secondary)
                            }
                            .frame(maxWidth: .infinity)
                            .padding(.top, 40)
                        } else {
                            ForEach(vm.chatMessages) { m in
                                VStack(alignment: m.is_mine ? .trailing : .leading, spacing: 2) {
                                    Text(m.sender_name).font(.caption2).foregroundStyle(.secondary)
                                    Text(m.body)
                                        .font(.callout)
                                        .padding(.horizontal, 10)
                                        .padding(.vertical, 6)
                                        .background(
                                            RoundedRectangle(cornerRadius: 12)
                                                .fill(m.is_mine ? Color.accentColor.opacity(0.22) : Color.secondary.opacity(0.14))
                                        )
                                }
                                .frame(maxWidth: .infinity, alignment: m.is_mine ? .trailing : .leading)
                            }
                        }
                    }
                    .padding(12)
                }
                Divider()
                HStack(spacing: 6) {
                    TextField("Message \(chatFriend.username)â€¦", text: $vm.chatDraft)
                        .textFieldStyle(.roundedBorder)
                        .onSubmit { vm.sendChat() }
                    Button("Send") { vm.sendChat() }.buttonStyle(.borderedProminent)
                }
                .padding(10)
            }
            .frame(width: vm.chatPanelWidth)
        }
        }
    }

    @ViewBuilder
    private func detailsHeaderButton(_ title: String, key: String) -> some View {
        Button {
            if vm.detailsSortKey == key {
                vm.detailsSortAscending.toggle()
            } else {
                vm.detailsSortKey = key
                vm.detailsSortAscending = true
            }
        } label: {
            HStack(spacing: 4) {
                Text(title).font(.caption.weight(.semibold)).foregroundStyle(.secondary)
                if vm.detailsSortKey == key {
                    Image(systemName: vm.detailsSortAscending ? "chevron.up" : "chevron.down")
                        .font(.caption2)
                        .foregroundStyle(.secondary)
                }
            }
        }
        .buttonStyle(.plain)
    }
}

@main
@MainActor
struct NebulaApp: App {
    init() {
        if let argument = CommandLine.arguments.first(where: { $0.hasPrefix("--capture-game-detail=") }) {
            do {
                try captureGameDetailPreview(String(argument.dropFirst("--capture-game-detail=".count)))
                exit(0)
            } catch {
                FileHandle.standardError.write(Data("Game detail capture failed: \(error)\n".utf8))
                exit(1)
            }
        }
    }

    var body: some Scene {
        WindowGroup {
            ContentView()
                .frame(minWidth: 900, minHeight: 600)
        }
        .defaultSize(width: 1140, height: 740)
    }
}
