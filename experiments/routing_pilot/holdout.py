"""Freeze protocols and require a custodian receipt before releasing a pilot holdout."""

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

from samplecraft.core import digest

from .contracts import BUDGET_FIELDS, GROUPS, encode_json, fields, number, read_json, require, sha, text, write_json
from .review import timestamp

PROTOCOL_FILES = ("protocol.md", "ordinary_vlm.md", "fixed_pipeline.md")
PLAN_FIELDS = ("experiment_id", "model", "model_version", "budget", "prompt_versions")
LOCK_FIELDS = ("schema_version", "plan", "files")
RECEIPT_FIELDS = ("schema_version", "input_sha256", "freeze_sha256", "protocol_sha256",
                  "experiment_id", "approved_by", "released_at")


def _protocol(directory):
    directory = Path(directory)
    plan, raw = read_json(directory / "plan.json")
    require(isinstance(plan, dict), "冻结运行配置必须是对象")
    fields(plan, (*PLAN_FIELDS, "provider_sha256") if "provider_sha256" in plan else PLAN_FIELDS, "冻结运行配置")
    if "provider_sha256" in plan:
        sha(plan["provider_sha256"], "冻结供应商配置指纹")
    for key in ("experiment_id", "model", "model_version"):
        text(plan[key], key)
        require(plan[key] != "UNKNOWN", f"{key} 不能为 UNKNOWN")
    budget = fields(plan["budget"], BUDGET_FIELDS, "固定总预算")
    for key in BUDGET_FIELDS:
        number(budget[key], key, integer=True, minimum=1)
    prompts = fields(plan["prompt_versions"], GROUPS, "各组提示版本")
    for value in prompts.values():
        text(value, "提示版本")
    files = {"plan.json": digest(raw)}
    for name in PROTOCOL_FILES:
        content = (directory / name).read_bytes()
        require(content.strip(), f"{name} 不能为空")
        files[name] = digest(content)
    return {"schema_version": 1, "plan": plan, "files": files}


def freeze_protocol(directory):
    require(not (Path(directory) / "release-anchor.json").exists(), "已释放的协议不能重新锁定")
    result = _protocol(directory)
    write_json(Path(directory) / "lock.json", result)
    return result


def load_protocol(directory):
    result, raw = read_json(Path(directory) / "lock.json")
    fields(result, LOCK_FIELDS, "协议冻结文件")
    require(result == _protocol(directory), "协议、模型配置、预算或提示文件在冻结后有变化")
    return result["plan"], digest(raw)


def release(cases, gold, freeze_path, directory, dest, approver, confirmation, *, fixture=False):
    from .validate import read_frozen

    require(confirmation == "RELEASE_HOLDOUT", "请明确确认 RELEASE_HOLDOUT")
    canonical_receipt = Path(freeze_path).resolve().parent / "holdout_release.json"
    require(Path(dest).resolve() == canonical_receipt, "每份冻结数据只有一个 holdout_release.json 释放记录")
    if canonical_receipt.exists() or (Path(directory) / "release-anchor.json").exists():
        raise FileExistsError("冻结集或协议已经有释放记录")
    _, _, frozen, freeze_hash = read_frozen(cases, gold, freeze_path, "holdout")
    expected = ("fixture", "FIXTURE_ONLY") if fixture else ("pilot", "DATA_READY")
    require((frozen["profile"], frozen["data_status"]) == expected, "保留集释放要求 pilot DATA_READY 或明确隔离的夹具")
    text(approver, "释放确认人")
    require(fixture or approver == frozen["review"]["custodian"], "须由冻结记录中的保留集保管人确认")
    plan, protocol_hash = load_protocol(directory)
    result = {"schema_version": 1, "input_sha256": frozen["input_sha256"], "freeze_sha256": freeze_hash,
              "protocol_sha256": protocol_hash, "experiment_id": plan["experiment_id"],
              "approved_by": approver, "released_at": datetime.now(timezone.utc).isoformat()}
    # A release attempt is fail-closed if interrupted between these two exclusive writes.
    write_json(Path(directory) / "release-anchor.json", {"receipt_sha256": digest(encode_json(result)),
               "profile": expected[0], "freeze_sha256": freeze_hash})
    write_json(dest, result)
    return result


def authorize_export(input_hash, receipt_path, directory, freeze_path=None, *, fixture=False):
    require(receipt_path and directory, "holdout 需要已冻结协议和人工释放凭据")
    receipt_path = Path(receipt_path).resolve()
    freeze_path = Path(freeze_path or receipt_path.with_name("freeze.json")).resolve()
    require(receipt_path == freeze_path.with_name("holdout_release.json"), "释放凭据须与冻结文件放在同一规范目录")
    receipt, raw = read_json(receipt_path)
    fields(receipt, RECEIPT_FIELDS, "保留集释放凭据")
    require(type(receipt["schema_version"]) is int and receipt["schema_version"] == 1, "释放凭据版本不符")
    for name in ("input_sha256", "freeze_sha256", "protocol_sha256"):
        sha(receipt[name], name)
    text(receipt["approved_by"], "保留集释放人")
    timestamp(receipt["released_at"], "保留集释放时间")
    plan, protocol_hash = load_protocol(directory)
    frozen, frozen_raw = read_json(freeze_path)
    profile, status = ("fixture", "FIXTURE_ONLY") if fixture else ("pilot", "DATA_READY")
    anchor, _ = read_json(Path(directory) / "release-anchor.json")
    require(anchor == {"receipt_sha256": digest(raw), "profile": profile, "freeze_sha256": digest(frozen_raw)},
            "释放凭据摘要、环境或冻结文件不符")
    require((frozen.get("profile"), frozen.get("data_status")) == (profile, status)
            and frozen.get("input_sha256") == input_hash and receipt["freeze_sha256"] == digest(frozen_raw)
            and (fixture or receipt["approved_by"] == (frozen.get("review") or {}).get("custodian")),
            "释放凭据与当前保管人或冻结数据不符")
    require(receipt["input_sha256"] == input_hash and receipt["protocol_sha256"] == protocol_hash
            and receipt["experiment_id"] == plan["experiment_id"], "释放凭据与当前输入或冻结协议不符")
    return receipt, plan


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("lock").add_argument("--protocol-dir", required=True, type=Path)
    release_cmd = commands.add_parser("release")
    for key in ("cases", "gold", "freeze", "protocol-dir", "dest"):
        release_cmd.add_argument("--" + key, type=Path, required=True)
    release_cmd.add_argument("--by", required=True)
    release_cmd.add_argument("--confirm", required=True)
    args = parser.parse_args()
    try:
        result = freeze_protocol(args.protocol_dir) if args.action == "lock" else release(
            args.cases, args.gold, args.freeze, args.protocol_dir, args.dest, args.by, args.confirm)
    except (ValueError, OSError) as exc:
        parser.exit(2, f"保留集操作失败：{exc}\n")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
