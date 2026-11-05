import Foundation

struct BurstProgress {
    enum Phase: Equatable { case waiting, capturing, stopping, finished, failed }
    enum Outcome: Equatable { case scheduleNext, completed, stopped, failed, ignore }

    let target: Int
    private(set) var saved = 0
    private(set) var phase: Phase = .waiting

    init(target: Int) {
        precondition(target > 0)
        self.target = target
    }

    mutating func beginFrame() -> Bool {
        guard phase == .waiting, saved < target else { return false }
        phase = .capturing
        return true
    }

    /// Returns true when no capture is in flight and the run can close now.
    mutating func requestStop() -> Bool {
        switch phase {
        case .waiting:
            phase = .finished
            return true
        case .capturing:
            phase = .stopping
            return false
        default:
            return false
        }
    }

    mutating func finishFrame(success: Bool) -> Outcome {
        guard phase == .capturing || phase == .stopping else { return .ignore }
        guard success else { phase = .failed; return .failed }
        saved += 1
        if phase == .stopping { phase = .finished; return .stopped }
        if saved == target { phase = .finished; return .completed }
        phase = .waiting
        return .scheduleNext
    }

    mutating func abort() { phase = .failed }
}
