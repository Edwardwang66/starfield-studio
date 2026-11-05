import XCTest
@testable import StarCaptureCore

final class BurstProgressTests: XCTestCase {
    func testNeverStartsTwoConcurrentFrames() {
        var run = BurstProgress(target: 2)
        XCTAssertTrue(run.beginFrame())
        XCTAssertFalse(run.beginFrame())
        XCTAssertEqual(run.saved, 0)
    }

    func testFinishesAtExactlyRequestedCount() {
        var run = BurstProgress(target: 2)
        XCTAssertTrue(run.beginFrame())
        XCTAssertEqual(run.finishFrame(success: true), .scheduleNext)
        XCTAssertTrue(run.beginFrame())
        XCTAssertEqual(run.finishFrame(success: true), .completed)
        XCTAssertEqual(run.saved, 2)
        XCTAssertFalse(run.beginFrame())
        XCTAssertEqual(run.finishFrame(success: true), .ignore)
        XCTAssertEqual(run.saved, 2)
    }

    func testStopDuringCountdownCapturesNothing() {
        var run = BurstProgress(target: 32)
        XCTAssertTrue(run.requestStop())
        XCTAssertFalse(run.beginFrame())
        XCTAssertEqual(run.saved, 0)
    }

    func testStopDuringCapturePreservesCurrentFrameThenStops() {
        var run = BurstProgress(target: 32)
        XCTAssertTrue(run.beginFrame())
        XCTAssertFalse(run.requestStop())
        XCTAssertEqual(run.finishFrame(success: true), .stopped)
        XCTAssertEqual(run.saved, 1)
        XCTAssertFalse(run.beginFrame())
    }

    func testWriteFailureDoesNotCountAnUncommittedFrame() {
        var run = BurstProgress(target: 32)
        XCTAssertTrue(run.beginFrame())
        XCTAssertEqual(run.finishFrame(success: true), .scheduleNext)
        XCTAssertTrue(run.beginFrame())
        XCTAssertEqual(run.finishFrame(success: false), .failed)
        XCTAssertEqual(run.saved, 1)
        XCTAssertFalse(run.beginFrame())
    }

    func testLateCallbackAfterAbortCannotRestartBurst() {
        var run = BurstProgress(target: 32)
        XCTAssertTrue(run.beginFrame())
        run.abort()
        XCTAssertEqual(run.finishFrame(success: true), .ignore)
        XCTAssertFalse(run.beginFrame())
    }
}
