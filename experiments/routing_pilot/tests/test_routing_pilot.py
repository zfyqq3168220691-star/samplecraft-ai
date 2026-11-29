import csv
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image, PngImagePlugin

from experiments.routing_pilot import contracts as c, manual_csv, score, validate
from samplecraft.batches import DISPOSITIONS
from samplecraft.core import digest

ROOT = Path(__file__).resolve().parents[1]


def _image(index):
    image = Image.new("RGB", (32, 32), (20 * index, 44, 120))
    metadata = PngImagePlugin.PngInfo()
    metadata.add_text("expected_disposition", "private-metadata-marker")
    buffer = io.BytesIO()
    image.save(buffer, format="PNG", pnginfo=metadata)
    return buffer.getvalue()


class RoutingPilotTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        (self.root / "inputs/images").mkdir(parents=True)
        (self.root / "private").mkdir()
        self.input = self.root / "inputs/cases.json"
        self.gold_path = self.root / "private/gold.json"
        self.frozen = self.root / "private/freeze.json"
        self.ratings = self.root / "private/ratings.json"
        self.cases, self.gold = [], []
        for i, route in enumerate(("PRODUCE", "CORRECT", "WAIT", "REFER") * 2, 1):
            key = f"SC-{i:04}"
            relative = f"images/fixture-{i}.png"
            data = _image(i)
            (self.input.parent / relative).write_bytes(data)
            self.cases.append({
                "case_id": key, "split": "dev" if i <= 4 else "holdout", "image_path": relative,
                "image_sha256": digest(data), "image_family_id": f"family-{i}", "derived_from_sha256": [],
                "source_type": "test_fixture", "source_reference": "test fixture",
                "license": "local test only", "authorization": "local_only", "target_model": None,
                "target_model_version": None, "run_reference": None, "question": "fixture question",
                "run_context": None, "observed_output": "fixture output",
                "reference_answer": None if route == "WAIT" else "fixture reference",
                "reference_status": "unverified" if route == "WAIT" else "verified",
                "accepted_fact": None if route == "WAIT" else "fixture fact", "fact_basis": "fixture basis",
            })
            self.gold.append({
                "case_id": key, "expected_disposition": route, "expected_root_cause": "fixture cause",
                "gold_reason": "private-gold-marker", "required_action": "private-action-marker",
                "production_acceptance_criteria": ["fixture rubric"] if route == "PRODUCE" else [],
                "severity": "high", "reviewer": "fixture", "review_status": "fixture_only", "wait_sla_hours": 24,
            })
        self.materialize()

    @staticmethod
    def replace(path, obj):
        path.write_bytes(json.dumps(obj, ensure_ascii=False).encode("utf-8"))

    def materialize(self):
        self.replace(self.input, {"schema_version": 1, "cases": self.cases})
        self.replace(self.gold_path, {"schema_version": 1, "gold": self.gold})

    def freeze(self):
        return validate.freeze(self.input, self.gold_path, "fixture", self.frozen)

    def predictions(self):
        self.freeze()
        groups = {}
        for index, group in enumerate(c.GROUPS):
            records = []
            for label in self.gold[:4]:
                plan = {key: f"fixture {key}" for key in c.PLAN_FIELDS}
                plan["asset_scope"] = "provided_image_only"
                row = {"case_id": label["case_id"], "disposition": label["expected_disposition"],
                       "root_cause": "fixture cause", "reason": "fixture explanation", "next_action": "fixture action",
                       "production_plan": plan if label["expected_disposition"] == "PRODUCE" else None,
                       "wait_hours": None, "human": dict.fromkeys(c.HUMAN_METRICS, c.UNKNOWN),
                       "resources": {"calls": index, "input_tokens": c.UNKNOWN, "output_tokens": c.UNKNOWN,
                                     "elapsed_seconds": c.UNKNOWN, "actual_fee": c.UNKNOWN}}
                records.append(row)
            groups[group] = {"schema_version": 1, "group": group, "input_sha256": digest(self.input.read_bytes()),
                             "split": "dev", "record_kind": "fixture", "model": "offline-fixture" if index else None,
                             "model_version": "test-v1" if index else None, "prompt_version": "fixture",
                             "budget": {"input_tokens": 500, "output_tokens": 100} if index else None,
                             "predictions": records}
        return groups

    def evaluate(self, groups, ratings=None):
        files = {}
        for group, run in groups.items():
            files[group] = self.root / ("private/" + group + ".json")
            self.replace(files[group], run)
        return score.score(self.input, self.gold_path, self.frozen, "dev", files, ratings)

    def test_four_routes_match_business_and_schema(self):
        result = self.freeze()
        self.assertEqual(set(result["splits"]["dev"]["by_disposition"]), DISPOSITIONS)
        self.assertEqual(set(result["splits"]["holdout"]["by_disposition"]), DISPOSITIONS)
        self.assertEqual(result["splits"]["dev"]["count"], 4)
        self.assertEqual(result["splits"]["holdout"]["count"], 4)
        for file, label, expected in (("case_schema.json","cases",c.CASE_FIELDS),
                                      ("gold_schema.json","gold",c.GOLD_FIELDS),
                                      ("prediction_schema.json","predictions",
                                       (*c.DECISION_FIELDS,"human","resources"))):
            schema = json.loads((ROOT / file).read_bytes())["properties"][label]["items"]
            self.assertEqual(set(schema["required"]), set(expected))
            self.assertFalse(schema["additionalProperties"])
        self.assertEqual(c.DISPOSITIONS, {"PRODUCE", "CORRECT", "WAIT", "REFER"})

    def test_missing_evidence_blocks_input_gold_and_decision(self):
        self.cases[0]["fact_basis"] = None
        self.materialize()
        with self.assertRaisesRegex(c.ContractError, "已确认事实缺少依据"):
            self.freeze()
        self.cases[0]["accepted_fact"] = None
        self.materialize()
        with self.assertRaisesRegex(c.ContractError, "金标准缺少必要"):
            self.freeze()
        self.assertIn("PRODUCE_WITHOUT_VERIFIED_FACT", c.decision_violations(self.cases[0], "PRODUCE"))
        self.assertIn("CORRECT_UNVERIFIED_REFERENCE", c.decision_violations(self.cases[2], "CORRECT"))

    def test_export_reads_only_inputs_and_strips_hidden_fields_and_metadata(self):
        frozen = self.freeze()
        with patch.object(validate, "read_json", wraps=validate.read_json) as read:
            info = validate.export_inputs(self.input, frozen["input_sha256"], "holdout", "fixture", self.root / "blind")
        self.assertEqual([call.args[0] for call in read.call_args_list], [self.input.resolve()])
        exported = json.loads((self.root / "blind/cases.json").read_bytes())["cases"]
        self.assertEqual(info["count"], 4)
        self.assertEqual(len(info["exported_images"]), 4)
        for row in exported:
            self.assertEqual(set(row), set(c.MODEL_FIELDS) | {"image_path"})
            self.assertNotIn("private-gold-marker", json.dumps(row))
            with Image.open(self.root / "blind" / row["image_path"]) as image:
                self.assertEqual(image.info, {})
                self.assertEqual(image.size, (32, 32))
        for value in ({"expected_disposition": "PRODUCE"}, {"observed_output": "expected_disposition: PRODUCE"}):
            with self.subTest(value=value):
                original = self.cases[0]
                self.cases[0] = original | value
                self.materialize()
                with self.assertRaises(c.ContractError):
                    validate.load_inputs(self.input, "fixture")
                self.cases[0] = original

    def test_gold_requires_different_directory_and_same_case_ids(self):
        duplicate = self.input.with_name("gold.json")
        duplicate.write_bytes(self.gold_path.read_bytes())
        with self.assertRaisesRegex(c.ContractError, "独立私有目录"):
            validate.certify(self.input, duplicate, "fixture")
        self.gold.pop()
        self.materialize()
        with self.assertRaisesRegex(c.ContractError, "case_id 集合"):
            self.freeze()

    def test_identical_hash_cannot_be_listed_twice(self):
        self.cases[4].update({key: self.cases[0][key] for key in ("image_sha256", "image_path")})
        self.materialize()
        with self.assertRaisesRegex(c.ContractError, "SHA-256 重复"):
            self.freeze()

    def test_same_family_cannot_cross_splits(self):
        self.cases[4]["image_family_id"] = self.cases[0]["image_family_id"]
        self.materialize()
        with self.assertRaisesRegex(c.ContractError, "家族跨集合"):
            self.freeze()

    def test_registered_derivation_cannot_cross_even_with_new_family_id(self):
        for links in (([], [self.cases[0]["image_sha256"]]), (["d" * 64], ["d" * 64])):
            with self.subTest(links=links):
                self.cases[0]["derived_from_sha256"], self.cases[4]["derived_from_sha256"] = links
                self.materialize()
                with self.assertRaisesRegex(c.ContractError, "已登记衍生关系"):
                    self.freeze()

    def test_detects_changed_image_and_frozen_gold(self):
        (self.input.parent / self.cases[0]["image_path"]).write_bytes(_image(9))
        with self.assertRaisesRegex(c.ContractError, "SHA-256 不匹配"):
            self.freeze()
        (self.input.parent / self.cases[0]["image_path"]).write_bytes(_image(1))
        groups = self.predictions()
        self.gold[0]["gold_reason"] = "changed after freeze"
        self.materialize()
        with self.assertRaisesRegex(c.ContractError, "有变化"):
            self.evaluate(groups)

    def test_rejects_illegal_routes_without_dropping_their_cases(self):
        groups = self.predictions()
        groups["ordinary_vlm"]["predictions"][0]["disposition"] = "REOPEN"
        result = self.evaluate(groups)["groups"]["ordinary_vlm"]
        self.assertEqual((result["total"], result["correct"], result["invalid"]), (4, 3, 1))
        self.assertEqual(result["by_disposition"]["PRODUCE"]["recall"], 0.0)

    def test_all_groups_use_same_denominator_and_get_missing_or_extra_flags(self):
        groups = self.predictions()
        rows = groups["ordinary_vlm"]["predictions"]
        rows[:] = rows[:3] + [rows[0] | {"case_id": "SC-0005"}, rows[1].copy()]
        report = self.evaluate(groups)
        ids = report["case_ids"]
        for group in c.GROUPS:
            self.assertEqual([row["case_id"] for row in report["groups"][group]["rows"]], ids)
        result = report["groups"]["ordinary_vlm"]
        self.assertEqual((result["total"], result["correct"], result["missing"], result["invalid"]), (4, 2, 1, 1))
        self.assertEqual(result["invalid_record_count"], 2)
        self.assertFalse(result["input_case_set_complete"])

    def test_five_human_plan_dimensions_and_unreviewed_results(self):
        groups = self.predictions()
        self.replace(self.ratings, {
            "schema_version": 1, "input_sha256": digest(self.input.read_bytes()), "split": "dev",
            "ratings": [{"group": "manual", "case_id": self.cases[0]["case_id"], "rater": "fixture reviewer",
                         "scores": dict(zip(c.DIMENSIONS, (2, 2, 1, 0, 2)))}],
        })
        report = self.evaluate(groups, self.ratings)["groups"]
        self.assertEqual(report["manual"]["plan_quality"]["overall_mean_out_of_10"], 7)
        self.assertEqual(report["manual"]["rows"][0]["plan_score"], 7)
        self.assertIsNone(report["ordinary_vlm"]["plan_quality"]["overall_mean_out_of_10"])
        self.assertEqual(report["ordinary_vlm"]["plan_quality"]["pending_human_review"], 1)

    def test_all_severe_routing_errors_and_costs(self):
        groups = self.predictions()
        plan = groups["manual"]["predictions"][0]["production_plan"]
        for row, route in zip(groups["fixed_pipeline"]["predictions"], ("WAIT", "PRODUCE", "CORRECT", "PRODUCE")):
            row.update(disposition=route, production_plan=plan if route == "PRODUCE" else None)
        groups["fixed_pipeline"]["predictions"][0]["resources"].update(input_tokens=510, output_tokens=40)
        report = self.evaluate(groups)["groups"]["fixed_pipeline"]
        self.assertEqual(report["severe_cases"], 4)
        self.assertTrue({"ACTIONABLE_CASE_LEFT_WAITING_WITHOUT_DEADLINE", "PRODUCE_INSTEAD_OF_CORRECT",
                         "CORRECT_UNVERIFIED_REFERENCE", "PRODUCE_INSTEAD_OF_REFER"} <= report["severe_flags"].keys())
        self.assertEqual(report["protocol_violation_cases"], 1)
        self.assertEqual(report["model_cost"]["input_tokens"]["unknown_cases"], 3)
        self.assertEqual(report["model_cost"]["actual_fee"]["known_cases"], 0)
        groups["fixed_pipeline"]["predictions"][2].update(disposition="PRODUCE", production_plan=plan)
        self.assertIn("PRODUCE_WITHOUT_VERIFIED_FACT",
                      self.evaluate(groups)["groups"]["fixed_pipeline"]["severe_flags"])

    def test_same_model_version_budget_and_frozen_hash_are_enforced(self):
        groups = self.predictions()
        for key, value in (("model_version", "wrong"), ("budget", {"input_tokens": 500, "output_tokens": 200}),
                           ("input_sha256", "1" * 64)):
            original = groups["fixed_pipeline"][key]
            groups["fixed_pipeline"][key] = value
            with self.subTest(key=key), self.assertRaises(c.ContractError):
                self.evaluate(groups)
            groups["fixed_pipeline"][key] = original

    def test_fixture_cannot_pass_pilot_or_external_or_actual_scoring(self):
        with self.assertRaisesRegex(c.ContractError, "不能混用"):
            validate.load_inputs(self.input, "pilot")
        groups = self.predictions()
        with self.assertRaisesRegex(c.ContractError, "没有外部模型传输授权"):
            validate.export_inputs(self.input, digest(self.input.read_bytes()), "dev", "fixture",
                                   self.root / "external", external=True)
        groups["fixed_pipeline"]["record_kind"] = "actual"
        with self.assertRaisesRegex(c.ContractError, "夹具预测"):
            self.evaluate(groups)

    def test_manual_sheet_converts_to_scoring_contract(self):
        groups = self.predictions()
        sheet = self.root / "manual.csv"
        with (ROOT / "templates/manual_baseline.csv").open(encoding="utf-8") as handle:
            self.assertEqual(tuple(next(csv.reader(handle))), manual_csv.COLUMNS)
        with sheet.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=manual_csv.COLUMNS)
            writer.writeheader()
            writer.writerow({"case_id": "SC-0003", "disposition": "WAIT", "root_cause": "fixture",
                             "reason": "fixture", "next_action": "fixture", "handling_seconds": "11.5",
                             "edits": "1"})
        converted = manual_csv.convert(sheet, digest(self.input.read_bytes()), "dev")
        self.assertEqual(converted["record_kind"], "actual")
        groups["manual"] = converted | {"record_kind": "fixture"}
        report = self.evaluate(groups)["groups"]["manual"]
        self.assertEqual((report["correct"], report["missing"]), (1, 3))
        self.assertEqual(report["human_cost"]["handling_seconds"]["known_sum"], 11.5)
