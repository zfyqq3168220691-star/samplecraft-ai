import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from samplecraft.core import Workspace, WorkflowError, digest
from samplecraft.demo import BRIEF, EVIDENCE, REWORK, SAMPLE, draw_image


class WorkflowTest(unittest.TestCase):
    def setUp(self):
        local = Path(__file__).resolve().parents[1] / ".local"
        local.mkdir(exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=local)
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.image = self.root / "source.png"
        draw_image(self.image)
        self.ws = Workspace(self.root / "data.sqlite3")
        self.issue = self.ws.intake(self.image, EVIDENCE)

    def submit(self):
        self.ws.draft(self.issue, BRIEF)
        self.ws.approve(self.issue, "operator")
        self.ws.submit(self.issue, SAMPLE)

    def test_rework_approval_export_survives_reopen(self):
        self.submit()
        self.ws.review(self.issue, 1, "REWORK", "operator", "范围只含反例", ["contrast"])
        self.assertEqual(self.ws.revise(self.issue, 1, REWORK), 2)
        self.ws.review(self.issue, 2, "APPROVE", "operator", "已检查")
        release = self.ws.publish(self.issue)
        self.assertEqual(self.ws.publish(self.issue), release)
        reopened = Workspace(self.root / "data.sqlite3")
        history = reopened.inspect(self.issue)
        self.assertEqual(history["samples"][0]["payload"], SAMPLE)
        self.assertEqual(history["samples"][1]["payload"], SAMPLE | REWORK)
        self.assertEqual([row["decision"] for row in history["reviews"]], ["REWORK", "APPROVE"])
        image_bytes = self.image.read_bytes()
        self.image.unlink()
        destination = self.root / "package.zip"
        reopened.export(release, destination)
        reopened.export(release, destination)
        with zipfile.ZipFile(io.BytesIO(destination.read_bytes())) as bundle:
            manifest = json.loads(bundle.read("manifest.json"))
            self.assertEqual(manifest["sample_version"], 2)
            self.assertEqual(manifest["source"]["observation_kind"], "synthetic_demo")
            self.assertEqual(manifest["asset_sha256"], digest(image_bytes))
            self.assertEqual(bundle.read(manifest["asset_path"]), image_bytes)

    def test_unapproved_states_cannot_publish(self):
        with self.assertRaises(WorkflowError):
            self.ws.submit(self.issue, SAMPLE)
        self.submit()
        with self.assertRaises(WorkflowError):
            self.ws.publish(self.issue)
        self.ws.review(self.issue, 1, "REWORK", "operator", "修改反例", ["contrast"])
        with self.assertRaises(WorkflowError):
            self.ws.publish(self.issue)
        self.assertEqual(self.ws.inspect(self.issue)["releases"], [])

    def test_rework_scope_and_stale_version_are_rejected(self):
        self.submit()
        self.ws.review(self.issue, 1, "REWORK", "operator", "修改反例", ["contrast"])
        with self.assertRaises(WorkflowError):
            self.ws.revise(self.issue, 1, REWORK | {"fact": "另一个结论"})
        self.ws.revise(self.issue, 1, REWORK)
        with self.assertRaises(WorkflowError):
            self.ws.revise(self.issue, 1, REWORK)
        with self.assertRaises(WorkflowError):
            self.ws.review(self.issue, 1, "APPROVE", "operator", "旧版本")
        self.assertEqual(len(self.ws.inspect(self.issue)["samples"]), 2)

    def test_intake_checks_source_and_static_image(self):
        with self.assertRaises(WorkflowError):
            self.ws.intake(self.image, EVIDENCE | {"observation_kind": "imported_model_output"})
        bad = self.root / "bad.png"
        bad.write_bytes(b"not an image")
        with self.assertRaises(WorkflowError):
            self.ws.intake(bad, EVIDENCE)

    def test_export_does_not_replace_existing_content(self):
        self.submit()
        self.ws.review(self.issue, 1, "APPROVE", "operator", "模拟审核")
        release = self.ws.publish(self.issue)
        destination = self.root / "package.zip"
        destination.write_bytes(b"existing archive")
        with self.assertRaises(WorkflowError):
            self.ws.export(release, destination)
        self.assertEqual(destination.read_bytes(), b"existing archive")
