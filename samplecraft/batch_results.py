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
    synthetic = any(member["source"]["observation_kind"] == "synthetic_demo" for member in manifest["members"])
    if synthetic and mode != "synthetic":
        raise WorkflowError("含合成样本的批次不能标为真实评价")
    key = uuid.uuid4().hex
    conn.execute("""INSERT INTO batch_evaluation
        (id,project_id,iteration_id,delivery_id,task_id,manifest_sha256,kind,setup,created_by,created_at)
        VALUES (?,?,?,?,?,?,?,?,?,?)""",
        (key, task["project_id"], task["iteration_id"], row["id"], task["id"],
         digest(row["manifest"].encode()), kind, canonical(setup | {"mode": mode}), user["id"], now()))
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
        return {"run_reference": record, "summary": summary, "rows": report["rows"], "resources": resource}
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
    if not tasks.allowed(conn, task, user["id"])["execute"] or task["kind"] != "evaluation":
        identity.forbidden()
    if task["blocked"]:
        raise WorkflowError("任务已阻塞")
    row = delivery(conn, task["delivery_id"])
    if name == "create" and task["state"] in ("IN_PROGRESS", "COMPLETED"):
        return {"id": _prepare(task, row, data, user, conn)}
    run = _row(conn, task_id, data.get("evaluation_id"))
    if name == "import" and not run["report"]:
        report = _validate_report(run, data.get("report"))
        data_hash = digest(canonical(data["report"]).encode())
        conn.execute("UPDATE batch_evaluation SET report=?,report_sha256=? WHERE id=?",
                     (canonical(report), data_hash, run["id"]))
        identity.audit(conn, user["id"], task["project_id"], "evaluation.import", run["id"], {"sha256": data_hash})
        return {"id": run["id"], "report_sha256": data_hash}
    if name == "review" and run["report"] and not run["review"]:
        review = {"actor": user["username"], "status": "human_reviewed",
                  "notes": require_text(data, "notes"), "at": now()}
        conn.execute("UPDATE batch_evaluation SET review=? WHERE id=?", (canonical(review), run["id"]))
        identity.audit(conn, user["id"], task["project_id"], "evaluation.review", run["id"])
        return {"id": run["id"]}
    if name == "decide" and run["report"] and run["review"] and not run["decision"]:
        mode = json.loads(run["setup"])["mode"]
        selected = data.get("decision")
        if selected not in ("ADOPT", "DECLINE", "STOP"):
            raise WorkflowError("请选择采纳、不采纳或停止")
        if selected == "ADOPT" and (mode != "external" or run["kind"] != "target_effect"
                                    or not json.loads(run["report"])["summary"]["eligible"]):
            raise WorkflowError("目标模型真实效果须改善且无退化、无缺失，才能通过采纳门槛")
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
    return setup | {"manifest_sha256": run["manifest_sha256"], "rows": rows, "summary": summary,
                    "run_reference": run_reference, "resources": predictions.get("resources", {})}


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
