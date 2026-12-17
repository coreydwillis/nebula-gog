import AppKit
import SwiftUI

enum SidebarSection: Hashable {
    case all
    case installed
    case hidden
    case savedView(SavedViewItem)
}

enum ViewMode: String, CaseIterable {
    case grid = "Grid"
    case list = "List"
    case details = "Details"
}

@MainActor
final class NebulaViewModel: ObservableObject {
    @Published var games: [GameItem] = []
    @Published var savedViews: [SavedViewItem] = []
    @Published var signedIn = false
    @Published var username = ""
    @Published var selectedSection: SidebarSection = .all
    @Published var selectedGame: GameItem?
    @Published var viewMode: ViewMode = .grid
    @Published var searchText = ""
    @Published var statusMessage = ""
    @Published var showLoginSheet = false
    @Published var loginRedirectInput = ""
    @Published var hasLoaded = false
    @Published var dismissedOnboarding = false

    var filteredGames: [GameItem] {
        games.filter { g in
            switch selectedSection {
            case .hidden:
                if !g.hidden { return false }
            case .installed:
                if g.hidden || !g.installed { return false }
            case .all:
                if g.hidden { return false }
            case .savedView(let sv):
                if g.hidden { return false }
                if !sv.tags.isEmpty {
                    let low = Set(g.tags.map { $0.lowercased() })
                    if !sv.tags.contains(where: { low.contains($0.lowercased()) }) {
                        return false
                    }
                }
            }
            if !searchText.isEmpty {
                let hay = ([g.title, g.category] + g.tags).joined(separator: " ").lowercased()
                return hay.contains(searchText.lowercased())
            }
            return true
        }
    }

    func load(sync: Bool = false) {
        Task.detached {
            let auth = try? NebulaBridge.shared.run(["auth-status"], as: AuthStatusPayload.self)
            let lib = try? NebulaBridge.shared.run(sync ? ["library", "--sync"] : ["library"], as: LibraryPayload.self)
            await MainActor.run {
                if let auth {
                    self.signedIn = auth.signed_in
                    self.username = auth.username
                }
                if let lib {
                    self.games = lib.games
                    self.savedViews = lib.saved_views
                }
                self.hasLoaded = true
            }
        }
    }

    func openLoginBrowser() {
        if let res = try? NebulaBridge.shared.run(["login-url"], as: LoginUrlPayload.self),
           let url = URL(string: res.url) {
            NSWorkspace.shared.open(url)
        }
    }

    func completeLogin() {
        let input = loginRedirectInput.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !input.isEmpty else { return }
        Task.detached {
            do {
                _ = try NebulaBridge.shared.run(["exchange-code", input], as: [String: String].self)
                await MainActor.run {
                    self.showLoginSheet = false
                    self.loginRedirectInput = ""
                    self.load(sync: true)
                }
            } catch {
                await MainActor.run { self.statusMessage = error.localizedDescription }
            }
        }
    }

    func signOut() {
        _ = try? NebulaBridge.shared.run(["sign-out"], as: [String: Bool].self)
        load(sync: false)
    }

    func launch(_ game: GameItem) {
        guard game.installed, !game.install_dir.isEmpty else { return }
        _ = try? NebulaBridge.shared.run(["launch", game.key, game.install_dir], as: [String: Int].self)
        statusMessage = "Launching \(game.title)…"
    }

    func setRating(_ game: GameItem, rating: Int) {
        _ = try? NebulaBridge.shared.run(["set-meta", game.key, "--rating", "\(rating)"], as: [String: String].self)
        load(sync: false)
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

struct ContentView: View {
    @StateObject private var vm = NebulaViewModel()
    @State private var sortOrder = [KeyPathComparator(\GameItem.title)]

    var body: some View {
        Group {
            if !vm.hasLoaded {
                ProgressView("Loading Nebula…")
                    .frame(maxWidth: .infinity, maxHeight: .infinity)
            } else if !vm.signedIn && vm.games.isEmpty && !vm.dismissedOnboarding {
                WelcomeOnboardingView(vm: vm)
            } else {
                librarySplitView
            }
        }
        .sheet(isPresented: $vm.showLoginSheet) {
            VStack(alignment: .leading, spacing: 14) {
                Text("Sign In with GOG").font(.title2.bold())
                Text("1. Click below to sign in to GOG in your browser.\n2. Copy the full redirect URL (starting with embed.gog.com/on_login_success) and paste it here.")
                    .font(.callout)
                    .foregroundStyle(.secondary)
                Button {
                    vm.openLoginBrowser()
                } label: {
                    Label("Open GOG Sign-In in Browser", systemImage: "safari")
                }
                .buttonStyle(.borderedProminent)

                TextField("Paste redirect URL here…", text: $vm.loginRedirectInput)
                    .textFieldStyle(.roundedBorder)

                if !vm.statusMessage.isEmpty {
                    Text(vm.statusMessage)
                        .font(.caption)
                        .foregroundStyle(.red)
                }

                HStack {
                    Button("Cancel") { vm.showLoginSheet = false }
                    Spacer()
                    Button("Complete Sign-In") { vm.completeLogin() }
                        .buttonStyle(.borderedProminent)
                        .disabled(vm.loginRedirectInput.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
                }
            }
            .padding(24)
            .frame(width: 460)
        }
        .onAppear { vm.load(sync: false) }
    }

    private var librarySplitView: some View {
        NavigationSplitView {
            List(selection: $vm.selectedSection) {
                Section("Library") {
                    Label("All Games", systemImage: "square.grid.2x2").tag(SidebarSection.all)
                    Label("Installed", systemImage: "checkmark.circle").tag(SidebarSection.installed)
                    Label("Hidden", systemImage: "eye.slash").tag(SidebarSection.hidden)
                }
                if !vm.savedViews.isEmpty {
                    Section("Saved Views") {
                        ForEach(vm.savedViews) { sv in
                            Label(sv.name, systemImage: "star").tag(SidebarSection.savedView(sv))
                        }
                    }
                }
            }
            .navigationTitle("Nebula")
        } content: {
            Group {
                switch vm.viewMode {
                case .grid:
                    ScrollView {
                        LazyVGrid(columns: [GridItem(.adaptive(minimum: 150))], spacing: 14) {
                            ForEach(vm.filteredGames) { game in
                                Button { vm.selectedGame = game } label: {
                                    VStack(alignment: .leading, spacing: 6) {
                                        AsyncImage(url: URL(string: game.cover_url)) { img in
                                            img.resizable().scaledToFill()
                                        } placeholder: {
                                            RoundedRectangle(cornerRadius: 8).fill(.quaternary)
                                        }
                                        .frame(height: 150)
                                        .clipShape(RoundedRectangle(cornerRadius: 8))
                                        Text(game.title).font(.headline).lineLimit(1)
                                        Text(game.installed ? "Installed" : game.category)
                                            .font(.caption).foregroundStyle(.secondary)
                                    }
                                }
                                .buttonStyle(.plain)
                            }
                        }
                        .padding()
                    }
                case .list:
                    List(vm.filteredGames, selection: $vm.selectedGame) { game in
                        HStack {
                            VStack(alignment: .leading) {
                                Text(game.title).font(.headline)
                                Text(game.category).font(.caption).foregroundStyle(.secondary)
                            }
                            Spacer()
                            if game.installed {
                                Button("Play") { vm.launch(game) }
                                    .buttonStyle(.borderedProminent)
                            }
                        }
                        .tag(game)
                    }
                case .details:
                    Table(vm.filteredGames.sorted(using: sortOrder), sortOrder: $sortOrder) {
                        TableColumn("Title", value: \.title)
                        TableColumn("Genre", value: \.category)
                        TableColumn("Playtime", value: \.playtime_text)
                        TableColumn("Version", value: \.version)
                    }
                }
            }
            .searchable(text: $vm.searchText, prompt: "Search games or tags…")
            .toolbar {
                Picker("View", selection: $vm.viewMode) {
                    ForEach(ViewMode.allCases, id: \.self) { Text($0.rawValue).tag($0) }
                }
                .pickerStyle(.segmented)

                Button { vm.load(sync: true) } label: {
                    Label("Sync GOG", systemImage: "arrow.triangle.2.circlepath")
                }

                if vm.signedIn {
                    Button("Sign Out (\(vm.username))") { vm.signOut() }
                } else {
                    Button("Sign In to GOG") { vm.showLoginSheet = true }
                }
            }
        } detail: {
            if let game = vm.selectedGame {
                VStack(alignment: .leading, spacing: 16) {
                    Text(game.title).font(.largeTitle.bold())
                    Text("Genre: \(game.category.isEmpty ? "—" : game.category) • Playtime: \(game.playtime_text)")
                        .foregroundStyle(.secondary)
                    if game.installed {
                        Button("Play") { vm.launch(game) }
                            .buttonStyle(.borderedProminent)
                            .controlSize(.large)
                    }
                    Spacer()
                }
                .padding(24)
                .frame(maxWidth: .infinity, alignment: .leading)
            } else {
                ContentUnavailableView("Select a Game", systemImage: "gamecontroller")
            }
        }
    }
}

@main
struct NebulaApp: App {
    var body: some Scene {
        WindowGroup {
            ContentView()
                .frame(minWidth: 760, minHeight: 520)
        }
    }
}
