import AppKit
import SwiftUI

struct DownloadsSheetView: View {
    @ObservedObject var vm: NebulaViewModel

    private var activeDownloads: [NebulaViewModel.ResumableDownloadEntry] {
        vm.downloads.filter { !$0.isDone }
    }

    private var finishedDownloads: [NebulaViewModel.ResumableDownloadEntry] {
        vm.downloads.filter { $0.isDone }
    }

    private var totalSpeedBytes: Double {
        activeDownloads.filter { !$0.isPaused }.reduce(0.0) { $0 + $1.speedBytesPerSec }
    }

    private var headerSubtitle: String {
        if activeDownloads.isEmpty && finishedDownloads.isEmpty {
            return "No active or recent transfers"
        }
        if activeDownloads.isEmpty {
            let n = finishedDownloads.count
            return "\(n) finished \(n == 1 ? "transfer" : "transfers")"
        }
        let running = activeDownloads.filter { !$0.isPaused }.count
        let paused = activeDownloads.count - running
        var parts: [String] = []
        if running > 0 { parts.append("\(running) downloading") }
        if paused > 0 { parts.append("\(paused) paused") }
        if totalSpeedBytes > 1024 {
            parts.append("\(ByteCountFormatter.string(fromByteCount: Int64(totalSpeedBytes), countStyle: .file))/s")
        }
        return parts.joined(separator: " · ")
    }

    var body: some View {
        VStack(spacing: 0) {
            // Header Bar
            HStack(spacing: 12) {
                Image(systemName: "arrow.down.circle.fill")
                    .font(.system(size: 24))
                    .foregroundStyle(.tint)
                VStack(alignment: .leading, spacing: 2) {
                    Text("Downloads")
                        .font(.title3.weight(.semibold))
                    Text(headerSubtitle)
                        .font(.caption)
                        .foregroundStyle(.secondary)
                        .monospacedDigit()
                }
                Spacer()
                if !activeDownloads.isEmpty {
                    let anyRunning = activeDownloads.contains { !$0.isPaused }
                    Button {
                        if anyRunning { vm.pauseAllDownloads() } else { vm.resumeAllDownloads() }
                    } label: {
                        Label(anyRunning ? "Pause All" : "Resume All", systemImage: anyRunning ? "pause.fill" : "play.fill")
                    }
                    .controlSize(.small)
                }
                Button("Clear Finished") {
                    vm.downloads.removeAll { $0.isDone }
                }
                .controlSize(.small)
                .disabled(finishedDownloads.isEmpty)

                Button("Done") {
                    vm.showDownloadsSheet = false
                }
                .buttonStyle(.borderedProminent)
                .controlSize(.regular)
                .keyboardShortcut(.cancelAction)
            }
            .padding(.horizontal, 20)
            .padding(.vertical, 14)

            Divider()

            // Main Body
            if vm.downloads.isEmpty {
                VStack(spacing: 16) {
                    Spacer()
                    ContentUnavailableView {
                        Label("No Downloads Yet", systemImage: "arrow.down.circle")
                    } description: {
                        Text("Game installers, multi-part .bin files, DLCs, and bonus extras you download from your GOG library appear here.")
                    } actions: {
                        HStack(spacing: 10) {
                            Button {
                                vm.openDownloadsFolder()
                            } label: {
                                Label("Open Downloads Folder", systemImage: "folder")
                            }
                            Button {
                                vm.showDownloadsSheet = false
                                vm.showBulkBackupSheet = true
                                if vm.bulkItems.isEmpty { vm.scanBulkInstallers() }
                            } label: {
                                Label("Bulk Offline Backup…", systemImage: "externaldrive.badge.plus")
                            }
                            .buttonStyle(.borderedProminent)
                        }
                    }
                    Spacer()
                }
                .padding(24)
            } else {
                ScrollView {
                    LazyVStack(alignment: .leading, spacing: 16) {
                        if !activeDownloads.isEmpty {
                            VStack(alignment: .leading, spacing: 8) {
                                Text("ACTIVE")
                                    .font(.caption.weight(.semibold))
                                    .foregroundStyle(.secondary)
                                    .padding(.horizontal, 4)
                                ForEach(activeDownloads) { entry in
                                    DownloadRowCard(entry: entry, vm: vm)
                                }
                            }
                        }
                        if !finishedDownloads.isEmpty {
                            VStack(alignment: .leading, spacing: 8) {
                                Text("COMPLETED & HISTORY")
                                    .font(.caption.weight(.semibold))
                                    .foregroundStyle(.secondary)
                                    .padding(.horizontal, 4)
                                ForEach(finishedDownloads) { entry in
                                    DownloadRowCard(entry: entry, vm: vm)
                                }
                            }
                        }
                    }
                    .padding(18)
                }
            }

            Divider()

            // Footer Bar
            HStack(spacing: 10) {
                Button {
                    vm.openDownloadsFolder()
                } label: {
                    Label("Open Downloads Folder", systemImage: "folder")
                        .font(.caption)
                }
                .buttonStyle(.borderless)
                .foregroundStyle(.secondary)

                Spacer()

                Button {
                    vm.showDownloadsSheet = false
                    vm.showBulkBackupSheet = true
                    if vm.bulkItems.isEmpty { vm.scanBulkInstallers() }
                } label: {
                    Label("Bulk Backup…", systemImage: "externaldrive")
                        .font(.caption)
                }
                .controlSize(.small)
            }
            .padding(.horizontal, 20)
            .padding(.vertical, 10)
            .background(.bar)
        }
        .frame(minWidth: 580, idealWidth: 640, minHeight: 420, idealHeight: 500)
    }
}

private struct DownloadRowCard: View {
    @ObservedObject var entry: NebulaViewModel.ResumableDownloadEntry
    @ObservedObject var vm: NebulaViewModel

    private var iconName: String {
        if entry.isDone {
            if entry.didFail { return "exclamationmark.triangle.fill" }
            if entry.status == "Cancelled" { return "xmark.circle.fill" }
            return "checkmark.circle.fill"
        }
        return entry.isPaused ? "pause.circle.fill" : "arrow.down.circle.fill"
    }

    private var iconColor: Color {
        if entry.isDone {
            if entry.didFail { return .red }
            if entry.status == "Cancelled" { return .secondary }
            return .green
        }
        return entry.isPaused ? .orange : .accentColor
    }

    private var detailLine: String {
        if !entry.isDone {
            var parts: [String] = []
            if entry.totalBytes > 0 {
                let doneStr = ByteCountFormatter.string(fromByteCount: entry.bytesDownloaded, countStyle: .file)
                let totStr = ByteCountFormatter.string(fromByteCount: entry.totalBytes, countStyle: .file)
                parts.append("\(doneStr) of \(totStr)")
            } else {
                parts.append(entry.status)
            }
            if !entry.isPaused && entry.speedBytesPerSec > 1024 {
                let spd = ByteCountFormatter.string(fromByteCount: Int64(entry.speedBytesPerSec), countStyle: .file)
                parts.append("\(spd)/s")
                if entry.totalBytes > entry.bytesDownloaded {
                    let remSec = Double(entry.totalBytes - entry.bytesDownloaded) / entry.speedBytesPerSec
                    if remSec.isFinite && remSec > 0 && remSec < 86400 * 7 {
                        parts.append(Self.formatEta(remSec))
                    }
                }
            } else if entry.isPaused {
                parts.append("Paused")
            }
            return parts.joined(separator: " · ")
        }
        if !entry.didFail, let saved = entry.savedFileURL {
            if entry.totalBytes > 0 {
                let totStr = ByteCountFormatter.string(fromByteCount: entry.totalBytes, countStyle: .file)
                return "\(saved.lastPathComponent) · \(totStr)"
            }
            return saved.lastPathComponent
        }
        return entry.status
    }

    private static func formatEta(_ seconds: Double) -> String {
        let s = Int(seconds.rounded())
        if s < 60 { return "\(s)s left" }
        let m = s / 60
        let remS = s % 60
        if m < 60 { return "\(m)m \(remS)s left" }
        let h = m / 60
        let remM = m % 60
        return "\(h)h \(remM)m left"
    }

    var body: some View {
        HStack(spacing: 12) {
            ZStack {
                RoundedRectangle(cornerRadius: 8, style: .continuous)
                    .fill(iconColor.opacity(0.14))
                    .frame(width: 36, height: 36)
                Image(systemName: iconName)
                    .font(.system(size: 16, weight: .semibold))
                    .foregroundStyle(iconColor)
            }

            VStack(alignment: .leading, spacing: 5) {
                HStack(alignment: .firstTextBaseline, spacing: 8) {
                    Text(entry.title)
                        .font(.headline)
                        .lineLimit(1)
                    Spacer(minLength: 4)
                    if !entry.isDone {
                        Text("\(Int((entry.progress * 100).rounded()))%")
                            .font(.caption.weight(.semibold))
                            .foregroundStyle(.secondary)
                            .monospacedDigit()
                    }
                }

                if !entry.isDone {
                    ProgressView(value: min(max(entry.progress, 0.0), 1.0))
                        .progressViewStyle(.linear)
                        .tint(entry.isPaused ? .orange : .accentColor)
                }

                Text(detailLine)
                    .font(.caption)
                    .foregroundStyle(entry.didFail ? .red : .secondary)
                    .lineLimit(1)
                    .monospacedDigit()
            }

            HStack(spacing: 6) {
                if !entry.isDone {
                    Button {
                        if entry.isPaused {
                            vm.resumeDownload(entry)
                        } else {
                            vm.pauseDownload(entry)
                        }
                    } label: {
                        Image(systemName: entry.isPaused ? "play.fill" : "pause.fill")
                    }
                    .buttonStyle(.bordered)
                    .controlSize(.small)
                    .disabled(entry.url == nil)
                    .help(entry.isPaused ? "Resume Download" : "Pause Download")

                    Button {
                        vm.cancelDownload(entry)
                    } label: {
                        Image(systemName: "xmark")
                    }
                    .buttonStyle(.bordered)
                    .controlSize(.small)
                    .help("Cancel Download")
                } else if !entry.didFail && entry.savedFileURL != nil {
                    Button("Open") {
                        vm.openDownloadedEntry(entry)
                    }
                    .buttonStyle(.bordered)
                    .controlSize(.small)
                    .help("Open or Install Downloaded File")

                    Button {
                        vm.revealDownloadedEntry(entry)
                    } label: {
                        Image(systemName: "magnifyingglass")
                    }
                    .buttonStyle(.bordered)
                    .controlSize(.small)
                    .help("Reveal in Finder")
                } else {
                    if entry.url != nil {
                        Button {
                            vm.retryDownload(entry)
                        } label: {
                            Label("Retry", systemImage: "arrow.clockwise")
                        }
                        .buttonStyle(.bordered)
                        .controlSize(.small)
                    }
                    Button {
                        vm.downloads.removeAll { $0.id == entry.id }
                    } label: {
                        Image(systemName: "trash")
                    }
                    .buttonStyle(.bordered)
                    .controlSize(.small)
                    .help("Remove from List")
                }
            }
        }
        .padding(12)
        .background(
            RoundedRectangle(cornerRadius: 10, style: .continuous)
                .fill(Color(nsColor: .controlBackgroundColor))
        )
        .overlay(
            RoundedRectangle(cornerRadius: 10, style: .continuous)
                .strokeBorder(Color.primary.opacity(0.08), lineWidth: 1)
        )
    }
}
