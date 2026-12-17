import Foundation

struct GameItem: Identifiable, Decodable, Hashable {
    var id: String { key }
    let key: String
    let title: String
    let product_id: Int
    let version: String
    let category: String
    let works_on_linux: Bool
    let works_on_windows: Bool
    let installed: Bool
    let install_dir: String
    let cover_url: String
    let tags: [String]
    let rating: Int
    let hidden: Bool
    let playtime_text: String
}

struct SavedViewItem: Identifiable, Decodable, Hashable {
    let id: String
    let name: String
    let base_filter: String
    let tags: [String]
    let view_mode: String
    let sort_by: String
}

struct LibraryPayload: Decodable {
    let games: [GameItem]
    let known_tags: [String]
    let saved_views: [SavedViewItem]
}

struct AuthStatusPayload: Decodable {
    let signed_in: Bool
    let username: String
}

struct LoginUrlPayload: Decodable {
    let url: String
}

private struct BridgeEnvelope<T: Decodable>: Decodable {
    let ok: Bool
    let data: T?
    let error: String?
}

/// Calls the shared Python `nebula_app.core.cli_bridge` so macOS reuses 100% of
/// Nebula's GOG OAuth2, Cloud Saves, Achievements, Tags, and Library logic.
final class NebulaBridge {
    static let shared = NebulaBridge()

    private var corePythonPath: String {
        if let res = Bundle.main.resourcePath {
            let bundled = (res as NSString).appendingPathComponent("core")
            if FileManager.default.fileExists(atPath: bundled) {
                return bundled
            }
        }
        // Development fallback relative to platforms/macos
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
        proc.environment = env

        let pipe = Pipe()
        proc.standardOutput = pipe
        proc.standardError = pipe
        try proc.run()
        proc.waitUntilExit()

        let data = pipe.fileHandleForReading.readDataToEndOfFile()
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
