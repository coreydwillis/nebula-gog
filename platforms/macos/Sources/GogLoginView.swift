import SwiftUI
import WebKit

/// Embedded GOG sign-in, matching the Linux WebKit login dialog.
/// The login URL and success prefix both come from the shared Python core
/// (`cli_bridge login-url`), so the OAuth flow is identical on every platform.
struct GogLoginWebView: NSViewRepresentable {
    let loginURL: URL
    let successPrefix: String
    let onRedirect: (String) -> Void

    func makeCoordinator() -> Coordinator {
        Coordinator(successPrefix: successPrefix, onRedirect: onRedirect)
    }

    func makeNSView(context: Context) -> WKWebView {
        let config = WKWebViewConfiguration()
        // Fresh, non-persistent session so a previous GOG web login never leaks in.
        config.websiteDataStore = .nonPersistent()
        let view = WKWebView(frame: .zero, configuration: config)
        view.navigationDelegate = context.coordinator
        view.load(URLRequest(url: loginURL))
        return view
    }

    func updateNSView(_ nsView: WKWebView, context: Context) {}

    final class Coordinator: NSObject, WKNavigationDelegate {
        let successPrefix: String
        let onRedirect: (String) -> Void
        private var handled = false

        init(successPrefix: String, onRedirect: @escaping (String) -> Void) {
            self.successPrefix = successPrefix
            self.onRedirect = onRedirect
        }

        func webView(
            _ webView: WKWebView,
            decidePolicyFor navigationAction: WKNavigationAction,
            decisionHandler: @escaping (WKNavigationActionPolicy) -> Void
        ) {
            let url = navigationAction.request.url?.absoluteString ?? ""
            if !handled, url.hasPrefix(successPrefix) {
                handled = true
                decisionHandler(.cancel)
                onRedirect(url)
                return
            }
            decisionHandler(.allow)
        }
    }
}

struct GogLoginSheet: View {
    @ObservedObject var vm: NebulaViewModel
    @State private var useBrowserFallback = false

    var body: some View {
        VStack(spacing: 0) {
            HStack {
                Text("Sign In to GOG").font(.headline)
                Spacer()
                Button("Cancel") { vm.showLoginSheet = false }
            }
            .padding(12)
            Divider()

            if vm.isExchangingCode {
                VStack(spacing: 12) {
                    ProgressView()
                    Text("Signing in to GOG…").foregroundStyle(.secondary)
                }
                .frame(maxWidth: .infinity, maxHeight: .infinity)
            } else if !useBrowserFallback, let url = vm.loginURL {
                GogLoginWebView(loginURL: url, successPrefix: vm.loginSuccessPrefix) { redirect in
                    vm.completeLogin(redirect: redirect)
                }
                Divider()
                HStack {
                    if !vm.statusMessage.isEmpty {
                        Text(vm.statusMessage).font(.caption).foregroundStyle(.red)
                    } else {
                        Text("Having trouble? Sign in using your web browser instead.")
                            .font(.caption).foregroundStyle(.secondary)
                    }
                    Spacer()
                    Button("Use Browser") { useBrowserFallback = true }
                        .buttonStyle(.borderless)
                }
                .padding(10)
            } else {
                browserFallback
            }
        }
        .frame(width: 520, height: 640)
        .onAppear { vm.prepareLogin() }
    }

    private var browserFallback: some View {
        VStack(alignment: .leading, spacing: 14) {
            Text("After signing in, your browser lands on a page starting with embed.gog.com/on_login_success. Copy that full address and paste it below.")
                .font(.callout).foregroundStyle(.secondary)
            Button {
                if let url = vm.loginURL { NSWorkspace.shared.open(url) }
            } label: {
                Label("Open GOG Sign-In in Browser", systemImage: "safari")
            }
            .buttonStyle(.borderedProminent)
            TextField("Paste redirect URL here…", text: $vm.loginRedirectInput)
                .textFieldStyle(.roundedBorder)
            if !vm.statusMessage.isEmpty {
                Text(vm.statusMessage).font(.caption).foregroundStyle(.red)
            }
            HStack {
                Button("Back") { useBrowserFallback = false }
                Spacer()
                Button("Complete Sign-In") { vm.completeLogin(redirect: vm.loginRedirectInput) }
                    .buttonStyle(.borderedProminent)
                    .disabled(vm.loginRedirectInput.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
            }
            Spacer()
        }
        .padding(20)
    }
}
