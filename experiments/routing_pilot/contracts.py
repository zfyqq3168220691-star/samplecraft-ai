"""Strict data contracts shared by the independent experiment tools."""

import json
import math
import re
from pathlib import Path

from samplecraft.batches import DISPOSITIONS

SPLITS = {"dev", "holdout"}
PROFILES = {"pilot", "fixture"}
GROUPS = ("manual", "ordinary_vlm", "fixed_pipeline")
SCHEMA_VERSION = 1
UNKNOWN = "UNKNOWN"
CASE_FIELDS = (
    "case_id", "split", "image_path", "image_sha256", "image_family_id", "derived_from_sha256",
    "source_type", "source_reference", "license", "authorization", "target_model",
    "target_model_version", "run_reference", "question", "run_context", "observed_output",
    "reference_answer", "reference_status", "accepted_fact", "fact_basis",
)
MODEL_FIELDS = (
    "case_id", "question", "run_context", "observed_output", "reference_answer",
    "reference_status", "accepted_fact", "fact_basis", "unconfirmed_content",
)
CASE_OPTIONAL_FIELDS = ("unconfirmed_content",)
REFERENCE_STATUS_NOTE = "verified 表示参考答案已经经过独立证据核实，不表示参考答案一定正确。"
GOLD_FIELDS = (
    "case_id", "expected_disposition", "expected_root_cause", "gold_reason", "required_action",
    "production_acceptance_criteria", "severity", "reviewer", "review_status", "wait_sla_hours",
)
PLAN_FIELDS = (
    "target_error", "change_only", "positive_caption", "negative_caption",
    "preserve_facts", "coverage", "stop_condition", "asset_scope",
)
DIMENSIONS = ("target_error", "single_variable", "valid_contrast", "fact_preservation", "coverage_and_stop")
HUMAN_METRICS = (
    "handling_seconds", "edits", "overturned_ai_decisions", "invalid_produced", "reworks",
)
MODEL_METRICS = ("calls", "input_tokens", "output_tokens", "elapsed_seconds", "actual_fee")
BUDGET_FIELDS = ("input_tokens", "output_tokens")
DECISION_FIELDS = ("case_id", "disposition", "root_cause", "reason", "next_action",
                   "production_plan", "wait_hours")
RUN_FIELDS = (
    "schema_version", "group", "input_sha256", "split", "record_kind",
    "model", "model_version", "prompt_version", "budget", "predictions",
)
SOURCES = {"real_model_failure", "synthetic_control", "test_fixture"}


class ContractError(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise ContractError(message)


def fields(value, keys, label):
    require(isinstance(value, dict), f"{label} 必须是对象")
    keys = set(keys)
    missing = keys - value.keys()
    extra = value.keys() - keys
    require(not missing and not extra,
            f"{label} 字段不符，缺少 {sorted(missing)}，多出 {sorted(extra)}")
    return value


def series(value, label, *, allow_empty=False):
    require(isinstance(value, list) and (allow_empty or value), f"{label} 必须是列表")
    return value


def text(value, label, *, optional=False):
    if optional and value is None:
        return
    require(isinstance(value, str) and bool(value.strip()), f"{label} 必须是非空文本")


def choice(value, choices, label):
    require(isinstance(value, str) and value in choices, f"{label} 值不合法")


def case_id(value):
    require(isinstance(value, str) and bool(re.fullmatch(r"SC-[0-9]{4,10}", value)),
            "case_id 应为无标签暗示的 SC-数字")
    return value


def sha(value, label):
    require(isinstance(value, str) and bool(re.fullmatch(r"[a-f0-9]{64}", value)),
            f"{label} 必须是小写 SHA-256")


def number(value, label, *, integer=False, unknown=False, minimum=0):
    if unknown and value == UNKNOWN:
        return
    valid = type(value) is int if integer else type(value) in (int, float)
    require(valid and (type(value) is int or math.isfinite(value)) and value >= minimum,
            f"{label} 必须是有效的非负{'整数' if integer else '数值'}")


def _json_pairs(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, f"JSON 键重复：{key}")
        result[key] = value
    return result


def _invalid_constant(value):
    raise ContractError(f"JSON 不能包含 {value}")


def read_json(path):
    path = Path(path)
    content = path.read_bytes()
    try:
        return json.loads(content, object_pairs_hook=_json_pairs, parse_constant=_invalid_constant), content
    except (UnicodeError, ValueError) as exc:
        raise ContractError(f"{path.name}：{exc}") from exc


def encode_json(data):
    return (json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode("utf-8")


def write_json(path, data):
    with Path(path).open("xb") as handle:
        handle.write(encode_json(data))


def index_rows(rows, label):
    result = {}
    for row in series(rows, label):
        require(isinstance(row, dict), f"{label} 行必须是对象")
        key = case_id(row.get("case_id"))
        require(key not in result, f"{label} 含重复 case_id：{key}")
        result[key] = row
    return result


def validate_case(row, profile):
    optional = tuple(key for key in CASE_OPTIONAL_FIELDS if isinstance(row, dict) and key in row)
    case = fields(row, (*CASE_FIELDS, *optional), "实验输入")
    key = case_id(case["case_id"])
    choice(case["split"], SPLITS, key + " split")
    choice(case["source_type"], SOURCES, key + " source_type")
    require((case["source_type"] == "test_fixture") == (profile == "fixture"),
            f"{key} 测试夹具与实验材料不能混用")
    choice(case["authorization"], {"local_only", "external_allowed"}, key + " authorization")
    if case["source_type"] == "test_fixture":
        require(case["authorization"] == "local_only", f"{key} 夹具只用于本机")
    choice(case["reference_status"], {"verified", "unverified"}, key + " reference_status")
    for name in ("image_path", "image_family_id", "source_reference", "license",
                 "question", "observed_output"):
        text(case[name], key + " " + name)
    for name in ("reference_answer", "accepted_fact", "fact_basis", "run_context"):
        text(case[name], key + " " + name, optional=True)
    text(case.get("unconfirmed_content"), key + " unconfirmed_content", optional=True)
    if case["reference_status"] == "verified":
        require(case["reference_answer"] is not None, f"{key} 已核实的参考答案不能为空")
    if case["accepted_fact"] is not None:
        require(case["fact_basis"] is not None, f"{key} 已确认事实缺少依据")
    for name in ("target_model", "target_model_version", "run_reference"):
        if case["source_type"] == "real_model_failure":
            text(case[name], key + " " + name)
            require(case[name] != UNKNOWN, f"{key} 真实坏例缺少 {name}")
        else:
            require(case[name] is None, f"{key} 控制或夹具不能声称来自模型运行")
    sha(case["image_sha256"], key + " image_sha256")
    parents = series(case["derived_from_sha256"], key + " derived_from_sha256", allow_empty=True)
    for parent in parents:
        sha(parent, key + " 衍生来源")
    require(len(set(parents)) == len(parents) and case["image_sha256"] not in parents,
            f"{key} 衍生来源重复或自引用")
    # Never carry a serialized answer record inside a business-text field.
    forbidden = set(GOLD_FIELDS) - {"case_id"}
    for name in MODEL_FIELDS:
        value = case.get(name)
        if value:
            require(not any(re.search(r"\b" + field + r"\b", value, re.I) for field in forbidden),
                    f"{key} {name} 含金标准字段名")


def decision_violations(case, disposition):
    """Check evidence availability. A verified reference can still be disproved by that evidence."""
    usable_fact = bool(case["accepted_fact"] and case["fact_basis"])
    violations = []
    if disposition == "PRODUCE":
        if not usable_fact:
            violations.append("PRODUCE_WITHOUT_VERIFIED_FACT")
        if case["reference_status"] != "verified":
            violations.append("PRODUCE_WITH_UNVERIFIED_REFERENCE")
    if disposition == "CORRECT":
        if case["reference_status"] != "verified":
            violations.append("CORRECT_UNVERIFIED_REFERENCE")
        if not usable_fact:
            violations.append("CORRECT_WITHOUT_VERIFIED_FACT")
    return violations


def validate_gold(row, case):
    gold = fields(row, GOLD_FIELDS, "人工金标准")
    for name in ("expected_root_cause", "gold_reason", "required_action", "reviewer"):
        text(gold[name], name)
    choice(gold["expected_disposition"], DISPOSITIONS, "expected_disposition")
    choice(gold["severity"], {"low", "moderate", "high", "critical"}, "severity")
    policy = {"human_confirmed"} if case["source_type"] == "real_model_failure" else (
        {"control_authored", "human_confirmed"} if case["source_type"] == "synthetic_control"
        else {"fixture_only"}
    )
    choice(gold["review_status"], policy, "review_status")
    criteria = series(gold["production_acceptance_criteria"], "production_acceptance_criteria",
                      allow_empty=True)
    for item in criteria:
        text(item, "production_acceptance_criteria")
    produce = gold["expected_disposition"] == "PRODUCE"
    require(bool(criteria) == produce, "生产验收要求仅在 PRODUCE 金标准中填写")
    require(not decision_violations(case, gold["expected_disposition"]),
            f"{case['case_id']} 金标准缺少必要的已核实证据")
    if gold["wait_sla_hours"] is not None:
        number(gold["wait_sla_hours"], "wait_sla_hours")


def validate_decision(row, *, with_metrics=False):
    fields(row, (*DECISION_FIELDS, "human", "resources") if with_metrics else DECISION_FIELDS, "预测")
    case_id(row["case_id"])
    choice(row["disposition"], DISPOSITIONS, "disposition")
    for name in ("root_cause", "reason", "next_action"):
        text(row[name], name)
    if row["disposition"] == "PRODUCE":
        plan = fields(row["production_plan"], PLAN_FIELDS, "生产计划")
        for name in PLAN_FIELDS:
            text(plan[name], name)
        choice(plan["asset_scope"], {"provided_image_only"}, "asset_scope")
        require(plan["positive_caption"].strip().casefold() != plan["negative_caption"].strip().casefold(),
                "正反描述必须有差异")
    else:
        require(row["production_plan"] is None, "非 PRODUCE 不应携带生产计划")
    if row["wait_hours"] is not None:
        require(row["disposition"] == "WAIT", "只有 WAIT 可以填 wait_hours")
        number(row["wait_hours"], "wait_hours")


def validate_resources(row, group):
    human = fields(row["human"], HUMAN_METRICS, "人工成本")
    for key in HUMAN_METRICS:
        number(human[key], key, integer=key != "handling_seconds", unknown=True)
    usage = fields(row["resources"], MODEL_METRICS, "模型资源")
    for key in ("calls", "input_tokens", "output_tokens", "elapsed_seconds"):
        number(usage[key], key, integer=key != "elapsed_seconds", unknown=key != "calls")
    if group == "manual":
        require(usage["calls"] == 0 and usage["input_tokens"] in (UNKNOWN, 0)
                and usage["output_tokens"] in (UNKNOWN, 0) and usage["actual_fee"] == UNKNOWN,
                "manual 不记录模型调用或费用")
    if usage["actual_fee"] != UNKNOWN:
        fee = fields(usage["actual_fee"], ("amount", "currency", "billing_reference"), "实际费用")
        number(fee["amount"], "amount")
        require(isinstance(fee["currency"], str) and bool(re.fullmatch(r"[A-Z]{3}", fee["currency"])),
                "currency 应为三位货币码")
        text(fee["billing_reference"], "billing_reference")
        require(fee["billing_reference"] != UNKNOWN, "实际费用须有账单引用")


def validate_run(run, group, input_hash, split, profile):
    fields(run, RUN_FIELDS, "预测文件")
    require(type(run["schema_version"]) is int and run["schema_version"] == SCHEMA_VERSION, "预测版本不符")
    require(run["group"] == group and run["input_sha256"] == input_hash and run["split"] == split,
            f"{group} 的分组、数据哈希或集合与冻结集不符")
    require(run["record_kind"] == ("fixture" if profile == "fixture" else "actual"),
            f"{group} 夹具预测不能用来评分正式实验")
    text(run["prompt_version"], "prompt_version")
    if group == "manual":
        require(all(run[key] is None for key in ("model", "model_version", "budget")),
                "人工组不能填模型配置")
    else:
        for name in ("model", "model_version"):
            text(run[name], name)
            require(run[name] != UNKNOWN, f"{group} 缺少可比较的 {name}")
        budget = fields(run["budget"], BUDGET_FIELDS, "每题共用预算")
        for name in BUDGET_FIELDS:
            number(budget[name], name, integer=True, minimum=1)
    series(run["predictions"], f"{group} predictions", allow_empty=True)
