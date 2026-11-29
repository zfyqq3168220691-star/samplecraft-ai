"""Offline scoring of supplied structured predictions against a frozen suite."""
import argparse
import json
import re
import uuid
from contextlib import closing
from pathlib import Path

from .core import Workspace, WorkflowError, canonical, digest, now, require_text

ANSWERS = {"left", "right", "unknown"}


def request(workspace, release_id, data):
    setup = {key: require_text(data, key) for key in (
        "intervention", "baseline_config", "candidate_config", "suite_sha256",
    )}
    if setup["baseline_config"] == setup["candidate_config"]:
        raise WorkflowError("候选配置必须有明确变化")
    if not re.fullmatch(r"[0-9a-f]{64}", setup["suite_sha256"]):
        raise WorkflowError("请填写冻结测试集的 SHA-256")
    run_id = uuid.uuid4().hex
    with workspace.write() as conn:
        if not conn.execute("SELECT 1 FROM release WHERE id=?", (release_id,)).fetchone():
            raise WorkflowError("请先发布交付版本")
        conn.execute("INSERT INTO evaluation VALUES (?,?,?,?,?,?)",
                     (run_id, release_id, canonical(setup), None, None, now()))
    return run_id


def _record(conn, run_id):
    row = conn.execute("SELECT * FROM evaluation WHERE id=?", (run_id,)).fetchone()
    if row is None:
        raise WorkflowError("复测请求不存在")
    return row


def inspect(workspace, release_id):
    with closing(workspace._connect()) as conn:
        records = [dict(row) for row in conn.execute(
            "SELECT * FROM evaluation WHERE release_id=? ORDER BY created_at DESC", (release_id,)
        )]
    for row in records:
        for field in ("setup", "result", "decision"):
            row[field] = json.loads(row[field]) if row[field] else None
    return records


def score(cases, predictions):
    if not isinstance(cases, list) or not cases:
        raise WorkflowError("冻结测试集不能为空")
    if not isinstance(predictions, dict) or not all(
        isinstance(predictions.get(key), dict) for key in ("baseline", "candidate")
    ):
        raise WorkflowError("预测文件必须包含 baseline 和 candidate 对象")
    gold = {}
    hashes = set()
    for case in cases:
        case_id = require_text(case, "id")
        label = require_text(case, "label")
        require_text(case, "family")
        fingerprint = require_text(case, "asset_sha256")
        if (case_id in gold or label not in ANSWERS or fingerprint in hashes
                or not re.fullmatch(r"[0-9a-f]{64}", fingerprint)):
            raise WorkflowError("测试集有重复样本或非法答案")
        gold[case_id] = label
        hashes.add(fingerprint)
    if any(set(predictions[key]) - gold.keys() for key in ("baseline", "candidate")):
        raise WorkflowError("预测文件含测试集外的样本")
    rows = []
    for case_id, expected in gold.items():
        baseline = predictions["baseline"].get(case_id)
        candidate = predictions["candidate"].get(case_id)
        rows.append((baseline == expected, candidate == expected,
                     baseline not in ("left", "right", "unknown") or candidate not in ("left", "right", "unknown")))
    improvements = sum(not base and cand for base, cand, _ in rows)
    regressions = sum(base and not cand for base, cand, _ in rows)
    incomplete = sum(missing for _, _, missing in rows)
    return {"total": len(rows), "baseline_correct": sum(r[0] for r in rows),
            "candidate_correct": sum(r[1] for r in rows), "improvements": improvements,
            "regressions": regressions, "incomplete": incomplete,
            "eligible": improvements >= 1 and regressions == 0 and incomplete == 0}


def finish(workspace, run_id, suite_bytes, predictions):
    with workspace.write() as conn:
        record = _record(conn, run_id)
        config = json.loads(record["setup"])
        if record["result"]:
            raise WorkflowError("复测结果已锁定")
        if config["suite_sha256"] != digest(suite_bytes):
            raise WorkflowError("测试集与冻结哈希不一致")
        if not isinstance(predictions, dict) or any(
            predictions.get(key) != config[key] for key in ("baseline_config", "candidate_config")
        ):
            raise WorkflowError("预测所用配置与冻结配置不一致")
        suite = json.loads(suite_bytes)
        if not isinstance(suite, dict) or not isinstance(suite.get("cases"), list):
            raise WorkflowError("测试集必须包含 cases 列表")
        cases = suite["cases"]
        if not all(isinstance(case, dict) for case in cases):
            raise WorkflowError("测试用例必须为对象")
        known = list(conn.execute("SELECT asset_hash,evidence FROM issue"))
        families = {json.loads(row["evidence"])["family"] for row in known}
        assets = {row["asset_hash"] for row in known}
        for case in cases:
            if case.get("family") in families or case.get("asset_sha256") in assets:
                raise WorkflowError("冻结测试集与生产素材的图片家族或内容重叠")
        result = score(cases, predictions)
        result["mode"] = predictions.get("mode")
        if result["mode"] not in {"synthetic_demo", "external_predictions"}:
            raise WorkflowError("请注明预测是合成演示还是外部运行输出")
        result["prediction_sha256"] = digest(canonical(predictions).encode("utf-8"))
        conn.execute("UPDATE evaluation SET result=? WHERE id=?", (canonical(result), run_id))
        return result


def decide(workspace, run_id, release_id, decision, actor, reason):
    if decision not in {"ADOPT", "DECLINE"}:
        raise WorkflowError("请选择采纳或不采纳")
    record = {"decision": decision, "actor": require_text({"actor": actor}, "actor"),
              "reason": require_text({"reason": reason}, "reason"), "at": now()}
    with workspace.write() as conn:
        run = _record(conn, run_id)
        if run["release_id"] != release_id or not run["result"] or run["decision"]:
            raise WorkflowError("复测未完成、已经处理或与交付版本不符")
        result = json.loads(run["result"])
        if decision == "ADOPT" and not result["eligible"]:
            raise WorkflowError("未达到采纳门槛")
        conn.execute("UPDATE evaluation SET decision=? WHERE id=?", (canonical(record), run_id))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", required=True)
    parser.add_argument("run")
    parser.add_argument("frozen_suite", type=Path)
    parser.add_argument("predictions", type=Path)
    args = parser.parse_args()
    try:
        result = finish(Workspace(args.db), args.run, args.frozen_suite.read_bytes(),
                        json.loads(args.predictions.read_bytes()))
    except (ValueError, OSError) as exc:
        parser.exit(2, f"复测失败：{exc}\n")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
