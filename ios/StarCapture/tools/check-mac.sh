#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
xcode-select -p
swift test
plutil -lint StarCapture/Info.plist StarCapture/PrivacyInfo.xcprivacy StarCapture.xcodeproj/project.pbxproj
xcodebuild -project StarCapture.xcodeproj -scheme StarCapture -configuration Debug \
  -destination 'generic/platform=iOS' -derivedDataPath .build-ios \
  CODE_SIGNING_ALLOWED=NO build
printf '\nUnsigned device build and core tests passed. Install/run with your Personal Team in Xcode next.\n'
