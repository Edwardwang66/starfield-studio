"""Audit an exported StarCapture folder using only Python's standard library.

This verifies file/log consistency and TIFF headers, not pixel decodability or
astronomical quality. Always open a real DNG in a RAW-capable viewer as well.
"""
import argparse
import json
import math
import struct
from pathlib import Path


def audit(directory):
    root = Path(directory)
    errors, warnings, frames = [], [], []
    report = {"folder": str(root), "errors": errors, "warnings": warnings}
    try:
        manifest = json.loads((root / "session.json").read_text(encoding="utf-8-sig"))
        if not isinstance(manifest, dict):
            raise ValueError("session.json must be an object")
    except (OSError, ValueError) as error:
        errors.append(f"Cannot read session.json: {error}")
        return report
    report["status"] = manifest.get("status")
    if manifest.get("schema_version") != 1:
        errors.append("Unsupported or missing schema_version")
    if manifest.get("status") not in {"completed", "stopped"}:
        errors.append(f"Session did not close successfully: {manifest.get('status')}")
    try:
        lines = (root / "frames.jsonl").read_text(encoding="utf-8-sig").splitlines()
        for number, line in enumerate(lines, 1):
            if not line.strip():
                continue
            try:
                frame = json.loads(line)
                if not isinstance(frame, dict):
                    raise ValueError("frame must be an object")
                frames.append(frame)
            except ValueError as error:
                errors.append(f"Invalid frame log line {number}: {error}")
    except OSError as error:
        errors.append(f"Cannot read frames.jsonl: {error}")
    report["frames_recorded"] = len(frames)
    if manifest.get("saved_frames") != len(frames):
        errors.append("Manifest saved_frames differs from frame log count")
    if manifest.get("status") == "completed" and manifest.get("planned_frames") != len(frames):
        errors.append("Completed session did not save its planned frame count")

    seen = set()
    exposures = []
    for expected, frame in enumerate(frames, 1):
        name = frame.get("filename", "")
        if not isinstance(name, str) or not name or "/" in name or "\\" in name or name in {".", ".."}:
            errors.append(f"Frame {expected}: unsafe filename")
            continue
        if name in seen:
            errors.append(f"Duplicate frame filename: {name}")
        seen.add(name)
        if frame.get("index") != expected:
            errors.append(f"Nonsequential index at frame {expected}")
        if frame.get("raw_mode") != manifest.get("raw_mode"):
            errors.append(f"RAW mode changed in {name}")
        path = root / name
        # Reject symlinks too: inspection never follows paths outside this capture.
        if path.is_symlink():
            errors.append(f"Unexpected symbolic link: {name}")
            continue
        try:
            size = path.stat().st_size
            if size != frame.get("bytes"):
                errors.append(f"Byte count mismatch: {name}")
            with path.open("rb") as handle:
                header = handle.read(16)
            if len(header) < 8 or header[:2] not in (b"II", b"MM"):
                errors.append(f"Missing TIFF/DNG header: {name}")
                continue
            endian = "<" if header[:2] == b"II" else ">"
            magic = struct.unpack(endian + "H", header[2:4])[0]
            if magic == 42:
                offset = struct.unpack(endian + "I", header[4:8])[0]
                if offset < 8 or offset + 2 > size:
                    errors.append(f"Invalid first TIFF directory offset: {name}")
            elif magic == 43 and len(header) >= 16:
                offset = struct.unpack(endian + "Q", header[8:16])[0]
                if offset < 16 or offset + 8 > size:
                    errors.append(f"Invalid BigTIFF directory offset: {name}")
            else:
                errors.append(f"Invalid TIFF magic: {name}")
        except OSError as error:
            errors.append(f"Missing/unreadable {name}: {error}")
        metadata = frame.get("metadata", {})
        exif = metadata.get("{Exif}", {}) if isinstance(metadata, dict) else {}
        actual = exif.get("ExposureTime") if isinstance(exif, dict) else None
        requested = frame.get("requested_exposure_seconds")
        if isinstance(actual, (int, float)) and math.isfinite(actual) and actual > 0:
            exposures.append(actual)
            if isinstance(requested, (int, float)) and math.isfinite(requested) and requested > 0:
                if abs(actual - requested) > max(0.001, 0.05 * requested):
                    warnings.append(f"{name}: EXIF exposure {actual}s differs from requested {requested}s")
        else:
            warnings.append(f"{name}: no numeric EXIF ExposureTime; verify original DNG metadata")
    actual_names = {path.name for path in root.glob("*.dng")}
    for name in sorted(actual_names - seen):
        errors.append(f"Unlogged DNG (possible interrupted save): {name}")
    if exposures:
        report["exif_exposure_range_seconds"] = [min(exposures), max(exposures)]
    report["scope"] = "File/log consistency only; not a RAW pixel decoder or optical-quality test."
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, help="Extracted session folder containing session.json")
    args = parser.parse_args()
    report = audit(args.folder)
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 1 if report["errors"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
