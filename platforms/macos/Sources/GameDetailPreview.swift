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
    NSApplication.shared.setActivationPolicy(.accessory)
    NSApplication.shared.finishLaunching()
    let destination = URL(fileURLWithPath: folder, isDirectory: true)
    try FileManager.default.createDirectory(at: destination, withIntermediateDirectories: true)
    for (name, scheme) in [("light", ColorScheme.light), ("dark", ColorScheme.dark)] {
        let content = GameDetailPane(vm: vm, game: game, loadsRemoteData: false)
            .frame(width: 1040, height: 900)
            .background(Color(nsColor: .windowBackgroundColor))
            .environment(\.colorScheme, scheme)
        // ScrollView uses native AppKit hosting; ImageRenderer can return a blank
        // image for it. Render in a real hosting window and cache the displayed view.
        let host = NSHostingView(rootView: content)
        let window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 1040, height: 900),
                              styleMask: [.titled], backing: .buffered, defer: false)
        window.isReleasedWhenClosed = false
        window.appearance = NSAppearance(named: scheme == .dark ? .darkAqua : .aqua)
        window.contentView = host
        window.makeKeyAndOrderFront(nil)
        RunLoop.current.run(until: Date().addingTimeInterval(1))
        host.layoutSubtreeIfNeeded()
        window.displayIfNeeded()
        guard let bitmap = host.bitmapImageRepForCachingDisplay(in: host.bounds) else {
            throw NSError(domain: "NebulaDetailPreview", code: 1)
        }
        host.cacheDisplay(in: host.bounds, to: bitmap)
        var colors = Set<String>()
        for x in stride(from: 0, to: bitmap.pixelsWide, by: max(1, bitmap.pixelsWide / 32)) {
            for y in stride(from: 0, to: bitmap.pixelsHigh, by: max(1, bitmap.pixelsHigh / 32)) {
                if let color = bitmap.colorAt(x: x, y: y)?.usingColorSpace(.deviceRGB) {
                    colors.insert("\(Int(color.redComponent * 255)),\(Int(color.greenComponent * 255)),\(Int(color.blueComponent * 255))")
                }
            }
        }
        guard bitmap.pixelsWide >= 800, bitmap.pixelsHigh >= 500, colors.count > 4,
              let png = bitmap.representation(using: .png, properties: [:]) else {
            throw NSError(domain: "NebulaDetailPreview", code: 2,
                          userInfo: [NSLocalizedDescriptionKey: "Game detail capture was blank or undersized."])
        }
        try png.write(to: destination.appendingPathComponent("macos-detail-\(name).png"))
        window.close()
    }
}
