"""Portable configuration consistency checks; NOT an Xcode/Swift compiler."""
import plistlib
import re
import xml.etree.ElementTree as ET
from pathlib import Path

root = Path(__file__).resolve().parents[1]
project = (root / "StarCapture.xcodeproj/project.pbxproj").read_text(encoding="utf-8")
definitions = re.findall(r"^([0-9A-F]{24}) = \{", project, re.MULTILINE)
assert len(definitions) == len(set(definitions)), "Duplicate project object IDs"
references = set(re.findall(r"\b[0-9A-F]{24}\b", project))
assert references == set(definitions), f"Undefined project IDs: {references - set(definitions)}"
file_paths = re.findall(r'path = "(StarCapture/[^"\n]+)";', project)
assert file_paths, "No source paths in project"
for path in file_paths:
    assert (root / path).is_file(), f"Missing project file {path}"
swift_paths = {str(p.relative_to(root)).replace('\\', '/') for p in (root / 'StarCapture').rglob('*.swift')}
assert swift_paths == {p for p in file_paths if p.endswith('.swift')}, "Swift source/project mismatch"
source_blocks = re.findall(r'isa = PBXSourcesBuildPhase;.*?files = \((.*?)\);', project)
assert len(source_blocks) == 1
assert len(re.findall(r'\b[0-9A-F]{24}\b', source_blocks[0])) == len(swift_paths)
info = plistlib.loads((root / 'StarCapture/Info.plist').read_bytes())
assert info['NSCameraUsageDescription']
assert info['UIFileSharingEnabled'] and info['LSSupportsOpeningDocumentsInPlace']
privacy = plistlib.loads((root / 'StarCapture/PrivacyInfo.xcprivacy').read_bytes())
assert privacy['NSPrivacyTracking'] is False
scheme = ET.parse(root / 'StarCapture.xcodeproj/xcshareddata/xcschemes/StarCapture.xcscheme')
for ref in scheme.findall('.//BuildableReference'):
    assert ref.attrib['BlueprintIdentifier'] in references
print(f'PASS: {len(swift_paths)} app Swift files, {len(definitions)} project objects, privacy/info plists and shared scheme references.')
print('This is structural validation only. Xcode build, Swift tests and device capture are still required.')
