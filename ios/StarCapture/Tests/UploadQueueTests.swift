import XCTest
import Foundation
@testable import StarCaptureCore

final class UploadQueueTests: XCTestCase {
    func testCaptureMetadataIsBoundedAndSurvivesRetarget() throws {
        let encoded = SyncCaptureMetadata.encode(["device_iso_at_request": 800, "metadata": ["private": "ignored"]], captureID: "focus-run")!
        let values = try JSONSerialization.jsonObject(with: Data(base64Encoded: encoded)!) as! [String: Any]
        XCTAssertEqual(values["device_iso_at_request"] as? Int, 800)
        XCTAssertNil(values["metadata"])
        let frame = UploadRecord(relativePath: "a.dng", endpoint: "http://mac.local", sessionID: "a", capturedAt: "now", captureMetadata: encoded)
        let moved = try UploadQueueState(pending: [frame]).retargetedPending(endpoint: "http://mac.local", sessionID: "b")
        XCTAssertEqual(moved.pending.first?.captureMetadata, encoded)
    }
    func testReceiptRequiresMatchingContentAndDestination() throws {
        let good = try JSONSerialization.data(withJSONObject: ["sha256": "abc", "session_id": "one", "device": "iphone"])
        XCTAssertTrue(SyncReceipt.matches(good, digest: "abc", sessionID: "one"))
        XCTAssertFalse(SyncReceipt.matches(good, digest: "wrong", sessionID: "one"))
        XCTAssertFalse(SyncReceipt.matches(good, digest: "abc", sessionID: "two"))
        XCTAssertFalse(SyncReceipt.matches(Data("{}".utf8), digest: "abc", sessionID: "one"))
        XCTAssertFalse(SyncReceipt.matches(nil, digest: "abc", sessionID: "one"))
    }
    func testQueueSurvivesReloadAndRetainsDestination() throws {
        let record = UploadRecord(relativePath: "Captures/sky/frame_0001.dng", endpoint: "http://192.168.1.2:8765", sessionID: "session-a", capturedAt: "2026-11-05T04:00:00Z")
        let state = UploadQueueState(pending: [record], completed: ["previous"])
        let loaded = try JSONDecoder().decode(UploadQueueState.self, from: JSONEncoder().encode(state))
        XCTAssertEqual(loaded.pending[0].id, record.id)
        XCTAssertEqual(loaded.pending[0].sessionID, "session-a")
        XCTAssertEqual(loaded.completed, ["previous"])
    }

    func testLocalEndpointValidationRejectsCredentialAndPublicCleartext() throws {
        XCTAssertEqual(try SyncEndpoint.normalize("http://192.168.1.2:8765/"), "http://192.168.1.2:8765")
        XCTAssertNoThrow(try SyncEndpoint.normalize("http://macbook.local:8765"))
        XCTAssertNoThrow(try SyncEndpoint.normalize("http://100.80.1.2:8765"))
        XCTAssertNoThrow(try SyncEndpoint.normalize("https://my-server.example"))
        XCTAssertThrowsError(try SyncEndpoint.normalize("http://example.com"))
        XCTAssertThrowsError(try SyncEndpoint.normalize("https://user:password@example.com"))
        XCTAssertThrowsError(try SyncEndpoint.normalize("http://192.168.1.2:8765/api?secret=x"))
    }

    func testQueueIdentityIncludesSessionAndHost() {
        let a = UploadRecord(relativePath: "Captures/a.dng", endpoint: "http://mac.local:8765", sessionID: "a", capturedAt: "now")
        let b = UploadRecord(relativePath: "Captures/a.dng", endpoint: a.endpoint, sessionID: "b", capturedAt: "now")
        XCTAssertNotEqual(a.key, b.key)
    }

    func testDarkAndProRAWMetadataSurvivePersistence() throws {
        let record = UploadRecord(relativePath: "Captures/dark.dng", endpoint: "http://mac.local:8765", sessionID: "a", capturedAt: "now", frameType: "dark", rawMode: "apple_proraw")
        let loaded = try JSONDecoder().decode(UploadRecord.self, from: JSONEncoder().encode(record))
        XCTAssertEqual(loaded.frameType, "dark")
        XCTAssertEqual(loaded.rawMode, "apple_proraw")
    }

    func testRetargetPreservesRecordsAndCaptureMetadata() throws {
        let record = UploadRecord(relativePath: "Captures/dark.dng", endpoint: "http://old.local:8765", sessionID: "typo", capturedAt: "2026-11-05T00:00:00Z", frameType: "dark", rawMode: "bayer_raw")
        let state = UploadQueueState(pending: [record, record], completed: ["previous-success"])
        let repaired = try state.retargetedPending(endpoint: "http://new.local:8765/", sessionID: " valid_session ")
        XCTAssertEqual(repaired.pending.count, 2, "Retargeting must not discard records")
        XCTAssertEqual(repaired.pending[0].id, record.id)
        XCTAssertEqual(repaired.pending[0].relativePath, record.relativePath)
        XCTAssertEqual(repaired.pending[0].capturedAt, record.capturedAt)
        XCTAssertEqual(repaired.pending[0].frameType, "dark")
        XCTAssertEqual(repaired.pending[0].rawMode, "bayer_raw")
        XCTAssertEqual(repaired.pending[0].endpoint, "http://new.local:8765")
        XCTAssertEqual(repaired.pending[0].sessionID, "valid_session")
        XCTAssertEqual(repaired.completed, state.completed)
        XCTAssertEqual(state.pending[0].sessionID, "typo", "Source state remains available for rollback")
    }

    func testInvalidRetargetLeavesOriginalStateIntact() {
        let record = UploadRecord(relativePath: "Captures/a.dng", endpoint: "http://mac.local:8765", sessionID: "old", capturedAt: "now")
        let state = UploadQueueState(pending: [record])
        XCTAssertThrowsError(try state.retargetedPending(endpoint: "http://public.example", sessionID: "valid"))
        XCTAssertThrowsError(try state.retargetedPending(endpoint: record.endpoint, sessionID: "../invalid"))
        XCTAssertEqual(state.pending[0].sessionID, "old")
        XCTAssertEqual(state.pending[0].id, record.id)
    }
}
