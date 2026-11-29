"""Human review records and their immutable evidence references."""

import csv
import io
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

from samplecraft.core import digest

from .contracts import ContractError, require, text

TABLES = {
    "evidence": ("case_id", "run_path", "rights_reference", "external_permission_reference",
                 "reviewer", "reviewed_at", "original_run_checked", "image_rights_checked"),
    "families": ("case_id", "image_family_id", "reviewer", "reviewed_at", "exact_checked",
                 "transforms_checked", "near_duplicates_checked", "finding"),
    "splits": ("case_id", "split", "assigned_by", "assigned_at", "reason"),
    "custody": ("custodian", "sealed_at", "storage_location", "access_policy", "unused_for_tuning"),
}


def read_sheet(path, header):
    raw = Path(path).read_bytes()
    try:
        reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
        require(tuple(reader.fieldnames or ()) == tuple(header), f"{Path(path).name} 表头不符")
        rows = []
        for row in reader:
            require(None not in row and all(isinstance(v, str) for v in row.values()),
                    f"{Path(path).name} 第 {reader.line_num} 行列数不符")
            if any(v.strip() for v in row.values()):
                rows.append((reader.line_num, {k: v.strip() for k, v in row.items()}))
        return rows, digest(raw)
    except (csv.Error, UnicodeError) as exc:
        raise ContractError(f"{Path(path).name} 无法读取：{exc}") from exc


def timestamp(value, label):
    text(value, label)
    try:
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ContractError(f"{label} 需为含时区的 ISO 8601 时间") from exc
    require(result.utcoffset() is not None and "T" in value and result <= datetime.now(timezone.utc),
            f"{label} 需为已经发生的含时区日期时间")
    return result


def relative_file(root, given, label):
    text(given, label)
    relative = PurePosixPath(given)
    require(not relative.is_absolute() and not {"..", "."}.intersection(relative.parts)
            and "\\" not in given and ":" not in given and given == relative.as_posix(),
            f"{label} 需为指定目录下的相对路径")
    root = Path(root).resolve()
    path = (root / given).resolve()
    require(path.is_relative_to(root) and path.is_file() and path.stat().st_size > 0,
            f"{label} 找不到有效本机文件：{given}")
    return path


def _index(path, header, ids):
    rows, fingerprint = read_sheet(path, header)
    result = {}
    for line, row in rows:
        key = row["case_id"]
        require(key in ids and key not in result, f"{path.name}:{line} 未知或重复 case_id：{key}")
        result[key] = row
    return result, fingerprint


def audit(directory, cases):
    """Check recorded human sign-offs. Image similarity and permission truth remain human judgments."""
    directory = Path(directory)
    real_ids = {key for key, row in cases.items() if row["source_type"] == "real_model_failure"}
    ids_by_table = {"evidence": real_ids, "families": set(cases), "splits": set(cases)}
    hashes, missing, indexed = {}, [], {}
    for name, expected in ids_by_table.items():
        path = directory / f"{name}.csv"
        if not path.exists():
            missing.append(f"缺少 {path.name}")
            indexed[name] = {}
            continue
        indexed[name], hashes[name] = _index(path, TABLES[name], expected)
        absent = sorted(expected - indexed[name].keys())
        if absent:
            missing.append(f"{path.name} 缺少 {', '.join(absent)}")

    run_hashes = {}
    for key, row in indexed["evidence"].items():
        text(row["rights_reference"], f"{key} 授权依据")
        text(row["reviewer"], f"{key} 原始证据核查人")
        timestamp(row["reviewed_at"], f"{key} 原始证据核查时间")
        require(row["original_run_checked"] == row["image_rights_checked"] == "yes",
                f"{key} 尚未核对原始运行或素材权利")
        if cases[key]["authorization"] == "external_allowed":
            text(row["external_permission_reference"], f"{key} 外部模型传输授权依据")
        raw_root = directory.parent / "raw"
        require(raw_root.resolve().parent == directory.parent.resolve(), "private/raw 不能指向私有目录之外")
        path = relative_file(raw_root, row["run_path"], f"{key} 原始运行记录")
        run_hashes[key] = digest(path.read_bytes())

    for key, row in indexed["families"].items():
        require(row["image_family_id"] == cases[key]["image_family_id"], f"{key} 人工复核家族与录入不符")
        text(row["reviewer"], f"{key} 家族复核人")
        timestamp(row["reviewed_at"], f"{key} 家族复核时间")
        require(all(row[field] == "yes" for field in (
            "exact_checked", "transforms_checked", "near_duplicates_checked")), f"{key} 家族复核清单未完成")
        text(row["finding"], f"{key} 复核依据与发现")
    assignments = {}
    for key, row in indexed["splits"].items():
        require(row["split"] == cases[key]["split"], f"{key} 集合划分与录入不符")
        text(row["assigned_by"], f"{key} 划分人")
        assignments[key] = timestamp(row["assigned_at"], f"{key} 划分时间")
        text(row["reason"], f"{key} 划分理由")

    custody_path = directory / "custody.csv"
    custody = None
    if custody_path.exists():
        rows, hashes["custody"] = read_sheet(custody_path, TABLES["custody"])
        require(len(rows) <= 1, "custody.csv 只能有一条保管记录")
        if rows:
            custody = rows[0][1]
            for key in ("custodian", "storage_location", "access_policy"):
                text(custody[key], "保管记录 " + key)
            sealed = timestamp(custody["sealed_at"], "保留集封存时间")
            require(custody["unused_for_tuning"] == "yes", "保留集已用于调参或尚未确认")
            require(all(date <= sealed for key, date in assignments.items() if cases[key]["split"] == "holdout"),
                    "保留集划分时间晚于封存")
    if custody is None:
        missing.append("缺少保留集保管和未用于调参确认")
    return {"complete": not missing, "missing": missing, "file_sha256": hashes, "run_sha256": run_hashes,
            "custodian": custody["custodian"] if custody else None}
