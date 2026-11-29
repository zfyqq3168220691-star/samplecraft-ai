import base64
import json
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener
from unittest.mock import patch

from samplecraft import evaluation, jobs
from samplecraft.core import Workspace, WorkflowError, digest
from samplecraft.demo import BRIEF, EVIDENCE, SAMPLE, draw_image
from samplecraft.web import server_for


class LocalCase(unittest.TestCase):
    def setUp(self):
        local = Path(__file__).resolve().parents[1] / ".local"
        local.mkdir(exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=local)
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.image = self.root / "source.png"
        draw_image(self.image)
        self.workspace = Workspace(self.root / "workspace.sqlite3")
        self.issue = self.workspace.intake(self.image, EVIDENCE)

    def publish(self):
        self.workspace.draft(self.issue, BRIEF)
        self.workspace.approve(self.issue, "测试操作人")
        self.workspace.submit(self.issue, SAMPLE)
        self.workspace.review(self.issue, 1, "APPROVE", "测试操作人", "受控样本")
        return self.workspace.publish(self.issue)


class QueueIntegration(LocalCase):
    def test_new_evidence_invalidates_old_proposal(self):
        jobs.enqueue(self.workspace, self.issue, "template")
        jobs.process_one(self.workspace)
        self.workspace.set_hold(self.issue, "证据口径更新")
        self.workspace.supply_facts(self.issue, EVIDENCE | {"accepted_fact": "更新后的认可事实"})
        self.assertEqual(jobs.history(self.workspace, self.issue)[0]["state"], "STALE")
        self.assertIsNone(self.workspace.inspect(self.issue)["brief"])

    def test_model_request_contract_over_loopback_fixture(self):
        captured = {}

        class Fixture(BaseHTTPRequestHandler):
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                captured.update(path=self.path, body=body)
                output = json.dumps({"model": "test-fixture", "choices": [
                    {"message": {"content": json.dumps(BRIEF)}}]}).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(output)))
                self.end_headers()
                self.wfile.write(output)

        server = HTTPServer(("127.0.0.1", 0), Fixture)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        with patch.dict("os.environ", {"SAMPLECRAFT_MODEL_PORT": str(server.server_port),
                                      "SAMPLECRAFT_LOCAL_MODEL": "test-fixture",
                                      "SAMPLECRAFT_LOCAL_MODEL_TOKEN": ""}):
            jobs.enqueue(self.workspace, self.issue, "local_model")
            self.assertTrue(jobs.process_one(self.workspace))
        self.assertEqual(captured["path"], "/v1/chat/completions")
        self.assertEqual(captured["body"]["max_tokens"], 1000)
        media = captured["body"]["messages"][0]["content"][1]["image_url"]["url"]
        self.assertEqual(base64.b64decode(media.split(",")[1]), self.image.read_bytes())
        self.assertEqual(jobs.history(self.workspace, self.issue)[0]["result"]["brief"], BRIEF)

    def test_hold_requires_facts_before_drafting(self):
        issue = self.workspace.intake(self.image, EVIDENCE | {"accepted_fact": ""})
        self.assertTrue(self.workspace.inspect(issue)["hold"])
        with self.assertRaises(WorkflowError):
            self.workspace.set_hold(issue, None)
        with self.assertRaises(WorkflowError):
            jobs.enqueue(self.workspace, issue, "template")
        self.workspace.supply_facts(issue, EVIDENCE)
        self.workspace.draft(issue, BRIEF)
        self.assertEqual(self.workspace.inspect(issue)["state"], "DRAFT")

    def test_worker_deduplicates_does_not_approve_and_can_cancel(self):
        job = jobs.enqueue(self.workspace, self.issue, "template")
        self.assertEqual(job, jobs.enqueue(self.workspace, self.issue, "template"))
        self.assertTrue(jobs.process_one(self.workspace))
        fresh = Workspace(self.workspace.database)
        self.assertEqual(jobs.history(fresh, self.issue)[0]["state"], "DONE")
        self.assertIsNone(fresh.inspect(self.issue)["brief"])
        job = jobs.enqueue(fresh, self.issue, "template")
        jobs.cancel(fresh, self.issue, job)
        self.assertFalse(jobs.process_one(fresh))
        self.assertEqual(jobs.history(fresh, self.issue)[0]["state"], "CANCELLED")

    def test_worker_records_bad_provider_without_business_change(self):
        jobs.enqueue(self.workspace, self.issue, "local_model")

        def failed(_workspace, _issue):
            raise OSError("simulated unavailable provider")

        self.assertTrue(jobs.process_one(self.workspace, plan=failed))
        row = jobs.history(self.workspace, self.issue)[0]
        self.assertEqual(row["state"], "FAILED")
        self.assertIsNone(row["result"])
        self.assertIsNone(self.workspace.inspect(self.issue)["brief"])

    def test_interrupted_local_model_calls_are_not_automatically_retried(self):
        job = jobs.enqueue(self.workspace, self.issue, "local_model")
        with self.workspace.write() as conn:
            conn.execute("UPDATE production_job SET state='RUNNING', attempts=1, claimed_at=? WHERE id=?",
                         (time.time() - 300, job))
        self.assertFalse(jobs.process_one(self.workspace))
        self.assertEqual(jobs.history(self.workspace, self.issue)[0]["state"], "FAILED")


class EvaluationIntegration(LocalCase):
    def setUp(self):
        super().setUp()
        self.release = self.publish()
        self.cases = [
            {"id": "A", "label": "left", "family": "hold-A", "asset_sha256": "a" * 64},
            {"id": "B", "label": "right", "family": "hold-B", "asset_sha256": "b" * 64},
        ]
        self.predictions = {"mode": "synthetic_demo", "baseline_config": "base", "candidate_config": "new",
                            "baseline": {"A": "right", "B": "right"},
                            "candidate": {"A": "left", "B": "right"}}

    def frozen(self):
        suite = json.dumps({"cases": self.cases}).encode()
        run = evaluation.request(self.workspace, self.release, {
            "intervention": "示例提示调整", "baseline_config": "base", "candidate_config": "new",
            "suite_sha256": digest(suite),
        })
        return run, suite

    def test_adoption_requires_scored_improvement(self):
        run, suite = self.frozen()
        with self.assertRaises(WorkflowError):
            evaluation.decide(self.workspace, run, self.release, "ADOPT", "QA", "尚未评分")
        result = evaluation.finish(self.workspace, run, suite, self.predictions)
        self.assertEqual((result["baseline_correct"], result["candidate_correct"]), (1, 2))
        evaluation.decide(self.workspace, run, self.release, "ADOPT", "QA", "演示达标")
        stored = evaluation.inspect(self.workspace, self.release)[0]
        self.assertEqual(stored["decision"]["decision"], "ADOPT")
        self.assertNotIn("cases", stored["result"])
        with self.assertRaises(WorkflowError):
            evaluation.finish(self.workspace, run, suite, self.predictions)

    def test_altered_suite_config_and_family_leak_are_blocked(self):
        self.cases[0]["family"] = EVIDENCE["family"]
        run, suite = self.frozen()
        for blob, response in ((suite + b" ", self.predictions),
                               (suite, self.predictions | {"candidate_config": "other"}),
                               (suite, self.predictions)):
            with self.assertRaises(WorkflowError):
                evaluation.finish(self.workspace, run, blob, response)
        self.assertIsNone(evaluation.inspect(self.workspace, self.release)[0]["result"])

    def test_incomplete_regression_and_empty_suite(self):
        run, suite = self.frozen()
        result = evaluation.finish(self.workspace, run, suite,
                                   self.predictions | {"candidate": {"A": "left"}})
        self.assertEqual((result["improvements"], result["regressions"], result["incomplete"]), (1, 1, 1))
        with self.assertRaises(WorkflowError):
            evaluation.decide(self.workspace, run, self.release, "ADOPT", "QA", "不应采纳")
        evaluation.decide(self.workspace, run, self.release, "DECLINE", "QA", "有退化")
        with self.assertRaises(WorkflowError):
            evaluation.score([], self.predictions)


class HTTPIntegration(LocalCase):
    def setUp(self):
        super().setUp()
        self.server = server_for(self.workspace, 0)
        thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def call(self, path, data=None, headers=None):
        custom = {"X-SampleCraft": "1", "Content-Type": "application/json"} | (headers or {})
        request = Request(f"http://127.0.0.1:{self.server.server_port}{path}",
                          data=json.dumps(data).encode() if data is not None else None, headers=custom)
        try:
            response = build_opener(ProxyHandler({})).open(request, timeout=5)
        except HTTPError as exc:
            response = exc
        with response:
            return response.status, response.read()

    def test_intake_and_served_image_are_persistent(self):
        status, response = self.call("/api/issues", EVIDENCE | {
            "image": base64.b64encode(self.image.read_bytes()).decode(),
        })
        self.assertEqual(status, 200)
        issue_id = json.loads(response)["id"]
        status, content = self.call(f"/api/issues/{issue_id}/image")
        self.assertEqual((status, content), (200, self.image.read_bytes()))

    def test_origin_guard_and_publish_state_apply_to_direct_requests(self):
        endpoint = f"/api/issues/{self.issue}/publish"
        self.assertEqual(self.call(endpoint, {}, {"Origin": "http://example.invalid"})[0], 403)
        self.assertEqual(self.call(endpoint, {}, {"Host": "example.invalid"})[0], 403)
        self.assertEqual(self.call(endpoint, {})[0], 400)
        self.assertEqual(self.call("/api/unknown")[0], 404)
