"""Persistent production workflow for one static image per case."""
import hashlib
import io
import json
import sqlite3
import uuid
import zipfile
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from pathlib import Path

from PIL import Image, UnidentifiedImageError


class WorkflowError(ValueError):
    """The requested action violates a business rule."""


ORIGINS = {"original", "authorized", "public", "synthetic"}
FIELDS = {"caption", "contrast", "fact", "evidence"}
MAX_IMAGE_BYTES = 16 * 1024 * 1024
FORMATS = {"PNG": "png", "JPEG": "jpg", "WEBP": "webp"}
SCHEMA = """
CREATE TABLE IF NOT EXISTS asset (
    hash TEXT PRIMARY KEY,
    extension TEXT NOT NULL,
    bytes BLOB NOT NULL
);
CREATE TABLE IF NOT EXISTS issue (
    id TEXT PRIMARY KEY,
    asset_hash TEXT NOT NULL REFERENCES asset(hash),
    evidence TEXT NOT NULL,
    brief TEXT,
    state TEXT NOT NULL CHECK(state IN ('INTAKE','DRAFT','APPROVED')),
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sample_version (
    issue_id TEXT NOT NULL REFERENCES issue(id),
    version INTEGER NOT NULL,
    payload TEXT NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY(issue_id,version)
);
CREATE TABLE IF NOT EXISTS review (
    issue_id TEXT NOT NULL,
    version INTEGER NOT NULL,
    decision TEXT NOT NULL CHECK(decision IN ('APPROVE','REWORK')),
    reason TEXT NOT NULL,
    fields TEXT NOT NULL,
    actor TEXT NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY(issue_id,version),
    FOREIGN KEY(issue_id,version) REFERENCES sample_version(issue_id,version)
);
CREATE TABLE IF NOT EXISTS release (
    id TEXT PRIMARY KEY,
    issue_id TEXT NOT NULL,
    version INTEGER NOT NULL,
    manifest TEXT NOT NULL,
    UNIQUE(issue_id,version),
    FOREIGN KEY(issue_id,version) REFERENCES sample_version(issue_id,version)
);
CREATE TABLE IF NOT EXISTS issue_hold (
    issue_id TEXT PRIMARY KEY REFERENCES issue(id),
    reason TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS production_job (
    id TEXT PRIMARY KEY,
    issue_id TEXT NOT NULL REFERENCES issue(id),
    mode TEXT NOT NULL,
    state TEXT NOT NULL,
    attempts INTEGER NOT NULL DEFAULT 0,
    claimed_at REAL,
    result TEXT,
    error TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS evaluation (
    id TEXT PRIMARY KEY,
    release_id TEXT NOT NULL REFERENCES release(id),
    setup TEXT NOT NULL,
    result TEXT,
    decision TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS iteration (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    kind TEXT NOT NULL CHECK(kind IN ('manual','demo')),
    plan TEXT,
    approved_by TEXT,
    approved_at TEXT,
    handoff TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS issue_group (
    iteration_id TEXT NOT NULL REFERENCES iteration(id),
    name TEXT NOT NULL,
    disposition TEXT,
    reason TEXT,
    PRIMARY KEY(iteration_id,name)
);
CREATE TABLE IF NOT EXISTS iteration_item (
    iteration_id TEXT NOT NULL,
    source_key TEXT NOT NULL,
    group_name TEXT NOT NULL,
    issue_id TEXT NOT NULL UNIQUE REFERENCES issue(id),
    corrected_fact TEXT,
    correction_basis TEXT,
    PRIMARY KEY(iteration_id,source_key),
    FOREIGN KEY(iteration_id,group_name) REFERENCES issue_group(iteration_id,name)
);
CREATE TABLE IF NOT EXISTS batch_delivery (
    iteration_id TEXT PRIMARY KEY REFERENCES iteration(id),
    id TEXT NOT NULL UNIQUE,
    manifest TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS import_pending (
    iteration_id TEXT NOT NULL REFERENCES iteration(id),
    source_key TEXT NOT NULL,
    PRIMARY KEY(iteration_id,source_key)
);
"""


def now():
    return datetime.now(timezone.utc).isoformat()


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                      allow_nan=False)


def digest(content):
    return hashlib.sha256(content).hexdigest()


def require_text(mapping, key):
    val = mapping.get(key)
    if not isinstance(val, str) or not val.strip():
        raise WorkflowError(f"请填写 {key}")
    return val.strip()


def read_image(path):
    with Path(path).open("rb") as handle:
        content = handle.read(MAX_IMAGE_BYTES + 1)
    return verify_image(content)


def verify_image(content):
    if len(content) > MAX_IMAGE_BYTES:
        raise WorkflowError("图片超过 16 MB")
    try:
        with Image.open(io.BytesIO(content)) as image:
            if image.format not in FORMATS or getattr(image, "n_frames", 1) != 1:
                raise WorkflowError("请选择单帧 PNG、JPEG 或 WebP")
            if image.width * image.height > 25_000_000:
                raise WorkflowError("图片超过 2500 万像素")
            extension = FORMATS[image.format]
            image.verify()
        with Image.open(io.BytesIO(content)) as image:
            image.load()
    except (UnidentifiedImageError, OSError, SyntaxError, Image.DecompressionBombError) as err:
        raise WorkflowError("无法读取完整静态图片") from err
    return digest(content), extension, content


def sample_payload(value):
    if set(value) != FIELDS:
        raise WorkflowError("样本必须包含 caption、contrast、fact、evidence")
    result = {field: require_text(value, field) for field in FIELDS}
    if result["caption"].casefold() == result["contrast"].casefold():
        raise WorkflowError("正例与反例必须不同")
    return result


class Workspace:
    def __init__(self, database):
        self.database = Path(database)
        self.database.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as conn:
            conn.executescript(SCHEMA)

    def _connect(self):
        conn = sqlite3.connect(self.database, timeout=5)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    @contextmanager
    def write(self):
        with closing(self._connect()) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            yield conn

    @staticmethod
    def _issue(conn, issue_id):
        issue = conn.execute("SELECT * FROM issue WHERE id=?", (issue_id,)).fetchone()
        if issue is None:
            raise WorkflowError(f"问题不存在：{issue_id}")
        return issue

    @staticmethod
    def _latest(conn, issue_id):
        return conn.execute(
            "SELECT * FROM sample_version WHERE issue_id=? ORDER BY version DESC LIMIT 1",
            (issue_id,),
        ).fetchone()

    def intake(self, image, metadata):
        return self._intake(read_image(image), metadata)

    def intake_bytes(self, content, metadata):
        return self._intake(verify_image(content), metadata)

    def _intake(self, asset, metadata):
        with self.write() as conn:
            return self._insert_issue(conn, asset, metadata)

    @staticmethod
    def _insert_issue(conn, asset, metadata):
        evidence = {key: require_text(metadata, key) for key in (
            "title", "family",
            "origin", "source", "license", "observation_kind",
        )}
        if evidence["origin"] not in ORIGINS:
            raise WorkflowError("origin 必须是 original、authorized、public 或 synthetic")
        if evidence["observation_kind"] not in {"imported_model_output", "synthetic_demo", "annotation_input"}:
            raise WorkflowError("请区分待标注图片、导入模型输出和合成示例")
        annotation = evidence["observation_kind"] == "annotation_input"
        evidence["observed_output"] = "" if annotation else require_text(metadata, "observed_output")
        if annotation:
            evidence["annotation_request"] = require_text(metadata, "annotation_request")
            # A source image is not a target-model failure or a human-verified gold label.
            evidence["reference_status"] = "unverified"
        if metadata.get("record_kind") == "synthetic_control":
            evidence["record_kind"] = "synthetic_control"
        if evidence["observation_kind"] == "imported_model_output":
            for key in ("model", "run_reference"):
                evidence[key] = require_text(metadata, key)
        for key in ("accepted_fact", "fact_basis"):
            entry = metadata.get(key, "")
            if not isinstance(entry, str):
                raise WorkflowError("认可事实与依据必须为文本")
            evidence[key] = entry.strip()
        asset_hash, extension, content = asset
        issue_id = uuid.uuid4().hex
        conn.execute("INSERT OR IGNORE INTO asset VALUES (?,?,?)",
                     (asset_hash, extension, content))
        conn.execute("INSERT INTO issue VALUES (?,?,?,?,?,?)",
                     (issue_id, asset_hash, canonical(evidence), None, "INTAKE", now()))
        if not annotation and not all(evidence[field] for field in ("accepted_fact", "fact_basis")):
            conn.execute("INSERT INTO issue_hold VALUES (?,?)", (issue_id, "缺少正确答案或图中依据"))
        return issue_id

    @staticmethod
    def require_standalone(conn, issue_id):
        if conn.execute("SELECT 1 FROM iteration_item WHERE issue_id=?", (issue_id,)).fetchone():
            raise WorkflowError("这是批次样本，请在所属迭代单中处理")

    def set_hold(self, issue_id, reason):
        with self.write() as conn:
            issue = self._issue(conn, issue_id)
            self.require_standalone(conn, issue_id)
            if issue["state"] == "APPROVED":
                raise WorkflowError("简报已批准，请在审核环节处理")
            if reason is None:
                evidence = json.loads(issue["evidence"])
                for key in ("accepted_fact", "fact_basis"):
                    require_text(evidence, key)
                conn.execute("DELETE FROM issue_hold WHERE issue_id=?", (issue_id,))
            else:
                reason = require_text({"reason": reason}, "reason")
                conn.execute("INSERT OR REPLACE INTO issue_hold VALUES (?,?)", (issue_id, reason))

    def supply_facts(self, issue_id, data):
        facts = {key: require_text(data, key) for key in ("accepted_fact", "fact_basis")}
        with self.write() as conn:
            issue = self._issue(conn, issue_id)
            if issue["state"] == "APPROVED" or not conn.execute(
                "SELECT 1 FROM issue_hold WHERE issue_id=?", (issue_id,)
            ).fetchone():
                raise WorkflowError("只可补充待补证的问题")
            evidence = json.loads(issue["evidence"]) | facts
            conn.execute("UPDATE issue SET evidence=?, brief=NULL, state='INTAKE' WHERE id=?",
                         (canonical(evidence), issue_id))
            conn.execute(
                """UPDATE production_job SET state='STALE', error='事实已补充，请重新生成'
                   WHERE issue_id=? AND state IN ('QUEUED','RUNNING','DONE')""", (issue_id,),
            )
            conn.execute("DELETE FROM issue_hold WHERE issue_id=?", (issue_id,))

    @staticmethod
    def require_active(conn, issue_id):
        if conn.execute("SELECT 1 FROM issue_hold WHERE issue_id=?", (issue_id,)).fetchone():
            raise WorkflowError("问题待补充，请先恢复")

    def list_issues(self):
        with closing(self._connect()) as conn:
            return [{"id": row["id"], "title": json.loads(row["evidence"])["title"],
                     "state": "DELIVERED" if row["delivered"] else row["state"],
                     "held": bool(row["held"])} for row in conn.execute(
                         """SELECT issue.*, issue_hold.reason AS held,
                            EXISTS(SELECT 1 FROM release WHERE release.issue_id=issue.id) AS delivered
                            FROM issue
                            LEFT JOIN issue_hold ON issue.id=issue_hold.issue_id
                            WHERE NOT EXISTS(SELECT 1 FROM iteration_item WHERE issue_id=issue.id)
                            ORDER BY issue.created_at DESC""")]

    def asset(self, issue_id):
        with closing(self._connect()) as conn:
            issue = self._issue(conn, issue_id)
            row = conn.execute("SELECT * FROM asset WHERE hash=?", (issue["asset_hash"],)).fetchone()
            return row["extension"], row["bytes"]

    def draft(self, issue_id, brief):
        record = {key: require_text(brief, key) for key in (
            "objective", "vary", "preserve", "stop_condition",
        )}
        with self.write() as conn:
            issue = self._issue(conn, issue_id)
            self.require_standalone(conn, issue_id)
            self.require_active(conn, issue_id)
            if issue["state"] == "APPROVED":
                raise WorkflowError("简报已批准")
            conn.execute("UPDATE issue SET brief=?, state='DRAFT' WHERE id=?",
                         (canonical(record), issue_id))

    def approve(self, issue_id, actor):
        with closing(self._connect()) as conn:
            if json.loads(self._issue(conn, issue_id)['evidence']).get('observation_kind') == 'annotation_input':
                raise WorkflowError('正常标注任务须在绑定正式规范的批次中批准生产')
        actor = require_text({"actor": actor}, "actor")
        with self.write() as conn:
            issue = self._issue(conn, issue_id)
            self.require_standalone(conn, issue_id)
            self.require_active(conn, issue_id)
            if issue["state"] != "DRAFT":
                raise WorkflowError("请先准备待批准简报")
            brief = json.loads(issue["brief"])
            brief.update(approved_by=actor, approved_at=now())
            conn.execute("UPDATE issue SET brief=?, state='APPROVED' WHERE id=?",
                         (canonical(brief), issue_id))

    def submit(self, issue_id, value):
        payload = sample_payload(value)
        with self.write() as conn:
            issue = self._issue(conn, issue_id)
            if issue["state"] != "APPROVED":
                raise WorkflowError("生产简报尚未批准")
            if self._latest(conn, issue_id):
                raise WorkflowError("样本已存在，请走审核或局部返工")
            conn.execute("INSERT INTO sample_version VALUES (?,?,?,?)",
                         (issue_id, 1, canonical(payload), now()))
        return 1

    def review(self, issue_id, version, decision, actor, reason, fields=()):
        actor = require_text({"actor": actor}, "actor")
        reason = require_text({"reason": reason}, "reason")
        chosen = set(fields)
        if decision not in {"APPROVE", "REWORK"}:
            raise WorkflowError("审核动作必须为 APPROVE 或 REWORK")
        if (decision == "REWORK" and (not chosen or not chosen <= FIELDS)) or (
            decision == "APPROVE" and chosen
        ):
            raise WorkflowError("退回时须指定允许修改的字段")
        with self.write() as conn:
            latest = self._latest(conn, issue_id)
            if not latest or latest["version"] != version:
                raise WorkflowError("请选择当前样本版本")
            if conn.execute("SELECT 1 FROM review WHERE issue_id=? AND version=?",
                            (issue_id, version)).fetchone():
                raise WorkflowError("当前版本已审核")
            conn.execute("INSERT INTO review VALUES (?,?,?,?,?,?,?)",
                         (issue_id, version, decision, reason, canonical(sorted(chosen)), actor, now()))

    def revise(self, issue_id, base_version, changes):
        with self.write() as conn:
            latest = self._latest(conn, issue_id)
            if not latest or latest["version"] != base_version:
                raise WorkflowError("版本已变化，请重新打开当前样本")
            review = conn.execute("SELECT * FROM review WHERE issue_id=? AND version=?",
                                  (issue_id, base_version)).fetchone()
            if not review or review["decision"] != "REWORK":
                raise WorkflowError("仅可修改已退回的当前版本")
            permitted = set(json.loads(review["fields"]))
            if not changes or not set(changes) <= permitted:
                raise WorkflowError("改动超出退回范围")
            original = json.loads(latest["payload"])
            updated = sample_payload(original | changes)
            if updated == original:
                raise WorkflowError("内容未变化")
            version = base_version + 1
            conn.execute("INSERT INTO sample_version VALUES (?,?,?,?)",
                         (issue_id, version, canonical(updated), now()))
        return version

    def publish(self, issue_id):
        with self.write() as conn:
            issue = self._issue(conn, issue_id)
            self.require_standalone(conn, issue_id)
            version = self._latest(conn, issue_id)
            if not version:
                raise WorkflowError("尚未提交样本")
            number = version["version"]
            review = conn.execute("SELECT * FROM review WHERE issue_id=? AND version=?",
                                  (issue_id, number)).fetchone()
            if not review or review["decision"] != "APPROVE":
                raise WorkflowError("当前样本版本尚未通过人工审核")
            existing = conn.execute("SELECT id FROM release WHERE issue_id=? AND version=?",
                                    (issue_id, number)).fetchone()
            if existing:
                return existing["id"]
            release_id = uuid.uuid4().hex
            asset = conn.execute("SELECT extension FROM asset WHERE hash=?", (issue["asset_hash"],)).fetchone()
            manifest = {
                "schema_version": 1, "id": release_id, "issue_id": issue_id,
                "created_at": now(), "source": json.loads(issue["evidence"]),
                "brief": json.loads(issue["brief"]),
                "sample": json.loads(version["payload"]), "sample_version": number,
                "review": {key: review[key] for key in ("actor", "reason", "decision", "created_at")},
                "asset_sha256": issue["asset_hash"],
                "asset_path": f"image.{asset['extension']}",
            }
            conn.execute("INSERT INTO release VALUES (?,?,?,?)",
                         (release_id, issue_id, number, canonical(manifest)))
            return release_id

    def bundle(self, release_id):
        with closing(self._connect()) as conn:
            release = conn.execute("SELECT manifest FROM release WHERE id=?", (release_id,)).fetchone()
            if release is None:
                raise WorkflowError("交付版本不存在")
            raw = release["manifest"]
            manifest = json.loads(raw)
            asset = conn.execute("SELECT bytes FROM asset WHERE hash=?",
                                 (manifest["asset_sha256"],)).fetchone()["bytes"]
        if digest(asset) != manifest["asset_sha256"]:
            raise WorkflowError("素材哈希与发布清单不符")
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as bundle:
            for name, body in (("manifest.json", raw.encode("utf-8")), (manifest["asset_path"], asset)):
                item = zipfile.ZipInfo(name)
                bundle.writestr(item, body, compress_type=zipfile.ZIP_DEFLATED)
        return buf.getvalue()

    def export(self, release_id, destination):
        destination = Path(destination)
        content = self.bundle(release_id)
        if (destination.is_file() and destination.stat().st_size == len(content)
                and destination.read_bytes() == content):
            return
        # Stage complete output first. Hard link provides exclusive publication on Windows and POSIX.
        temp = destination.with_name(f".{destination.name}.{uuid.uuid4().hex}.tmp")
        created = False
        try:
            with temp.open("xb") as handle:
                created = True
                handle.write(content)
            destination.hardlink_to(temp)
        except FileExistsError as err:
            raise WorkflowError("目标文件已存在且内容不同，请使用新路径") from err
        finally:
            if created:
                temp.unlink(missing_ok=True)

    def inspect(self, issue_id):
        with closing(self._connect()) as conn:
            conn.execute("BEGIN")
            issue = dict(self._issue(conn, issue_id))
            hold = conn.execute("SELECT reason FROM issue_hold WHERE issue_id=?", (issue_id,)).fetchone()
            issue["hold"] = hold["reason"] if hold else None
            batch = conn.execute("SELECT iteration_id FROM iteration_item WHERE issue_id=?",
                                 (issue_id,)).fetchone()
            issue["iteration_id"] = batch["iteration_id"] if batch else None
            for field in ("brief", "evidence"):
                if issue[field] is not None:
                    issue[field] = json.loads(issue[field])
            issue["samples"] = []
            for row in conn.execute("SELECT * FROM sample_version WHERE issue_id=? ORDER BY version",
                                    (issue_id,)):
                item = dict(row)
                item["payload"] = json.loads(item["payload"])
                issue["samples"].append(item)
            issue["reviews"] = []
            for row in conn.execute("SELECT * FROM review WHERE issue_id=? ORDER BY version", (issue_id,)):
                item = dict(row)
                item["fields"] = json.loads(item["fields"])
                issue["reviews"].append(item)
            issue["releases"] = [dict(row) for row in conn.execute(
                "SELECT id, version FROM release WHERE issue_id=? ORDER BY version", (issue_id,))]
            return issue
