import SwiftUI

struct MacSyncView: View {
    @ObservedObject private var sync = MacSync.shared
    @State private var host = ""
    @State private var token = ""
    @State private var session = ""
    @State private var expanded = false
    @State private var confirmRetarget = false
    @AppStorage("sync.connectionHint") private var connectionHint = "wifi"

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack {
                Label("Live Mac sync", systemImage: "laptopcomputer.and.iphone")
                Spacer()
                Text("Pending: \(sync.pendingCount)").monospacedDigit().font(.caption)
            }
            Text(sync.status).font(.caption).foregroundStyle(.secondary)
            Text(sync.connectionStatus).font(.caption)
            DisclosureGroup("Connection settings", isExpanded: $expanded) {
                VStack(alignment: .leading, spacing: 10) {
                    Picker("Connection type", selection: $connectionHint) {
                        Text("Wi-Fi / Hotspot").tag("wifi")
                        Text("USB (Personal Hotspot)").tag("usb")
                    }.pickerStyle(.segmented)
                    if connectionHint == "usb" {
                        Text("Connect by cable, trust the Mac, and turn on iPhone Personal Hotspot. In the Mac console, select USB and detect the address, then enter the Mac's USB address below. Your plan must support Personal Hotspot. Turn off Wi-Fi on both devices and take a test frame to verify the wired connection.")
                            .font(.caption).foregroundStyle(.secondary)
                    }
                    TextField("http://192.168.1.2:8765", text: $host)
                        .keyboardType(.URL).textInputAutocapitalization(.never).autocorrectionDisabled()
                    SecureField("Access token (blank keeps saved token)", text: $token)
                        .textInputAutocapitalization(.never).autocorrectionDisabled()
                    TextField("Current Mac session ID", text: $session)
                        .textInputAutocapitalization(.never).autocorrectionDisabled()
                    Button("Save & enable sync") {
                        sync.configure(host: host, token: token, session: session, enabled: true)
                        token = ""
                    }.buttonStyle(.borderedProminent)
                    Button("Test saved connection") { sync.testConnection() }
                        .buttonStyle(.bordered).disabled(!sync.enabled)
                    Text("Create a session on the Mac, then enter its address, access token, and session ID. Each saved DNG is sent automatically, with retries after disconnection. Originals stay on your phone. The connection type provides setup guidance; the address and system routing determine the actual path.")
                        .font(.caption).foregroundStyle(.secondary)
                    Text("File transfer does not synchronize camera shutters. The access token is stored in the system Keychain. Changing sessions does not change the destination of photos already queued.")
                        .font(.caption).foregroundStyle(.secondary)
                    if sync.pendingCount > 0 {
                        Button("Change pending destination…") { confirmRetarget = true }
                            .buttonStyle(.bordered)
                            .disabled(sync.enabled || sync.isUploading)
                        Text("If an incorrect session ID causes repeated failures, pause sync and wait for the current transfer to finish. Edit the address and session ID above, then choose Change pending destination. Confirming resumes sync.")
                            .font(.caption).foregroundStyle(.secondary)
                    }
                }.padding(.top, 8)
            }
            HStack {
                Button("Retry now") { sync.retryNow() }.disabled(!sync.enabled)
                Spacer()
                if sync.enabled { Button("Pause sync") { sync.pause() } }
            }.font(.caption)
        }
        .padding(16)
        .background(Color.white.opacity(0.05), in: RoundedRectangle(cornerRadius: 16))
        .onAppear { host = sync.savedEndpoint; session = sync.savedSession }
        .confirmationDialog("Send all pending photos to this destination?", isPresented: $confirmRetarget, titleVisibility: .visible) {
            Button("Change destination & resume") {
                sync.retargetPending(host: host, token: token, session: session)
                token = ""
            }
            Button("Cancel", role: .cancel) { }
        } message: {
            Text("\(sync.pendingCount) pending records will be sent to \(host), session \(session). This changes their experiment session. Confirmed transfers stay where they are. Frame IDs, capture metadata, and phone originals are preserved. If an earlier transfer reached the Mac but its acknowledgment was lost, that frame may also exist in the old session.")
        }
    }
}
