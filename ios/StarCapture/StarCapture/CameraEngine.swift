import AVFoundation
import Combine
import CoreMotion
import UIKit

final class CameraEngine: NSObject, ObservableObject, AVCapturePhotoCaptureDelegate {
    @Published private(set) var capabilities = CameraCapabilities()
    @Published private(set) var ready = false
    @Published private(set) var busy = false
    @Published private(set) var status = "准备相机…"
    @Published private(set) var saved = 0
    @Published private(set) var thermal = ""
    @Published private(set) var archives: [CaptureArchive] = []
    @Published private(set) var exporting = false
    @Published var errorMessage: String?
    @Published var sharedExport: SharedExport?

    let session = AVCaptureSession()
    private let queue = DispatchQueue(label: "StarCapture.camera", qos: .userInitiated)
    private let exportQueue = DispatchQueue(label: "StarCapture.export", qos: .utility)
    private let output = AVCapturePhotoOutput()
    private let motion = CMMotionManager()
    private let motionQueue = OperationQueue()
    private var device: AVCaptureDevice?
    private var limits = CameraCapabilities()
    private var configured = false
    private var controlsPending = false
    private var controlToken = UUID()
    private var run: Run?
    private var pending: Pending?
    private var observers: [NSObjectProtocol] = []
    private var appActive = true

    private final class Run {
        let id = UUID()
        let plan: CapturePlan
        let store: SessionStore
        let uptimeOrigin = ProcessInfo.processInfo.systemUptime
        let hostOrigin = CMTimeGetSeconds(CMClockGetTime(CMClockGetHostTimeClock()))
        let sessionOrigin: Double?
        var progress: BurstProgress
        init(plan: CapturePlan, store: SessionStore, masterClock: CMClock?) {
            self.plan = plan; self.store = store
            sessionOrigin = masterClock.map { CMTimeGetSeconds(CMClockGetTime($0)) }
            progress = BurstProgress(target: plan.frames)
        }
    }

    private final class Pending {
        let captureID: Int64
        let runID: UUID
        let index: Int
        var record: [String: Any]
        var saved = false
        var failure: String?
        init(captureID: Int64, runID: UUID, index: Int, record: [String: Any]) {
            self.captureID = captureID; self.runID = runID
            self.index = index; self.record = record
        }
    }

    override init() {
        super.init()
        motionQueue.maxConcurrentOperationCount = 1
        let center = NotificationCenter.default
        observers.append(center.addObserver(forName: AVCaptureSession.wasInterruptedNotification,
                                             object: session, queue: nil) { [weak self] _ in
            self?.queue.async { self?.interrupt("相机被系统中断；已保存的文件保留。") }
        })
        observers.append(center.addObserver(forName: AVCaptureSession.runtimeErrorNotification,
                                             object: session, queue: nil) { [weak self] note in
            let message = (note.userInfo?[AVCaptureSessionErrorKey] as? NSError)?.localizedDescription ?? "相机会话错误"
            self?.queue.async { self?.interrupt(message) }
        })
        observers.append(center.addObserver(forName: ProcessInfo.thermalStateDidChangeNotification,
                                             object: nil, queue: nil) { [weak self] _ in
            self?.queue.async {
                self?.updateThermal()
                if ProcessInfo.processInfo.thermalState == .critical {
                    self?.interrupt("设备温度达到 critical，已停止本次拍摄。")
                }
            }
        })
    }

    private func publish(_ update: @escaping () -> Void) { DispatchQueue.main.async(execute: update) }

    func prepare() {
        switch AVCaptureDevice.authorizationStatus(for: .video) {
        case .authorized:
            queue.async { self.configureAndStart() }
        case .notDetermined:
            AVCaptureDevice.requestAccess(for: .video) { allowed in
                if allowed { self.queue.async { self.configureAndStart() } }
                else { self.showError("请在系统设置中允许 StarCapture 使用相机。") }
            }
        default:
            showError("没有相机权限。请到设置 → StarCapture → 相机，允许访问。")
        }
        refreshArchives()
    }

    private func configureAndStart() {
        guard appActive, run == nil, pending == nil else { return }
        do {
            if !configured {
                guard let camera = AVCaptureDevice.default(.builtInWideAngleCamera, for: .video, position: .back) else {
                    throw CaptureError.message("找不到后置主摄。模拟器无法验证 RAW 拍摄。")
                }
                let input = try AVCaptureDeviceInput(device: camera)
                session.beginConfiguration()
                session.sessionPreset = .photo
                guard session.canAddInput(input), session.canAddOutput(output) else {
                    session.commitConfiguration()
                    throw CaptureError.message("无法建立相机输入与照片输出。")
                }
                session.addInput(input)
                session.addOutput(output)
                output.maxPhotoQualityPrioritization = .quality
                output.isAppleProRAWEnabled = output.isAppleProRAWSupported
                let dimensions = camera.activeFormat.supportedMaxPhotoDimensions.sorted {
                    Int64($0.width) * Int64($0.height) < Int64($1.width) * Int64($1.height)
                }
                if let selected = dimensions.first(where: { Int64($0.width) * Int64($0.height) >= 8_000_000 }) ?? dimensions.last {
                    output.maxPhotoDimensions = selected
                }
                session.commitConfiguration()
                device = camera
                configured = true
            }
            if !session.isRunning { session.startRunning() }
            guard let camera = device, camera.isExposureModeSupported(.custom) else {
                throw CaptureError.message("当前相机不支持手动曝光。")
            }
            var modes: [RawMode] = []
            if output.availableRawPhotoPixelFormatTypes.contains(where: { AVCapturePhotoOutput.isBayerRAWPixelFormat($0) }) { modes.append(.bayer) }
            if output.availableRawPhotoPixelFormatTypes.contains(where: { AVCapturePhotoOutput.isAppleProRAWPixelFormat($0) }) { modes.append(.proRAW) }
            let minDuration = CMTimeGetSeconds(camera.activeFormat.minExposureDuration)
            let maxDuration = CMTimeGetSeconds(camera.activeFormat.maxExposureDuration)
            guard !modes.isEmpty, minDuration.isFinite, maxDuration.isFinite, minDuration > 0, maxDuration >= minDuration,
                  output.maxPhotoDimensions.width > 0, output.maxPhotoDimensions.height > 0 else {
                throw CaptureError.message("当前主摄配置没有可用 RAW 或有效曝光范围；不会改存 JPEG。")
            }
            limits = CameraCapabilities(name: camera.localizedName, minExposure: minDuration,
                maxExposure: maxDuration, minISO: camera.activeFormat.minISO, maxISO: camera.activeFormat.maxISO,
                rawModes: modes, manualFocus: camera.isLockingFocusWithCustomLensPositionSupported,
                dimensions: "\(output.maxPhotoDimensions.width) × \(output.maxPhotoDimensions.height)")
            let snapshot = limits
            publish {
                self.capabilities = snapshot
                self.ready = true
                self.status = "主摄已就绪 · 先拍 1 张检查对焦和文件"
            }
            updateThermal()
        } catch { publish { self.ready = false }; showError(error.localizedDescription) }
    }

    func apply(_ plan: CapturePlan) {
        queue.async {
            guard self.run == nil, self.pending == nil, !self.controlsPending else { return }
            self.applyControls(plan) { result in
                if case .success = result { self.publish { self.status = "曝光、对焦及白平衡已锁定；检查亮星是否最小。" } }
                if case .failure(let error) = result { self.showError(error.localizedDescription) }
            }
        }
    }

    private func applyControls(_ plan: CapturePlan, completion: @escaping (Result<Void, Error>) -> Void) {
        do {
            try plan.validate(limits)
            guard let camera = device, session.isRunning, appActive,
                  camera.isLockingFocusWithCustomLensPositionSupported,
                  camera.isWhiteBalanceModeSupported(.locked) else {
                throw CaptureError.message("相机未运行，或当前设备不支持所需的对焦／白平衡锁定。")
            }
            try camera.lockForConfiguration()
            defer { camera.unlockForConfiguration() }
            controlsPending = true
            let token = UUID()
            controlToken = token
            publish { self.busy = true; self.status = "正在应用并等待相机参数生效…" }
            camera.videoZoomFactor = 1
            camera.isSubjectAreaChangeMonitoringEnabled = false
            if camera.hasTorch { camera.torchMode = .off }
            camera.whiteBalanceMode = .locked
            let group = DispatchGroup()
            var duration = CMTime(seconds: plan.exposure, preferredTimescale: 1_000_000_000)
            // Rational CMTime limits can lie just below a rounded Double value.
            if CMTimeCompare(duration, camera.activeFormat.minExposureDuration) < 0 { duration = camera.activeFormat.minExposureDuration }
            if CMTimeCompare(duration, camera.activeFormat.maxExposureDuration) > 0 { duration = camera.activeFormat.maxExposureDuration }
            group.enter()
            camera.setExposureModeCustom(duration: duration, iso: plan.iso) { _ in group.leave() }
            group.enter()
            camera.setFocusModeLocked(lensPosition: plan.focus) { _ in group.leave() }
            group.notify(queue: queue) {
                guard self.controlsPending, self.controlToken == token else { return }
                self.controlsPending = false
                let capturing = self.run != nil
                self.publish { self.busy = capturing }
                completion(.success(()))
            }
            queue.asyncAfter(deadline: .now() + max(10, plan.exposure * 3 + 5)) {
                guard self.controlsPending, self.controlToken == token else { return }
                self.controlsPending = false
                let capturing = self.run != nil
                self.publish { self.busy = capturing }
                completion(.failure(CaptureError.message("等待手动参数生效超时；请重新准备相机。")))
            }
        } catch { completion(.failure(error)) }
    }

    func start(_ plan: CapturePlan) {
        queue.async {
            guard self.run == nil, self.pending == nil, !self.controlsPending else { return }
            do {
                try plan.validate(self.limits)
                guard self.session.isRunning, self.appActive, let camera = self.device else {
                    throw CaptureError.message("相机尚未准备好。")
                }
                let store = try SessionStore(plan: plan, device: [
                    "camera_name": camera.localizedName, "camera_type": camera.deviceType.rawValue,
                    "system_version": ProcessInfo.processInfo.operatingSystemVersionString,
                    "requested_max_dimensions": self.limits.dimensions,
                    "min_exposure_seconds": self.limits.minExposure, "max_exposure_seconds": self.limits.maxExposure,
                    "min_iso": self.limits.minISO, "max_iso": self.limits.maxISO
                ])
                let context = Run(plan: plan, store: store, masterClock: self.session.masterClock)
                self.run = context
                self.publish {
                    self.busy = true; self.saved = 0; self.errorMessage = nil
                    UIApplication.shared.isIdleTimerDisabled = true
                }
                self.applyControls(plan) { result in
                    guard self.run?.id == context.id else { return }
                    switch result {
                    case .success:
                        self.startMotionIfRequested(context)
                        guard self.run?.id == context.id else { return }
                        self.publish { self.status = "等待 \(Int(plan.delay)) 秒后开始 · \(plan.frames) 张" }
                        self.scheduleFrame(after: plan.delay, runID: context.id)
                    case .failure(let error):
                        self.finishRun(status: "failed", reason: error.localizedDescription)
                    }
                }
            } catch { self.showError(error.localizedDescription) }
        }
    }

    private func scheduleFrame(after delay: Double, runID: UUID) {
        queue.asyncAfter(deadline: .now() + delay) {
            guard self.run?.id == runID else { return }
            self.captureNext()
        }
    }

    private func captureNext() {
        guard let context = run, let camera = device, pending == nil else { return }
        guard appActive, session.isRunning else { finishRun(status: "failed", reason: "相机会话已停止。"); return }
        guard context.progress.beginFrame() else { return }
        let isBayer = context.plan.mode == .bayer
        guard let rawFormat = output.availableRawPhotoPixelFormatTypes.first(where: {
            isBayer ? AVCapturePhotoOutput.isBayerRAWPixelFormat($0) : AVCapturePhotoOutput.isAppleProRAWPixelFormat($0)
        }) else { finishRun(status: "failed", reason: "所选 RAW 格式已不可用。"); return }
        let settings = AVCapturePhotoSettings(rawPixelFormatType: rawFormat)
        if let connection = output.connection(with: .video), connection.isVideoRotationAngleSupported(90) {
            connection.videoRotationAngle = 90
        }
        settings.maxPhotoDimensions = output.maxPhotoDimensions
        settings.photoQualityPrioritization = .speed
        // AVCapturePhotoSettings defaults to flash off; do not request flash.
        let index = context.progress.saved + 1
        let gains = camera.deviceWhiteBalanceGains
        var record: [String: Any] = [
            "request_utc": SessionStore.utc(), "raw_mode": context.plan.mode.rawValue,
            "raw_pixel_format": rawFormat, "requested_exposure_seconds": context.plan.exposure,
            "requested_iso": context.plan.iso, "device_exposure_seconds_at_request": CMTimeGetSeconds(camera.exposureDuration),
            "device_iso_at_request": camera.iso, "lens_position_at_request": camera.lensPosition,
            "lens_aperture_at_request": camera.lensAperture,
            "white_balance_gains_at_request": [gains.redGain, gains.greenGain, gains.blueGain],
            "elapsed_seconds_at_request": ProcessInfo.processInfo.systemUptime - context.uptimeOrigin,
            "host_elapsed_seconds_at_request": CMTimeGetSeconds(CMClockGetTime(CMClockGetHostTimeClock())) - context.hostOrigin,
            "thermal_state_at_request": ProcessInfo.processInfo.thermalState.rawValue
        ]
        if let clock = session.masterClock, let origin = context.sessionOrigin {
            record["session_elapsed_seconds_at_request"] = CMTimeGetSeconds(CMClockGetTime(clock)) - origin
        }
        let request = Pending(captureID: settings.uniqueID, runID: context.id, index: index, record: record)
        pending = request
        publish { self.status = "正在拍摄 \(index) / \(context.plan.frames) · RAW 写入后继续" }
        output.capturePhoto(with: settings, delegate: self)
        queue.asyncAfter(deadline: .now() + max(45, context.plan.exposure * 3 + 20)) {
            guard self.pending?.captureID == request.captureID else { return }
            self.interrupt("照片回调超时；已保存的文件保留。请重新打开 App 检查相机。")
        }
    }

    func photoOutput(_ output: AVCapturePhotoOutput, didFinishProcessingPhoto photo: AVCapturePhoto, error: Error?) {
        queue.async {
            guard let request = self.pending, request.captureID == photo.resolvedSettings.uniqueID,
                  let context = self.run, context.id == request.runID else { return }
            do {
                if let error { throw error }
                guard photo.isRawPhoto, !request.saved, let data = photo.fileDataRepresentation(), !data.isEmpty else {
                    throw CaptureError.message("没有收到有效 RAW 数据。")
                }
                var record = request.record
                record["callback_utc"] = SessionStore.utc()
                if let origin = context.sessionOrigin {
                    record["photo_session_elapsed_seconds"] = CMTimeGetSeconds(photo.timestamp) - origin
                }
                record["metadata"] = photo.metadata
                record["raw_width"] = photo.resolvedSettings.rawPhotoDimensions.width
                record["raw_height"] = photo.resolvedSettings.rawPhotoDimensions.height
                try context.store.saveFrame(data: data, index: request.index, record: record)
                request.saved = true
                self.publish { self.saved = request.index }
            } catch { request.failure = error.localizedDescription }
        }
    }

    func photoOutput(_ output: AVCapturePhotoOutput, didFinishCaptureFor resolvedSettings: AVCaptureResolvedPhotoSettings, error: Error?) {
        queue.async {
            guard let request = self.pending, request.captureID == resolvedSettings.uniqueID else { return }
            self.pending = nil
            guard let context = self.run, context.id == request.runID else { return }
            let failure = request.failure ?? error?.localizedDescription
            let outcome = context.progress.finishFrame(success: request.saved && failure == nil)
            switch outcome {
            case .scheduleNext: self.scheduleFrame(after: context.plan.gap, runID: context.id)
            case .completed: self.finishRun(status: "completed", reason: nil)
            case .stopped: self.finishRun(status: "stopped", reason: "用户停止；当前帧保存完成。")
            case .failed: self.finishRun(status: "failed", reason: failure ?? "RAW 文件未成功保存。")
            case .ignore: break
            }
        }
    }

    func stop() {
        queue.async {
            guard let context = self.run else { return }
            if context.progress.requestStop() {
                self.finishRun(status: "stopped", reason: "用户停止。")
            } else { self.publish { self.status = "正在停止：等待当前 RAW 保存完成…" } }
        }
    }

    private func finishRun(status: String, reason: String?) {
        guard let context = run else { return }
        motion.stopDeviceMotionUpdates()
        var closingError: String?
        do { try context.store.finish(status: status, reason: reason) }
        catch { closingError = "文件夹结束记录未写入：\(error.localizedDescription)。已有 DNG 保留。" }
        run = nil
        let applying = controlsPending
        let problem = closingError ?? (status == "failed" ? reason : nil)
        publish {
            self.busy = applying
            UIApplication.shared.isIdleTimerDisabled = false
            self.status = status == "completed" ? "拍摄完成 · 原始文件已保存" : "本组已结束 · 已有文件保留"
            if let problem { self.errorMessage = problem }
        }
        refreshArchivesOnQueue()
    }

    private func interrupt(_ reason: String) {
        controlToken = UUID()
        controlsPending = false
        run?.progress.abort()
        finishRun(status: "failed", reason: reason)
        publish { self.ready = false; self.busy = false; self.status = reason; self.errorMessage = reason }
        // Preserve the pending ID until its callback arrives: never overlap captures.
    }

    func setActive(_ active: Bool) {
        queue.async {
            self.appActive = active
            if active { self.configureAndStart() }
            else {
                if self.run != nil { self.interrupt("App 离开前台，已结束本组；返回后请手动开始新组。") }
                if self.pending == nil, self.session.isRunning { self.session.stopRunning() }
            }
        }
    }

    private func startMotionIfRequested(_ context: Run) {
        guard context.plan.recordMotion else { return }
        guard motion.isDeviceMotionAvailable,
              CMMotionManager.availableAttitudeReferenceFrames().contains(.xArbitraryZVertical) else {
            try? context.store.setDetail("motion_status", "unavailable")
            return
        }
        do { try context.store.startMotion() }
        catch { finishRun(status: "failed", reason: error.localizedDescription); return }
        motion.deviceMotionUpdateInterval = 0.1
        motion.startDeviceMotionUpdates(using: .xArbitraryZVertical, to: motionQueue) { [weak self] data, error in
            self?.queue.async {
                guard let self, self.run?.id == context.id else { return }
                if let error {
                    self.motion.stopDeviceMotionUpdates()
                    try? context.store.setDetail("motion_status", "error: \(error.localizedDescription)")
                    return
                }
                guard let data else { return }
                let q = data.attitude.quaternion, r = data.rotationRate, g = data.gravity
                let values = [data.timestamp - context.uptimeOrigin, q.x, q.y, q.z, q.w, r.x, r.y, r.z, g.x, g.y, g.z]
                let line = values.map { String($0) }.joined(separator: ",") + "\n"
                do { try context.store.appendMotion(line) }
                catch { self.finishRun(status: "failed", reason: "姿态记录写入失败：\(error.localizedDescription)") }
            }
        }
    }

    func refreshArchives() { queue.async { self.refreshArchivesOnQueue() } }
    private func refreshArchivesOnQueue() {
        let items = SessionStore.archives()
        publish { self.archives = items }
    }

    func export(_ archive: CaptureArchive) {
        guard !busy, !exporting else { return }
        exporting = true
        exportQueue.async {
            do {
                let url = try SessionStore.makeExport(of: archive.url)
                self.publish { self.exporting = false; self.sharedExport = SharedExport(url: url) }
            } catch { self.publish { self.exporting = false; self.errorMessage = error.localizedDescription } }
        }
    }

    private func updateThermal() {
        let labels = ["正常", "温暖", "较热 · 留意噪声", "过热"]
        let value = ProcessInfo.processInfo.thermalState.rawValue
        publish { self.thermal = labels[min(max(value, 0), labels.count - 1)] }
    }

    private func showError(_ message: String) { publish { self.errorMessage = message; self.status = message } }

    deinit {
        motion.stopDeviceMotionUpdates()
        for observer in observers { NotificationCenter.default.removeObserver(observer) }
    }
}
