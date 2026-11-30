"""Prepare a sealed dev-only blind pack and run the same model in both S3 arms."""

import argparse
import uuid
from dataclasses import asdict
from pathlib import Path

from samplecraft import ai
from samplecraft.core import canonical, digest, read_image

from . import contracts as c
from .review import audit
from .validate import export_inputs, load_inputs

ARMS = ("ordinary_vlm", "fixed_pipeline")


def prepare(cases_path, frozen_path, dest, *, fixture=False, external=False):
    """Only the custodian receipt is read. Gold is never a runner/packer argument."""
    profile = "fixture" if fixture else "pilot"
    cases, _, source_hash = load_inputs(cases_path, profile)
    dev_ids = sorted(key for key, row in cases.items() if row["split"] == "dev")
    if fixture:
        c.require(not external and not frozen_path, "Mock 夹具不得使用真实凭据或外部服务")
        proof = None
        data_status = "FIXTURE_ONLY"
    else:
        c.require(frozen_path is not None, "S3 BLOCKED：需要 DATA_READY 冻结凭据")
        frozen, raw = c.read_json(frozen_path)
        c.require(frozen.get("data_status") == "DATA_READY" and frozen.get("profile") == "pilot"
                  and frozen.get("input_sha256") == source_hash and frozen.get("gold_sha256")
                  and (frozen.get("review") or {}).get("complete") is True,
                  "S3 BLOCKED：数据未就绪或输入与冻结凭据不符")
        c.require(audit(Path(frozen_path).resolve().parent / "review_records", cases) == frozen["review"],
                  "S3 BLOCKED：原始运行记录或人工复核文件已变化")
        for split, required in (("dev", 12), ("holdout", 4)):
            group = frozen["splits"][split]
            selected = [row for row in cases.values() if row["split"] == split]
            c.require(group["case_ids"] == sorted(row["case_id"] for row in selected)
                      and sum(row["source_type"] == "real_model_failure" for row in selected) >= required,
                      f"S3 BLOCKED：{split} 未达到冻结准入")
        proof, data_status = digest(raw), "DATA_READY"
    receipt = export_inputs(cases_path, source_hash, "dev", profile, dest, external=external)
    c.require(sorted(receipt["exported_images"]) == dev_ids, "盲包成员与冻结开发集不符")
    seal = receipt | {"profile": profile, "status": data_status, "custodian_receipt_sha256": proof,
                      "external_allowed": external}
    ai.save_json(Path(dest) / "permit.json", seal)
    return seal


def load_blind(pack):
    pack = Path(pack).resolve()
    seal, _ = c.read_json(pack / "permit.json")
    payload, raw = c.read_json(pack / "cases.json")
    c.fields(payload, ("schema_version", "cases"), "盲包")
    c.require(seal.get("split") == "dev" and payload["schema_version"] == c.SCHEMA_VERSION
              and digest(raw) == seal.get("model_input_sha256"), "只允许已封存的 dev 盲包")
    c.sha(seal["input_sha256"], "冻结输入")
    records = c.index_rows(payload["cases"], "dev 盲包")
    c.require(records and len(records) == seal["count"] and set(records) == set(seal["exported_images"]),
              "盲包成员不符")
    result = {}
    for key, row in records.items():
        c.fields(row, (*c.MODEL_FIELDS, "image_path"), "模型输入")
        c.require(all(value is None or isinstance(value, str) for value in row.values()), "盲包只能包含已投影的文本字段")
        relative = f"images/{key}.png"
        image = pack / relative
        c.require(row["image_path"] == relative and image.resolve() == image, "盲包图像路径越界")
        fingerprint, kind, _ = read_image(image)
        c.require(kind == "png" and fingerprint == seal["exported_images"][key], "盲包图像指纹不符")
        result[key] = ({field: row[field] for field in c.MODEL_FIELDS}, image, fingerprint)
    return seal, result


def _check_pins(root, pins):
    try:
        ai.save_json(root / "session.json", pins)
    except FileExistsError:
        current, _ = c.read_json(root / "session.json")
        c.require(current == pins, "模型、提示、盲包或预算已变化，请使用单独的运行目录")


def _replace_projection(path, report):
    temp = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    ai.save_json(temp, report)
    try:
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def _prediction(arm, seal, pins, rows):
    model = pins["provider"]
    return {"schema_version": c.SCHEMA_VERSION, "group": arm, "input_sha256": seal["input_sha256"],
            "split": "dev", "record_kind": "fixture" if model["mode"] == "mock" else "actual",
            "model": model["model"], "model_version": model["version"], "prompt_version": pins["prompts"][arm]["version"],
            "budget": pins["budget"], "predictions": rows}


def execute(pack, out, provider, confirm, ordinary_path=None, fixed_path=None):
    seal, cases = load_blind(pack)
    mock = provider.mode == "mock"
    if mock:
        c.require(seal.get("profile") == "fixture" and seal.get("status") == "FIXTURE_ONLY",
                  "Mock 只运行合成测试夹具")
    else:
        c.require(seal.get("profile") == "pilot" and seal.get("status") == "DATA_READY",
                  "S3 BLOCKED：真实推理需要 DATA_READY 的开发集盲包")
        c.sha(seal.get("custodian_receipt_sha256"), "保管人冻结凭据")
    external = seal.get("external_allowed") is True
    provider.permit(confirm, external)
    c.require(provider.max_retries == 0, "S3 使用固定调用次数，请将 max_retries 配为 0")
    paths = (Path(ordinary_path or ai.PROMPTS / "ordinary_vlm_v1.md"), Path(fixed_path or ai.PROMPTS / "fixed_pipeline_v1.md"))
    prompts = tuple(path.read_bytes().decode("utf-8") for path in paths)
    stages = ai.fixed_prompts(prompts[1])
    budget = {"input_tokens": provider.max_input_tokens, "output_tokens": provider.max_output_tokens}
    pins = {"protocol": "s3-dev-v1", "seal": seal, "provider": asdict(provider), "budget": budget,
            "prompts": {arm: {"version": path.stem + ":" + digest(prompt.encode())[:12], "sha256": digest(prompt.encode())}
                        for arm, path, prompt in zip(ARMS, paths, prompts)}}
    root = Path(out).resolve()
    pack = Path(pack).resolve()
    c.require(not root.is_relative_to(pack) and not pack.is_relative_to(root), "运行结果必须与盲包物理隔离")
    root.mkdir(parents=True, exist_ok=True)
    _check_pins(root, pins)
    report = {"status": "FIXTURE_ONLY" if mock else "EXECUTED_DEV", "mode": provider.mode,
              "per_case_budget": budget, "max_reserved_cost_micros": provider.max_cost_micros * len(cases) * len(ARMS),
              "currency": provider.currency, "groups": {}}
    for arm, prompt in zip(ARMS, prompts):
        results, failures, stops = [], {}, []
        for key, (case, image, expected_hash) in sorted(cases.items()):
            directory = root / arm / key
            result_path, failure_path = directory / "prediction.json", directory / "failure.json"
            if directory.exists():
                if result_path.is_file():
                    result, _ = c.read_json(result_path)
                    results.append(result)
                else:
                    failures[key] = c.read_json(failure_path)[0] if failure_path.is_file() else {"error": "UNCERTAIN_NO_REPLAY"}
                continue
            if (root / "CANCEL").exists():
                stops.append(key)
                continue
            identity, _, content = read_image(image)
            c.require(identity == expected_hash, "运行前图片发生变化")
            try:
                run = ai.Run(provider, directory, arm, confirm, external, cancel_file=root / "CANCEL")
            except FileExistsError:
                failures[key] = {"error": "CONCURRENT_OR_UNCERTAIN_NO_REPLAY"}
                continue
            version = pins["prompts"][arm]["version"]
            try:
                if arm == "ordinary_vlm":
                    proposed = run.call("direct", prompt, case, content, lambda value: ai.route_output(value, key),
                                        prompt_version=version)
                    flags = []
                else:
                    fixed = ai.fixed_route(run, case, content, stages, version)
                    proposed, flags = fixed["proposal"], fixed["gate_flags"]
                ai.save_json(directory / "gate.json", {"flags": flags, "requires_review": bool(flags)})
                result = proposed | {"human": dict.fromkeys(c.HUMAN_METRICS, c.UNKNOWN), "resources": run.resources()}
                ai.save_json(result_path, result)
                results.append(result)
            except (ValueError, OSError) as exc:
                failure = {"error": str(exc) if isinstance(exc, ValueError) else "IO_OR_NETWORK_ERROR_NO_REPLAY",
                           "resources": run.resources(), "status": "FAILED_NO_REPLAY"}
                ai.save_json(failure_path, failure)
                failures[key] = failure
        output = _prediction(arm, seal, pins, results)
        c.validate_run(output, arm, seal["input_sha256"], "dev", "fixture" if mock else "pilot")
        _replace_projection(root / (arm + ".json"), output)
        resources = [row["resources"] for row in results] + [item["resources"] for item in failures.values() if "resources" in item]
        totals = {key: sum(row[key] for row in resources) if resources and all(row[key] != c.UNKNOWN for row in resources)
                  else c.UNKNOWN for key in ("calls", "input_tokens", "output_tokens", "elapsed_seconds")}
        report["groups"][arm] = {"expected": len(cases), "predictions": len(results), "failed_count": len(failures),
                                  "failures": failures,
                                  "cancelled_before_request": stops,
                                  "known_run_totals": totals | {"actual_fee": c.UNKNOWN}, "resources": resources}
    _replace_projection(root / "summary.json", report)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    build = sub.add_parser("prepare")
    for key in ("cases", "freeze", "out"):
        build.add_argument("--" + key, type=Path, required=key != "freeze")
    build.add_argument("--fixture", action="store_true")
    build.add_argument("--external", action="store_true")
    run = sub.add_parser("run")
    for key in ("pack", "out", "provider", "ordinary-prompt", "fixed-prompt"):
        run.add_argument("--" + key, type=Path, required=key in ("pack", "out"))
    run.add_argument("--confirm", required=True)
    args = parser.parse_args()
    try:
        result = (prepare(args.cases, args.freeze, args.out, fixture=args.fixture, external=args.external)
                  if args.action == "prepare" else execute(args.pack, args.out, ai.Provider.load(args.provider),
                                                          args.confirm, args.ordinary_prompt, args.fixed_prompt))
    except (ValueError, OSError, KeyError, TypeError) as exc:
        parser.exit(2, f"{exc}\n")
    print(canonical(result))


if __name__ == "__main__":
    main()
