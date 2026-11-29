"""Convert the manually completed result sheet to an offline score input."""

import argparse
import csv
from pathlib import Path

from .contracts import (
    HUMAN_METRICS, PLAN_FIELDS, SPLITS, UNKNOWN, SCHEMA_VERSION, ContractError, require, sha,
    validate_decision, validate_resources, write_json,
)

COLUMNS = (
    "case_id", "disposition", "root_cause", "reason", "next_action", "wait_hours",
    *PLAN_FIELDS, *HUMAN_METRICS,
)


def _measure(value, integer=False):
    if value in ("", UNKNOWN):
        return UNKNOWN
    return int(value) if integer else float(value)


def convert(sheet, input_sha256, split):
    sha(input_sha256, "冻结输入 SHA-256")
    predictions, seen = [], set()
    with Path(sheet).open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        require(tuple(reader.fieldnames or ()) == COLUMNS, "人工表头应与 manual_baseline.csv 模板一致")
        for raw in reader:
            require(None not in raw and all(isinstance(value, str) for value in raw.values()), "人工表行列不完整")
            if not any(value.strip() for value in raw.values()):
                continue
            draft = {key: value.strip() for key, value in raw.items()}
            choice_fields = ("case_id", "disposition", "root_cause", "reason", "next_action")
            decision = {key: draft[key] for key in choice_fields}
            plan_values = {key: draft[key] for key in PLAN_FIELDS}
            decision["production_plan"] = plan_values if any(plan_values.values()) else None
            decision["wait_hours"] = None if not draft["wait_hours"] else float(draft["wait_hours"])
            decision["human"] = {key: _measure(draft[key], integer=key != "handling_seconds")
                                 for key in HUMAN_METRICS}
            decision["resources"] = {"calls": 0, "input_tokens": UNKNOWN, "output_tokens": UNKNOWN,
                                     "elapsed_seconds": UNKNOWN, "actual_fee": UNKNOWN}
            validate_decision(decision, with_metrics=True)
            validate_resources(decision, "manual")
            key = decision["case_id"]
            require(key not in seen, f"人工表含重复案例：{key}")
            seen.add(key)
            predictions.append(decision)
    return {"schema_version": SCHEMA_VERSION, "group": "manual", "input_sha256": input_sha256,
            "split": split, "record_kind": "actual", "model": None, "model_version": None,
            "prompt_version": "manual_template_v1", "budget": None, "predictions": predictions}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--csv", type=Path, required=True)
    parser.add_argument("--input-sha256", required=True)
    parser.add_argument("--split", choices=sorted(SPLITS), required=True)
    parser.add_argument("--dest", type=Path, required=True)
    args = parser.parse_args()
    try:
        result = convert(args.csv, args.input_sha256, args.split)
        write_json(args.dest, result)
    except (ValueError, OSError) as exc:
        parser.exit(2, f"人工结果导入失败：{exc}\n")


if __name__ == "__main__":
    main()
