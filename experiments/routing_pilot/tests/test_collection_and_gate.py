import csv
import json
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from experiments.routing_pilot import collect, contracts as c, controls, holdout, score, validate
from experiments.routing_pilot.review import TABLES
from samplecraft.core import digest

TIME = "2025-10-01T10:00:00+08:00"
TOOLS = Path(__file__).resolve().parents[1]


def sheet(path, header, rows):
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=header)
        writer.writeheader()
        writer.writerows(rows)


class CollectionAndGateTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name) / "pilot"
        collect.initialize(self.root)
        self.inputs = self.root / "inputs/cases.json"
        self.private = self.root / "private"
        self.gold = self.private / "gold.json"
        self.reviews = self.private / "review_records"
        self.frozen = self.private / "freeze.json"
        self.protocol = self.private / "protocol"
        self.receipt = self.private / "holdout_release.json"

    def populate(self, dev=12, held=4, control=0):
        # Contract-level test records only. Every file is scoped to this temporary test directory.
        intake, gold = [], []
        review = {name: [] for name in TABLES}
        review["custody"] = [{"custodian": "test custodian", "sealed_at": TIME, "storage_location": "fixture only",
                              "access_policy": "test file only", "unused_for_tuning": "yes"}]
        for i, split in enumerate(["dev"] * dev + ["holdout"] * held + ["dev"] * control, 1):
            key = f"SC-{i:04}"
            image_path = f"images/{key}.png"
            Image.new("RGB", (48, 48), (14, i, 72)).save(self.root / "inputs" / image_path)
            is_control = i > dev + held
            intake.append(dict(case_id=key, split=split, image_path=image_path, image_family_id=f"fixture-family-{i}",
                source_type="synthetic_control" if is_control else "real_model_failure",
                source_reference="temporary contract test", license="test only", authorization="local_only",
                target_model="" if is_control else "test target", target_model_version="" if is_control else "test version",
                run_reference="" if is_control else f"local-test-{i}", question="fixture question",
                observed_output="test fixture answer", reference_status="unverified", fact_basis="test uncertain evidence",
                unconfirmed_content="fixture unknown"))
            gold.append(dict(case_id=key, expected_disposition="WAIT", expected_root_cause="fixture",
                gold_reason="fixture reason", required_action="fixture action", severity="low", reviewer="test",
                review_status="control_authored" if is_control else "human_confirmed"))
            if not is_control:
                raw_name = key + ".txt"
                (self.private / "raw" / raw_name).write_text("test fixture raw record", encoding="utf-8")
                review["evidence"].append(dict(case_id=key, run_path=raw_name, rights_reference="test permission",
                    reviewer="tester", reviewed_at=TIME, original_run_checked="yes", image_rights_checked="yes"))
            review["families"].append(dict(case_id=key, image_family_id=f"fixture-family-{i}", reviewer="tester",
                reviewed_at=TIME, exact_checked="yes", transforms_checked="yes", near_duplicates_checked="yes",
                finding="fixture single image"))
            review["splits"].append(dict(case_id=key, split=split, assigned_by="tester",
                                          assigned_at=TIME, reason="fixture independent sources"))
        self.fill(intake, gold, review)
        return intake, gold, review

    def fill(self, intake, gold, review):
        sheet(self.root / "inputs/case_intake.csv", collect.CASE_HEADER, intake)
        sheet(self.private / "gold_review.csv", c.GOLD_FIELDS, gold)
        for key, rows in review.items():
            sheet(self.reviews / (key + ".csv"), TABLES[key], rows)

    def freeze(self):
        return validate.freeze(self.inputs, self.gold, "pilot", self.frozen)

    def outputs(self, split="dev", miss_controls=False):
        rows, _, fingerprint = validate.load_inputs(self.inputs, "pilot")
        paths = {}
        for n, group in enumerate(c.GROUPS):
            predictions = []
            for key, row in rows.items():
                if row["split"] != split:
                    continue
                predictions.append(dict(case_id=key,
                    disposition="REFER" if miss_controls and row["source_type"] == "synthetic_control" else "WAIT",
                    root_cause="fixture", reason="fixture", next_action="fixture", production_plan=None, wait_hours=None,
                    human=dict.fromkeys(c.HUMAN_METRICS, c.UNKNOWN), resources=dict(calls=n, input_tokens=c.UNKNOWN,
                        output_tokens=c.UNKNOWN, elapsed_seconds=c.UNKNOWN, actual_fee=c.UNKNOWN)))
            record = dict(schema_version=1, group=group, input_sha256=fingerprint, split=split,
                          record_kind="actual", model="test B/C" if n else None, model_version="test v" if n else None,
                          prompt_version=group + "_v1", budget={"input_tokens": 2000, "output_tokens": 300} if n else None,
                          predictions=predictions)
            path = paths[group] = self.private / (group + ".json")
            c.write_json(path, record)
        return paths

    def lock(self):
        c.write_json(self.protocol / "plan.json", dict(experiment_id="test-v1", model="test B/C", model_version="test v",
            budget={"input_tokens": 2000, "output_tokens": 300},
            prompt_versions={group: group + "_v1" for group in c.GROUPS}))
        for name in holdout.PROTOCOL_FILES:
            (self.protocol / name).write_text("test content " + name, encoding="utf-8")
        holdout.freeze_protocol(self.protocol)

    def release(self, approval="RELEASE_HOLDOUT"):
        return holdout.release(self.inputs, self.gold, self.frozen, self.protocol, self.receipt, "test custodian", approval)

    def test_reference_status_accepts_conflicting_gold_only_with_independent_fact(self):
        intake, expected, records = self.populate(1, 0)
        intake[0].update(reference_status="verified", reference_answer="红色图形在右侧",
                         accepted_fact="红色图形在左侧")
        expected[0]["expected_disposition"] = "CORRECT"
        self.fill(intake, expected, records)
        collect.build(self.root)
        cases, _, _ = validate.load_inputs(self.inputs, "pilot")
        case = cases["SC-0001"]
        self.assertEqual(c.decision_violations(case, "CORRECT"), [])
        self.assertIn("CORRECT_UNVERIFIED_REFERENCE",
                      c.decision_violations(case | {"reference_status": "unverified"}, "CORRECT"))
        for file in ("case_schema.json", "gold_schema.json", "README.md", "DATA_COLLECTION_GUIDE.md",
                     "prompts/ordinary_vlm_v1.md", "prompts/fixed_pipeline_v1.md"):
            self.assertIn(c.REFERENCE_STATUS_NOTE, (TOOLS / file).read_text(encoding="utf-8"), file)

    def test_minimums_use_real_cases_only_with_explicit_shortfalls(self):
        for dev, held, control in ((11, 4, 2), (12, 3, 2), (0, 0, 16)):
            with self.subTest(dev=dev, holdout=held, controls=control):
                self.populate(dev, held, control)
                status = collect.build(self.root)
                self.assertEqual(status["data_status"], "DATA_NOT_READY")
                self.assertEqual(status["splits"]["dev"]["real_shortfall"], max(0, 12 - dev))
                self.assertEqual(status["splits"]["holdout"]["real_shortfall"], max(0, 4 - held))
        self.populate(11, 4, 2)
        collect.build(self.root)
        with self.assertRaisesRegex(c.ContractError, "DATA_NOT_READY"):
            self.freeze()
        self.assertFalse(self.frozen.exists())

    def test_ready_requires_all_case_reviews_and_custody(self):
        intake, gold, review = self.populate()
        self.assertEqual(collect.build(self.root)["data_status"], "DATA_READY")
        review["families"].pop()
        review["custody"].clear()
        self.fill(intake, gold, review)
        status = collect.build(self.root)
        self.assertEqual(status["data_status"], "DATA_NOT_READY")
        self.assertEqual(len(status["missing_reviews"]), 2)
        review["families"][0]["near_duplicates_checked"] = ""
        self.fill(intake, gold, review)
        with self.assertRaisesRegex(c.ContractError, "清单未完成"):
            collect.build(self.root)

    def test_unconfirmed_gold_and_fake_or_missing_run_evidence_rejected(self):
        intake, gold, review = self.populate(1, 0)
        gold[0]["review_status"] = "control_authored"
        self.fill(intake, gold, review)
        with self.assertRaisesRegex(c.ContractError, "review_status"):
            collect.build(self.root)
        gold[0]["review_status"] = "human_confirmed"
        review["evidence"][0]["run_path"] = "missing.txt"
        self.fill(intake, gold, review)
        with self.assertRaisesRegex(c.ContractError, "找不到有效本机文件"):
            collect.build(self.root)

    def test_pilot_not_ready_cannot_score_even_with_valid_control_freeze(self):
        directory = self.root / "synthetic"
        controls.build(directory)
        with self.assertRaisesRegex(c.ContractError, "DATA_NOT_READY"):
            score.score(directory / "inputs/cases.json", directory / "private/gold.json",
                        directory / "private/freeze.json", "dev", {})

    def test_primary_score_excludes_synthetic_control_metrics_and_reports_denominators(self):
        self.populate(control=1)
        collect.build(self.root)
        self.freeze()
        report = score.score(self.inputs, self.gold, self.frozen, "dev", self.outputs(miss_controls=True))
        self.assertEqual(report["report_kind"], "FORMAL")
        self.assertEqual(report["source_counts"], {"real_model_failure": 12, "synthetic_control": 1})
        self.assertEqual(len(report["case_ids"]), 12)
        for group in c.GROUPS:
            self.assertEqual(report["groups"][group]["accuracy"], 1)
            control = report["synthetic_controls"]["groups"][group]
            self.assertEqual((control["total"], control["accuracy"]), (1, 0))

    def test_holdout_requires_protocol_and_confirmation_and_checks_protocol_change(self):
        self.populate()
        collect.build(self.root)
        frozen = self.freeze()
        sha = frozen["input_sha256"]
        with self.assertRaisesRegex(c.ContractError, "释放凭据"):
            validate.export_inputs(self.inputs, sha, "holdout", "pilot", self.root / "blind")
        with self.assertRaisesRegex(c.ContractError, "释放凭据"):
            score.score(self.inputs, self.gold, self.frozen, "holdout", {})
        self.lock()
        with self.assertRaisesRegex(c.ContractError, "明确确认"):
            self.release("no")
        self.release()
        kwargs = {"receipt_path": self.receipt, "protocol_dir": self.protocol}
        self.assertEqual(validate.export_inputs(self.inputs, sha, "holdout", "pilot", self.root / "blind", **kwargs)["count"], 4)
        predictions = self.outputs("holdout")
        report = score.score(self.inputs, self.gold, self.frozen, "holdout", predictions, **kwargs)
        self.assertEqual(len(report["case_ids"]), 4)
        self.assertEqual(report["holdout_release"]["approved_by"], "test custodian")
        candidate = predictions["fixed_pipeline"]
        prior = candidate.read_bytes()
        candidate.write_text(json.dumps(json.loads(prior) | {"prompt_version": "changed"}), encoding="utf-8")
        with self.assertRaisesRegex(c.ContractError, "配置与 holdout 冻结协议不一致"):
            score.score(self.inputs, self.gold, self.frozen, "holdout", predictions, **kwargs)
        candidate.write_bytes(prior)
        with self.assertRaises(FileExistsError):
            self.release()
        (self.protocol / "fixed_pipeline.md").write_text("test mutation", encoding="utf-8")
        with self.assertRaisesRegex(c.ContractError, "有变化"):
            validate.export_inputs(self.inputs, sha, "holdout", "pilot", self.root / "blind-2", **kwargs)

    def test_frozen_input_gold_images_and_original_evidence_mutations_rejected(self):
        self.populate()
        collect.build(self.root)
        self.freeze()
        for path, appendix in ((self.inputs, b" "), (self.gold, b" "),
                               (self.root / "inputs/images/SC-0001.png", b" "),
                               (self.private / "raw/SC-0001.txt", b"changed")):
            original = path.read_bytes()
            with self.subTest(path=path):
                path.write_bytes(original + appendix)
                with self.assertRaises(c.ContractError):
                    validate.read_frozen(self.inputs, self.gold, self.frozen, "dev")
                path.write_bytes(original)

    def test_external_export_requires_verified_permission_in_private_record(self):
        intake, gold, review = self.populate(1, 0)
        collect.build(self.root)
        args = (self.inputs, digest(self.inputs.read_bytes()), "dev", "pilot", self.root / "external")
        with self.assertRaisesRegex(c.ContractError, "没有外部模型传输授权"):
            validate.export_inputs(*args, external=True)
        intake[0]["authorization"] = "external_allowed"
        self.fill(intake, gold, review)
        with self.assertRaisesRegex(c.ContractError, "外部模型传输授权依据"):
            collect.build(self.root)
        review["evidence"][0]["external_permission_reference"] = "temporary test permission"
        self.fill(intake, gold, review)
        collect.build(self.root)
        args = (self.inputs, digest(self.inputs.read_bytes()), "dev", "pilot", self.root / "external")
        self.assertEqual(validate.export_inputs(*args, external=True)["count"], 1)

    def test_collection_init_empty_then_normalizes_hashes_rejects_duplicate_and_bad_path(self):
        self.assertFalse(self.inputs.exists())
        with self.assertRaisesRegex(c.ContractError, "尚无案例"):
            collect.build(self.root)
        intake, gold, review = self.populate(2, 0)
        result = collect.build(self.root)
        self.assertEqual((result["cases"], result["data_status"]), (2, "DATA_NOT_READY"))
        cases = json.loads(self.inputs.read_bytes())["cases"]
        self.assertEqual(cases[0]["image_sha256"], digest((self.root / "inputs" / intake[0]["image_path"]).read_bytes()))
        self.assertEqual(cases[0]["unconfirmed_content"], "fixture unknown")
        saved = self.inputs.read_bytes()
        for field, value in (("image_path", "images/../missing.png"), ("case_id", intake[0]["case_id"]),
                             ("image_path", intake[0]["image_path"]), ("target_model_version", "")):
            original = intake[1][field]
            intake[1][field] = value
            self.fill(intake, gold, review)
            with self.subTest(field=field), self.assertRaises(c.ContractError):
                collect.build(self.root)
            self.assertEqual(self.inputs.read_bytes(), saved)
            intake[1][field] = original
