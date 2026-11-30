"""Run the same model in both decision arms on dev or explicitly released holdout."""

import argparse
import uuid
from dataclasses import asdict
from pathlib import Path

from samplecraft import ai
from samplecraft.core import canonical, digest, read_image

from . import contracts as c
from .holdout import authorize_export
from .review import audit
from .validate import export_inputs, load_inputs

ARMS = ("ordinary_vlm", "fixed_pipeline")


def provider_fingerprint(provider):
    return digest(canonical(asdict(provider)).encode())


def _pack_proof(frozen_path, external):
    return Path(frozen_path).resolve().with_name("holdout_pack_external.json" if external else "holdout_pack_local.json")


def prepare(cases_path, frozen_path, dest, *, fixture=False, external=False, split="dev", release=None, protocol=None):
    """Only the custodian receipt is read. Gold is never a runner/packer argument."""
    profile = "fixture" if fixture else "pilot"
    cases, _, source_hash = load_inputs(cases_path, profile)
    c.choice(split, c.SPLITS, "盲包集合")
    selected_ids = sorted(key for key, row in cases.items() if row["split"] == split)
    if fixture and split == "dev":
        c.require(not external and not frozen_path, "Mock 夹具不得使用真实凭据或外部服务")
        proof = None
        data_status = "FIXTURE_ONLY"
    elif fixture:
        c.require(not external and frozen_path and release and protocol, "保留集夹具同样需要冻结与释放凭据")
        _, raw = c.read_json(frozen_path)
        proof, data_status = digest(raw), "FIXTURE_ONLY"
    else:
        c.require(frozen_path is not None, "S3 BLOCKED：需要 DATA_READY 冻结凭据")
        frozen, raw = c.read_json(frozen_path)
        c.require(frozen.get("data_status") == "DATA_READY" and frozen.get("profile") == "pilot"
                  and frozen.get("input_sha256") == source_hash and frozen.get("gold_sha256")
                  and (frozen.get("review") or {}).get("complete") is True,
                  "S3 BLOCKED：数据未就绪或输入与冻结凭据不符")
        c.require(audit(Path(frozen_path).resolve().parent / "review_records", cases) == frozen["review"],
                  "S3 BLOCKED：原始运行记录或人工复核文件已变化")
        for dataset, required in (("dev", 12), ("holdout", 4)):
            group = frozen["splits"][dataset]
            selected = [row for row in cases.values() if row["split"] == dataset]
            c.require(group["case_ids"] == sorted(row["case_id"] for row in selected)
                      and sum(row["source_type"] == "real_model_failure" for row in selected) >= required,
                      f"S3 BLOCKED：{dataset} 未达到冻结准入")
        proof, data_status = digest(raw), "DATA_READY"
    if split == "holdout":
        authorize_export(source_hash, release, protocol, frozen_path, fixture=fixture)
        frozen, _ = c.read_json(frozen_path)
        c.require(selected_ids == frozen["splits"][split]["case_ids"], "保留集成员与冻结不符")
        c.require(not _pack_proof(frozen_path, external).exists(), "此保留集传输模式已经导出盲包")
        receipt_sha = digest(Path(release).read_bytes())
    else:
        c.require(not release and not protocol, "开发集不使用保留集释放凭据")
    receipt = export_inputs(cases_path, source_hash, split, profile, dest, external=external,
                            receipt_path=release, protocol_dir=protocol, freeze_path=frozen_path)
    c.require(sorted(receipt["exported_images"]) == selected_ids, "盲包成员与冻结集合不符")
    seal = receipt | {"profile": profile, "status": data_status, "custodian_receipt_sha256": proof,
                      "external_allowed": external}
    if split == "holdout":
        seal |= {"release_sha256": receipt_sha}
        ai.save_json(_pack_proof(frozen_path, external), seal)
    ai.save_json(Path(dest) / "permit.json", seal)
    return seal


def load_blind(pack):
    pack = Path(pack).resolve()
    seal, _ = c.read_json(pack / "permit.json")
    payload, raw = c.read_json(pack / "cases.json")
    c.fields(payload, ("schema_version", "cases"), "盲包")
    c.require(seal.get("split") in c.SPLITS and payload["schema_version"] == c.SCHEMA_VERSION
              and digest(raw) == seal.get("model_input_sha256"), "只允许已封存的盲包")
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
            "split": seal["split"], "record_kind": "fixture" if model["mode"] == "mock" else "actual",
            "model": model["model"], "model_version": model["version"], "prompt_version": pins["prompts"][arm]["version"],
            "budget": pins["budget"], "predictions": rows}


def execute(pack, out, provider, confirm, ordinary_path=None, fixed_path=None, *, freeze=None, release=None, protocol=None):
    seal, _ = c.read_json(Path(pack) / "permit.json")
    mock = provider.mode == "mock"
    if mock:
        c.require(seal.get("profile") == "fixture" and seal.get("status") == "FIXTURE_ONLY",
                  "Mock 只运行合成测试夹具")
    else:
        c.require(seal.get("profile") == "pilot" and seal.get("status") == "DATA_READY",
                  "S3 BLOCKED：真实推理需要 DATA_READY 的开发集盲包")
        c.sha(seal.get("custodian_receipt_sha256"), "保管人冻结凭据")
    external = seal.get("external_allowed") is True
    c.require(provider.max_retries == 0, "S3 使用固定调用次数，请将 max_retries 配为 0")
    budget = {"input_tokens": provider.max_input_tokens, "output_tokens": provider.max_output_tokens}
    split = seal["split"]
    if split == "holdout":
        c.require(freeze and release and protocol and not (ordinary_path or fixed_path),
                  "保留集只使用已冻结的协议、提示文件与释放凭据")
        receipt, plan = authorize_export(seal["input_sha256"], release, protocol, freeze, fixture=mock)
        c.require(c.read_json(_pack_proof(freeze, external))[0] == seal
                  and receipt["freeze_sha256"] == seal["custodian_receipt_sha256"]
                  and digest(Path(release).read_bytes()) == seal["release_sha256"], "盲包与保管人凭据不符")
        c.require((provider.model, provider.version, budget) == (plan["model"], plan["model_version"], plan["budget"]),
                  "供应商模型、版本或预算与冻结协议不符")
        c.require((mock and not plan.get("provider_sha256")) or plan.get("provider_sha256") == provider_fingerprint(provider),
                  "供应商地址、重试或费用配置与冻结协议不符")
        paths = tuple(Path(protocol) / (name + ".md") for name in ARMS)
        versions = plan["prompt_versions"]
        locked_files = c.read_json(Path(protocol) / "lock.json")[0]["files"]
        protocol_pin = receipt["protocol_sha256"]
    else:
        c.require(not (freeze or release or protocol), "开发执行不接收保留集凭据")
        paths = (Path(ordinary_path or ai.PROMPTS / "ordinary_vlm_v1.md"), Path(fixed_path or ai.PROMPTS / "fixed_pipeline_v1.md"))
        versions, locked_files, protocol_pin = {}, {}, "s3-dev-v1"
    provider.permit(confirm, external)
    verified_seal, cases = load_blind(pack)
    c.require(verified_seal == seal, "盲包凭据在校验后发生变化")
    prompts = tuple(path.read_bytes().decode("utf-8") for path in paths)
    stages = ai.fixed_prompts(prompts[1])
    prompt_pins = {}
    for arm, path, prompt in zip(ARMS, paths, prompts):
        sha = digest(prompt.encode())
        c.require(not locked_files or sha == locked_files[path.name], "实际 Prompt 已偏离冻结协议")
        prompt_pins[arm] = {"version": versions.get(arm, path.stem + ":" + sha[:12]), "sha256": sha}
    pins = {"protocol": protocol_pin, "seal": seal, "provider": asdict(provider), "budget": budget, "prompts": prompt_pins}
    root = Path(out).resolve()
    pack = Path(pack).resolve()
    c.require(not root.is_relative_to(pack) and not pack.is_relative_to(root), "运行结果必须与盲包物理隔离")
    root.mkdir(parents=True, exist_ok=True)
    _check_pins(root, pins)
    report = {"status": "FIXTURE_ONLY" if mock else "EXECUTED_" + split.upper(), "mode": provider.mode, "split": split,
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
        c.validate_run(output, arm, seal["input_sha256"], split, "fixture" if mock else "pilot")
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
    for key in ("cases", "freeze", "out", "release", "protocol-dir"):
        build.add_argument("--" + key, type=Path, required=key in ("cases", "out"))
    build.add_argument("--split", choices=sorted(c.SPLITS), default="dev")
    build.add_argument("--fixture", action="store_true")
    build.add_argument("--external", action="store_true")
    run = sub.add_parser("run")
    for key in ("pack", "out", "provider", "ordinary-prompt", "fixed-prompt", "freeze", "release", "protocol-dir"):
        run.add_argument("--" + key, type=Path, required=key in ("pack", "out"))
    run.add_argument("--confirm", required=True)
    args = parser.parse_args()
    try:
        result = (prepare(args.cases, args.freeze, args.out, fixture=args.fixture, external=args.external, split=args.split,
                          release=args.release, protocol=args.protocol_dir)
                  if args.action == "prepare" else execute(args.pack, args.out, ai.Provider.load(args.provider),
                                                          args.confirm, args.ordinary_prompt, args.fixed_prompt,
                                                          freeze=args.freeze, release=args.release, protocol=args.protocol_dir))
    except (ValueError, OSError, KeyError, TypeError) as exc:
        parser.exit(2, f"{exc}\n")
    print(canonical(result))


if __name__ == "__main__":
    main()
