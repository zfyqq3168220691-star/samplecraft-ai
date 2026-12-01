"""Immutable batch evaluation imports. Gold stays with the offline evaluator."""

import argparse
import json
import re
import sqlite3
import uuid
from contextlib import closing
from pathlib import Path

from . import evaluation, identity, tasks
from .core import WorkflowError, canonical, digest, now, require_text

SETUP = ("dataset_sha256", "experiment_id", "intervention", "baseline_config",
         "candidate_config", "model", "model_version", "prompt_version")
PROTOCOL = ("case_ids", "metric", "scope", "min_valid", "min_net_gain", "max_regressions", "missing_policy", "source_reference")


def _registration(data, user):
    from experiments.routing_pilot.contracts import choice, fields, number, series

    if "protocol" not in data:
        return {}
    if data.get("confirm_before_results") is not True:
        raise WorkflowError("需要人工确认评测结果尚未打开，才可冻结预登记门槛")
    plan = fields(data["protocol"], PROTOCOL, "预登记方案")
    ids = series(plan["case_ids"], "冻结题目 ID")
    if len(ids) > 10000 or any(not isinstance(key, str) or not key.strip() or len(key) > 150 for key in ids) or len(ids) != len(set(ids)):
        raise WorkflowError("冻结题目 ID 格式无效或有重复")
    choice(plan["metric"], {"net_correct_gain"}, "指标")
    choice(plan["missing_policy"], {"reject", "count_as_incorrect"}, "缺失策略")
    number(plan["min_valid"], "最少有效配对", integer=True, minimum=1)
    number(plan["min_net_gain"], "最低正确数净增", integer=True, minimum=1)
    number(plan["max_regressions"], "容忍退化数", integer=True)
    if max(plan["min_valid"], plan["min_net_gain"], plan["max_regressions"]) > len(ids):
        raise WorkflowError("预登记门槛大于冻结样本数")
    require_text(plan, "scope")
    require_text(plan, "source_reference")
    frozen = plan | {"case_ids": sorted(ids), "registered_by": user["id"], "registered_at": now()}
    return {"protocol": frozen, "protocol_sha256": digest(canonical(frozen).encode())}


def _protocol_result(setup, rows, summary):
    plan = setup.get("protocol")
    valid = sum(not row["incomplete"] for row in rows)
    status = "EXPLORATORY_IMPROVEMENT" if summary["candidate_correct"] > summary["baseline_correct"] else "ENGINEERING_VALID"
    if not plan:
        return {"status": status, "valid_pairs": valid, "reasons": ["NO_PREREGISTRATION"],
                "business_value": "NOT_VERIFIED"}
    if sorted(row["case_id"] for row in rows) != plan["case_ids"]:
        raise WorkflowError("逐题结果 ID 与预登记冻结分母不一致；缺失预测必须保留原 ID")
    paired = [row for row in rows if not row["incomplete"]]
    # Under the counted-missing policy a missing pair gives neither arm a correct answer.
    gain = sum(row["candidate_ok"] - row["baseline_ok"] for row in paired)
    regressions = sum(row["baseline_ok"] and not row["candidate_ok"] for row in paired)
    reasons = []
    if valid < plan["min_valid"]:
        reasons.append("TOO_FEW_VALID_PAIRS")
    if gain < plan["min_net_gain"]:
        reasons.append("INSUFFICIENT_GAIN")
    if regressions > plan["max_regressions"]:
        reasons.append("REGRESSION_LIMIT_EXCEEDED")
    if plan["missing_policy"] == "reject" and valid != len(rows):
        reasons.append("MISSING_PREDICTIONS")
    return {"status": status if reasons else "PREREGISTERED_THRESHOLDS_MET", "valid_pairs": valid,
            "net_gain": gain, "paired_regressions": regressions, "reasons": reasons, "business_value": "NOT_VERIFIED"}


def _external_evidence(setup, report):
    evidence = report.get("evidence")
    if setup["mode"] != "external" or not setup.get("protocol"):
        return None
    if not isinstance(evidence, dict) or evidence.get("source_reference") != setup["protocol"]["source_reference"]:
        raise WorkflowError("正式外部报告须提供与预登记相符的来源证据")
    fields = ("source_reference", "baseline_run_reference", "candidate_run_reference", "baseline_run_sha256", "candidate_run_sha256")
    if evidence.keys() != set(fields):
        raise WorkflowError("需要两组原始记录位置和 SHA-256")
    for name in fields:
        value = require_text(evidence, name)
        if value.upper() == "UNKNOWN" or (name.endswith("sha256") and not re.fullmatch(r"[a-f0-9]{64}", value)):
            raise WorkflowError("原始运行证据不完整")
    if evidence["baseline_run_sha256"] == evidence["candidate_run_sha256"]:
        raise WorkflowError("基线与候选须分别提供原始运行证据")
    return evidence


def _row(conn, task, key):
    row = conn.execute("SELECT * FROM batch_evaluation WHERE task_id=? AND id=?", (task, key)).fetchone()
    if not row:
        identity.forbidden()
    return dict(row)


def delivery(conn, key):
    row = conn.execute("SELECT manifest,id,iteration_id FROM batch_delivery WHERE id=?", (key,)).fetchone()
    if not row:
        raise WorkflowError("没有冻结交付版本")
    return dict(row)


def inspect(conn, task_id):
    result = []
    for row in conn.execute("SELECT * FROM batch_evaluation WHERE task_id=? ORDER BY created_at", (task_id,)):
        item = dict(row)
        for key in ("setup", "report", "decision", "review"):
            item[key] = json.loads(item[key]) if item[key] else None
        result.append(item)
    return result


def quality_snapshot(conn, iteration, manifest):
    counts = conn.execute("""SELECT COUNT(*) AS imports, COUNT(DISTINCT i.asset_hash) AS unique_images
        FROM iteration_item x JOIN issue i ON x.issue_id=i.id WHERE x.iteration_id=?""", (iteration,)).fetchone()
    reviews = conn.execute("""SELECT COUNT(*) AS review_count, SUM(r.decision='REWORK') AS reworks
        FROM review r JOIN iteration_item x ON x.issue_id=r.issue_id WHERE x.iteration_id=?""", (iteration,)).fetchone()
    coverage = [{"group": group, "minimum": minimum, "approved": len({member["asset_sha256"]
                 for member in manifest["members"] if member["group"] == group})}
                for group, minimum in manifest["plan"]["coverage"].items()]
    return {"imports": counts["imports"], "duplicate_images": counts["imports"] - counts["unique_images"],
            "reworks": reviews["reworks"], "review_count": reviews["review_count"],
            "coverage": coverage, "source": "交付清单与样本审核历史"}


def _prepare(task, row, data, user, conn):
    kind = data.get("kind")
    if kind not in ("production_quality", "target_effect"):
        raise WorkflowError("请选择数据生产质量或目标模型效果")
    setup = {key: require_text(data, key) for key in SETUP}
    if not re.fullmatch(r"[a-f0-9]{64}", setup["dataset_sha256"]):
        raise WorkflowError("请提供冻结数据集 SHA-256")
    if setup["baseline_config"] == setup["candidate_config"]:
        raise WorkflowError("候选配置必须有明确干预")
    mode = data.get("mode")
    if mode not in ("synthetic", "external"):
        raise WorkflowError("请标记合成演示或外部真实记录")
    manifest = json.loads(row["manifest"])
    synthetic = any(member['source'].get('observation_kind')=='synthetic_demo' or member['source'].get('record_kind') in ('synthetic_control','synthetic_demo') for member in manifest['members'])
    if synthetic and mode != "synthetic":
        raise WorkflowError("含合成样本的批次不能标为真实评价")
    registration = _registration(data, user) if kind == "target_effect" else {}
    if registration and mode == "external":
        existing = conn.execute("""SELECT 1 FROM batch_evaluation WHERE project_id=? AND kind='target_effect'
            AND json_extract(setup,'$.mode')='external'
            AND json_extract(setup,'$.dataset_sha256')=? AND json_extract(setup,'$.baseline_config')=?
            AND json_extract(setup,'$.candidate_config')=? AND (report IS NOT NULL OR json_extract(setup,'$.protocol') IS NOT NULL)""",
            (task["project_id"], setup["dataset_sha256"], setup["baseline_config"], setup["candidate_config"])).fetchone()
        if existing:
            raise WorkflowError("此数据和干预已有预登记或结果，不能重新设定门槛")
    key = uuid.uuid4().hex
    conn.execute("""INSERT INTO batch_evaluation
        (id,project_id,iteration_id,delivery_id,task_id,manifest_sha256,kind,setup,created_by,created_at)
        VALUES (?,?,?,?,?,?,?,?,?,?)""",
        (key, task["project_id"], task["iteration_id"], row["id"], task["id"],
         digest(row["manifest"].encode()), kind, canonical(setup | {"mode": mode} | registration), user["id"], now()))
    if registration:
        identity.audit(conn, user["id"], task["project_id"], "evaluation.preregister", key,
                       {"protocol_sha256": registration["protocol_sha256"]})
    return key


def _target_report(report):
    rows = report.get("rows")
    if not isinstance(rows, list) or not rows:
        raise WorkflowError("目标效果报告缺少逐题结果")
    ids = set()
    for row in rows:
        if not isinstance(row, dict) or set(row) != {"case_id", "baseline_ok", "candidate_ok", "incomplete"}:
            raise WorkflowError("逐题结果格式无效")
        key = require_text(row, "case_id")
        if key in ids or any(type(row[k]) is not bool for k in ("baseline_ok", "candidate_ok", "incomplete")):
            raise WorkflowError("逐题 ID 重复或结果无效")
        ids.add(key)
    result = {
        "total": len(rows), "baseline_correct": sum(x["baseline_ok"] for x in rows),
        "candidate_correct": sum(x["candidate_ok"] for x in rows),
        "improvements": sum(not x["baseline_ok"] and x["candidate_ok"] for x in rows),
        "regressions": sum(x["baseline_ok"] and not x["candidate_ok"] for x in rows),
        "incomplete": sum(x["incomplete"] for x in rows),
    }
    result["eligible"] = result["improvements"] > 0 and result["regressions"] == result["incomplete"] == 0
    return result


def _validate_report(run, report):
    setup = json.loads(run["setup"])
    if not isinstance(report, dict) or any(report.get(k) != setup[k] for k in
        (*SETUP, "mode")):
        raise WorkflowError("报告来源和模型、数据或配置与冻结记录不符")
    if report.get("manifest_sha256") != run["manifest_sha256"]:
        raise WorkflowError("报告与冻结交付不匹配")
    record = require_text(report, "run_reference")
    if run["kind"] == "target_effect":
        summary = _target_report(report)
        if summary != report.get("summary"):
            raise WorkflowError("目标效果逐题记录与分母不符")
        if setup.get("protocol_sha256") and report.get("protocol_sha256") != setup["protocol_sha256"]:
            raise WorkflowError("报告与预登记协议摘要不符")
        acceptance = _protocol_result(setup, report["rows"], summary)
        evidence = _external_evidence(setup, report)
        resource = report.get("resources", {})
        if not isinstance(resource, dict) or set(resource) - {"input_tokens", "output_tokens", "elapsed_seconds", "actual_fee", "billing_reference", "currency"}:
            raise WorkflowError("报告资源记录格式无效")
        for name in ("input_tokens", "output_tokens", "elapsed_seconds", "actual_fee"):
            value = resource.get(name, "UNKNOWN")
            if value != "UNKNOWN":
                from experiments.routing_pilot.contracts import number
                number(value, name, integer=name.endswith("tokens"))
        if resource.get("actual_fee", "UNKNOWN") != "UNKNOWN":
            require_text(resource, "billing_reference")
            require_text(resource, "currency")
        return {"run_reference": record, "summary": summary, "rows": report["rows"], "resources": resource,
                "acceptance": acceptance, "evidence": evidence}
    quality = report.get("routing_report")
    if not isinstance(quality, dict):
        raise WorkflowError("请输入 routing_pilot/score.py 的报告")
    expected = ("pilot", "FORMAL", "DATA_READY") if setup["mode"] == "external" else ("fixture", "FIXTURE_ONLY", "FIXTURE_ONLY")
    if (quality.get("profile"), quality.get("report_kind"), quality.get("data_status")) != expected:
        raise WorkflowError("质量报告来源与正式或合成模式不匹配")
    if quality.get("input_sha256") != setup["dataset_sha256"]:
        raise WorkflowError("质量报告与冻结输入不匹配")
    groups = quality.get("groups", {})
    if not isinstance(groups, dict) or set(groups) != {"manual", "ordinary_vlm", "fixed_pipeline"}:
        raise WorkflowError("质量报告缺少 A/B/C 三组")
    count = len(quality.get("case_ids", []))
    if not count or any(not isinstance(value, dict) or value.get("total") != count for value in groups.values()):
        raise WorkflowError("A/B/C 报告分母不一致")
    for key in ("ordinary_vlm", "fixed_pipeline"):
        group_config = groups[key].get("configuration", {})
        if any(group_config.get(field) != setup[field] for field in ("model", "model_version")):
            raise WorkflowError("A/B/C 报告模型与登记版本不一致")
    if groups["fixed_pipeline"]["configuration"].get("prompt_version") != setup["prompt_version"]:
        raise WorkflowError("固定流程的提示版本不匹配")
    allowed_group_keys = ("total", "correct", "incorrect", "missing", "invalid", "severe_cases", "severe_flags",
                          "plan_quality", "by_disposition", "human_cost", "model_cost", "configuration")
    allowed_row_keys = ("case_id", "status", "plan_status", "plan_score", "plan_dimensions")
    safe_groups = {}
    for name, group in groups.items():
        safe_groups[name] = {key: group[key] for key in allowed_group_keys if key in group}
        # Only dev exposes safe row-level diagnostics. Holdout exports aggregate results.
        if quality.get("split") == "dev":
            safe_groups[name]["rows"] = [{key: row[key] for key in allowed_row_keys if key in row}
                                          for row in group.get("rows", [])]
    return {"run_reference": record, "routing_report": {"split": quality.get("split"),
            "primary_source": quality.get("primary_source"), "groups": safe_groups}}


def operate(conn, user, task_id, name, data):
    task = tasks.lookup(conn, task_id)
    grants = tasks.allowed(conn, task, user["id"])
    if (not grants["execute"] and not (name == "review" and grants["manage"])) or task["kind"] != "evaluation":
        identity.forbidden()
    if task["blocked"]:
        raise WorkflowError("任务已阻塞")
    row = delivery(conn, task["delivery_id"])
    if name == "create" and task["state"] in ("IN_PROGRESS", "COMPLETED"):
        return {"id": _prepare(task, row, data, user, conn)}
    run = _row(conn, task_id, data.get("evaluation_id"))
    if name == "import" and not run["report"]:
        report = _validate_report(run, data.get("report"))
        evidence = report.get("evidence")
        if evidence and conn.execute("""SELECT 1 FROM batch_evaluation WHERE project_id=? AND id<>?
              AND json_extract(report,'$.evidence.baseline_run_sha256')=? AND json_extract(report,'$.evidence.candidate_run_sha256')=?""",
              (task["project_id"], run["id"], evidence["baseline_run_sha256"], evidence["candidate_run_sha256"])).fetchone():
            raise WorkflowError("这对原始结果已经用于正式报告，不能换一套门槛重复导入")
        data_hash = digest(canonical(data["report"]).encode())
        conn.execute("UPDATE batch_evaluation SET report=?,report_sha256=? WHERE id=?",
                     (canonical(report), data_hash, run["id"]))
        identity.audit(conn, user["id"], task["project_id"], "evaluation.import", run["id"], {"sha256": data_hash})
        return {"id": run["id"], "report_sha256": data_hash}
    if name == "review" and run["report"] and not run["review"]:
        setup = json.loads(run["setup"])
        formal = run["kind"] == "target_effect" and setup["mode"] == "external" and bool(setup.get("protocol"))
        if formal and (not grants["manage"] or user["id"] in {run["created_by"], task["assignee"]}):
            identity.forbidden("须由独立运营账号复核外部证据")
        if formal and (data.get("source_verified") is not True or data.get("report_sha256") != run["report_sha256"]):
            raise WorkflowError("需确认原始记录、数据权利、独立性和当前报告摘要")
        review = {"actor": user["username"], "status": "human_reviewed",
                  "notes": require_text(data, "notes"), "at": now(), "source_verified": formal,
                  "report_sha256": run["report_sha256"]}
        conn.execute("UPDATE batch_evaluation SET review=? WHERE id=?", (canonical(review), run["id"]))
        identity.audit(conn, user["id"], task["project_id"], "evaluation.review", run["id"])
        return {"id": run["id"]}
    if name == "decide" and run["report"] and run["review"] and not run["decision"]:
        mode = json.loads(run["setup"])["mode"]
        selected = data.get("decision")
        if selected not in ("ADOPT", "DECLINE", "STOP"):
            raise WorkflowError("请选择采纳、不采纳或停止")
        if selected == "ADOPT":
            validated, review = json.loads(run["report"]), json.loads(run["review"])
            if (mode != "external" or run["kind"] != "target_effect" or not validated.get("evidence")
                    or validated.get("acceptance", {}).get("status") != "PREREGISTERED_THRESHOLDS_MET"
                    or review.get("source_verified") is not True or review.get("report_sha256") != run["report_sha256"]):
                raise WorkflowError("正式采纳要求预登记达标及独立来源复核")
        decision = {"decision": selected, "actor": user["username"],
                    "reason": require_text(data, "reason"), "at": now()}
        conn.execute("UPDATE batch_evaluation SET decision=? WHERE id=?", (canonical(decision), run["id"]))
        identity.audit(conn, user["id"], task["project_id"], "evaluation.decide", run["id"], {"decision": selected})
        if task["state"] == "IN_PROGRESS":
            tasks._transition(conn, task, user["id"], "evaluation_complete", "COMPLETED", {"completed_at": now()})
        return {"id": run["id"], "decision": selected}
    raise WorkflowError("评价状态不允许操作，历史记录已锁定")


def compare(run, delivered_manifest, suite_raw, predictions, run_reference):
    setup = json.loads(run["setup"])
    if digest(suite_raw) != setup["dataset_sha256"]:
        raise WorkflowError("复测集哈希与登记不符")
    if any(predictions.get(key) != setup[key] for key in ("baseline_config", "candidate_config", "mode")):
        raise WorkflowError("预测配置或来源与登记不一致")
    suite = json.loads(suite_raw)
    if suite.get("mode") in {"synthetic", "synthetic_demo"} and setup["mode"] != "synthetic":
        raise WorkflowError("合成评价素材不能登记为真实结果")
    cases = suite["cases"]
    members = delivered_manifest["members"]
    families = {x["source"]["family"] for x in members}
    assets = {x["asset_sha256"] for x in members}
    if any(case.get("family") in families or case.get("asset_sha256") in assets for case in cases):
        raise WorkflowError("复测集与交付素材重叠")
    old = evaluation.score(cases, predictions)
    rows = []
    for case in cases:
        key, label = case["id"], case["label"]
        base, candidate = (predictions[group].get(key) for group in ("baseline", "candidate"))
        rows.append({"case_id": key, "baseline_ok": base == label, "candidate_ok": candidate == label,
                     "incomplete": base not in evaluation.ANSWERS or candidate not in evaluation.ANSWERS})
    summary = {k: old[k] for k in ("total", "baseline_correct", "candidate_correct", "improvements",
                                  "regressions", "incomplete", "eligible")}
    _protocol_result(setup, rows, summary)
    result = setup | {"manifest_sha256": run["manifest_sha256"], "rows": rows, "summary": summary,
                      "run_reference": run_reference, "resources": predictions.get("resources", {})}
    if setup.get("protocol") and setup["mode"] == "external":
        result["evidence"] = _external_evidence(setup, predictions)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("db", "suite", "predictions", "routing-report", "out"):
        parser.add_argument("--" + name, type=Path, required=name in ("db", "out"))
    parser.add_argument("--id", required=True)
    parser.add_argument("--reference", required=True)
    a = parser.parse_args()
    with closing(sqlite3.connect(a.db.resolve().as_uri() + "?mode=ro", uri=True)) as conn:
        conn.row_factory = sqlite3.Row
        run = conn.execute("SELECT * FROM batch_evaluation WHERE id=?", (a.id,)).fetchone()
        if not run:
            parser.error("请先登记批次评价")
        if run["kind"] == "production_quality" and a.routing_report and not (a.suite or a.predictions):
            result = json.loads(run["setup"]) | {"manifest_sha256": run["manifest_sha256"],
                     "run_reference": a.reference, "routing_report": json.loads(a.routing_report.read_bytes())}
            _validate_report(dict(run), result)
        elif run["kind"] == "target_effect" and a.suite and a.predictions and not a.routing_report:
            result = compare(dict(run), json.loads(delivery(conn, run["delivery_id"])["manifest"]),
                             a.suite.read_bytes(), json.loads(a.predictions.read_bytes()), a.reference)
        else:
            parser.error("质量评价使用 --routing-report，模型效果评价使用 --suite 和 --predictions")
    with a.out.open("xb") as output:
        output.write((canonical(result) + "\n").encode())


if __name__ == "__main__":
    main()
