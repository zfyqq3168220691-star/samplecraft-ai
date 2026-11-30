import json
import random
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from experiments.routing_pilot import acquire, contracts as c, execute, holdout, human_review, validate
from samplecraft import admin, ai, batch_results, batches, tasks
from samplecraft.core import canonical, digest, read_image
from samplecraft.identity import AccessError
from samplecraft.store import CollaborativeWorkspace


class S23Test(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.sources = self.root / "source"
        self.sources.mkdir()
        self.provider = ai.Provider("fixture", "http://127.0.0.1:18862/v1", "vision-fixture", "test-version", mode="mock")
        self.rows = []
        for i in range(3):
            rng = random.Random(i)
            im = Image.frombytes("RGB", (64, 64), rng.randbytes(64 * 64 * 3))
            name = f"original-{i}.png"
            im.save(self.sources / name)
            self.rows.append(dict(candidate_id=f"SC-{6000+i}", filename=name, source_url=f"https://example.org/test/{i}",
                dataset="fixture", dataset_version="test", license="CC0 1.0", attribution="Local synthetic fixture",
                license_evidence="Fixture owner terms", external_permission=None, scope="left_right",
                question_draft="哪边？待人确认", family_hint=f"fixture-family-{i}"))

    def load_candidates(self, rows=None):
        path = self.sources / "sources.json"
        path.write_bytes(c.encode_json(rows if rows is not None else self.rows))
        return acquire.import_images(path, self.root / "candidates")

    @staticmethod
    def response(value):
        return canonical({"choices": [{"message": {"content": canonical(value)}}],
                          "usage": {"prompt_tokens": 4, "completion_tokens": 2}}).encode()

    def test_image_intake_validates_provenance_image_and_exact_duplicates(self):
        with self.assertRaisesRegex(ValueError, "许可"):
            self.load_candidates([self.rows[0] | {"license": "UNKNOWN"}])
        with self.assertRaisesRegex(ValueError, "完全重复"):
            self.load_candidates([self.rows[0], self.rows[1] | {"filename": self.rows[0]["filename"]}])
        (self.sources / "not.png").write_text("invalid")
        with self.assertRaisesRegex(ValueError, "静态图片"):
            self.load_candidates([self.rows[0] | {"filename": "not.png"}])
        self.assertEqual(self.load_candidates()["candidates"], 3)
        records, _ = acquire.inventory(self.root / "candidates")
        self.assertEqual(len({row["image_sha256"] for row in records.values()}), 3)

    def test_resized_near_duplicate_stays_with_its_family_candidate(self):
        original = Image.new("RGB", (64, 64))
        original.putdata([(x * 4, 255 - y * 4, x * 4) for y in range(64) for x in range(64)])
        original.save(self.sources / self.rows[0]["filename"])
        original.resize((128, 128), Image.Resampling.NEAREST).save(self.sources / self.rows[1]["filename"])
        self.assertGreaterEqual(self.load_candidates()["near_duplicate_pairs"], 1)
        root = self.root / "candidates"
        records, _ = acquire.inventory(root)
        self.assertIn("SC-6001", records["SC-6000"]["near_duplicate_hints"])
        with self.assertRaisesRegex(ValueError, "相似图片"):
            acquire.partition(root, ["SC-6001"])

    def test_target_freeze_resume_cost_and_no_gold_in_mock_request(self):
        self.load_candidates()
        root, out, frozen = self.root / "candidates", self.root / "results", self.root / "tasks.json"
        acquire.partition(root, ["SC-6002"])
        reviewer = human_review.ReviewWorkspace(root, "dev")
        self.assertNotIn("SC-6002", reviewer.items)
        with self.assertRaisesRegex(ValueError, "人工确认"):
            acquire.freeze_questions(root, "dev", frozen)
        draft = {key: False if key in human_review.CHECKS else "" for key in human_review.INPUT_FIELDS}
        draft.update(reviewer="test reviewer", question="Which direction is α relative to β?", approve_input=True,
                     pre_reference="right", pre_reference_source="test label source", label_kind="verified_categorical")
        reviewer.save("SC-6000", draft)
        reviewer.save("SC-6001", draft)
        acquire.freeze_questions(root, "dev", frozen)
        with self.assertRaisesRegex(ValueError, "已冻结"):
            reviewer.save("SC-6000", draft | {"question": "changed"})
        provider = replace(self.provider, max_cost_micros=50)
        with patch.object(ai.Run, "_send", return_value=self.response({"answer": "left"})) as request:
            report = acquire.run_target(root, frozen, out, provider, "CONFIRM_MOCK", 2, 50)
            self.assertEqual(report["statuses"], {"ANSWERED": 1, "BUDGET_BLOCKED": 1})
            self.assertEqual(report["reserved_cost_micros"], 50)
            raw = request.call_args.args[0].decode()
            self.assertNotIn("test label source", raw)
            self.assertNotIn('"right"', raw)
            self.assertEqual(acquire.run_target(root, frozen, out, provider, "CONFIRM_MOCK", 2, 50), report)
            self.assertEqual(request.call_count, 1)
            (out / "SC-6000/outcome.json").unlink()
            report = acquire.run_target(root, frozen, out, provider, "CONFIRM_MOCK", 2, 50)
            self.assertEqual(report["statuses"], {"BUDGET_BLOCKED": 1, "UNCERTAIN_NO_REPLAY": 1})
            self.assertEqual(request.call_count, 1)
            with self.assertRaisesRegex(ValueError, "extend-budget"):
                acquire.run_target(root, frozen, out, provider, "CONFIRM_MOCK", 2, 100)
            resumed = acquire.run_target(root, frozen, out, provider, "CONFIRM_MOCK", 2, 100, extend_budget=True)
            self.assertEqual(resumed["statuses"], {"ANSWERED": 1, "UNCERTAIN_NO_REPLAY": 1})
            self.assertEqual(request.call_count, 2)

    def test_mock_cannot_enter_confirmed_review_or_collection(self):
        self.load_candidates()
        root, out, frozen = self.root / "candidates", self.root / "results", self.root / "tasks.json"
        acquire.partition(root, ["SC-6002"])
        reviewer = human_review.ReviewWorkspace(root, "dev")
        draft = {key: False if key in human_review.CHECKS else "" for key in human_review.INPUT_FIELDS}
        draft.update(reviewer="fixture", question="Can the relation be determined?", approve_input=True, label_kind="human_pending")
        reviewer.save("SC-6000", draft)
        acquire.freeze_questions(root, "dev", frozen)
        with patch.object(ai.Run, "_send", return_value=self.response({"answer": "fixture"})):
            report = acquire.run_target(root, frozen, out, self.provider, "CONFIRM_MOCK", 1, 0)
        self.assertEqual(report["requests_observed"], 1)
        reviewer = human_review.ReviewWorkspace(root, "dev", out)
        self.assertTrue(reviewer.run_detail("SC-6000")["response.txt"])
        with self.assertRaisesRegex(ValueError, "实际采集"):
            reviewer.save("SC-6000", draft | {"human_confirmed_failure": True})
        with self.assertRaisesRegex(ValueError, "没有完整"):
            human_review.export(root, self.root / "new-pilot", out, None, "custodian", "EXPORT_REVIEWED_CASES")

    def _holdout(self):
        for name in ("input/images", "private/protocol"):
            (self.root / name).mkdir(parents=True)
        image = self.sources / self.rows[0]["filename"]
        key = "SC-6000"
        rel = f"images/{key}.png"
        (self.root / "input" / rel).write_bytes(image.read_bytes())
        sha = read_image(image)[0]
        inputs, gold, freeze = self.root / "input/cases.json", self.root / "private/gold.json", self.root / "private/freeze.json"
        row = dict(case_id=key, split="holdout", image_path=rel, image_sha256=sha, image_family_id="test-family",
                   derived_from_sha256=[], source_type="test_fixture", source_reference="generated", license="fixture", authorization="local_only",
                   target_model=None, target_model_version=None, run_reference=None, question="test question", run_context=None,
                   observed_output="fixture", reference_answer=None, reference_status="unverified", accepted_fact=None, fact_basis="unknown")
        label = dict(case_id=key, expected_disposition="WAIT", expected_root_cause="fixture", gold_reason="do not disclose", required_action="check",
                     production_acceptance_criteria=[], severity="low", reviewer="fixture", review_status="fixture_only", wait_sla_hours=None)
        c.write_json(inputs, {"schema_version": 1, "cases": [row]})
        c.write_json(gold, {"schema_version": 1, "gold": [label]})
        validate.freeze(inputs, gold, "fixture", freeze)
        protocol, release = freeze.parent / "protocol", freeze.parent / "holdout_release.json"
        c.write_json(protocol / "plan.json", dict(experiment_id="fixture-holdout", model=self.provider.model, model_version=self.provider.version,
            budget={"input_tokens": self.provider.max_input_tokens, "output_tokens": self.provider.max_output_tokens},
            prompt_versions={key: key+"-v1" for key in c.GROUPS}, provider_sha256=execute.provider_fingerprint(self.provider)))
        (protocol / "protocol.md").write_text("fixture policy")
        for name in execute.ARMS:
            (protocol / (name+".md")).write_bytes((ai.PROMPTS / (name+"_v1.md")).read_bytes())
        holdout.freeze_protocol(protocol)
        return inputs, gold, freeze, protocol, release, key

    def test_holdout_requires_anchored_release_actual_prompts_and_matching_version(self):
        inputs, gold, freeze, protocol, release, key = self._holdout()
        pack, out = self.root / "blind", self.root / "out"
        with self.assertRaises(FileNotFoundError):
            execute.prepare(inputs, freeze, pack, fixture=True, split="holdout", release=release, protocol=protocol)
        with self.assertRaisesRegex(ValueError, "DATA_READY"):
            holdout.release(inputs, gold, freeze, protocol, release, "fixture custodian", "RELEASE_HOLDOUT")
        holdout.release(inputs, gold, freeze, protocol, release, "fixture custodian", "RELEASE_HOLDOUT", fixture=True)
        with self.assertRaises(FileExistsError):
            holdout.release(inputs, gold, freeze, protocol, release, "fixture custodian", "RELEASE_HOLDOUT", fixture=True)
        with self.assertRaisesRegex(ValueError, "重新锁定"):
            holdout.freeze_protocol(protocol)
        execute.prepare(inputs, freeze, pack, fixture=True, split="holdout", release=release, protocol=protocol)
        kwargs = {"freeze": freeze, "release": release, "protocol": protocol}
        with self.assertRaisesRegex(ValueError, "释放凭据"):
            execute.execute(pack, out, self.provider, "CONFIRM_MOCK")
        with self.assertRaisesRegex(ValueError, "与冻结协议不符"):
            execute.execute(pack, out, replace(self.provider, version="different"), "CONFIRM_MOCK", **kwargs)
        with self.assertRaisesRegex(ValueError, "费用配置"):
            execute.execute(pack, out, replace(self.provider, max_cost_micros=1), "CONFIRM_MOCK", **kwargs)
        route = dict(case_id=key, disposition="WAIT", root_cause="fixture", reason="fixture", next_action="verify", production_plan=None, wait_hours=None)
        vision = dict(case_id=key, visible_objects=[], visible_relations=[], evidence_regions=[], uncertainties=[])
        with patch.object(ai.Run, "_send", side_effect=[self.response(route), self.response(vision), self.response(route)]) as send:
            result = execute.execute(pack, out, self.provider, "CONFIRM_MOCK", **kwargs)
            self.assertEqual(result["split"], "holdout")
            self.assertEqual(send.call_count, 3)
            self.assertNotIn("do not disclose", str(send.call_args_list))
        for path in (protocol / "ordinary_vlm.md", freeze, release):
            original = path.read_bytes()
            path.write_bytes(original + b" ")
            with self.assertRaises(ValueError):
                execute.execute(pack, out, self.provider, "CONFIRM_MOCK", **kwargs)
            path.write_bytes(original)

    def test_preregistration_denominator_evidence_and_small_sample_status(self):
        plan = dict(case_ids=["two", "one"], metric="net_correct_gain", scope="fixture distribution", min_valid=2,
                    min_net_gain=1, max_regressions=0, missing_policy="reject", source_reference="independent suite")
        with self.assertRaisesRegex(ValueError, "尚未打开"):
            batch_results._registration({"protocol": plan}, {"id": "reviewer"})
        setup = batch_results._registration({"protocol": plan, "confirm_before_results": True}, {"id": "reviewer"})
        self.assertEqual(setup["protocol"]["case_ids"], ["one", "two"])
        rows = [dict(case_id="one", baseline_ok=False, candidate_ok=True, incomplete=False),
                dict(case_id="two", baseline_ok=False, candidate_ok=False, incomplete=True)]
        summary = batch_results._target_report({"rows": rows})
        check = batch_results._protocol_result(setup, rows, summary)
        self.assertEqual(check["status"], "EXPLORATORY_IMPROVEMENT")
        self.assertIn("TOO_FEW_VALID_PAIRS", check["reasons"])
        rows[1]["incomplete"] = False
        check = batch_results._protocol_result(setup, rows, summary)
        self.assertEqual(check["status"], "PREREGISTERED_THRESHOLDS_MET")
        self.assertEqual(check["business_value"], "NOT_VERIFIED")
        with self.assertRaisesRegex(ValueError, "分母"):
            batch_results._protocol_result(setup, rows[:1], summary)
        with self.assertRaisesRegex(ValueError, "来源证据"):
            batch_results._external_evidence(setup | {"mode": "external"}, {"source_verified": True})

    def test_formal_adoption_requires_separate_source_reviewer_and_frozen_report(self):
        ws = CollaborativeWorkspace(self.root / "adopt.sqlite3")
        project, people = admin.demo(ws)
        ops, model = (next(person for person in people if person['role']==role) for role in ('operations','model'))
        base = {"dataset_sha256": "a"*64, "experiment_id": "external fixture", "intervention": "prompt fixture",
                "baseline_config": "base", "candidate_config": "new", "model": "fixture", "model_version": "v1",
                "prompt_version": "fixture-v2", "kind": "target_effect", "mode": "external"}
        protocol = dict(case_ids=["p1"], metric="net_correct_gain", scope="fixture", min_valid=1, min_net_gain=1,
                        max_regressions=0, missing_policy="reject", source_reference="source fixture")
        with ws.write() as conn:
            iteration = batches._create(conn, "controlled fixture", "manual")
            conn.execute("INSERT INTO project_iteration VALUES (?,?)", (iteration, project))
            manifest = canonical({"members": [{"source": {"observation_kind": "imported_model_output"}}]})
            conn.execute("INSERT INTO batch_delivery VALUES (?,?,?)", (iteration, "fixture-release", manifest))
            key = tasks.assign(conn, ops["id"], iteration, {"kind": "evaluation", "assignee": model["id"]})
            tasks.action(ws, conn, model, key, "accept", {})
            tasks.action(ws, conn, model, key, "start", {})
            run = batch_results.operate(conn, model, key, "create", base | {"protocol": protocol, "confirm_before_results": True})["id"]
            item = batch_results.inspect(conn, key)[0]
            rows = [{"case_id": "p1", "baseline_ok": False, "candidate_ok": True, "incomplete": False}]
            report = base | {"rows": rows, "summary": batch_results._target_report({"rows": rows}), "run_reference": "fixture",
                             "manifest_sha256": digest(manifest.encode()), "protocol_sha256": item["setup"]["protocol_sha256"],
                             "evidence": {"source_reference": "source fixture", "baseline_run_reference": "fixture-baseline",
                                          "candidate_run_reference": "fixture-candidate", "baseline_run_sha256": "b"*64,
                                          "candidate_run_sha256": "c"*64}}
            with self.assertRaisesRegex(ValueError, "协议摘要"):
                batch_results.operate(conn, model, key, "import", {"evaluation_id": run, "report": report | {"protocol_sha256": "changed"}})
            stored = batch_results.operate(conn, model, key, "import", {"evaluation_id": run, "report": report})
            with self.assertRaisesRegex(ValueError, "不能重新"):
                batch_results.operate(conn, model, key, "create", base | {"experiment_id": "alternate",
                                      "protocol": protocol, "confirm_before_results": True})
            review = {"evaluation_id": run, "notes": "checked fixture", "source_verified": True, "report_sha256": stored["report_sha256"]}
            with self.assertRaises(AccessError):
                batch_results.operate(conn, model, key, "review", review)
            with self.assertRaisesRegex(ValueError, "原始记录"):
                batch_results.operate(conn, ops, key, "review", review | {"report_sha256": "wrong"})
            batch_results.operate(conn, ops, key, "review", review)
            chosen = batch_results.operate(conn, model, key, "decide", {"evaluation_id": run, "decision": "ADOPT", "reason": "fixture only"})
            self.assertEqual(chosen["decision"], "ADOPT")
