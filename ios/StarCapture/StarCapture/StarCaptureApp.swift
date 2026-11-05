import SwiftUI

@main
struct StarCaptureApp: App {
    var body: some Scene {
        WindowGroup { CaptureView().preferredColorScheme(.dark) }
    }
}
