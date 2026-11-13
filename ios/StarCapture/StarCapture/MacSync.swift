import Foundation
import Combine
import CryptoKit
import Security

private final class NoRedirectDelegate: NSObject, URLSessionTaskDelegate {
    func urlSession(_ session: URLSession, task: URLSessionTask,
                    willPerformHTTPRedirection response: HTTPURLResponse,
                    newRequest request: URLRequest,
                    completionHandler: @escaping (URLRequest?) -> Void) {
        // Never forward captured data or pairing credentials to a redirect target.
        completionHandler(nil)
    }
}

/// All mutable queue state lives on `queue`. Uploads stream from saved files,
/// never retain a RAW burst in RAM, and never remove the original DNG.
final class MacSync: ObservableObject {
    static let shared = MacSync()
    @Published private(set) var status = "Mac sync is not configured"
    @Published private(set) var pendingCount = 0
    @Published private(set) var enabled = false
    @Published private(set) var isUploading = false
    @Published private(set) var connectionStatus = "Mac connection not verified"

    private let queue = DispatchQueue(label: "StarCapture.mac-sync", qos: .utility)
    private let defaults = UserDefaults.standard
    private var state = UploadQueueState()
    private var active = false
    private var configured = false
    private var endpoint = ""
    private var sessionID = ""
    private var retryDelay: TimeInterval = 5
    private var retry: DispatchWorkItem?
    private var storageError: String?
    private var heartbeat: DispatchSourceTimer?
    private var probing = false
    // A RAW upload can hold the one upload connection for minutes. Heartbeats
    // use an independent short-lived request budget so liveness stays truthful.
    private lazy var heartbeatNetwork: URLSession = {
        let config = URLSessionConfiguration.ephemeral
        config.timeoutIntervalForRequest = 15
        config.timeoutIntervalForResource = 20
        config.httpMaximumConnectionsPerHost = 1
        return URLSession(configuration: config, delegate: NoRedirectDelegate(), delegateQueue: nil)
    }()
    private lazy var network: URLSession = {
        let config = URLSessionConfiguration.default
        config.timeoutIntervalForRequest = 60
        config.timeoutIntervalForResource = 600
        config.httpMaximumConnectionsPerHost = 1
        // Foreground acquisition is intentional. Relaunch resumes persisted work.
        return URLSession(configuration: config, delegate: NoRedirectDelegate(), delegateQueue: nil)
    }()
    private var documents: URL {
        FileManager.default.urls(for: .documentDirectory, in: .userDomainMask)[0]
    }
    private var queueFile: URL { documents.appendingPathComponent("MacSync/queue.json") }

    private init() {
        endpoint = defaults.string(forKey: "sync.endpoint") ?? ""
        sessionID = defaults.string(forKey: "sync.session") ?? ""
        configured = defaults.bool(forKey: "sync.enabled")
        enabled = configured
        queue.async {
            do {
                if FileManager.default.fileExists(atPath: self.queueFile.path) {
                    self.state = try JSONDecoder().decode(UploadQueueState.self, from: Data(contentsOf: self.queueFile))
                }
                self.publish(self.configured ? "Waiting to sync" : "Sync paused")
                self.pump()
                let timer = DispatchSource.makeTimerSource(queue: self.queue)
                timer.schedule(deadline: .now(), repeating: 25)
                timer.setEventHandler { [weak self] in self?.probe() }
                self.heartbeat = timer
                timer.resume()
            } catch {
                // Never overwrite an unreadable durable queue with an empty one.
                self.storageError = error.localizedDescription
                self.publish("Could not read the sync queue. Original photos are kept. Export the MacSync folder for troubleshooting.")
            }
        }
    }

    var savedEndpoint: String { defaults.string(forKey: "sync.endpoint") ?? "" }
    var savedSession: String { defaults.string(forKey: "sync.session") ?? "" }

    func configure(host: String, token: String, session: String, enabled: Bool) {
        queue.async {
            do {
                let host = try SyncEndpoint.normalize(host)
                let session = try SyncSession.normalize(session)
                if !token.isEmpty { try self.saveToken(token, host: host) }
                guard !enabled || self.readToken(host: host) != nil else { throw CaptureError.message("Enter the access token shown on the Mac.") }
                self.endpoint = host
                self.sessionID = session
                self.configured = enabled
                self.defaults.set(host, forKey: "sync.endpoint")
                self.defaults.set(session, forKey: "sync.session")
                self.defaults.set(enabled, forKey: "sync.enabled")
                DispatchQueue.main.async { self.enabled = enabled }
                self.retry?.cancel()
                self.retryDelay = 5
                self.publish(enabled ? "Settings saved · New photos will transfer automatically" : "Sync paused · Photos will still be saved on your phone")
                self.pump()
                self.probe()
            } catch { self.publish(error.localizedDescription) }
        }
    }

    func pause() {
        queue.async {
            self.configured = false
            self.defaults.set(false, forKey: "sync.enabled")
            self.retry?.cancel()
            DispatchQueue.main.async {
                self.enabled = false
                self.connectionStatus = "Sync paused · Connection checks stopped"
            }
            self.publish("Sync paused · The current transfer will finish")
        }
    }

    func retryNow() {
        queue.async {
            self.retry?.cancel()
            self.retryDelay = 5
            self.pump()
            self.probe()
        }
    }

    func testConnection() { queue.async { self.probe() } }

    private func probe() {
        guard configured else {
            DispatchQueue.main.async { self.connectionStatus = "Save and enable sync before testing the connection" }
            return
        }
        guard !probing else { return }
        let target = endpoint, targetSession = sessionID
        guard let token = readToken(host: target), let url = URL(string: target + "/api/iphone/hello") else {
            DispatchQueue.main.async { self.connectionStatus = "No saved address or access token" }
            return
        }
        var request = URLRequest(url: url, timeoutInterval: 15)
        request.httpMethod = "POST"
        request.setValue("Bearer " + token, forHTTPHeaderField: "Authorization")
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        request.httpBody = try? JSONSerialization.data(withJSONObject: ["session_id": targetSession])
        probing = true
        heartbeatNetwork.dataTask(with: request) { data, response, error in
            self.queue.async {
                self.probing = false
                guard self.configured, target == self.endpoint, targetSession == self.sessionID else { return }
                let code = (response as? HTTPURLResponse)?.statusCode ?? 0
                let reply = data.flatMap { try? JSONDecoder().decode(SyncHello.self, from: $0) }
                let message: String
                if code == 200, let reply, reply.ok, reply.service == "Starfield Studio", reply.session_id == targetSession {
                    let formatter = DateFormatter()
                    formatter.locale = Locale(identifier: "en_US_POSIX")
                    formatter.timeStyle = .medium
                    let clock = formatter.string(from: Date())
                    message = reply.active_session == targetSession
                        ? "Mac handshake successful · \(clock); photo receipt is confirmed separately"
                        : "Mac is reachable, but the phone targets an older session. Check the current Mac session ID."
                } else if code == 401 {
                    message = "Mac is reachable, but the access token is incorrect. Copy it again."
                } else if code == 409 {
                    message = "Mac is reachable, but the session ID was not found. Copy it again."
                } else if code == 404 {
                    message = "The Mac service is outdated. Update Starfield Studio and try again."
                } else {
                    message = "Connection not verified: \(error?.localizedDescription ?? "HTTP \(code) or invalid response"). Check the Mac address, both network connections, Local Network permission, and firewall."
                }
                DispatchQueue.main.async { self.connectionStatus = message }
            }
        }.resume()
    }

    /// Only invoked after the UI's explicit confirmation. Pausing is mandatory;
    /// an in-flight request may already have reached its former destination.
    func retargetPending(host: String, token: String, session: String) {
        queue.async {
            guard !self.configured, !self.active else {
                self.publish("Pause sync and wait for the current transfer to finish before changing the destination.")
                return
            }
            guard self.storageError == nil else {
                self.publish("The sync queue could not be read. Resolve the queue file error first.")
                return
            }
            guard !self.state.pending.isEmpty else { self.publish("No pending photos to redirect"); return }
            do {
                let host = try SyncEndpoint.normalize(host)
                let session = try SyncSession.normalize(session)
                let replacement = try self.state.retargetedPending(endpoint: host, sessionID: session)
                if !token.isEmpty { try self.saveToken(token, host: host) }
                guard self.readToken(host: host) != nil else { throw CaptureError.message("Enter the access token for the new destination Mac.") }
                let previous = self.state
                self.state = replacement
                do { try self.persist() }
                catch { self.state = previous; throw error }
                // Do not change the active configuration until queue persistence succeeds.
                self.endpoint = host
                self.sessionID = session
                self.defaults.set(host, forKey: "sync.endpoint")
                self.defaults.set(session, forKey: "sync.session")
                self.defaults.set(true, forKey: "sync.enabled")
                self.configured = true
                DispatchQueue.main.async { self.enabled = true }
                self.retry?.cancel()
                self.retryDelay = 5
                self.publish("Pending destination changed · Resuming sync")
                self.pump()
            } catch {
                self.publish("Destination change failed. The original queue is kept: \(error.localizedDescription)")
            }
        }
    }

    func enqueue(file: URL, capturedAt: String, frameType: String, rawMode: String, captureMetadata: String? = nil) {
        queue.async {
            self.add(file: file, capturedAt: capturedAt, frameType: frameType, rawMode: rawMode, captureMetadata: captureMetadata)
            self.pump()
        }
    }

    /// Explicit archive recovery covers a crash between saving a DNG and queuing it.
    func enqueueArchive(_ directory: URL) {
        queue.async {
            guard self.configured else { self.publish("Save and enable Mac sync first"); return }
            do {
                let manifestData = try Data(contentsOf: directory.appendingPathComponent("session.json"))
                let manifest = try JSONSerialization.jsonObject(with: manifestData) as? [String: Any] ?? [:]
                let frameType = manifest["kind"] as? String ?? "light"
                let rawMode = manifest["raw_mode"] as? String ?? "unknown"
                let log = try String(contentsOf: directory.appendingPathComponent("frames.jsonl"), encoding: .utf8)
                for line in log.split(separator: "\n") {
                    guard let data = line.data(using: .utf8),
                          let entry = try JSONSerialization.jsonObject(with: data) as? [String: Any],
                          let filename = entry["filename"] as? String,
                          URL(fileURLWithPath: filename).lastPathComponent == filename else { continue }
                    let captured = entry["request_utc"] as? String ?? ""
                    self.add(file: directory.appendingPathComponent(filename), capturedAt: captured, frameType: frameType, rawMode: rawMode,
                             captureMetadata: SyncCaptureMetadata.encode(entry, captureID: directory.lastPathComponent))
                }
                self.pump()
            } catch { self.publish("Could not read capture records: \(error.localizedDescription)") }
        }
    }

    private func add(file: URL, capturedAt: String, frameType: String, rawMode: String, captureMetadata: String? = nil) {
        guard configured, storageError == nil else { return }
        let root = documents.standardizedFileURL.path + "/"
        guard file.standardizedFileURL.path.hasPrefix(root) else { publish("Only photos saved by this app can be synced"); return }
        let record = UploadRecord(relativePath: String(file.standardizedFileURL.path.dropFirst(root.count)),
                                  endpoint: endpoint, sessionID: sessionID, capturedAt: capturedAt,
                                  frameType: frameType, rawMode: rawMode, captureMetadata: captureMetadata)
        guard !state.completed.contains(record.key), !state.pending.contains(where: { $0.key == record.key }) else { return }
        state.pending.append(record)
        do { try persist(); publish("Photo added to the sync queue") }
        catch {
            state.pending.removeLast()
            publish("Could not save the sync queue: \(error.localizedDescription). You can retry from the capture archive.")
        }
    }

    private func persist() throws {
        try FileManager.default.createDirectory(at: queueFile.deletingLastPathComponent(), withIntermediateDirectories: true)
        try JSONEncoder().encode(state).write(to: queueFile, options: .atomic)
    }

    private func pump() {
        guard configured, !active, storageError == nil else { return }
        guard let item = state.pending.first else { publish("No pending photos · See the handshake result for connection status"); return }
        // The saved endpoint/session belongs to this record, not to current UI input.
        guard let token = readToken(host: item.endpoint) else { publish("No access token for a pending photo's destination Mac. Configure that address again."); return }
        let file = documents.appendingPathComponent(item.relativePath)
        do {
            let digest = try sha256(file)
            var parts = URLComponents(string: item.endpoint + "/api/frames/iphone/" + item.id)!
            parts.queryItems = [URLQueryItem(name: "session_id", value: item.sessionID),
                                URLQueryItem(name: "filename", value: file.lastPathComponent),
                                URLQueryItem(name: "captured_at", value: item.capturedAt),
                                URLQueryItem(name: "frame_type", value: item.frameType ?? "light"),
                                URLQueryItem(name: "raw_mode", value: item.rawMode ?? "unknown")]
            guard let url = parts.url else { throw CaptureError.message("Invalid sync address") }
            var request = URLRequest(url: url)
            request.httpMethod = "PUT"
            request.setValue("Bearer " + token, forHTTPHeaderField: "Authorization")
            request.setValue(digest, forHTTPHeaderField: "X-Content-SHA256")
            if let metadata = item.captureMetadata { request.setValue(metadata, forHTTPHeaderField: "X-Capture-Metadata") }
            request.setValue("application/octet-stream", forHTTPHeaderField: "Content-Type")
            active = true
            publish("Sending \(file.lastPathComponent)")
            network.uploadTask(with: request, fromFile: file) { data, response, error in
                self.queue.async {
                    self.active = false
                    let status = (response as? HTTPURLResponse)?.statusCode ?? 0
                    if error == nil && (200...299).contains(status)
                        && SyncReceipt.matches(data, digest: digest, sessionID: item.sessionID) {
                        let previous = self.state
                        self.state.pending.removeAll { $0.id == item.id }
                        self.state.completed.insert(item.key)
                        do {
                            try self.persist()
                            self.retryDelay = 5
                            self.publish("Mac received \(file.lastPathComponent)")
                            self.pump()
                        } catch {
                            self.state = previous
                            self.scheduleRetry("Could not save the acknowledgment. The same frame will be retried safely.")
                        }
                    } else {
                        let detail = error?.localizedDescription ?? "HTTP \(status) or mismatched photo receipt. Check the access token and session ID, and update the Mac service."
                        self.scheduleRetry("Transfer incomplete: \(detail)")
                    }
                }
            }.resume()
        } catch {
            scheduleRetry("Waiting to retry: \(error.localizedDescription)")
        }
    }

    private func scheduleRetry(_ message: String) {
        publish(message)
        retry?.cancel()
        let work = DispatchWorkItem { self.pump() }
        retry = work
        queue.asyncAfter(deadline: .now() + retryDelay, execute: work)
        retryDelay = min(120, retryDelay * 2)
    }

    private func sha256(_ url: URL) throws -> String {
        let handle = try FileHandle(forReadingFrom: url)
        defer { try? handle.close() }
        var digest = SHA256()
        while let chunk = try handle.read(upToCount: 1_048_576), !chunk.isEmpty { digest.update(data: chunk) }
        return digest.finalize().map { String(format: "%02x", $0) }.joined()
    }

    private func publish(_ message: String) {
        let count = state.pending.count
        let uploading = active
        DispatchQueue.main.async {
            self.status = message
            self.pendingCount = count
            self.isUploading = uploading
        }
    }

    private func tokenQuery(_ host: String) -> [String: Any] {
        [kSecClass as String: kSecClassGenericPassword, kSecAttrService as String: "StarCapture.MacSync", kSecAttrAccount as String: host]
    }

    private func saveToken(_ value: String, host: String) throws {
        var query = tokenQuery(host)
        let update = [kSecValueData as String: Data(value.utf8)]
        let result = SecItemUpdate(query as CFDictionary, update as CFDictionary)
        if result == errSecItemNotFound {
            query[kSecValueData as String] = Data(value.utf8)
            query[kSecAttrAccessible as String] = kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly
            guard SecItemAdd(query as CFDictionary, nil) == errSecSuccess else { throw CaptureError.message("Could not save the access token") }
        } else if result != errSecSuccess { throw CaptureError.message("Could not update the access token") }
    }

    private func readToken(host: String) -> String? {
        var query = tokenQuery(host)
        query[kSecReturnData as String] = true
        query[kSecMatchLimit as String] = kSecMatchLimitOne
        var result: CFTypeRef?
        guard SecItemCopyMatching(query as CFDictionary, &result) == errSecSuccess, let data = result as? Data else { return nil }
        return String(data: data, encoding: .utf8)
    }
}
