import SwiftUI

struct CaptureView: View {
    @StateObject private var camera = CameraEngine()
    @Environment(\.scenePhase) private var scenePhase
    @State private var plan = CapturePlan()
    @State private var enlarged = false
    @State private var initialized = false
    @State private var showArchives = false

    private let accent = Color(red: 0.95, green: 0.35, blue: 0.28)

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(spacing: 16) {
                    header
                    ZStack(alignment: .bottomTrailing) {
                        CameraPreview(session: camera.session)
                            .scaleEffect(enlarged ? 3 : 1)
                            .frame(height: 275)
                            .clipped()
                        Button(enlarged ? "还原预览" : "3× 对焦预览") { enlarged.toggle() }
                            .buttonStyle(.bordered).padding(10)
                    }
                    .background(Color.black)
                    .clipShape(RoundedRectangle(cornerRadius: 16))
                    Text("预览放大不改变照片取景。此版保存原始序列，不做星空堆栈。")
                        .font(.caption).foregroundStyle(.secondary)
                    statusCard
                    MacSyncView()
                    controlCard
                    sequenceCard
                    actionButtons
                    Text("请保持 App 在前台。返回主屏幕、锁屏或来电可能结束本组；已有文件保留。")
                        .font(.caption).foregroundStyle(.secondary)
                    Button { camera.refreshArchives(); showArchives = true } label: {
                        Label("拍摄文件夹与 ZIP 导出", systemImage: "folder")
                            .frame(maxWidth: .infinity).padding(.vertical, 8)
                    }.buttonStyle(.bordered).disabled(camera.busy || camera.exporting)
                    if camera.exporting { ProgressView("正在打包原始文件…") }
                }.padding(16)
            }
            .background(Color(red: 0.035, green: 0.045, blue: 0.06))
            .navigationBarHidden(true)
            .tint(accent)
            .onAppear { camera.prepare() }
            .onChange(of: camera.ready) { _, ready in
                guard ready, !initialized else { return }
                initialized = true
                plan.exposure = min(max(1, camera.capabilities.minExposure), camera.capabilities.maxExposure)
                plan.iso = min(max(800, camera.capabilities.minISO), camera.capabilities.maxISO)
                plan.mode = camera.capabilities.rawModes.first ?? .bayer
            }
            .onChange(of: scenePhase) { _, phase in
                camera.setActive(phase == .active)
            }
            .alert("拍摄提示", isPresented: Binding(get: { camera.errorMessage != nil },
                                                  set: { if !$0 { camera.errorMessage = nil } })) {
                Button("知道了", role: .cancel) { camera.errorMessage = nil }
            } message: { Text(camera.errorMessage ?? "") }
            .sheet(isPresented: $showArchives) { archiveList }
        }
    }

    private var header: some View {
        HStack(alignment: .top) {
            VStack(alignment: .leading, spacing: 5) {
                Text("STAR CAPTURE").font(.caption.weight(.bold)).tracking(3).foregroundStyle(accent)
                Text("让每一帧星光留下来").font(.title2.weight(.semibold))
                Text("主摄 · 独立 RAW · 三脚架").font(.caption).foregroundStyle(.secondary)
            }
            Spacer()
            Image(systemName: "sparkles").font(.title).foregroundStyle(accent)
        }
    }

    private var statusCard: some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack {
                Text(camera.busy ? "已保存 \(camera.saved) 张" : "\(camera.capabilities.name)")
                    .font(.headline.monospacedDigit())
                Spacer()
                Text(camera.thermal).font(.caption).foregroundStyle(.secondary)
            }
            Text(camera.status).font(.subheadline)
            if !camera.ready {
                Button("重新准备相机") { camera.prepare() }.disabled(camera.busy)
            }
        }.cardStyle()
    }

    private var controlCard: some View {
        VStack(alignment: .leading, spacing: 14) {
            Text("01 / 相机参数").font(.caption.weight(.semibold)).foregroundStyle(accent)
            Picker("原始格式", selection: $plan.mode) {
                ForEach(camera.capabilities.rawModes) { mode in Text(mode.title).tag(mode) }
            }
            if plan.mode == .proRAW {
                Text("ProRAW 含苹果计算摄影处理；不要当作独立 Bayer 数据。")
                    .font(.caption).foregroundStyle(.orange)
            }
            HStack {
                Text("单张曝光")
                Spacer()
                Text(exposureText(plan.exposure)).monospacedDigit()
                Button("最长") { plan.exposure = camera.capabilities.maxExposure }.font(.caption)
            }
            Slider(value: Binding(get: { log10(max(plan.exposure, camera.capabilities.minExposure)) },
                                  set: { plan.exposure = min(max(pow(10, $0), camera.capabilities.minExposure), camera.capabilities.maxExposure) }),
                   in: log10(camera.capabilities.minExposure)...log10(max(camera.capabilities.maxExposure, camera.capabilities.minExposure * 1.001)))
            Text("硬件范围 \(exposureText(camera.capabilities.minExposure)) – \(exposureText(camera.capabilities.maxExposure))；不等于原生夜景总拍摄时长。")
                .font(.caption).foregroundStyle(.secondary)
            HStack { Text("ISO"); Spacer(); Text("\(Int(plan.iso))").monospacedDigit() }
            Slider(value: $plan.iso, in: camera.capabilities.minISO...max(camera.capabilities.maxISO, camera.capabilities.minISO + 1))
            HStack { Text("手动对焦位置"); Spacer(); Text(String(format: "%.3f", plan.focus)).monospacedDigit() }
            Slider(value: $plan.focus, in: 0...1, step: 0.001)
            Text("0–1 是镜头位置，不是米数。以亮星最小、最清晰为准；不要直接假定 1 就是准确无穷远。")
                .font(.caption).foregroundStyle(.secondary)
            Button("应用参数到预览") { camera.apply(plan) }
                .buttonStyle(.bordered).frame(maxWidth: .infinity)
            Text("主摄固定 1×；应用时锁定白平衡。光圈由当前设备配置决定并记录；本版不提供光圈调节。")
                .font(.caption).foregroundStyle(.secondary)
        }
        .cardStyle()
        .disabled(!camera.ready || camera.busy || camera.exporting)
    }

    private var sequenceCard: some View {
        VStack(alignment: .leading, spacing: 14) {
            Text("02 / 连拍计划").font(.caption.weight(.semibold)).foregroundStyle(accent)
            HStack {
                Text("天区名称")
                TextField("sky01", text: $plan.label)
                    .multilineTextAlignment(.trailing).textInputAutocapitalization(.never)
                    .autocorrectionDisabled()
            }
            Picker("序列类型", selection: $plan.kind) {
                Text("星空 Light").tag("light")
                Text("遮光 Dark").tag("dark")
            }.pickerStyle(.segmented)
            Picker("张数", selection: $plan.frames) {
                ForEach([1, 16, 32, 64], id: \.self) { Text("\($0)").tag($0) }
            }.pickerStyle(.segmented)
            Stepper("启动延时：\(Int(plan.delay)) 秒", value: $plan.delay, in: 0...30, step: 1)
            Stepper("保存后间隔：\(String(format: "%.1f", plan.gap)) 秒", value: $plan.gap, in: 0...10, step: 0.5)
            Toggle("记录相对姿态 · 10 Hz", isOn: $plan.recordMotion)
            Text("单张写入成功后再拍下一张。总时长还包括读出、处理和写盘；姿态不是绝对星空朝向。")
                .font(.caption).foregroundStyle(.secondary)
        }.cardStyle().disabled(camera.busy || camera.exporting)
    }

    private var actionButtons: some View {
        HStack(spacing: 12) {
            Button {
                camera.start(plan)
            } label: {
                Label(plan.frames == 1 ? "拍摄测试帧" : "开始 \(plan.frames) 张", systemImage: "camera.aperture")
                    .font(.headline).frame(maxWidth: .infinity).padding(.vertical, 12)
            }.buttonStyle(.borderedProminent).disabled(!camera.ready || camera.busy || camera.exporting)
            if camera.busy {
                Button("停止") { camera.stop() }
                    .font(.headline).padding(.vertical, 12).buttonStyle(.bordered)
            }
        }
    }

    private var archiveList: some View {
        NavigationStack {
            List {
                Section {
                    Text("也可在“文件 → 我的 iPhone → StarCapture → Captures”中访问。running 表示尚未正常结束，可能是拍摄中或上次中断。请勿删除 App，卸载会删除本机数据。")
                        .font(.caption)
                }
                ForEach(camera.archives) { archive in
                    VStack(alignment: .leading, spacing: 8) {
                        Text(archive.url.lastPathComponent).font(.caption.monospaced()).textSelection(.enabled)
                        Text("\(archive.count) 张已记录 · \(archive.status)").font(.subheadline)
                        Button("导出此组 ZIP") {
                            camera.export(archive)
                        }.disabled(camera.exporting)
                        Button("将此组同步到当前 Mac 会话") {
                            MacSync.shared.enqueueArchive(archive.url)
                        }.disabled(camera.busy || camera.exporting)
                    }.padding(.vertical, 5)
                }
                if camera.archives.isEmpty { Text("还没有拍摄记录") }
                if camera.exporting { ProgressView("正在打包，请稍候…") }
            }
            .navigationTitle("原始拍摄文件")
            .toolbar { Button("完成") { showArchives = false }.disabled(camera.exporting) }
            .sheet(item: $camera.sharedExport) { export in ExportSheet(url: export.url) }
        }
        .interactiveDismissDisabled(camera.exporting)
    }

    private func exposureText(_ seconds: Double) -> String {
        seconds >= 0.1 ? String(format: "%.3f s", seconds) : String(format: "1/%.0f s", 1 / max(seconds, 0.0000001))
    }
}

private extension View {
    func cardStyle() -> some View {
        padding(16).frame(maxWidth: .infinity, alignment: .leading)
            .background(Color.white.opacity(0.045))
            .clipShape(RoundedRectangle(cornerRadius: 16))
    }
}
