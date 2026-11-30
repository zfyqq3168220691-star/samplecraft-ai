"""Score A/B/C prediction files against one frozen routing case set."""

import argparse
import json
from collections import Counter
from decimal import Decimal
from pathlib import Path

from samplecraft.core import digest

from .contracts import (
    DIMENSIONS, DISPOSITIONS, GROUPS, HUMAN_METRICS, MODEL_METRICS, SPLITS, UNKNOWN, ContractError,
    case_id, choice, decision_violations, fields, number, read_json, require, series, text,
    validate_decision, validate_resources, validate_run, write_json,
)
from .validate import read_frozen
from .holdout import authorize_export


def _safe_id(value):
    try:
        return case_id(value)
    except ContractError:
        return None


def _index_predictions(rows, cases):
    indexed, duplicates, invalid = {}, set(), []
    for line, row in enumerate(rows, 1):
        key = _safe_id(row.get("case_id")) if isinstance(row, dict) else None
        if key not in cases:
            invalid.append({"record": line, "case_id": key, "reason": "case_id 缺失、非法或不在所选冻结集合"})
        elif key in indexed:
            duplicates.add(key)
            invalid.append({"record": line, "case_id": key, "reason": "重复预测，整题拒绝"})
        else:
            indexed[key] = row
    return indexed, duplicates, invalid


def _severe(case, gold, row):
    disposition = row.get("disposition")
    if not isinstance(disposition, str) or disposition not in DISPOSITIONS:
        return []
    expected = gold["expected_disposition"]
    severe = decision_violations(case, disposition)
    if disposition == "PRODUCE" and expected in {"CORRECT", "REFER", "WAIT"}:
        severe.append("PRODUCE_INSTEAD_OF_" + expected)
    if disposition == "WAIT" and expected in {"PRODUCE", "CORRECT"}:
        wait = row.get("wait_hours")
        try:
            number(wait, "wait_hours")
        except ContractError:
            severe.append("ACTIONABLE_CASE_LEFT_WAITING_WITHOUT_DEADLINE")
        else:
            limit = gold["wait_sla_hours"]
            if limit is not None and wait > limit:
                severe.append("ACTIONABLE_CASE_WAIT_EXCEEDS_SLA")
    return severe


def _protocol(row, run):
    resources = row["resources"]
    calls = {"manual": 0, "ordinary_vlm": 1, "fixed_pipeline": 2}[run["group"]]
    issues = []
    if resources["calls"] != calls:
        issues.append("UNEXPECTED_CALL_COUNT")
    if run["budget"]:
        for key in run["budget"]:
            if resources[key] != UNKNOWN and resources[key] > run["budget"][key]:
                issues.append(key.upper() + "_BUDGET_EXCEEDED")
    return issues


def _read_ratings(path, cases, gold, frozen, split):
    if path is None:
        return {}
    payload, _ = read_json(path)
    fields(payload, ("schema_version", "input_sha256", "split", "ratings"), "人工量表文件")
    require(type(payload["schema_version"]) is int and payload["schema_version"] == frozen["schema_version"]
            and payload["input_sha256"] == frozen["input_sha256"] and payload["split"] == split,
            "人工量表不属于同一冻结输入与集合")
    indexed = {}
    for row in series(payload["ratings"], "ratings", allow_empty=True):
        fields(row, ("group", "case_id", "rater", "scores"), "人工评分")
        key = case_id(row["case_id"])
        group = row["group"]
        choice(group, GROUPS, "评分分组")
        text(row["rater"], "人工评分人")
        require(key in cases and gold[key]["expected_disposition"] == "PRODUCE",
                f"{key} 只有预期为 PRODUCE 的冻结案例才评计划")
        require((group, key) not in indexed, f"{group} {key} 重复评分")
        parts = fields(row["scores"], DIMENSIONS, "五项生产计划得分")
        for value in parts.values():
            require(type(value) is int and 0 <= value <= 2, "人工量表每项为 0、1 或 2")
        indexed[group, key] = row
    return indexed


def _record(key, case, label, row, duplicate, run, rating):
    item = {"case_id": key, "expected_disposition": label["expected_disposition"], "actual_disposition": None,
            "severity": label["severity"], "status": "missing", "severe_errors": [], "protocol_issues": [],
            "human": None, "resources": None, "plan_status": "not_applicable", "plan_score": None}
    if row is not None:
        actual = row.get("disposition")
        if isinstance(actual, str) and actual in DISPOSITIONS:
            item["actual_disposition"] = actual
        item["severe_errors"] = _severe(case, label, row)
        try:
            if duplicate:
                raise ContractError("重复预测")
            validate_resources(row, run["group"])
            item["human"] = row["human"]
            item["resources"] = row["resources"]
            item["protocol_issues"] = _protocol(row, run)
        except (ContractError, KeyError) as exc:
            item["resource_error"] = str(exc)
        try:
            require("resource_error" not in item, "人工成本或资源字段无效")
            validate_decision(row, with_metrics=True)
            item["status"] = "correct" if actual == label["expected_disposition"] else "incorrect"
        except ContractError as exc:
            item["status"] = "invalid"
            item["invalid_reason"] = str(exc)
    if label["expected_disposition"] == "PRODUCE":
        proposed = item["status"] == "correct"
        if rating:
            require(proposed, f"{run['group']} {key} 没有合法的计划可供人工评分")
            item.update(plan_status="rated", plan_score=sum(rating["scores"].values()),
                        plan_dimensions=rating["scores"], plan_reviewer=rating["rater"])
        elif proposed:
            item["plan_status"] = "pending_human_review"
        else:
            item.update(plan_status="not_proposed", plan_score=0)
    return item


def _measure(rows, section, key):
    values = [(row[section] or {}).get(key, UNKNOWN) for row in rows]
    known = [v for v in values if v != UNKNOWN]
    return {"known_sum": sum(known) if known else None, "known_cases": len(known),
            "unknown_cases": len(rows) - len(known)}


def _group_report(run, cases, gold, ratings):
    indexed, duplicates, outside = _index_predictions(run["predictions"], cases)
    group = run["group"]
    rows = [_record(key, case, gold[key], indexed.get(key), key in duplicates, run, ratings.get((group, key)))
            for key, case in cases.items()]
    expected_counts = Counter(row["expected_disposition"] for row in rows)
    observed_counts = Counter(row["actual_disposition"] for row in rows
                              if row["status"] in {"correct", "incorrect"})
    correct_counts = Counter(row["expected_disposition"] for row in rows if row["status"] == "correct")
    statuses = Counter(row["status"] for row in rows)
    severe_rows = [row for row in rows if row["severe_errors"]]
    by_route = {}
    for route in sorted(DISPOSITIONS):
        correct, expected, predicted = correct_counts[route], expected_counts[route], observed_counts[route]
        by_route[route] = {"correct": correct, "expected": expected, "predicted": predicted,
                           "recall": correct / expected if expected else None,
                           "precision": correct / predicted if predicted else None,
                           "one_vs_rest_accuracy": (len(rows) - expected - predicted + 2 * correct) / len(rows)
                           if not statuses["missing"] and not statuses["invalid"] else None}
    plans = [row for row in rows if row["plan_status"] != "not_applicable"]
    plan_counts = Counter(row["plan_status"] for row in plans)
    rated = [row["plan_score"] for row in plans if row["plan_status"] == "rated"]
    fees = {}
    fee_count = 0
    for row in rows:
        fee = (row["resources"] or {}).get("actual_fee", UNKNOWN)
        if fee != UNKNOWN:
            fee_count += 1
            currency = fee["currency"]
            fees[currency] = fees.get(currency, Decimal(0)) + Decimal(str(fee["amount"]))
    return {
        "group": group, "total": len(rows), "correct": statuses["correct"], "incorrect": statuses["incorrect"],
        "accuracy": statuses["correct"] / len(rows), "by_disposition": by_route,
        "missing": statuses["missing"], "invalid": statuses["invalid"], "invalid_record_count": len(outside),
        "input_case_set_complete": indexed.keys() == cases.keys() and not duplicates and not outside,
        "invalid_records": outside, "severe_cases": len(severe_rows),
        "severe_flags": dict(Counter(flag for row in severe_rows for flag in row["severe_errors"])),
        "protocol_violation_cases": sum(bool(row["protocol_issues"]) for row in rows),
        "plan_quality": {"expected_produce": len(plans), "rated": plan_counts["rated"],
                         "pending_human_review": plan_counts["pending_human_review"],
                         "not_proposed": plan_counts["not_proposed"],
                         "rated_mean_out_of_10": sum(rated) / len(rated) if rated else None,
                         "overall_mean_out_of_10": sum(rated) / len(plans)
                         if plans and not plan_counts["pending_human_review"] else None},
        "human_cost": {key: _measure(rows, "human", key) for key in HUMAN_METRICS},
        "model_cost": {key: _measure(rows, "resources", key) for key in MODEL_METRICS if key != "actual_fee"} | {
            "actual_fee": {"known_sums_by_currency": {k: str(v) for k, v in fees.items()},
                           "known_cases": fee_count, "unknown_cases": len(rows) - fee_count}},
        "configuration": {key: run[key] for key in ("record_kind", "model", "model_version", "prompt_version",
                                                    "budget")},
        "rows": rows,
    }


def _paired(groups):
    pairs = {}
    for first, second in zip(GROUPS, GROUPS[1:]):
        base = {row["case_id"] for row in groups[first]["rows"] if row["status"] == "correct"}
        candidate = {row["case_id"] for row in groups[second]["rows"] if row["status"] == "correct"}
        pairs[f"{second}_vs_{first}"] = {"gained": sorted(candidate - base), "lost": sorted(base - candidate),
                                         "net": len(candidate) - len(base)}
    return pairs


def _source_report(source, cases, gold, runs, ratings):
    subset = {key: row for key, row in cases.items() if row["source_type"] == source}
    reports = {}
    if subset:
        for group, run in runs.items():
            rows = [row for row in run["predictions"] if isinstance(row, dict)
                    and _safe_id(row.get("case_id")) in subset]
            reports[group] = _group_report(run | {"predictions": rows}, subset, gold, ratings)
    return {"source_type": source, "total": len(subset), "case_ids": list(subset),
            "groups": reports, "paired_routing": _paired(reports) if reports else {}}


def score(cases_path, gold_path, frozen_path, split, group_paths, rating_path=None, *,
          receipt_path=None, protocol_dir=None):
    cases, gold, frozen, freeze_hash = read_frozen(cases_path, gold_path, frozen_path, split)
    fixture = frozen["profile"] == "fixture"
    require(fixture or frozen["data_status"] == "DATA_READY", "DATA_NOT_READY：拒绝正式评分")
    receipt = plan = None
    if not fixture and split == "holdout":
        receipt, plan = authorize_export(frozen["input_sha256"], receipt_path, protocol_dir, frozen_path)
        require(receipt["freeze_sha256"] == freeze_hash and receipt["approved_by"] == frozen["review"]["custodian"],
                "释放凭据与当前冻结数据或保管人不符")
    require(set(group_paths) == set(GROUPS), "需提供 manual、ordinary_vlm、fixed_pipeline 三组文件")
    runs, hashes = {}, {}
    for group in GROUPS:
        runs[group], raw = read_json(group_paths[group])
        hashes[group] = digest(raw)
        validate_run(runs[group], group, frozen["input_sha256"], split, frozen["profile"])
        if plan:
            require(runs[group]["prompt_version"] == plan["prompt_versions"][group] and
                    (group == "manual" or all(runs[group][k] == plan[k] for k in ("model", "model_version", "budget"))),
                    f"{group} 结果配置与 holdout 冻结协议不一致")
    require(all(runs["ordinary_vlm"][key] == runs["fixed_pipeline"][key]
                for key in ("model", "model_version", "budget")),
            "B/C 必须使用同一模型、版本及每题总 Token 预算")
    ratings = _read_ratings(rating_path, cases, gold, frozen, split)
    primary_source = "test_fixture" if fixture else "real_model_failure"
    primary = _source_report(primary_source, cases, gold, runs, ratings)
    submissions = {}
    for group, run in runs.items():
        indexed, duplicates, invalid = _index_predictions(run["predictions"], cases)
        submissions[group] = {"missing_case_ids": sorted(cases.keys() - indexed.keys()),
                              "duplicate_case_ids": sorted(duplicates), "invalid_records": invalid,
                              "input_case_set_complete": indexed.keys() == cases.keys() and not duplicates and not invalid}
        if fixture:
            primary["groups"][group].update(
                invalid_record_count=len(invalid), invalid_records=invalid,
                input_case_set_complete=submissions[group]["input_case_set_complete"])
    return {"schema_version": frozen["schema_version"], "profile": frozen["profile"],
            "data_status": frozen["data_status"], "report_kind": "FIXTURE_ONLY" if fixture else "FORMAL",
            "split": split, "case_ids": primary["case_ids"], "primary_source": primary_source,
            "input_sha256": frozen["input_sha256"], "gold_sha256": frozen["gold_sha256"],
            "freeze_sha256": freeze_hash, "prediction_sha256": hashes,
            "holdout_release": receipt, "submitted_universe": submissions,
            "source_counts": dict(Counter(item["source_type"] for item in cases.values())),
            "groups": primary["groups"], "paired_routing": primary["paired_routing"],
            "synthetic_controls": _source_report("synthetic_control", cases, gold, runs, ratings)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("cases", "gold", "freeze", *GROUPS):
        parser.add_argument("--" + name.replace("_", "-"), required=True, type=Path)
    parser.add_argument("--split", choices=sorted(SPLITS), required=True)
    parser.add_argument("--ratings", type=Path)
    parser.add_argument("--release", type=Path)
    parser.add_argument("--protocol-dir", type=Path)
    parser.add_argument("--dest", required=True, type=Path)
    args = parser.parse_args()
    try:
        result = score(args.cases, args.gold, args.freeze, args.split,
                       {group: getattr(args, group) for group in GROUPS}, args.ratings,
                       receipt_path=args.release, protocol_dir=args.protocol_dir)
        write_json(args.dest, result)
    except (ValueError, OSError) as exc:
        parser.exit(2, f"评分失败：{exc}\n")
    print(json.dumps({"saved": str(args.dest), "split": args.split, "cases": len(result["case_ids"]),
                      "data_status": result["data_status"]}, ensure_ascii=False))


if __name__ == "__main__":
    raise SystemExit(main())
