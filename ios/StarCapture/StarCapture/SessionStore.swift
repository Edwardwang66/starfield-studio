import Foundation

/// All instance methods are called on the camera's serial queue.
final class SessionStore {
    let directory: URL
    private var manifest: [String: Any]
    private let records: FileHandle
    private var motion: FileHandle?
    private var closed = false

    static var root: URL {
        FileManager.default.urls(for: .documentDirectory, in: .userDomainMask)[0]
            .appendingPathComponent("Captures", isDirectory: true)
    }

    static func utc(_ date: Date = Date()) -> String {
        let format = ISO8601DateFormatter()
        format.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
        return format.string(from: date)
    }

    init(plan: CapturePlan, device: [String: Any]) throws {
        let fm = FileManager.default
        try fm.createDirectory(at: Self.root, withIntermediateDirectories: true)
        let format = DateFormatter()
        format.locale = Locale(identifier: "en_US_POSIX")
        format.timeZone = TimeZone(secondsFromGMT: 0)
        format.dateFormat = "yyyyMMdd_HHmmss"
        let safeLabel = String(plan.label.unicodeScalars.map {
            CharacterSet.alphanumerics.contains($0) ? String($0) : "_"
        }.joined().prefix(40))
        let name = "\(format.string(from: Date()))_\(plan.kind)_\(safeLabel)_\(UUID().uuidString.prefix(6))"
        directory = Self.root.appendingPathComponent(name, isDirectory: true)
        try fm.createDirectory(at: directory, withIntermediateDirectories: false)
        let log = directory.appendingPathComponent("frames.jsonl")
        guard fm.createFile(atPath: log.path, contents: nil) else {
            throw CaptureError.message("Could not create the frame log.")
        }
        records = try FileHandle(forWritingTo: log)
        manifest = [
            "schema_version": 1, "app": "StarCapture", "created_utc": Self.utc(),
            "status": "running", "saved_frames": 0, "planned_frames": plan.frames,
            "kind": plan.kind, "label": plan.label, "raw_mode": plan.mode.rawValue,
            "requested_exposure_seconds": plan.exposure, "requested_iso": plan.iso,
            "requested_lens_position": plan.focus, "initial_delay_seconds": plan.delay,
            "post_save_gap_seconds": plan.gap, "device": device,
            "motion_requested": plan.recordMotion,
            "motion_reference": "xArbitraryZVertical; relative attitude, not celestial north",
            "timestamp_note": "Photo, motion and host times are elapsed seconds from separately sampled run-start origins in their respective clocks. Motion uses CoreMotion; photos use AVCaptureSession master clock. UTC request/callback times are not exposure-start times. Origins are close but not a calibrated synchronization guarantee. Absolute boot times are not exported.",
            "processing": "Independent capture requests; no app stacking, denoising or demosaicing. Apple ProRAW includes system processing."
        ]
        try writeManifest()
    }

    func setDetail(_ key: String, _ value: Any) throws {
        manifest[key] = value
        try writeManifest()
    }

    func startMotion() throws {
        let url = directory.appendingPathComponent("motion.csv")
        let header = "motion_elapsed_seconds,qx,qy,qz,qw,rotation_x,rotation_y,rotation_z,gravity_x,gravity_y,gravity_z\n"
        try Data(header.utf8).write(to: url, options: .atomic)
        motion = try FileHandle(forWritingTo: url)
        try motion?.seekToEnd()
        try setDetail("motion_status", "recording_10_hz")
    }

    func appendMotion(_ line: String) throws {
        guard !closed else { return }
        try motion?.write(contentsOf: Data(line.utf8))
    }

    func saveFrame(data: Data, index: Int, record: [String: Any]) throws {
        guard !closed else { throw CaptureError.message("This capture folder is already closed.") }
        let name = String(format: "frame_%04d.dng", index)
        let url = directory.appendingPathComponent(name)
        guard !FileManager.default.fileExists(atPath: url.path) else {
            throw CaptureError.message("The frame file already exists and will not be overwritten.")
        }
        try data.write(to: url, options: .atomic)
        var entry = record
        entry["index"] = index
        entry["filename"] = name
        entry["bytes"] = data.count
        var line = try JSONSerialization.data(withJSONObject: Self.jsonSafe(entry), options: [.sortedKeys])
        line.append(0x0A)
        try records.write(contentsOf: line)
        try records.synchronize()
        manifest["saved_frames"] = index
        try writeManifest()
        // A crash between these writes leaves an auditable orphan, never an overwritten frame.
        MacSync.shared.enqueue(file: url, capturedAt: record["request_utc"] as? String ?? Self.utc(),
                               frameType: manifest["kind"] as? String ?? "light",
                               rawMode: manifest["raw_mode"] as? String ?? "unknown",
                               captureMetadata: SyncCaptureMetadata.encode(record, captureID: directory.lastPathComponent))
    }

    func finish(status: String, reason: String?) throws {
        guard !closed else { return }
        manifest["status"] = status
        manifest["finished_utc"] = Self.utc()
        if let reason { manifest["reason"] = reason }
        try writeManifest()
        try records.synchronize()
        try motion?.synchronize()
        try records.close()
        try motion?.close()
        closed = true
    }

    private func writeManifest() throws {
        let data = try JSONSerialization.data(withJSONObject: Self.jsonSafe(manifest), options: [.prettyPrinted, .sortedKeys])
        try data.write(to: directory.appendingPathComponent("session.json"), options: .atomic)
    }

    static func jsonSafe(_ value: Any) -> Any {
        if let dictionary = value as? [String: Any] { return dictionary.mapValues { jsonSafe($0) } }
        if let array = value as? [Any] { return array.map { jsonSafe($0) } }
        if let number = value as? NSNumber { return number.doubleValue.isFinite ? number : NSNull() }
        if value is String || value is NSNull { return value }
        return String(describing: value)
    }

    static func archives() -> [CaptureArchive] {
        let urls = (try? FileManager.default.contentsOfDirectory(at: root, includingPropertiesForKeys: [.isDirectoryKey])) ?? []
        return urls.compactMap { url in
            guard (try? url.resourceValues(forKeys: [.isDirectoryKey]).isDirectory) == true else { return nil }
            let data = try? Data(contentsOf: url.appendingPathComponent("session.json"))
            let object = data.flatMap { try? JSONSerialization.jsonObject(with: $0) } as? [String: Any]
            return CaptureArchive(url: url, count: object?["saved_frames"] as? Int ?? 0,
                                  status: object?["status"] as? String ?? "incomplete")
        }.sorted { $0.url.lastPathComponent > $1.url.lastPathComponent }
    }

    static func makeExport(of directory: URL) throws -> URL {
        let exports = FileManager.default.urls(for: .cachesDirectory, in: .userDomainMask)[0]
            .appendingPathComponent("Exports", isDirectory: true)
        try FileManager.default.createDirectory(at: exports, withIntermediateDirectories: true)
        let destination = exports.appendingPathComponent("\(directory.lastPathComponent)_\(UUID().uuidString.prefix(6)).zip")
        var coordinationError: NSError?
        var copyError: Error?
        var copied = false
        NSFileCoordinator(filePresenter: nil).coordinate(readingItemAt: directory, options: .forUploading,
                                                         error: &coordinationError) { snapshot in
            do {
                try FileManager.default.copyItem(at: snapshot, to: destination)
                copied = true
            } catch { copyError = error }
        }
        if let coordinationError { throw coordinationError }
        if let copyError { throw copyError }
        guard copied else { throw CaptureError.message("Could not create a ZIP. Export the original folder from the Files app.") }
        return destination
    }

    deinit {
        try? records.close()
        try? motion?.close()
    }
}
