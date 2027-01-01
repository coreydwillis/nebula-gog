import AppKit
import SwiftUI

/// Renders the actual SwiftUI page with fixture data and no GOG requests or state writes.
@MainActor
func captureGameDetailPreview(_ folder: String) throws {
    let gate = DownloadAttemptGate()
    let first = gate.begin()
    guard let stopped = gate.stop(), !gate.claim(first), !gate.isActive(first) else {
        throw NSError(domain: "NebulaDownloadAttempt", code: 1)
    }
    let second = gate.begin()
    guard !gate.isCurrent(stopped), !gate.claim(first), gate.isActive(second),
          gate.claim(second), !gate.claim(second), gate.stop() == nil else {
        throw NSError(domain: "NebulaDownloadAttempt", code: 2)
    }
    guard safeDownloadFilename("folder%2Fsetup.exe", fallback: "fallback.bin") == "setup.exe",
          ["CON.txt", "LPT¹.zip", "game.exe:stream", "bad%00name", "..", "file."].allSatisfy({
              safeDownloadFilename($0, fallback: "fallback.bin") == "fallback.bin"
          }) else {
        throw NSError(domain: "NebulaDownloadFilename", code: 1)
    }
    func decode<T: Decodable>(_ data: [String: Any], as type: T.Type) throws -> T {
        try JSONDecoder().decode(type, from: JSONSerialization.data(withJSONObject: data))
    }
    guard let fixture = try JSONSerialization.jsonObject(with: Data(UiCatalog.detailPreviewJSON.utf8)) as? [String: Any],
          let gameData = fixture["game"] as? [String: Any],
          let details = fixture["details"] as? [String: Any],
          let dlcs = fixture["dlcs"] as? [String: Any] else {
        throw NSError(domain: "NebulaDetailPreview", code: 3)
    }
    let game = try decode(gameData, as: GameItem.self)
    let vm = NebulaViewModel()
    vm.detailPayload = try decode(details, as: GameDetailsPayload.self)
    vm.dlcPayload = try decode(dlcs, as: GameDlcsPayload.self)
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
