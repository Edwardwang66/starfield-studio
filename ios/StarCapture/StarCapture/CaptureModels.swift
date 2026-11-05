import Foundation

enum RawMode: String, CaseIterable, Identifiable {
    case bayer = "bayer_raw"
    case proRAW = "apple_proraw"
    var id: String { rawValue }
    var title: String { self == .bayer ? "Bayer RAW · 推荐" : "Apple ProRAW · 已处理" }
}

struct CameraCapabilities {
    var name = "正在检测相机"
    var minExposure = 0.0001
    var maxExposure = 1.0
    var minISO: Float = 25
    var maxISO: Float = 1600
    var rawModes: [RawMode] = []
    var manualFocus = false
    var dimensions = ""
}

struct CapturePlan {
    var mode: RawMode = .bayer
    var exposure = 1.0
    var iso: Float = 800
    var focus: Float = 0.95
    var frames = 32
    var delay = 5.0
    var gap = 0.5
    var kind = "light"
    var label = "sky01"
    var recordMotion = false

    func validate(_ limits: CameraCapabilities) throws {
        guard limits.rawModes.contains(mode) else { throw CaptureError.message("当前主摄不支持所选 RAW 格式。") }
        guard exposure.isFinite, exposure >= limits.minExposure, exposure <= limits.maxExposure,
              iso.isFinite, iso >= limits.minISO, iso <= limits.maxISO,
              focus.isFinite, (0...1).contains(focus), (1...256).contains(frames),
              delay.isFinite, (0...30).contains(delay), gap.isFinite, (0...60).contains(gap),
              ["light", "dark"].contains(kind)
        else { throw CaptureError.message("参数超出设备支持范围，请重新设置。") }
    }
}

enum CaptureError: LocalizedError {
    case message(String)
    var errorDescription: String? {
        switch self { case .message(let message): return message }
    }
}

struct CaptureArchive: Identifiable {
    let url: URL
    let count: Int
    let status: String
    var id: String { url.path }
}

struct SharedExport: Identifiable {
    let id = UUID()
    let url: URL
}
