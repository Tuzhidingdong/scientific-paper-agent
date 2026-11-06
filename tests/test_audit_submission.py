import tempfile
import unittest
from pathlib import Path

from smaf.audit_submission import audit_manifest


class AuditSubmissionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def test_required_file_passes(self):
        (self.root / "manuscript.docx").write_bytes(b"example")
        report = audit_manifest({
            "journal": "Example Journal",
            "files": [{"path": "manuscript.docx", "role": "main manuscript", "requirement": "mandatory"}]
        }, self.root)
        self.assertEqual(report["overall_status"], "FILE_INVENTORY_PASS")
        self.assertEqual(report["summary"]["passed"], 1)

    def test_missing_mandatory_file_fails(self):
        report = audit_manifest({
            "files": [{"path": "cover-letter.docx", "role": "cover letter", "requirement": "mandatory"}]
        }, self.root)
        self.assertEqual(report["overall_status"], "NOT_READY")

    def test_unknown_conditional_requires_author_input(self):
        report = audit_manifest({
            "files": [{"path": "ethics.pdf", "role": "ethics form", "requirement": "conditional", "condition_applies": None}]
        }, self.root)
        self.assertEqual(report["overall_status"], "NEEDS_AUTHOR_INPUT")

    def test_path_traversal_fails(self):
        report = audit_manifest({
            "files": [{"path": "../outside.txt", "role": "unexpected", "requirement": "mandatory"}]
        }, self.root)
        self.assertEqual(report["overall_status"], "NOT_READY")

    def test_optional_missing_is_not_blocking(self):
        report = audit_manifest({
            "files": [{"path": "extra.mp4", "role": "optional video", "requirement": "optional"}]
        }, self.root)
        self.assertEqual(report["overall_status"], "FILE_INVENTORY_PASS")
        self.assertEqual(report["summary"]["optional_missing"], 1)


if __name__ == "__main__":
    unittest.main()
