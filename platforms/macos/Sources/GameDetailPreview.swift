import AppKit
import SwiftUI

/// Renders the actual SwiftUI page with fixture data and no GOG requests or state writes.
@MainActor
func captureGameDetailPreview(_ folder: String) throws {
    func decode<T: Decodable>(_ data: [String: Any], as type: T.Type) throws -> T {
        try JSONDecoder().decode(type, from: JSONSerialization.data(withJSONObject: data))
    }
    let game = try decode([
        "key": "preview", "title": "Test Game", "product_id": 1, "category": "Adventure",
        "works_on_mac": true, "installed": true, "install_dir": "/Games/Preview", "playtime_text": "1 hour",
    ], as: GameItem.self)
    let vm = NebulaViewModel()
    vm.detailPayload = try decode([
        "store": ["summary": "Explore the game, watch trailers and browse screenshots before managing your installation and personal settings."],
        "achievements": [["name": "First Steps", "description": "Complete the opening chapter.", "unlocked": false]],
        "stats": [["name": "Chapters completed", "value": "1"]],
        "reviews": ["average_rating": 4.5, "review_count": 12, "reviews": []] as [String: Any],
    ], as: GameDetailsPayload.self)
    vm.dlcPayload = try decode([
        "product_id": 1, "current_language": "English", "available_languages": ["English", "French"],
        "dlcs": [["title": "Adventure Pack", "installed": false, "installer_name": "", "os_name": "mac",
                  "language": "English", "size_text": "1 GB", "downlink": ""] as [String: Any]],
    ], as: GameDlcsPayload.self)
    let destination = URL(fileURLWithPath: folder, isDirectory: true)
    try FileManager.default.createDirectory(at: destination, withIntermediateDirectories: true)
    for (name, scheme) in [("light", ColorScheme.light), ("dark", ColorScheme.dark)] {
        let content = GameDetailPane(vm: vm, game: game, loadsRemoteData: false)
            .frame(width: 1040, height: 900)
            .background(Color(nsColor: .windowBackgroundColor))
            .environment(\.colorScheme, scheme)
        let renderer = ImageRenderer(content: content)
        renderer.scale = 1
        guard let image = renderer.cgImage,
              image.width == 1040, image.height == 900,
              let png = NSBitmapImageRep(cgImage: image).representation(using: .png, properties: [:]) else {
            throw NSError(domain: "NebulaDetailPreview", code: 1)
        }
        try png.write(to: destination.appendingPathComponent("macos-detail-\(name).png"))
    }
}
