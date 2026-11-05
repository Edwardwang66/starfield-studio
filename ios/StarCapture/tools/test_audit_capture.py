import json
import tempfile
import unittest
from pathlib import Path
from audit_capture import audit


class CaptureAuditTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent)
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.dng = b"II\x2a\x00\x08\x00\x00\x00" + bytes(64)
        (self.root / "frame_0001.dng").write_bytes(self.dng)
        self.manifest = {"schema_version": 1, "status": "completed", "saved_frames": 1,
                         "planned_frames": 1, "raw_mode": "bayer_raw"}
        self.frame = {"index": 1, "filename": "frame_0001.dng", "bytes": len(self.dng),
                      "raw_mode": "bayer_raw", "requested_exposure_seconds": 1,
                      "metadata": {"{Exif}": {"ExposureTime": 1, "ISOSpeedRatings": [800]}}}
        self.write_logs()

    def write_logs(self):
        (self.root / "session.json").write_text(json.dumps(self.manifest), encoding="utf-8")
        (self.root / "frames.jsonl").write_text(json.dumps(self.frame) + "\n", encoding="utf-8")

    def test_complete_consistent_session(self):
        report = audit(self.root)
        self.assertEqual(report["errors"], [])
        self.assertEqual(report["frames_recorded"], 1)

    def test_missing_frame_is_an_error(self):
        (self.root / "frame_0001.dng").unlink()
        self.assertTrue(audit(self.root)["errors"])

    def test_truncated_data_is_an_error(self):
        (self.root / "frame_0001.dng").write_bytes(b"II")
        self.assertTrue(audit(self.root)["errors"])

    def test_orphan_file_after_interrupted_commit_is_visible(self):
        (self.root / "frame_0002.dng").write_bytes(self.dng)
        self.assertTrue(audit(self.root)["errors"])

    def test_manifest_count_cannot_hide_lost_frame(self):
        self.manifest["saved_frames"] = 2
        self.write_logs()
        self.assertTrue(audit(self.root)["errors"])

    def test_crashed_running_session_is_not_complete(self):
        self.manifest["status"] = "running"
        self.write_logs()
        self.assertTrue(audit(self.root)["errors"])

    def test_stopped_session_can_preserve_valid_partial_data(self):
        self.manifest.update(status="stopped", planned_frames=32)
        self.write_logs()
        self.assertEqual(audit(self.root)["errors"], [])

    def test_metadata_filename_cannot_escape_capture_directory(self):
        self.frame["filename"] = "../outside.dng"
        self.write_logs()
        self.assertTrue(audit(self.root)["errors"])

    def test_exposure_mismatch_is_reported(self):
        self.frame["metadata"]["{Exif}"]["ExposureTime"] = 0.5
        self.write_logs()
        self.assertTrue(audit(self.root)["warnings"])


if __name__ == "__main__":
    unittest.main()
