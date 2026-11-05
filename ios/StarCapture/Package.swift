// swift-tools-version: 5.9
import PackageDescription

let package = Package(
    name: "StarCaptureCore",
    products: [.library(name: "StarCaptureCore", targets: ["StarCaptureCore"])],
    targets: [
        .target(name: "StarCaptureCore", path: "StarCapture/Core"),
        .testTarget(name: "StarCaptureCoreTests", dependencies: ["StarCaptureCore"], path: "Tests")
    ]
)
