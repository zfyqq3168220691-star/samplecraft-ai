import hashlib
import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from samplecraft import batches
from samplecraft.core import Workspace, WorkflowError


class BatchWorkflowTest(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.db = Path(self.directory.name) / "batch.sqlite3"
        self.workspace = Workspace(self.db)
        self.records = list(batches.demo_records())
        self.iteration = batches.create(self.workspace, {"迭代名称": "定向补产"})
        self.group = self.records[0][1]["group"]
        self.correction = self.records[2][1]["group"]
        self.plan = {"objective": "对照对象关系", "vary": "参照对象位置", "preserve": "主体及视角",
                     "stop_condition": "通过人工核验", "coverage": {self.group: 2}}

    def upload(self, content, record):
        return batches.import_item(self.workspace, self.iteration, content, record)

    def route(self, group, decision):
        batches.diagnose(self.workspace, self.iteration, {"group": group, "decision": decision, "reason": "核查原图"})

    def test_partial_retries_are_persistent_and_gate_planning(self):
        keys = [r["key"] for _, r in self.records]
        batches.declare_import(self.workspace, self.iteration, {"keys": keys})
        self.upload(*self.records[0])
        self.upload(*self.records[1])
        self.route(self.group, "PRODUCE")
        self.workspace = Workspace(self.db)
        self.assertEqual(batches.inspect(self.workspace, self.iteration)["pending_imports"], [keys[2]])
        with self.assertRaisesRegex(WorkflowError, "仍未导入"):
            batches.save_plan(self.workspace, self.iteration, self.plan)
        self.assertEqual(self.upload(*self.records[0])["status"], "duplicate")
        with self.assertRaisesRegex(WorkflowError, "已绑定"):
            self.upload(self.records[2][0], self.records[0][1])
        self.upload(*self.records[2])
        self.route(self.correction, "CORRECT")
        self.assertEqual(batches.inspect(self.workspace, self.iteration)["pending_imports"], [])
        self.assertEqual(len(batches.inspect(self.workspace, self.iteration)["items"]), 3)

    def test_incomplete_evidence_blocks_production_and_same_image_does_not_count_twice(self):
        content, record = self.records[0]
        first = self.upload(content, record | {"accepted_fact": ""})
        self.upload(content, record | {"key": "repeated-photo"})
        with self.assertRaisesRegex(WorkflowError, "缺少正确答案"):
            self.route(self.group, "PRODUCE")
        self.workspace.supply_facts(first["issue_id"], record)
        self.route(self.group, "PRODUCE")
        with self.assertRaisesRegex(WorkflowError, "独立图片数量"):
            batches.save_plan(self.workspace, self.iteration, self.plan)

    def test_batch_approval_local_rework_correction_and_immutable_export(self):
        ids = [self.upload(*record)["issue_id"] for record in self.records]
        self.route(self.group, "PRODUCE")
        self.route(self.correction, "CORRECT")
        batches.save_plan(self.workspace, self.iteration, self.plan)
        batches.approve(self.workspace, self.iteration, {"actor": "运营"})
        self.assertEqual(self.workspace.list_issues(), [])
        with self.assertRaisesRegex(WorkflowError, "范围已批准"):
            self.route(self.group, "REFER")
        correction = {"issue_id": ids[2], "corrected_fact": "紫色圆形在蓝色方块左侧。",
                      "correction_basis": "紫色图形的中心在左"}
        batches.correct(self.workspace, self.iteration, correction)
        item = next(i for i in batches.inspect(self.workspace, self.iteration)["items"] if i["issue_id"] == ids[2])
        self.assertNotEqual(item["corrected_fact"], item["evidence"]["accepted_fact"])
        payload = {"caption": "甲在乙左侧", "contrast": "甲在乙右侧", "fact": "甲在左", "evidence": "主体中心"}
        with self.assertRaisesRegex(WorkflowError, "尚未批准"):
            self.workspace.submit(ids[2], payload)
        for issue_id in ids[:2]:
            self.workspace.submit(issue_id, payload)
        self.workspace.review(ids[0], 1, "REWORK", "审核", "明确反例中的参照物", ["contrast"])
        with self.assertRaisesRegex(WorkflowError, "覆盖不足"):
            batches.publish(self.workspace, self.iteration)
        self.workspace.revise(ids[0], 1, {"contrast": "以观察者视角，甲位于乙的右侧"})
        self.workspace.review(ids[0], 2, "APPROVE", "审核", "通过")
        self.workspace.review(ids[1], 1, "APPROVE", "审核", "通过")
        with self.assertRaisesRegex(WorkflowError, "批次样本"):
            self.workspace.publish(ids[0])
        release = batches.publish(self.workspace, self.iteration)
        first_bytes = batches.bundle(self.workspace, self.iteration)
        self.assertEqual(batches.publish(Workspace(self.db), self.iteration), release)
        self.assertEqual(batches.bundle(Workspace(self.db), self.iteration), first_bytes)
        with zipfile.ZipFile(io.BytesIO(first_bytes)) as archive:
            manifest = json.loads(archive.read("manifest.json"))
            self.assertEqual([item["version"] for item in manifest["members"]], [2, 1])
            for item in manifest["members"]:
                self.assertEqual(hashlib.sha256(archive.read(item["asset_path"])).hexdigest(),
                                 item["asset_sha256"])
        batches.handoff(self.workspace, self.iteration, {"note": "等待配置"})
        self.assertEqual(batches.overview(self.workspace)[0]["label"], "等待复测")
