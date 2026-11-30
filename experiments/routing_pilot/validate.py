"""Validate/freeze local routing data, export blind inputs, and check decisions."""

import argparse
import io
import json
from collections import Counter
from pathlib import Path, PurePosixPath

from PIL import Image, ImageOps

from samplecraft.core import digest, read_image

from .contracts import (
    ContractError, DISPOSITIONS, MODEL_FIELDS, PROFILES, SCHEMA_VERSION, SPLITS, decision_violations,
    fields, index_rows, read_json, require, sha, validate_case, validate_decision, validate_gold,
    write_json,
)
from .holdout import authorize_export
from .review import audit

TARGET_COUNTS = {"dev": 12, "holdout": 4}


def _bind(index, key, group, label):
    require(key not in index or index[key] == group, f"{label}：{key}")
    index[key] = group


def load_inputs(path, profile):
    """Read exactly one input manifest and its declared image files."""
    require(profile in PROFILES, "无效数据用途")
    path = Path(path).resolve()
    payload, raw = read_json(path)
    fields(payload, ("schema_version", "cases"), "输入文件")
    require(type(payload["schema_version"]) is int and payload["schema_version"] == SCHEMA_VERSION,
            "输入版本不符")
    cases = index_rows(payload["cases"], "输入")
    images, hashes, lineage, families = {}, {}, {}, {}
    image_root = (path.parent / "images").resolve()
    require(image_root.parent == path.parent, "images 目录不能指向输入目录之外")
    for key, case in cases.items():
        validate_case(case, profile)
        given = case["image_path"]
        relative = PurePosixPath(given)
        require(len(relative.parts) >= 2 and relative.parts[0] == "images" and ".." not in relative.parts
                and "\\" not in given and ":" not in given and given == relative.as_posix(),
                f"{key} image_path 应为 images/ 下的相对文件")
        root_file = path.parent / given
        image_path = root_file.resolve()
        require(image_path.is_relative_to(image_root), f"{key} 图片路径超出 images 目录")
        try:
            fingerprint, extension, _ = read_image(image_path)
        except (ValueError, OSError) as exc:
            raise ContractError(f"{key} 无法验证静态图片：{exc}") from exc
        require(relative.suffix.lower() in ({"jpg": {".jpg", ".jpeg"}}.get(extension, {"." + extension})),
                f"{key} 扩展名与实际图片格式不符")
        require(fingerprint == case["image_sha256"], f"{key} 图片 SHA-256 不匹配")
        require(fingerprint not in hashes, f"图片 SHA-256 重复：{hashes.get(fingerprint)} 与 {key}")
        hashes[fingerprint] = key
        family = case["image_family_id"]
        split = case["split"]
        _bind(families, family, split, "图片家族跨集合")
        for parent in [fingerprint, *case["derived_from_sha256"]]:
            _bind(lineage, parent, (family, split), "已登记衍生关系使用不同家族或集合")
        images[key] = image_path
    return cases, images, digest(raw)


def load_gold(path, input_path, cases):
    path = Path(path).resolve()
    inputs = Path(input_path).resolve()
    require(path != inputs and not path.is_relative_to(inputs.parent),
            "金标准必须位于独立私有目录")
    payload, raw = read_json(path)
    fields(payload, ("schema_version", "gold"), "金标准文件")
    require(type(payload["schema_version"]) is int and payload["schema_version"] == SCHEMA_VERSION,
            "金标准版本不符")
    gold = index_rows(payload["gold"], "金标准")
    require(gold.keys() == cases.keys(), "金标准与输入 case_id 集合必须完全相等")
    for key, label in gold.items():
        validate_gold(label, cases[key])
        require(cases[key]["fact_basis"] or cases[key]["run_context"],
                f"{key} 金标准缺少图像观察依据或运行证据")
    return gold, digest(raw)


def certificate(cases, gold, input_hash, gold_hash, profile, review=None):
    summaries = {}
    for split in sorted(SPLITS):
        ids = sorted(key for key, case in cases.items() if case["split"] == split)
        counts = Counter(cases[key]["source_type"] for key in ids)
        routes = Counter(gold[key]["expected_disposition"] for key in ids) if gold else {}
        real = counts["real_model_failure"]
        summaries[split] = {"case_ids": ids, "count": len(ids), "by_source": dict(counts),
                            "by_disposition": dict(routes), "target": TARGET_COUNTS[split],
                            "real_model_failures": real, "real_shortfall": max(0, TARGET_COUNTS[split] - real)}
    gold_confirmed = len(gold) == len(cases) and all(gold[key]["review_status"] == "human_confirmed"
        for key, row in cases.items() if row["source_type"] == "real_model_failure")
    data_status = "FIXTURE_ONLY" if profile == "fixture" else (
        "DATA_READY" if gold_confirmed and review and review["complete"] and
        all(not group["real_shortfall"] for group in summaries.values()) else "DATA_NOT_READY")
    return {"schema_version": SCHEMA_VERSION, "profile": profile, "input_sha256": input_hash,
            "gold_sha256": gold_hash, "data_status": data_status, "splits": summaries,
            "review": review, "automatic_family_checks": ["SHA-256", "family_id",
                                                                                    "registered_lineage"]}


def _review_for(gold_path, cases, profile):
    if profile != "pilot" or not gold_path:
        return None
    return audit(Path(gold_path).resolve().parent / "review_records", cases)


def certify(cases_path, gold_path, profile):
    cases, _, input_hash = load_inputs(cases_path, profile)
    gold, gold_hash = load_gold(gold_path, cases_path, cases) if gold_path else ({}, None)
    return certificate(cases, gold, input_hash, gold_hash, profile, _review_for(gold_path, cases, profile))


def freeze(cases_path, gold_path, profile, dest):
    dest = Path(dest).resolve()
    require(not dest.is_relative_to(Path(cases_path).resolve().parent), "冻结凭据应保存在私有目录")
    result = certify(cases_path, gold_path, profile)
    if profile == "pilot" and any(group["real_model_failures"] for group in result["splits"].values()):
        require(result["data_status"] == "DATA_READY", "DATA_NOT_READY：真实试点未达到 12/4 或复核条件，不能冻结")
    write_json(dest, result)
    return result


def read_frozen(cases_path, gold_path, frozen_path, split):
    frozen, frozen_raw = read_json(frozen_path)
    require(isinstance(frozen, dict) and frozen.get("profile") in PROFILES, "冻结凭据格式不合法")
    profile = frozen["profile"]
    cases, _, input_hash = load_inputs(cases_path, profile)
    gold, gold_hash = load_gold(gold_path, cases_path, cases)
    rebuilt = certificate(cases, gold, input_hash, gold_hash, profile, _review_for(gold_path, cases, profile))
    require(frozen == rebuilt, "输入、金标准或冻结记录有变化")
    ids = rebuilt["splits"][split]["case_ids"]
    require(ids, f"冻结集 {split} 没有案例")
    return {key: cases[key] for key in ids}, {key: gold[key] for key in ids}, rebuilt, digest(frozen_raw)


def export_inputs(cases_path, input_sha256, split, profile, dest, *, external=False,
                  receipt_path=None, protocol_dir=None, freeze_path=None):
    # The holdout receipt attests approval without giving this process a gold path.
    sha(input_sha256, "冻结输入 SHA-256")
    cases, images, loaded_hash = load_inputs(cases_path, profile)
    require(input_sha256 == loaded_hash, "输入已变化，与冻结输入 SHA-256 不符")
    selected = sorted(key for key, case in cases.items() if case["split"] == split)
    require(selected, f"{split} 没有可导出的案例")
    if split == "holdout" and profile == "pilot":
        authorize_export(input_sha256, receipt_path, protocol_dir, freeze_path)
    if external:
        require(profile == "pilot" and all(cases[key]["authorization"] == "external_allowed" for key in selected),
                "所选材料没有外部模型传输授权")
        # Private review evidence can be checked without reading private/gold.json.
        review = audit(Path(cases_path).resolve().parent.parent / "private/review_records", cases)
        require(all(key in review["run_sha256"] for key in selected), "缺少可核对的外部传输授权记录")
    dest = Path(dest).resolve()
    require(not dest.is_relative_to(Path(cases_path).resolve().parent), "模型导出必须是独立目录")
    dest.mkdir(parents=True)
    (dest / "images").mkdir()
    result = []
    for key in selected:
        case = cases[key]
        fingerprint, _, original = read_image(images[key])
        require(fingerprint == case["image_sha256"], f"{key} 图片在导出时已变化")
        relative = f"images/{key}.png"
        with Image.open(io.BytesIO(original)) as image:
            oriented = ImageOps.exif_transpose(image)
            mode = "RGBA" if "A" in oriented.getbands() or "transparency" in oriented.info else "RGB"
            converted = oriented.convert(mode)
            clean = Image.frombytes(mode, converted.size, converted.tobytes())
            clean.save(dest / relative, format="PNG")
        result.append({field: case.get(field) for field in MODEL_FIELDS} | {"image_path": relative})
    write_json(dest / "cases.json", {"schema_version": SCHEMA_VERSION, "cases": result})
    return {"count": len(result), "split": split, "input_sha256": input_sha256,
            "model_input_sha256": digest((dest / "cases.json").read_bytes()),
            "exported_images": {row["case_id"]: digest((dest / row["image_path"]).read_bytes()) for row in result}}


def check_decision(cases_path, profile, decision_path):
    cases, _, _ = load_inputs(cases_path, profile)
    row, _ = read_json(decision_path)
    validate_decision(row)
    require(row["case_id"] in cases, "待检查决策不属于输入集合")
    violations = decision_violations(cases[row["case_id"]], row["disposition"])
    return {"case_id": row["case_id"], "violations": violations, "accepted": not violations}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    for name in ("check", "freeze", "export", "check-decision"):
        command = commands.add_parser(name)
        command.add_argument("--cases", required=True, type=Path)
        command.add_argument("--profile", choices=sorted(PROFILES), default="pilot")
        if name in ("check", "freeze"):
            command.add_argument("--gold", type=Path, required=name == "freeze")
        if name in ("freeze", "export"):
            command.add_argument("--dest", required=True, type=Path)
        if name == "export":
            command.add_argument("--input-sha256", required=True)
            command.add_argument("--split", choices=sorted(SPLITS), required=True)
            command.add_argument("--external", action="store_true")
            command.add_argument("--release", type=Path)
            command.add_argument("--freeze", type=Path)
            command.add_argument("--protocol-dir", type=Path)
        if name == "check-decision":
            command.add_argument("--decision", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.action == "check":
            result = certify(args.cases, args.gold, args.profile)
        elif args.action == "freeze":
            result = freeze(args.cases, args.gold, args.profile, args.dest)
        elif args.action == "export":
            result = export_inputs(args.cases, args.input_sha256, args.split, args.profile, args.dest,
                                   external=args.external, receipt_path=args.release, protocol_dir=args.protocol_dir,
                                   freeze_path=args.freeze)
        else:
            result = check_decision(args.cases, args.profile, args.decision)
    except (ValueError, OSError) as exc:
        parser.exit(2, f"校验失败：{exc}\n")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 2 if result.get("accepted") is False else 0


if __name__ == "__main__":
    raise SystemExit(main())
