import base64
import json
import os
import tempfile
import threading
import unittest
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from experiments.routing_pilot import contracts as c, execute
from samplecraft import ai, batches
from samplecraft.core import WorkflowError, canonical, digest


class ModelExecutionTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.image = next(batches.demo_records())[0]
        self.calls, self.replies = [], []
        case = self.case = {"case_id": "SC-0001", "accepted_fact": None, "fact_basis": None,
                            "reference_status": "unverified"}
        self.route = dict(case_id=case["case_id"], disposition="WAIT", root_cause="证据不足", reason="需核查",
                          next_action="核对原图", production_plan=None, wait_hours=None)
        self.vision = dict(case_id=case["case_id"], visible_objects=["fixture"], visible_relations=[], evidence_regions=[],
                           uncertainties=["fixture"])
        host = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                host.calls.append((payload, self.headers.get("Authorization")))
                status, body = host.replies.pop(0)
                content = body if isinstance(body, bytes) else canonical(body).encode()
                self.send_response(status)
                self.send_header("Content-Length", str(len(content)))
                self.end_headers()
                self.wfile.write(content)

            def log_message(self, *_args):
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)
        self.provider = ai.Provider("test-only", f"http://127.0.0.1:{server.server_port}/v1", "mock-model", "v1", mode="mock")

    @staticmethod
    def reply(data, usage=True):
        return {"choices": [{"message": {"content": canonical(data)}}]} | (
            {"usage": {"prompt_tokens": 23, "completion_tokens": 12}} if usage else {})

    def invoke(self, run, **kwargs):
        return run.call("one", "reasoned test", self.case, self.image,
                        lambda value: ai.route_output(value, self.case["case_id"]), **kwargs)

    def test_multimodal_request_schema_usage_and_secret_redaction(self):
        secret = "fixture-only-bearer-confidential"
        self.replies.extend([(200, self.reply(self.route, usage=False)), (200, self.reply(self.route | {"reason": secret})),
                             (200, self.reply(self.route | {"disposition": "FORGED"}))])
        provider = replace(self.provider, api_key_env="SAMPLECRAFT_TEST_TOKEN")
        with patch.dict(os.environ, {"SAMPLECRAFT_TEST_TOKEN": secret}):
            run = ai.Run(provider, self.root / "one", "fixture", "CONFIRM_MOCK")
            self.assertEqual(self.invoke(run, prompt_version="test-v3"), self.route)
            self.assertEqual(run.resources()["input_tokens"], c.UNKNOWN)
            for key in ("secret", "invalid"):
                broken = ai.Run(provider, self.root / key, "fixture", "CONFIRM_MOCK")
                with self.assertRaises(ValueError):
                    self.invoke(broken)
                self.assertEqual(broken.resources()["calls"], 1)
        payload, bearer = self.calls[0]
        self.assertEqual(bearer, "Bearer " + secret)
        uri = payload["messages"][-1]["content"][1]["image_url"]["url"]
        self.assertEqual(base64.b64decode(uri.partition(",")[2]), self.image)
        trace, _ = c.read_json(self.root / "one/one/0/request.json")
        self.assertEqual(trace["prompt_version"], "test-v3")
        self.assertEqual(trace["image_sha256"], digest(self.image))
        self.assertFalse(any(secret.encode() in path.read_bytes() for path in self.root.rglob("*") if path.is_file()))

    def test_budget_cancel_no_authorization_and_no_timeout_replay(self):
        with self.assertRaises(WorkflowError):
            ai.Run(self.provider, self.root / "unauthorized", "fixture", "invalid")
        run = ai.Run(replace(self.provider, max_input_tokens=5), self.root / "budget", "fixture", "CONFIRM_MOCK")
        with self.assertRaisesRegex(WorkflowError, "预算"):
            self.invoke(run)
        run = ai.Run(self.provider, self.root / "cancel", "fixture", "CONFIRM_MOCK")
        (run.root / "CANCEL").touch()
        with self.assertRaisesRegex(WorkflowError, "取消"):
            self.invoke(run)
        self.assertEqual(len(self.calls), 0)
        run = ai.Run(replace(self.provider, max_retries=2), self.root / "timeout", "fixture", "CONFIRM_MOCK")
        with patch.object(run, "_send", side_effect=TimeoutError) as send, self.assertRaisesRegex(WorkflowError, "超时"):
            self.invoke(run)
        self.assertEqual(send.call_count, 1)
        self.assertEqual(run.resources()["actual_fee"], c.UNKNOWN)

    def test_retry_limit_and_rework_schema(self):
        self.replies[:] = [(429, b"rate limit"), (429, b"rate limit"), (200, self.reply({"caption": "unauthorized"}))]
        run = ai.Run(replace(self.provider, max_retries=1), self.root / "retry", "fixture", "CONFIRM_MOCK")
        with self.assertRaisesRegex(WorkflowError, "429"):
            self.invoke(run)
        self.assertEqual(len(self.calls), 2)
        run = ai.Run(self.provider, self.root / "rework", "fixture", "CONFIRM_MOCK")
        with self.assertRaisesRegex(WorkflowError, "超出"):
            ai.product_proposal(run, "rework", self.case, self.image, current={"caption": "A", "contrast": "B"},
                                feedback="modify contrast", allowed_fields=["contrast"])

    def fixture(self):
        source = self.root / "input"
        (source / "images").mkdir(parents=True)
        relative = "images/original.png"
        (source / relative).write_bytes(self.image)
        data = {"case_id": "SC-0001", "split": "dev", "image_path": relative, "image_sha256": digest(self.image),
                "image_family_id": "new-fixture-family", "derived_from_sha256": [], "source_type": "test_fixture",
                "source_reference": "original demo drawing", "license": "project-owned fixture", "authorization": "local_only",
                "target_model": None, "target_model_version": None, "run_reference": None, "question": "check both sides",
                "run_context": None, "observed_output": "unknown", "reference_answer": None,
                "reference_status": "unverified", "accepted_fact": None, "fact_basis": None}
        c.write_json(source / "cases.json", {"schema_version": c.SCHEMA_VERSION, "cases": [data]})
        return source / "cases.json"

    def test_blind_two_arm_protocol_failed_resume_and_real_gate(self):
        source = self.fixture()
        pack, out = self.root / "blind", self.root / "arms"
        execute.prepare(source, None, pack, fixture=True)
        with self.assertRaisesRegex(ValueError, "DATA_READY"):
            execute.execute(pack, out, replace(self.provider, mode="live"), "CONFIRM_LIVE_MODEL")
        self.assertEqual(len(self.calls), 0)
        self.replies[:] = [(200, self.reply(self.route)), (200, self.reply(self.vision)), (200, self.reply(self.route))]
        report = execute.execute(pack, out, self.provider, "CONFIRM_MOCK")
        self.assertEqual(report["mode"], "mock")
        a, b = (c.read_json(out / (name + ".json"))[0] for name in execute.ARMS)
        self.assertEqual(a["budget"], b["budget"])
        self.assertEqual([row["resources"]["calls"] for row in a["predictions"] + b["predictions"]], [1, 2])
        self.assertEqual(execute.execute(pack, out, self.provider, "CONFIRM_MOCK"), report)
        self.assertEqual(len(self.calls), 3)
        self.assertFalse(any("gold" in canonical(body) for body, _ in self.calls))
        (out / "fixed_pipeline/SC-0001/prediction.json").unlink()
        report = execute.execute(pack, out, self.provider, "CONFIRM_MOCK")
        self.assertEqual(report["groups"]["fixed_pipeline"]["failures"]["SC-0001"]["error"], "UNCERTAIN_NO_REPLAY")
        self.assertEqual(len(self.calls), 3)
        with self.assertRaisesRegex(ValueError, "变化"):
            execute.execute(pack, out, replace(self.provider, version="changed"), "CONFIRM_MOCK")
