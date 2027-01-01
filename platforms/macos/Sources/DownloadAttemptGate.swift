import Foundation

/// Serializes cancellation and completion across URLSession and the UI thread.
final class DownloadAttemptGate {
    private let lock = NSLock()
    private var generation: UInt64 = 0
    private enum State { case active, stopped, finished }
    private var state = State.active

    func begin() -> UInt64 {
        lock.lock()
        defer { lock.unlock() }
        generation &+= 1
        state = .active
        return generation
    }

    func stop() -> UInt64? {
        lock.lock()
        defer { lock.unlock() }
        guard state != .finished else { return nil }
        generation &+= 1
        state = .stopped
        return generation
    }

    func claim(_ attempt: UInt64) -> Bool {
        lock.lock()
        defer { lock.unlock() }
        guard generation == attempt, state == .active else { return false }
        state = .finished
        return true
    }

    func isActive(_ attempt: UInt64) -> Bool {
        lock.lock()
        defer { lock.unlock() }
        return generation == attempt && state == .active
    }

    func isCurrent(_ attempt: UInt64) -> Bool {
        lock.lock()
        defer { lock.unlock() }
        return generation == attempt
    }
}
