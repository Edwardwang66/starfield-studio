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
                Label("Mac 实时同步", systemImage: "laptopcomputer.and.iphone")
                Spacer()
                Text("待传 \(sync.pendingCount)").monospacedDigit().font(.caption)
            }
            Text(sync.status).font(.caption).foregroundStyle(.secondary)
            Text(sync.connectionStatus).font(.caption)
            DisclosureGroup("连接设置", isExpanded: $expanded) {
                VStack(alignment: .leading, spacing: 10) {
                    Picker("连接方式", selection: $connectionHint) {
                        Text("Wi-Fi / 热点").tag("wifi")
                        Text("USB（个人热点）").tag("usb")
                    }.pickerStyle(.segmented)
                    if connectionHint == "usb" {
                        Text("用数据线连接并信任 Mac，开启 iPhone 个人热点。在 Mac 控制台选择 USB 并检测地址，将检测到的 Mac USB 地址填到下方。此模式需要套餐支持个人热点；关闭两端 Wi-Fi 后试拍确认走线。")
                            .font(.caption).foregroundStyle(.secondary)
                    }
                    TextField("http://192.168.1.2:8765", text: $host)
                        .keyboardType(.URL).textInputAutocapitalization(.never).autocorrectionDisabled()
                    SecureField("配对密钥（留空使用已保存密钥）", text: $token)
                        .textInputAutocapitalization(.never).autocorrectionDisabled()
                    TextField("Mac 当前会话 ID", text: $session)
                        .textInputAutocapitalization(.never).autocorrectionDisabled()
                    Button("保存并启用同步") {
                        sync.configure(host: host, token: token, session: session, enabled: true)
                        token = ""
                    }.buttonStyle(.borderedProminent)
                    Button("测试已保存的连接") { sync.testConnection() }
                        .buttonStyle(.bordered).disabled(!sync.enabled)
                    Text("先在 Mac 创建会话，再填写所选连接的 Mac 地址、密钥和会话 ID。每张 DNG 保存后自动发送；断线重试，原文件始终留在手机。连接方式选项用于设置引导，实际传输路径取决于填写的地址和系统路由。")
                        .font(.caption).foregroundStyle(.secondary)
                    Text("此连接同步文件，不是硬件同步快门。配对密钥保存在系统钥匙串。更换会话后，已排队照片仍发送到原会话。")
                        .font(.caption).foregroundStyle(.secondary)
                    if sync.pendingCount > 0 {
                        Button("更正待传照片的目标会话…") { confirmRetarget = true }
                            .buttonStyle(.bordered)
                            .disabled(sync.enabled || sync.isUploading)
                        Text("会话 ID 填错导致持续失败时：先暂停，等待当前传输结束，修改上方地址和会话 ID，再点“更正”。确认后会恢复同步。")
                            .font(.caption).foregroundStyle(.secondary)
                    }
                }.padding(.top, 8)
            }
            HStack {
                Button("立即重试") { sync.retryNow() }.disabled(!sync.enabled)
                Spacer()
                if sync.enabled { Button("暂停同步") { sync.pause() } }
            }.font(.caption)
        }
        .padding(16)
        .background(Color.white.opacity(0.05), in: RoundedRectangle(cornerRadius: 16))
        .onAppear { host = sync.savedEndpoint; session = sync.savedSession }
        .confirmationDialog("将所有待传照片改发到填写的目标？", isPresented: $confirmRetarget, titleVisibility: .visible) {
            Button("确认更正并恢复同步") {
                sync.retargetPending(host: host, token: token, session: session)
                token = ""
            }
            Button("取消", role: .cancel) { }
        } message: {
            Text("\(sync.pendingCount) 条待传记录将改发到 \(host)，会话 \(session)。这会改变这些照片所属的实验会话；已确认发送的记录不会移动。帧 ID、拍摄信息和手机原文件均保留。如果旧请求已到达 Mac 但确认丢失，旧会话中也可能存在该帧。")
        }
    }
}
