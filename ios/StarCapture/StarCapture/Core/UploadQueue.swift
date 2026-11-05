import Foundation

struct UploadRecord: Codable {
    var id = UUID().uuidString.lowercased()
    let relativePath: String
    let endpoint: String
    let sessionID: String
    let capturedAt: String
    var frameType: String? = nil
    var rawMode: String? = nil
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
                         frameType: record.frameType, rawMode: record.rawMode)
        }
        return result
    }
}

enum SyncSession {
    enum ValidationError: LocalizedError {
        case invalid
        var errorDescription: String? { "请完整复制 Mac 界面上的会话 ID。" }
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
        var errorDescription: String? { "请输入 Mac 的局域网地址，例如 http://192.168.1.2:8765；公网地址必须使用 HTTPS。" }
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
