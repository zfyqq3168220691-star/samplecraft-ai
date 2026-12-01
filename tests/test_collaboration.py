import base64
import json
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from http.client import HTTPConnection
from pathlib import Path
from unittest.mock import patch

from samplecraft import admin, ai, batch_results, batches, identity
from samplecraft.core import Workspace, WorkflowError, canonical, digest
from samplecraft.store import CollaborativeWorkspace
from samplecraft.web import server_for


class CollaborationTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.workspace = CollaborativeWorkspace(self.root / "team.sqlite3")
        self.project, roster = admin.demo(self.workspace)
        self.roster = {user["role"]: user for user in roster}
        self.server = server_for(self.workspace, 0, collaboration=True)
        thread = threading.Thread(target=self.server.serve_forever)
        thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(thread.join)
        self.addCleanup(self.server.shutdown)
        self.sessions = {}

    def call(self, path, data=None, *, role=None, expected=200, csrf=True, explicit_cookie=None):
        headers = {"X-SampleCraft": "1", "Content-Type": "application/json"}
        if role in self.sessions:
            cookie, token = self.sessions[role]
            headers["Cookie"] = cookie
            if csrf:
                headers["X-CSRF-Token"] = token
        if explicit_cookie is not None:
            headers["Cookie"] = explicit_cookie
        with closing(HTTPConnection("127.0.0.1", self.server.server_port, timeout=8)) as conn:
            conn.request("GET" if data is None else "POST", path, None if data is None else canonical(data).encode(), headers)
            response = conn.getresponse()
            payload = response.read()
            self.assertEqual(response.status, expected, (path, payload[:450]))
            if response.getheader("Content-Type").startswith("application/json"):
                return json.loads(payload), response.getheader("Set-Cookie")
            return payload, None

    def login(self, role):
        member = self.roster[role]
        _, header = self.call("/api/login", {key: member[key] for key in ("username", "password")})
        self.assertIn("HttpOnly", header)
        self.assertIn("SameSite=Strict", header)
        cookie = header.split(";", 1)[0]
        view, _ = self.call("/api/session", explicit_cookie=cookie)
        self.assertEqual(view["user"]["id"], member["id"])
        self.sessions[role] = cookie, view["csrf"]

    def test_session_denials_throttling_logout_and_expiry(self):
        self.call("/api/projects", expected=401)
        self.call("/api/login", {"username": self.roster["qa"]["username"], "password": "wrong"}, expected=401)
        for _ in range(5):
            self.call("/api/login", {"username": "missing", "password": "wrong"}, expected=401)
        self.call("/api/login", {"username": "missing", "password": "wrong"}, expected=429)
        self.login("qa")
        self.call("/api/logout", {}, role="qa", csrf=False, expected=403)
        with self.workspace.write() as conn:
            stored = conn.execute("SELECT token_hash FROM session").fetchone()[0]
            self.assertEqual(stored, digest(self.sessions["qa"][0].split("=", 1)[1].encode()))
            conn.execute("UPDATE session SET expires_at=1")
        self.call("/api/session", role="qa", expected=401)
        self.login("qa")
        self.call("/api/logout", {}, role="qa")
        self.call("/api/session", role="qa", expected=401)
        with self.workspace.write() as conn:
            self.assertFalse(conn.execute("SELECT 1 FROM session").fetchone())

    def test_additive_migration_backup_reopening_and_actor_preservation(self):
        path = self.root / "previous.sqlite3"
        previous = Workspace(path)
        content, info = next(batches.demo_records())
        issue = previous.intake_bytes(content, info)
        brief = {"objective": "旧计划", "vary": "左右", "preserve": "对象", "stop_condition": "人工查看"}
        previous.draft(issue, brief)
        previous.approve(issue, "原始历史操作人")
        migrated = CollaborativeWorkspace(path)
        self.assertTrue(migrated.migration_backup.is_file())
        self.assertEqual(Workspace(migrated.migration_backup).inspect(issue), previous.inspect(issue))
        self.assertEqual(migrated.inspect(issue)["brief"]["approved_by"], "原始历史操作人")
        self.assertIsNone(CollaborativeWorkspace(path).migration_backup)
        with self.assertRaises(WorkflowError):
            server_for(previous, 0)

    def test_active_reader_does_not_block_writer_and_keeps_its_snapshot(self):
        with closing(self.workspace._connect()) as reader:
            reader.execute("BEGIN")
            count = reader.execute("SELECT COUNT(*) FROM project").fetchone()[0]
            with self.workspace.write() as writer:
                identity.create_project(writer, self.roster["operations"]["id"], "并行创建")
            self.assertEqual(reader.execute("SELECT COUNT(*) FROM project").fetchone()[0], count)
        with closing(self.workspace._connect()) as reader:
            self.assertEqual(reader.execute("SELECT COUNT(*) FROM project").fetchone()[0], count + 1)

    def test_authorized_proposal_is_traced_without_mutating_batch(self):
        self.login("operations")
        self.login("qa")
        batch, _ = self.call("/api/iteration-demo?project=" + self.project, {}, role="operations")
        endpoint = "/api/iterations/" + batch["id"]
        before, _ = self.call(endpoint, role="operations")
        issue = before["items"][0]["issue_id"]
        proposal = "/api/issues/" + issue + "/ai-proposal"
        case = "SC-0001"
        outputs = [dict(case_id=case, visible_objects=["mock fixture"], visible_relations=[], evidence_regions=[], uncertainties=[]),
                   dict(case_id=case, disposition="WAIT", root_cause="待核验", reason="测试输出",
                        next_action="核实证据", production_plan=None, wait_hours=None)]
        replies = [canonical({"choices": [{"message": {"content": canonical(value)}}]}).encode() for value in outputs]
        provider = ai.Provider("mock", "http://127.0.0.1:17381/v1", "mock", "fixture", mode="mock")
        with patch.object(ai.Provider, "load", return_value=provider), patch.object(ai.Run, "_send", side_effect=replies) as send:
            self.call(proposal, {"confirmation": "CONFIRM_MOCK"}, role="qa", expected=403)
            self.call(proposal, {"confirmation": "INVALID"}, role="operations", expected=400)
            output, _ = self.call(proposal, {"confirmation": "CONFIRM_MOCK"}, role="operations")
            self.assertEqual(send.call_count, 2)
        self.assertEqual(output["status"], "PROPOSAL")
        self.assertEqual(output["proposal"], outputs[-1])
        self.assertTrue((self.root / "model-traces" / output["id"] / "summary.json").is_file())
        self.assertEqual(self.call(endpoint, role="operations")[0], before)

    def test_quality_report_hides_holdout_labels_and_rejects_wrong_denominator(self):
        from experiments.routing_pilot import contracts as c, score

        key = "SC-0001"
        cases = {key: {"case_id": key, "accepted_fact": None, "fact_basis": None, "reference_status": "unverified"}}
        gold = {key: {"expected_disposition": "WAIT", "severity": "low", "wait_sla_hours": None}}
        configuration = {"record_kind": "fixture", "model": "mock", "model_version": "v1", "prompt_version": "v1", "budget": {}}
        groups = {name: score._group_report(configuration | {"group": name, "predictions": []}, cases, gold, {}) for name in c.GROUPS}
        setup = dict(mode="synthetic", dataset_sha256="d" * 64, experiment_id="quality-test", intervention="受控测试",
                     baseline_config="base", candidate_config="candidate", model="mock", model_version="v1", prompt_version="v1")
        evaluator = {"setup": canonical(setup), "kind": "production_quality", "manifest_sha256": "a" * 64}
        routing = {"profile": "fixture", "data_status": "FIXTURE_ONLY", "report_kind": "FIXTURE_ONLY",
                   "groups": groups, "input_sha256": setup["dataset_sha256"], "case_ids": [key], "split": "holdout"}
        report = setup | {"run_reference": "qa fixture", "manifest_sha256": evaluator["manifest_sha256"], "routing_report": routing}
        imported = batch_results._validate_report(evaluator, report)
        rendered = canonical(imported)
        self.assertNotIn(key, rendered)
        self.assertNotIn("expected_disposition", rendered)
        self.assertEqual(imported["routing_report"]["groups"]["manual"]["missing"], 1)
        with self.assertRaisesRegex(WorkflowError, "分母"):
            batch_results._validate_report(evaluator, report | {"routing_report": routing | {"case_ids": []}})

    def test_four_role_handoff_guarded_versions_and_batch_evaluations(self):
        for role in self.roster:
            self.login(role)
        ops = "operations"
        query = "?project=" + self.project
        iteration, _ = self.call("/api/iterations" + query, {"迭代名称": "测试批次"}, role=ops)
        endpoint = "/api/iterations/" + iteration["id"]
        self.call("/api/iterations" + query, {"迭代名称": "越权"}, role="model", expected=403)
        for role in ("production", "qa", "model"):
            self.call(endpoint, role=role, expected=403)
        records = list(batches.demo_records())
        for content, record in records:
            self.call(endpoint + "/import-item", record | {"image": base64.b64encode(content).decode()}, role=ops)
        group, other = records[0][1]["group"], records[2][1]["group"]
        for name, route in ((group, "PRODUCE"), (other, "REFER")):
            self.call(endpoint + "/diagnose", {"group": name, "decision": route, "reason": "原图证据"}, role=ops)
        self.call(endpoint + "/plan", {"objective": "左右关系", "vary": "左右", "preserve": "画面主体",
                  "stop_condition": "人工验证", "coverage": {group: 2}}, role=ops)
        self.call(endpoint + "/approve", {"actor": "伪造身份"}, role=ops)
        batch, _ = self.call(endpoint, role=ops)
        self.assertEqual(batch["approved_by"], "demo-operations")
        self.call(endpoint + "/publish", {}, role=ops, expected=400)
        sample = {"caption": "甲在乙的左侧", "contrast": "甲在乙的右侧", "fact": "甲在左", "evidence": "中心位置"}
        for index, item in enumerate(x for x in batch["items"] if x["group_name"] == group):
            data = {"kind": "sample", "issue_id": item["issue_id"], "assignee": self.roster["production"]["id"],
                    "reviewer": self.roster["qa"]["id"], "notes": "测试派工"}
            created, _ = self.call(endpoint + "/tasks", data, role=ops)
            self.call(endpoint + "/tasks", data, role=ops, expected=400)
            task = "/api/tasks/" + created["id"]
            self.call(task, role="model", expected=403)
            self.call(task + "/start", {}, role="qa", expected=403)
            if index == 0:
                self.call(task + "/decline", {"reason": "排期冲突"}, role="production")
                self.call(task + "/reassign", data | {"reason": "重新确认排期"}, role=ops)
                self.call(task + "/block", {"reason": "等待证据"}, role=ops)
                self.call(task + "/accept", {}, role="production", expected=400)
                self.call(task + "/unblock", {"reason": "证据已补齐"}, role=ops)
                def accept():
                    try:
                        self.call(task + "/accept", {}, role="production")
                        return True
                    except AssertionError as exc:
                        if "400" not in str(exc):
                            raise
                        return False
                with ThreadPoolExecutor(max_workers=2) as pool:
                    self.assertEqual(sum(pool.map(lambda _: accept(), range(2))), 1)
            else:
                self.call(task + "/accept", {}, role="production")
            self.call(task + "/start", {}, role="production")
            self.call(task + "/submit", {"payload": sample}, role="production")
            self.call(task + "/begin-review", {}, role="production", expected=403)
            self.call(task + "/begin-review", {}, role="qa")
            version = 1
            if index == 0:
                self.call(task + "/review", {"version": version, "decision": "REWORK", "fields": ["contrast"],
                          "reason": "加强反例"}, role="qa")
                self.call(task + "/start", {}, role="production")
                self.call(task + "/submit", {"base_version": 1, "payload": {"caption": "越权"}}, role="production", expected=400)
                self.call(task + "/submit", {"base_version": 1, "payload": {"contrast": "乙在甲左侧"}}, role="production")
                self.call(task + "/begin-review", {}, role="qa")
                version = 2
            self.call(task + "/review", {"version": version, "decision": "APPROVE", "fields": [],
                      "reason": "证据确认", "actor": "伪造身份"}, role="qa")
            self.call(endpoint + "/publish", {}, role=ops, expected=400)
            self.call(task + "/complete", {}, role="qa", expected=400)
            self.call(task + "/review", {"version": version, "stage": 2, "decision": "APPROVE",
                      "fields": [], "reason": "二审核对当前版本及一审依据"}, role="qa")
        published, _ = self.call(endpoint + "/publish", {}, role=ops)
        self.assertEqual(self.call(endpoint + "/publish", {}, role=ops)[0], published)
        self.call(endpoint + "/zip", role="production", expected=403)
        self.call(endpoint + "/zip", role="model", expected=403)
        handoff, _ = self.call(endpoint + "/tasks", {"kind": "evaluation", "assignee": self.roster["model"]["id"]}, role=ops)
        self.call(endpoint + '/zip', role='model')
        task = "/api/tasks/" + handoff["id"]
        self.call(task + "/accept", {}, role="model")
        self.call(task + "/start", {}, role="model")
        data, _ = self.call(task, role="model")
        self.assertEqual(data["delivery"]["quality"]["reworks"], 1)
        suite = canonical({"cases": [dict(id=str(i), label=label, family=f"qa-{i}", asset_sha256=digest(str(i).encode()))
                                     for i, label in enumerate(("left", "right", "left"))]}).encode()
        setup = dict(kind="target_effect", mode="synthetic", dataset_sha256=digest(suite), experiment_id="demo-test",
                     intervention="带证据的明确参照系", baseline_config="base", candidate_config="changed",
                     model="fixture", model_version="v1", prompt_version="v1")
        prefix = task + "/evaluation"
        self.call(prefix + "/create", setup | {"mode": "external"}, role="model", expected=400)
        run, _ = self.call(prefix + "/create", setup, role="model")
        with closing(self.workspace._connect()) as conn:
            raw = batch_results._row(conn, handoff["id"], run["id"])
            manifest = json.loads(batch_results.delivery(conn, published["id"])["manifest"])
        self.assertEqual([row["version"] for row in manifest["members"]], [2, 1])
        self.assertEqual({row["review"]["actor"] for row in manifest["members"]}, {"demo-qa"})
        scores = dict(mode="synthetic", baseline_config="base", candidate_config="changed",
                      baseline={"0": "right", "1": "right", "2": "right"}, candidate={"0": "left", "1": "left"})
        report = batch_results.compare(raw, manifest, suite, scores, "fixture trace")
        self.assertEqual(tuple(report["summary"][key] for key in ("total", "improvements", "regressions", "incomplete")),
                         (3, 1, 1, 1))
        payload = {"evaluation_id": run["id"], "report": report}
        self.call(prefix + "/import", payload | {"report": report | {"manifest_sha256": "invalid"}}, role="model", expected=400)
        self.call(prefix + "/import", payload, role="model")
        self.call(prefix + "/import", payload, role="model", expected=400)
        self.call(prefix + "/review", {"evaluation_id": run["id"], "notes": "合成逐题复核"}, role="model")
        for decision, code in (("ADOPT", 400), ("DECLINE", 200), ("STOP", 400)):
            self.call(prefix + "/decide", {"evaluation_id": run["id"], "reason": "测试记录", "decision": decision},
                      role="model", expected=code)
        self.call(prefix + "/create", setup | {"experiment_id": "second independent run"}, role="model")
        complete, _ = self.call(task, role=ops)
        self.assertEqual(complete["state"], "COMPLETED")
        self.assertEqual(len(complete["evaluations"]), 2)
        with self.workspace.write() as conn:
            outside = identity.create_project(conn, self.roster["operations"]["id"], "隔离项目")
        self.call("/api/projects/" + outside + "/tasks", role="model", expected=403)
