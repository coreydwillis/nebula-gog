import AppKit
import SwiftUI
import WebKit

struct TrailerWebView: NSViewRepresentable {
    let url: URL

    final class Coordinator {
        var lastRequestedURL: URL?
    }

    func makeCoordinator() -> Coordinator {
        Coordinator()
    }

    private func request() -> URLRequest {
        var request = URLRequest(url: url)
        request.setValue("https://io.github.coreydwillis.nebula/", forHTTPHeaderField: "Referer")
        return request
    }

    func makeNSView(context: Context) -> WKWebView {
        let cfg = WKWebViewConfiguration()
        cfg.mediaTypesRequiringUserActionForPlayback = []
        let wv = WKWebView(frame: .zero, configuration: cfg)
        context.coordinator.lastRequestedURL = url
        wv.load(request())
        return wv
    }

    func updateNSView(_ nsView: WKWebView, context: Context) {
        if context.coordinator.lastRequestedURL != url {
            context.coordinator.lastRequestedURL = url
            nsView.load(request())
        }
    }
}

struct TrailerPlayerSheet: View {
    let gameTitle: String
    let video: StoreVideoItem
    let onDismiss: () -> Void

    var body: some View {
        VStack(spacing: 0) {
            HStack(spacing: 12) {
                Image(systemName: "play.rectangle.fill")
                    .font(.title3)
                    .foregroundStyle(.tint)
                VStack(alignment: .leading, spacing: 1) {
                    Text(gameTitle)
                        .font(.headline)
                        .lineLimit(1)
                    Text(video.title ?? "Official Trailer")
                        .font(.caption)
                        .foregroundStyle(.secondary)
                }
                Spacer()
                if let watchStr = video.watch_url ?? Optional(video.video_url),
                   let watchURL = URL(string: watchStr) {
                    Button {
                        NSWorkspace.shared.open(watchURL)
                    } label: {
                        Label("Open in Browser", systemImage: "safari")
                    }
                    .controlSize(.small)
                }
                Button("Done") {
                    onDismiss()
                }
                .buttonStyle(.borderedProminent)
                .keyboardShortcut(.cancelAction)
            }
            .padding(.horizontal, 18)
            .padding(.vertical, 12)

            Divider()

            if let embedURL = URL(string: video.video_url) {
                TrailerWebView(url: embedURL)
                    .frame(maxWidth: .infinity, maxHeight: .infinity)
            } else {
                ContentUnavailableView("Trailer Unavailable", systemImage: "video.slash")
            }
        }
        .frame(minWidth: 760, idealWidth: 880, minHeight: 480, idealHeight: 540)
    }
}
