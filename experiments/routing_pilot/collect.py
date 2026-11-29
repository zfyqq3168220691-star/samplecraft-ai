"""Initialize local CSV sheets and build a validated pilot manifest without guessing facts."""

import argparse
import json
import os
import tempfile
from pathlib import Path

from samplecraft.core import read_image

from .contracts import CASE_FIELDS, CASE_OPTIONAL_FIELDS, GOLD_FIELDS, index_rows, require, validate_case, validate_gold
from .review import TABLES, read_sheet, relative_file
from .validate import certify

TEMPLATES = Path(__file__).with_name("templates")
LOCAL_ROOT = Path(__file__).resolve().parents[2] / ".local/experiments/routing_pilot"
CASE_HEADER = (*CASE_FIELDS, *CASE_OPTIONAL_FIELDS)
NULLABLE = {"target_model", "target_model_version", "run_reference", "run_context",
            "reference_answer", "accepted_fact", "fact_basis", "unconfirmed_content"}


def initialize(root):
    root = Path(root)
    for name in ("inputs/images", "private/raw", "private/review_records", "private/protocol"):
        (root / name).mkdir(parents=True, exist_ok=True)
    sheets = {"case_intake.csv": "inputs/case_intake.csv", "gold_review.csv": "private/gold_review.csv"}
    for table in TABLES:
        sheets[table + ".csv"] = f"private/review_records/{table}.csv"
    for filename, relative in sheets.items():
        target = root / relative
        if not target.exists():
            with target.open("xb") as handle:
                handle.write((TEMPLATES / filename).read_bytes())
    return {"status": "COLLECTION_INITIALIZED", "root": str(root), "case_sheets": list(sheets.values()),
            "created_fake_cases": 0}


def _case(root, row):
    require(row["image_path"].startswith("images/"), "image_path 应以 images/ 开头")
    file = relative_file(root / "inputs", row["image_path"], "原图")
    sha, _, _ = read_image(file)
    require(not row["image_sha256"] or row["image_sha256"] == sha, "手填 SHA-256 与原图不符")
    if row["derived_from_sha256"]:
        row["derived_from_sha256"] = json.loads(row["derived_from_sha256"])
    else:
        row["derived_from_sha256"] = []
    row["image_sha256"] = sha
    for key in NULLABLE:
        row[key] = row[key] or None
    validate_case(row, "pilot")
    return row


def _gold(row, cases):
    row["production_acceptance_criteria"] = [
        line.strip() for line in row["production_acceptance_criteria"].splitlines() if line.strip()]
    if row["wait_sla_hours"]:
        row["wait_sla_hours"] = float(row["wait_sla_hours"])
    else:
        row["wait_sla_hours"] = None
    require(row["case_id"] in cases, "人工金标准的 case_id 不在录入表中")
    validate_gold(row, cases[row["case_id"]])
    return row


def _parse(path, header, converter):
    rows, _ = read_sheet(path, header)
    cases, errors = [], []
    for line, row in rows:
        try:
            cases.append(converter(row))
        except (ValueError, OSError) as exc:
            errors.append(f"{path.name} 第 {line} 行 ({row.get('case_id', '')})：{exc}")
    require(not errors, "\n".join(errors))
    return cases


def _candidate(path, obj):
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".collection-", suffix=".json",
                                     delete=False) as handle:
        candidate = Path(handle.name)
        try:
            handle.write((json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode())
        except BaseException:
            handle.close()
            candidate.unlink(missing_ok=True)
            raise
    return candidate


def build(root):
    root = Path(root)
    private = root / "private"
    require(not (private / "freeze.json").exists(), "该采集版本已冻结，请另建版本")
    cases = _parse(root / "inputs/case_intake.csv", CASE_HEADER, lambda row: _case(root, row))
    require(cases, "尚无案例。请先填写 inputs/case_intake.csv")
    indexed = index_rows(cases, "案例表")
    gold = _parse(private / "gold_review.csv", GOLD_FIELDS, lambda row: _gold(row, indexed))
    require(gold, "尚无人工作业金标准。请先填写 private/gold_review.csv")
    input_path, gold_path = root / "inputs/cases.json", private / "gold.json"
    temporary = []
    try:
        temporary.append(_candidate(input_path, {"schema_version": 1, "cases": cases}))
        temporary.append(_candidate(gold_path, {"schema_version": 1, "gold": gold}))
        result = certify(*temporary, "pilot")
        os.replace(temporary[0], input_path)
        os.replace(temporary[1], gold_path)
    finally:
        for path in temporary:
            path.unlink(missing_ok=True)
    return {"status": "COLLECTION_BUILT", "cases": len(cases), "input": str(input_path),
            "gold": str(gold_path), "data_status": result["data_status"], "splits": result["splits"],
            "missing_reviews": result["review"]["missing"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("init", "build"))
    parser.add_argument("--root", type=Path, default=LOCAL_ROOT / "real-v1")
    args = parser.parse_args()
    try:
        root = args.root.resolve()
        require(root.is_relative_to(LOCAL_ROOT.resolve()) and root != LOCAL_ROOT.resolve(),
                f"采集目录应在 Git 忽略的 {LOCAL_ROOT} 下")
        result = initialize(root) if args.action == "init" else build(root)
    except (ValueError, OSError) as exc:
        parser.exit(2, f"采集失败：{exc}\n")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
