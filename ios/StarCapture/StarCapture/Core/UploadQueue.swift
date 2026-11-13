import Foundation

enum SyncReceipt {
    /// Content deduplication may return an existing frame ID; the hash, device
    /// and destination must still match before a durable queue entry is removed.
    static func matches(_ data: Data?, digest: String, sessionID: String) -> Bool {
        guard let data,
              let value = try? JSONSerialization.jsonObject(with: data) as? [String: Any] else { return false }
        return value["sha256"] as? String == digest && value["session_id"] as? String == sessionID
            && value["device"] as? String == "iphone"
    }
}

struct SyncHello: Decodable {
    let ok: Bool
    let service: String
    let session_id: String
    let active_session: String
}

enum SyncCaptureMetadata {
    static func encode(_ record: [String: Any], captureID: String) -> String? {
        let keys = ["request_utc", "callback_utc", "requested_exposure_seconds", "requested_iso",
                    "device_exposure_seconds_at_request", "device_iso_at_request", "lens_position_at_request",
                    "lens_aperture_at_request", "raw_width", "raw_height"]
        var values = record.filter { keys.contains($0.key) }
        values["phone_capture_id"] = captureID
        guard JSONSerialization.isValidJSONObject(values),
              let data = try? JSONSerialization.data(withJSONObject: values), data.count <= 4096 else { return nil }
        return data.base64EncodedString()
    }
}

struct UploadRecord: Codable {
    var id = UUID().uuidString.lowercased()
    let relativePath: String
    let endpoint: String
    let sessionID: String
    let capturedAt: String
    var frameType: String? = nil
    var rawMode: String? = nil
    var captureMetadata: String? = nil
    var key: String { endpoint + "|" + sessionID + "|" + relativePath }
}

struct UploadQueueState: Codable {
    var pending: [UploadRecord] = []
    var completed: Set<String> = []

    /// Returns a new snapshot so callers can atomically persist or roll back.
    /// Already confirmed records and all original capture metadata stay intact.
    func retargetedPending(endpoint: String, sessionID: String) throws -> UploadQueueState {
        let endpoint = try SyncEndpoint.normalize(endpoint)
        let sessionID = try SyncSession.normalize(sessionID)
        var result = self
        result.pending = pending.map { record in
            UploadRecord(id: record.id, relativePath: record.relativePath,
                         endpoint: endpoint, sessionID: sessionID, capturedAt: record.capturedAt,
                         frameType: record.frameType, rawMode: record.rawMode, captureMetadata: record.captureMetadata)
        }
        return result
    }
}

enum SyncSession {
    enum ValidationError: LocalizedError {
        case invalid
        var errorDescription: String? { "Copy the complete session ID from the Mac interface." }
    }
    static func normalize(_ input: String) throws -> String {
        let value = input.trimmingCharacters(in: .whitespacesAndNewlines)
        guard value.range(of: "^[A-Za-z0-9_-]{1,128}$", options: .regularExpression) != nil else {
            throw ValidationError.invalid
        }
        return value
    }
}

enum SyncEndpoint {
    enum ValidationError: LocalizedError {
        case invalid
        var errorDescription: String? { "Enter the Mac's local network address, such as http://192.168.1.2:8765. Public addresses require HTTPS." }
    }

    static func normalize(_ input: String) throws -> String {
        guard var parts = URLComponents(string: input.trimmingCharacters(in: .whitespacesAndNewlines)),
              let scheme = parts.scheme?.lowercased(), ["http", "https"].contains(scheme),
              let host = parts.host?.lowercased(), !host.isEmpty,
              parts.user == nil, parts.password == nil, parts.query == nil, parts.fragment == nil,
              parts.path.isEmpty || parts.path == "/" else { throw ValidationError.invalid }
        let numbers = host.split(separator: ".").compactMap { Int($0) }
        let v4 = numbers.count == 4 && numbers.allSatisfy { (0...255).contains($0) }
        let localV4 = v4 && (numbers[0] == 10 || numbers[0] == 127 ||
            (numbers[0] == 192 && numbers[1] == 168) ||
            (numbers[0] == 172 && (16...31).contains(numbers[1])) ||
            (numbers[0] == 100 && (64...127).contains(numbers[1])) ||
            (numbers[0] == 169 && numbers[1] == 254))
        let localName = host == "localhost" || host.hasSuffix(".local")
        guard scheme == "https" || localV4 || localName else { throw ValidationError.invalid }
        parts.scheme = scheme
        parts.host = host
        parts.path = ""
        guard let url = parts.url else { throw ValidationError.invalid }
        return url.absoluteString
    }
}
