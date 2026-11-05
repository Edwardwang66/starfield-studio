// Reproducible, dependency-free project generation. The generated .xcodeproj
// is shipped: the user does not need Node or a generator on their Mac.
const fs = require('node:fs');
const path = require('node:path');
const crypto = require('node:crypto');
const root = path.resolve(__dirname, '..');
const id = name => crypto.createHash('sha256').update(name).digest('hex').slice(0, 24).toUpperCase();
const sources = ['StarCaptureApp.swift', 'CaptureModels.swift', 'Core/BurstProgress.swift', 'Core/UploadQueue.swift', 'SessionStore.swift', 'CameraEngine.swift', 'CameraPreview.swift', 'CaptureView.swift', 'MacSync.swift', 'MacSyncView.swift'];
const allFiles = [...sources, 'Info.plist', 'PrivacyInfo.xcprivacy'];
const objects = [];
function add(name, value) { objects.push(`${id(name)} = { ${value} };`); }
function ids(names) { return names.map(n => id(n)).join(', ') + ','; }
for (const file of allFiles) {
  const type = file.endsWith('.swift') ? 'sourcecode.swift' : 'text.plist.xml';
  add(`file:${file}`, `isa = PBXFileReference; lastKnownFileType = ${type}; path = "StarCapture/${file}"; sourceTree = SOURCE_ROOT;`);
}
for (const file of [...sources, 'PrivacyInfo.xcprivacy']) {
  add(`build:${file}`, `isa = PBXBuildFile; fileRef = ${id(`file:${file}`)};`);
}
add('product', 'isa = PBXFileReference; explicitFileType = wrapper.application; includeInIndex = 0; path = StarCapture.app; sourceTree = BUILT_PRODUCTS_DIR;');
add('products', `isa = PBXGroup; children = (${id('product')},); name = Products; sourceTree = "<group>";`);
add('mainGroup', `isa = PBXGroup; children = (${ids(allFiles.map(f => `file:${f}`))} ${id('products')},); sourceTree = "<group>";`);
add('sources', `isa = PBXSourcesBuildPhase; buildActionMask = 2147483647; files = (${ids(sources.map(f => `build:${f}`))}); runOnlyForDeploymentPostprocessing = 0;`);
add('resources', `isa = PBXResourcesBuildPhase; buildActionMask = 2147483647; files = (${id('build:PrivacyInfo.xcprivacy')},); runOnlyForDeploymentPostprocessing = 0;`);
add('frameworks', 'isa = PBXFrameworksBuildPhase; buildActionMask = 2147483647; files = (); runOnlyForDeploymentPostprocessing = 0;');
for (const mode of ['Debug', 'Release']) {
  add(`project:${mode}`, `isa = XCBuildConfiguration; buildSettings = { CLANG_ENABLE_MODULES = YES; SDKROOT = iphoneos; IPHONEOS_DEPLOYMENT_TARGET = 17.0; SWIFT_VERSION = 5.0; SWIFT_STRICT_CONCURRENCY = minimal; SWIFT_DEFAULT_ACTOR_ISOLATION = nonisolated; ${mode === 'Debug' ? 'SWIFT_OPTIMIZATION_LEVEL = "-Onone"; DEBUG_INFORMATION_FORMAT = dwarf;' : 'SWIFT_OPTIMIZATION_LEVEL = "-O"; DEBUG_INFORMATION_FORMAT = "dwarf-with-dsym";'} }; name = ${mode};`);
  add(`target:${mode}`, `isa = XCBuildConfiguration; buildSettings = { PRODUCT_NAME = "$(TARGET_NAME)"; PRODUCT_BUNDLE_IDENTIFIER = com.edwardwang.StarCapture; INFOPLIST_FILE = StarCapture/Info.plist; GENERATE_INFOPLIST_FILE = NO; CODE_SIGN_STYLE = Automatic; TARGETED_DEVICE_FAMILY = 1; SUPPORTED_PLATFORMS = "iphoneos iphonesimulator"; SUPPORTS_MACCATALYST = NO; MARKETING_VERSION = 0.1.0; CURRENT_PROJECT_VERSION = 1; ENABLE_USER_SCRIPT_SANDBOXING = YES; LD_RUNPATH_SEARCH_PATHS = ("$(inherited)", "@executable_path/Frameworks",); }; name = ${mode};`);
}
for (const scope of ['project', 'target']) {
  add(`${scope}Configs`, `isa = XCConfigurationList; buildConfigurations = (${id(`${scope}:Debug`)}, ${id(`${scope}:Release`)},); defaultConfigurationIsVisible = 0; defaultConfigurationName = Release;`);
}
add('target', `isa = PBXNativeTarget; buildConfigurationList = ${id('targetConfigs')}; buildPhases = (${id('sources')}, ${id('frameworks')}, ${id('resources')},); buildRules = (); dependencies = (); name = StarCapture; productName = StarCapture; productReference = ${id('product')}; productType = "com.apple.product-type.application";`);
add('project', `isa = PBXProject; attributes = { BuildIndependentTargetsInParallel = YES; LastUpgradeCheck = 1600; TargetAttributes = { ${id('target')} = { CreatedOnToolsVersion = 16.0; }; }; }; buildConfigurationList = ${id('projectConfigs')}; compatibilityVersion = "Xcode 14.0"; developmentRegion = en; hasScannedForEncodings = 0; knownRegions = (en, Base, "zh-Hans",); mainGroup = ${id('mainGroup')}; productRefGroup = ${id('products')}; projectDirPath = ""; projectRoot = ""; targets = (${id('target')},);`);
const projectDir = path.join(root, 'StarCapture.xcodeproj');
fs.mkdirSync(path.join(projectDir, 'xcshareddata', 'xcschemes'), {recursive: true});
fs.writeFileSync(path.join(projectDir, 'project.pbxproj'), `// !$*UTF8*$!\n{ archiveVersion = 1; classes = {}; objectVersion = 56; objects = {\n${objects.join('\n')}\n}; rootObject = ${id('project')}; }\n`);
const ref = `<BuildableReference BuildableIdentifier="primary" BlueprintIdentifier="${id('target')}" BuildableName="StarCapture.app" BlueprintName="StarCapture" ReferencedContainer="container:StarCapture.xcodeproj"/>`;
fs.writeFileSync(path.join(projectDir, 'xcshareddata', 'xcschemes', 'StarCapture.xcscheme'), `<?xml version="1.0" encoding="UTF-8"?>
<Scheme LastUpgradeVersion="1600" version="1.3">
<BuildAction parallelizeBuildables="YES" buildImplicitDependencies="YES"><BuildActionEntries><BuildActionEntry buildForTesting="YES" buildForRunning="YES" buildForProfiling="YES" buildForArchiving="YES" buildForAnalyzing="YES">${ref}</BuildActionEntry></BuildActionEntries></BuildAction>
<TestAction buildConfiguration="Debug" selectedDebuggerIdentifier="Xcode.DebuggerFoundation.Debugger.LLDB" selectedLauncherIdentifier="Xcode.IDEFoundation.Launcher.LLDB" shouldUseLaunchSchemeArgsEnv="YES"><Testables/></TestAction>
<LaunchAction buildConfiguration="Debug" selectedDebuggerIdentifier="Xcode.DebuggerFoundation.Debugger.LLDB" selectedLauncherIdentifier="Xcode.IDEFoundation.Launcher.LLDB" launchStyle="0" useCustomWorkingDirectory="NO" ignoresPersistentStateOnLaunch="NO" debugDocumentVersioning="YES" debugServiceExtension="internal" allowLocationSimulation="YES"><BuildableProductRunnable runnableDebuggingMode="0">${ref}</BuildableProductRunnable></LaunchAction>
<ProfileAction buildConfiguration="Release" shouldUseLaunchSchemeArgsEnv="YES" useCustomWorkingDirectory="NO" debugDocumentVersioning="YES"><BuildableProductRunnable runnableDebuggingMode="0">${ref}</BuildableProductRunnable></ProfileAction>
<AnalyzeAction buildConfiguration="Debug"/><ArchiveAction buildConfiguration="Release" revealArchiveInOrganizer="YES"/>
</Scheme>\n`);
console.log('Generated StarCapture.xcodeproj and shared scheme.');
