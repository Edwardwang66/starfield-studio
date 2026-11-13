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
                        Button(enlarged ? "Reset preview" : "3× focus preview") { enlarged.toggle() }
                            .buttonStyle(.bordered).padding(10)
                    }
                    .background(Color.black)
                    .clipShape(RoundedRectangle(cornerRadius: 16))
                    Text("Preview zoom does not change the captured field of view. This app saves RAW sequences; it does not stack them.")
                        .font(.caption).foregroundStyle(.secondary)
                    statusCard
                    MacSyncView()
                    controlCard
                    sequenceCard
                    actionButtons
                    Text("Keep the app open. Going to the Home Screen, locking your phone, or receiving a call may end this sequence. Saved files are kept.")
                        .font(.caption).foregroundStyle(.secondary)
                    Button { camera.refreshArchives(); showArchives = true } label: {
                        Label("Captures & ZIP export", systemImage: "folder")
                            .frame(maxWidth: .infinity).padding(.vertical, 8)
                    }.buttonStyle(.bordered).disabled(camera.busy || camera.exporting)
                    if camera.exporting { ProgressView("Packaging original files…") }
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
            .alert("Capture notice", isPresented: Binding(get: { camera.errorMessage != nil },
                                                  set: { if !$0 { camera.errorMessage = nil } })) {
                Button("OK", role: .cancel) { camera.errorMessage = nil }
            } message: { Text(camera.errorMessage ?? "") }
            .sheet(isPresented: $showArchives) { archiveList }
        }
    }

    private var header: some View {
        HStack(alignment: .top) {
            VStack(alignment: .leading, spacing: 5) {
                Text("STAR CAPTURE").font(.caption.weight(.bold)).tracking(3).foregroundStyle(accent)
                Text("Keep every frame of starlight").font(.title2.weight(.semibold))
                Text("Main camera · RAW sequences · Tripod").font(.caption).foregroundStyle(.secondary)
            }
            Spacer()
            Image(systemName: "sparkles").font(.title).foregroundStyle(accent)
        }
    }

    private var statusCard: some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack {
                Text(camera.busy ? "Saved: \(camera.saved) frames" : "\(camera.capabilities.name)")
                    .font(.headline.monospacedDigit())
                Spacer()
                Text(camera.thermal).font(.caption).foregroundStyle(.secondary)
            }
            Text(camera.status).font(.subheadline)
            if !camera.ready {
                Button("Prepare camera again") { camera.prepare() }.disabled(camera.busy)
            }
        }.cardStyle()
    }

    private var controlCard: some View {
        VStack(alignment: .leading, spacing: 14) {
            Text("01 / Camera settings").font(.caption.weight(.semibold)).foregroundStyle(accent)
            Picker("RAW format", selection: $plan.mode) {
                ForEach(camera.capabilities.rawModes) { mode in Text(mode.title).tag(mode) }
            }
            if plan.mode == .proRAW {
                Text("ProRAW includes Apple computational processing. Treat it separately from Bayer RAW data.")
                    .font(.caption).foregroundStyle(.orange)
            }
            HStack {
                Text("Exposure per frame")
                Spacer()
                Text(exposureText(plan.exposure)).monospacedDigit()
                Button("Max") { plan.exposure = camera.capabilities.maxExposure }.font(.caption)
            }
            Slider(value: Binding(get: { log10(max(plan.exposure, camera.capabilities.minExposure)) },
                                  set: { plan.exposure = min(max(pow(10, $0), camera.capabilities.minExposure), camera.capabilities.maxExposure) }),
                   in: log10(camera.capabilities.minExposure)...log10(max(camera.capabilities.maxExposure, camera.capabilities.minExposure * 1.001)))
            Text("Hardware range: \(exposureText(camera.capabilities.minExposure))–\(exposureText(camera.capabilities.maxExposure)). This is not the total capture time of Apple's Night mode.")
                .font(.caption).foregroundStyle(.secondary)
            HStack { Text("ISO"); Spacer(); Text("\(Int(plan.iso))").monospacedDigit() }
            Slider(value: $plan.iso, in: camera.capabilities.minISO...max(camera.capabilities.maxISO, camera.capabilities.minISO + 1))
            HStack { Text("Manual focus position"); Spacer(); Text(String(format: "%.3f", plan.focus)).monospacedDigit() }
            Slider(value: $plan.focus, in: 0...1, step: 0.001)
            Text("0–1 is lens position, not distance in meters. Adjust until a bright star is smallest and sharpest; 1 may not be exact infinity focus.")
                .font(.caption).foregroundStyle(.secondary)
            Button("Apply settings to preview") { camera.apply(plan) }
                .buttonStyle(.bordered).frame(maxWidth: .infinity)
            Text("The main camera stays at 1×. Applying settings locks white balance. Aperture is set by the device configuration and recorded; it is not adjustable here.")
                .font(.caption).foregroundStyle(.secondary)
        }
        .cardStyle()
        .disabled(!camera.ready || camera.busy || camera.exporting)
    }

    private var sequenceCard: some View {
        VStack(alignment: .leading, spacing: 14) {
            Text("02 / Capture sequence").font(.caption.weight(.semibold)).foregroundStyle(accent)
            HStack {
                Text("Target name")
                TextField("sky01", text: $plan.label)
                    .multilineTextAlignment(.trailing).textInputAutocapitalization(.never)
                    .autocorrectionDisabled()
            }
            Picker("Frame type", selection: $plan.kind) {
                Text("Light frames").tag("light")
                Text("Dark frames").tag("dark")
            }.pickerStyle(.segmented)
            Picker("Frame count", selection: $plan.frames) {
                ForEach([1, 16, 32, 64], id: \.self) { Text("\($0)").tag($0) }
            }.pickerStyle(.segmented)
            Stepper("Start delay: \(Int(plan.delay)) s", value: $plan.delay, in: 0...30, step: 1)
            Stepper("Delay after saving: \(String(format: "%.1f", plan.gap)) s", value: $plan.gap, in: 0...10, step: 0.5)
            Toggle("Record relative orientation · 10 Hz", isOn: $plan.recordMotion)
            Text("Each frame is saved before the next capture starts. Total time includes readout, processing, and writing. Orientation is relative, not an absolute sky direction.")
                .font(.caption).foregroundStyle(.secondary)
        }.cardStyle().disabled(camera.busy || camera.exporting)
    }

    private var actionButtons: some View {
        HStack(spacing: 12) {
            Button {
                camera.start(plan)
            } label: {
                Label(plan.frames == 1 ? "Capture test frame" : "Capture \(plan.frames) frames", systemImage: "camera.aperture")
                    .font(.headline).frame(maxWidth: .infinity).padding(.vertical, 12)
            }.buttonStyle(.borderedProminent).disabled(!camera.ready || camera.busy || camera.exporting)
            if camera.busy {
                Button("Stop") { camera.stop() }
                    .font(.headline).padding(.vertical, 12).buttonStyle(.bordered)
            }
        }
    }

    private var archiveList: some View {
        NavigationStack {
            List {
                Section {
                    Text("Also available in Files → On My iPhone → StarCapture → Captures. A running status means the sequence is active or was interrupted before it closed. Deleting the app deletes its local data.")
                        .font(.caption)
                }
                ForEach(camera.archives) { archive in
                    VStack(alignment: .leading, spacing: 8) {
                        Text(archive.url.lastPathComponent).font(.caption.monospaced()).textSelection(.enabled)
                        Text("Recorded: \(archive.count) frames · \(archive.status)").font(.subheadline)
                        Button("Export sequence as ZIP") {
                            camera.export(archive)
                        }.disabled(camera.exporting)
                        Button("Sync sequence to current Mac session") {
                            MacSync.shared.enqueueArchive(archive.url)
                        }.disabled(camera.busy || camera.exporting)
                    }.padding(.vertical, 5)
                }
                if camera.archives.isEmpty { Text("No captures yet") }
                if camera.exporting { ProgressView("Packaging files…") }
            }
            .navigationTitle("Original captures")
            .toolbar { Button("Done") { showArchives = false }.disabled(camera.exporting) }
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
