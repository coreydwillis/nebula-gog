import AppKit
import CryptoKit
import SwiftUI

/// High-concurrency in-memory + disk-cached image loader for GOG cover art & screenshots.
/// Avoids SwiftUI AsyncImage's tiny default URLCache and per-scroll cancellation/re-downloads.
final class CoverImageCache {
    static let shared = CoverImageCache()

    private let memory = NSCache<NSString, NSImage>()
    private let diskDir: URL
    private let session: URLSession
    private let lock = NSLock()
    private var inFlight: [String: [(NSImage?) -> Void]] = [:]

    private init() {
        memory.countLimit = 500
        let caches = FileManager.default.urls(for: .cachesDirectory, in: .userDomainMask).first
            ?? FileManager.default.temporaryDirectory
        diskDir = caches.appendingPathComponent("Nebula/covers", isDirectory: true)
        try? FileManager.default.createDirectory(at: diskDir, withIntermediateDirectories: true)

        let cfg = URLSessionConfiguration.default
        cfg.httpMaximumConnectionsPerHost = 16
        cfg.timeoutIntervalForRequest = 12
        cfg.urlCache = nil
        session = URLSession(configuration: cfg)
    }

    func memoryImage(for urlString: String) -> NSImage? {
        memory.object(forKey: urlString as NSString)
    }

    private func diskPath(for urlString: String) -> URL {
        let digest = SHA256.hash(data: Data(urlString.utf8))
        let hex = digest.map { String(format: "%02x", $0) }.joined()
        return diskDir.appendingPathComponent("\(hex).img")
    }

    func load(_ urlString: String, completion: @escaping (NSImage?) -> Void) {
        guard !urlString.isEmpty, let url = URL(string: urlString) else {
            completion(nil)
            return
        }
        if let hit = memory.object(forKey: urlString as NSString) {
            completion(hit)
            return
        }

        lock.lock()
        if inFlight[urlString] != nil {
            inFlight[urlString]?.append(completion)
            lock.unlock()
            return
        }
        inFlight[urlString] = [completion]
        lock.unlock()

        let file = diskPath(for: urlString)
        DispatchQueue.global(qos: .userInitiated).async {
            if let data = try? Data(contentsOf: file), let img = NSImage(data: data) {
                self.memory.setObject(img, forKey: urlString as NSString)
                self.finish(urlString, image: img)
                return
            }

            self.session.dataTask(with: url) { data, _, _ in
                var loaded: NSImage? = nil
                if let data, let img = NSImage(data: data) {
                    try? data.write(to: file, options: .atomic)
                    self.memory.setObject(img, forKey: urlString as NSString)
                    loaded = img
                }
                self.finish(urlString, image: loaded)
            }.resume()
        }
    }

    private func finish(_ urlString: String, image: NSImage?) {
        lock.lock()
        let callbacks = inFlight.removeValue(forKey: urlString) ?? []
        lock.unlock()
        DispatchQueue.main.async {
            for cb in callbacks {
                cb(image)
            }
        }
    }
}

struct CachedCoverImage: View {
    let urlString: String
    var contentMode: ContentMode = .fill

    @State private var image: NSImage? = nil

    var body: some View {
        Group {
            if let img = image ?? CoverImageCache.shared.memoryImage(for: urlString) {
                Image(nsImage: img)
                    .resizable()
                    .aspectRatio(contentMode: contentMode)
            } else {
                Rectangle()
                    .fill(Color.secondary.opacity(0.14))
                    .onAppear {
                        CoverImageCache.shared.load(urlString) { loaded in
                            if let loaded {
                                self.image = loaded
                            }
                        }
                    }
            }
        }
        .onChange(of: urlString) { _, newURL in
            if let cached = CoverImageCache.shared.memoryImage(for: newURL) {
                image = cached
            } else {
                image = nil
                CoverImageCache.shared.load(newURL) { loaded in
                    if urlString == newURL {
                        self.image = loaded
                    }
                }
            }
        }
    }
}
