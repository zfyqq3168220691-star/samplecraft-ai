"""Batch intake, diagnosis, production planning and immutable handoff."""

import io
import json
import uuid
import zipfile
from contextlib import closing

from PIL import Image, ImageDraw

from .core import WorkflowError, canonical, digest, now, require_text, verify_image

DISPOSITIONS = {"PRODUCE", "CORRECT", "WAIT", "REFER"}
PLAN_FIELDS = ("objective", "vary", "preserve", "stop_condition")
MAX_ITEMS = 60
MAX_ASSETS_BYTES = 48 * 1024 * 1024


def _iteration(conn, iteration_id):
    row = conn.execute("SELECT * FROM iteration WHERE id=?", (iteration_id,)).fetchone()
    if row is None:
        raise WorkflowError("找不到迭代单")
    return row


def _editable(row):
    if row["approved_at"]:
        raise WorkflowError("生产范围已批准。新增资料请另建一轮")


def _create(conn, title, kind):
    iteration_id = uuid.uuid4().hex
    conn.execute("INSERT INTO iteration(id,title,kind,created_at) VALUES (?,?,?,?)",
                 (iteration_id, title, kind, now()))
    return iteration_id


def create(workspace, data):
    title = require_text(data, "迭代名称")
    if len(title) > 100:
        raise WorkflowError("迭代名称最多 100 字")
    with workspace.write() as conn:
        return _create(conn, title, "manual")


def _items(conn, iteration_id):
    return conn.execute(
        """SELECT bi.*, i.evidence, i.asset_hash, a.extension, h.reason AS hold,
                  sv.version, sv.payload, r.decision AS review_decision,
                  r.fields AS review_fields, r.reason AS review_reason, r.actor, r.created_at
           FROM iteration_item bi JOIN issue i ON i.id=bi.issue_id JOIN asset a ON a.hash=i.asset_hash
           LEFT JOIN issue_hold h ON h.issue_id=i.id
           LEFT JOIN sample_version sv ON sv.issue_id=i.id AND sv.version=(
               SELECT MAX(version) FROM sample_version WHERE issue_id=i.id)
           LEFT JOIN review r ON r.issue_id=sv.issue_id AND r.version=sv.version
           WHERE bi.iteration_id=? ORDER BY bi.group_name, bi.source_key""", (iteration_id,)
    ).fetchall()


def _groups(conn, iteration_id):
    return conn.execute("SELECT * FROM issue_group WHERE iteration_id=? ORDER BY rowid",
                        (iteration_id,)).fetchall()


def _status(row, delivery, total, pending, has_production):
    if delivery:
        return {"step": "delivery", "label": "等待复测" if row["handoff"] else "已交付"}
    if row["approved_at"]:
        return {"step": "quality", "label": "制作与质检"}
    if not total:
        return {"step": "import", "label": "等待导入"}
    if pending:
        return {"step": "diagnosis", "label": "坏例待分流"}
    if has_production:
        return {"step": "plan", "label": "待确认生产计划"}
    return {"step": "diagnosis", "label": "已分流"}


def overview(workspace):
    with closing(workspace._connect()) as conn:
        conn.execute("BEGIN")
        rows = conn.execute(
            """SELECT t.*, d.id AS delivery_id,
                      (SELECT COUNT(*) FROM iteration_item WHERE iteration_id=t.id) AS item_count,
                      (SELECT COUNT(*) FROM issue_group WHERE iteration_id=t.id AND disposition IS NULL)
                      AS pending_count,
                      EXISTS(SELECT 1 FROM issue_group WHERE iteration_id=t.id AND disposition='PRODUCE')
                      AS has_production
               FROM iteration t LEFT JOIN batch_delivery d ON d.iteration_id=t.id
               ORDER BY t.created_at DESC"""
        ).fetchall()
        return [{"id": row["id"], "title": row["title"], "kind": row["kind"],
                 "total": row["item_count"], "pending": row["pending_count"], "created_at": row['created_at'],
                 **_status(row, row["delivery_id"], row["item_count"], row["pending_count"],
                           row["has_production"])} for row in rows]


def _add_item(workspace, conn, iteration_id, asset, data):
    source_key = require_text(data, "key")
    group_name = require_text(data, "group")
    if len(source_key) > 100 or len(group_name) > 100:
        raise WorkflowError("记录 ID 或候选分组超过 100 字")
    current = conn.execute(
        """SELECT b.group_name, i.asset_hash FROM iteration_item b JOIN issue i ON b.issue_id=i.id
           WHERE b.iteration_id=? AND b.source_key=?""", (iteration_id, source_key)
    ).fetchone()
    if current:
        if current["asset_hash"] != asset[0] or current["group_name"] != group_name:
            raise WorkflowError("同一记录 ID 已绑定其他图片或分组")
        return {"status": "duplicate"}
    count, size = conn.execute(
        """SELECT COUNT(*), COALESCE(SUM(LENGTH(a.bytes)),0) FROM iteration_item b
           JOIN issue i ON i.id=b.issue_id JOIN asset a ON a.hash=i.asset_hash WHERE b.iteration_id=?""",
        (iteration_id,),
    ).fetchone()
    if count >= MAX_ITEMS or size + len(asset[2]) > MAX_ASSETS_BYTES:
        raise WorkflowError("单轮最多 60 条、图片合计 48 MB")
    conn.execute("INSERT OR IGNORE INTO issue_group(iteration_id,name) VALUES (?,?)",
                 (iteration_id, group_name))
    group = conn.execute("SELECT disposition FROM issue_group WHERE iteration_id=? AND name=?",
                         (iteration_id, group_name)).fetchone()
    if group["disposition"]:
        raise WorkflowError("该问题组已分流，请先重新打开分组")
    issue_id = workspace._insert_issue(conn, asset, data)
    conn.execute(
        "INSERT INTO iteration_item(iteration_id,source_key,group_name,issue_id) VALUES (?,?,?,?)",
        (iteration_id, source_key, group_name, issue_id),
    )
    return {"status": "accepted", "issue_id": issue_id}


def import_item(workspace, iteration_id, content, data):
    asset = verify_image(content)
    with workspace.write() as conn:
        _editable(_iteration(conn, iteration_id))
        result = _add_item(workspace, conn, iteration_id, asset, data)
        conn.execute("DELETE FROM import_pending WHERE iteration_id=? AND source_key=?",
                     (iteration_id, data["key"].strip()))
        return result


def declare_import(workspace, iteration_id, data):
    keys = data.get("keys")
    if not isinstance(keys, list) or not 1 <= len(keys) <= MAX_ITEMS or any(
        not isinstance(key, str) or not 1 <= len(key.strip()) <= 100 for key in keys
    ):
        raise WorkflowError("每次导入须声明 1 至 60 个有效记录 ID")
    cleaned = {key.strip() for key in keys}
    if len(cleaned) != len(keys):
        raise WorkflowError("同一导入文件中有重复记录 ID，请先修正")
    with workspace.write() as conn:
        _editable(_iteration(conn, iteration_id))
        existing = {row["source_key"] for row in conn.execute(
            "SELECT source_key FROM iteration_item WHERE iteration_id=?", (iteration_id,))}
        pending = {row["source_key"] for row in conn.execute(
            "SELECT source_key FROM import_pending WHERE iteration_id=?", (iteration_id,))}
        if len(cleaned | existing | pending) > MAX_ITEMS:
            raise WorkflowError("单轮最多 60 条记录")
        conn.executemany("INSERT OR IGNORE INTO import_pending VALUES (?,?)",
                         ((iteration_id, key) for key in cleaned - existing))


def diagnose(workspace, iteration_id, data):
    name = require_text(data, "group")
    decision = require_text(data, "decision")
    reason = require_text(data, "reason")
    if decision not in DISPOSITIONS | {"REOPEN"}:
        raise WorkflowError("请选择有效的分流去向")
    with workspace.write() as conn:
        _editable(_iteration(conn, iteration_id))
        group = conn.execute("SELECT * FROM issue_group WHERE iteration_id=? AND name=?",
                             (iteration_id, name)).fetchone()
        if not group:
            raise WorkflowError("分组不存在")
        if any(item["corrected_fact"] for item in _items(conn, iteration_id) if item["group_name"] == name):
            raise WorkflowError("该组已有参考答案更正记录")
        if decision == "PRODUCE" and any(item["hold"] for item in _items(conn, iteration_id)
                                         if item["group_name"] == name):
            raise WorkflowError("组内有缺少正确答案或图中依据的样本")
        conn.execute("UPDATE issue_group SET disposition=?,reason=? WHERE iteration_id=? AND name=?",
                     (None if decision == "REOPEN" else decision, reason, iteration_id, name))
        conn.execute("UPDATE iteration SET plan=NULL WHERE id=?", (iteration_id,))


def diagnose_item(workspace,iteration_id,issue_id,decision,reason,run_id,actor):
    """Route exactly the inspected item; regroup only editable production scope.

    Existing plan/dispatch uses homogeneous groups. Splitting before approval
    preserves that contract without applying one item's judgement to siblings.
    """
    if decision not in DISPOSITIONS:raise WorkflowError('分流去向无效')
    labels={'PRODUCE':'补充生产','WAIT':'待补充证据','REFER':'转交调查','CORRECT':'参考修订'}
    with workspace.write() as conn:
        _editable(_iteration(conn,iteration_id))
        item=conn.execute('SELECT x.*,i.evidence FROM iteration_item x JOIN issue i ON i.id=x.issue_id WHERE x.iteration_id=? AND x.issue_id=?',(iteration_id,issue_id)).fetchone()
        if not item:raise WorkflowError('记录不属于本批次')
        previous=conn.execute('SELECT original_group FROM issue_routing WHERE issue_id=?',(issue_id,)).fetchone()
        origin=previous[0] if previous else item['group_name']
        target=origin+' · '+labels[decision]
        conn.execute('INSERT INTO issue_routing VALUES (?,?,?,?,?,?,?,?) ON CONFLICT(issue_id) DO UPDATE SET decision=excluded.decision,reason=excluded.reason,run_id=excluded.run_id,actor=excluded.actor,evidence_sha256=excluded.evidence_sha256,updated_at=excluded.updated_at',
            (issue_id,origin,decision,reason,run_id,actor,digest(item['evidence'].encode()),now()))
        conn.execute('INSERT OR IGNORE INTO issue_group(iteration_id,name) VALUES (?,?)',(iteration_id,target))
        conn.execute('UPDATE iteration_item SET group_name=? WHERE iteration_id=? AND issue_id=?',(target,iteration_id,issue_id))
        count=conn.execute('SELECT COUNT(*) FROM iteration_item WHERE iteration_id=? AND group_name=?',(iteration_id,target)).fetchone()[0]
        conn.execute('UPDATE issue_group SET disposition=?,reason=? WHERE iteration_id=? AND name=?',(decision,reason if count==1 else '已逐条核实 '+str(count)+' 条记录，具体依据见各条处理记录。',iteration_id,target))
        conn.execute('DELETE FROM issue_group WHERE iteration_id=? AND name=? AND NOT EXISTS(SELECT 1 FROM iteration_item WHERE iteration_id=? AND group_name=?)',(iteration_id,item['group_name'],iteration_id,item['group_name']))
        conn.execute('UPDATE iteration SET plan=NULL WHERE id=?',(iteration_id,))


def correct(workspace, iteration_id, data):
    issue_id = require_text(data, "issue_id")
    fact = require_text(data, "corrected_fact")
    basis = require_text(data, "correction_basis")
    with workspace.write() as conn:
        if conn.execute('SELECT 1 FROM batch_delivery WHERE iteration_id=?',(iteration_id,)).fetchone():
            raise WorkflowError('本批次已交付，参考答案变更请另建修订轮次')
        # A reference-answer correction can be completed while the production branch proceeds.
        _iteration(conn, iteration_id)
        item = conn.execute(
            """SELECT b.corrected_fact,g.disposition FROM iteration_item b JOIN issue_group g
               ON g.iteration_id=b.iteration_id AND g.name=b.group_name
               WHERE b.iteration_id=? AND b.issue_id=?""", (iteration_id, issue_id),
        ).fetchone()
        if not item or item["disposition"] != "CORRECT" or item["corrected_fact"]:
            raise WorkflowError("只有待改标记录可以保存一次参考答案修订")
        conn.execute(
            "UPDATE iteration_item SET corrected_fact=?,correction_basis=? WHERE issue_id=?",
            (fact, basis, issue_id),
        )


def _plan(conn, iteration_id, data):
    if conn.execute("SELECT 1 FROM import_pending WHERE iteration_id=?", (iteration_id,)).fetchone():
        raise WorkflowError("部分声明的记录仍未导入，请先补齐")
    groups = _groups(conn, iteration_id)
    if not groups or any(not g["disposition"] for g in groups):
        raise WorkflowError("请先完成所有问题组的分流")
    scopes = {g["name"] for g in groups if g["disposition"] == "PRODUCE"}
    items = [item for item in _items(conn, iteration_id) if item["group_name"] in scopes]
    if not items or any(item["hold"] for item in items):
        raise WorkflowError("生产计划需要至少一个已补齐证据的样本")
    if any(json.loads(item['evidence']).get('observation_kind') == 'annotation_input' for item in items):
        bound = conn.execute('''SELECT 1 FROM batch_guideline b JOIN document_revision d
            ON d.document_id=b.document_id AND d.version=b.version
            WHERE b.iteration_id=? AND d.status='approved' ''', (iteration_id,)).fetchone()
        if not bound:
            raise WorkflowError('正常标注生产须先绑定已发布的规范版本')
    coverage = data.get("coverage")
    if not isinstance(coverage, dict) or set(coverage) != scopes:
        raise WorkflowError("请设置各生产组的最低覆盖数量")
    for group, need in coverage.items():
        unique = {item["asset_hash"] for item in items if item["group_name"] == group}
        if type(need) is not int or not 1 <= need <= len(unique):
            raise WorkflowError(f"{group} 的最低覆盖数超出独立图片数量")
    return {key: require_text(data, key) for key in PLAN_FIELDS} | {"coverage": coverage}, items


def save_plan(workspace, iteration_id, data):
    with workspace.write() as conn:
        _editable(_iteration(conn, iteration_id))
        plan, _ = _plan(conn, iteration_id, data)
        conn.execute("UPDATE iteration SET plan=? WHERE id=?", (canonical(plan), iteration_id))


def approve(workspace, iteration_id, data):
    actor = require_text(data, "actor")
    with workspace.write() as conn:
        row = _iteration(conn, iteration_id)
        _editable(row)
        if not row["plan"]:
            raise WorkflowError("请先保存生产计划")
        plan, items = _plan(conn, iteration_id, json.loads(row["plan"]))
        timestamp = now()
        conn.execute("UPDATE iteration SET approved_by=?,approved_at=? WHERE id=?",
                     (actor, timestamp, iteration_id))
        for item in items:
            objective = f'{plan["objective"]} · {item["group_name"]}'
            brief = plan | {"objective": objective, "approved_by": actor, "approved_at": timestamp}
            conn.execute("UPDATE issue SET brief=?, state='APPROVED' WHERE id=?",
                         (canonical(brief), item["issue_id"]))


def _readiness(plan, groups, items):
    selected = [item for item in items if item["group_name"] in plan["coverage"]]
    approved = [item for item in selected if item["review_decision"] == "APPROVE"]
    coverage = [{"group": group, "minimum": minimum,
                 "approved": len({item["asset_hash"] for item in approved if item["group_name"] == group})}
                for group, minimum in plan["coverage"].items()]
    blockers = [{"issue_id": item["issue_id"], "group": item["group_name"],
                 "label": "待返工" if item["review_decision"] == "REWORK" else
                 "待审核" if item["version"] else "待制作"} for item in selected if item not in approved]
    corrections_pending = sum(
        item["corrected_fact"] is None for item in items
        if any(g["name"] == item["group_name"] and g["disposition"] == "CORRECT" for g in groups)
    )
    ready = not blockers and all(c["approved"] >= c["minimum"] for c in coverage)
    return {"coverage": coverage, "blockers": blockers, "corrections_pending": corrections_pending,
            "approved": len(approved), "total": len(selected), "ready": ready}, approved


def inspect(workspace, iteration_id):
    with closing(workspace._connect()) as conn:
        conn.execute("BEGIN")
        row = dict(_iteration(conn, iteration_id))
        groups = _groups(conn, iteration_id)
        items = _items(conn, iteration_id)
        delivery = conn.execute("SELECT id,manifest FROM batch_delivery WHERE iteration_id=?",
                                (iteration_id,)).fetchone()
        plan = json.loads(row["plan"]) if row["plan"] else None
        status = _status(row, delivery, len(items), any(not g["disposition"] for g in groups),
                         any(g["disposition"] == "PRODUCE" for g in groups))
        evidence_fields = ("source_key", "issue_id", "group_name", "hold", "version",
                           "review_decision", "corrected_fact", "correction_basis")
        return row | status | {
            "groups": [dict(group) for group in groups], "plan": plan,
              "routing": [dict(r) for r in conn.execute('SELECT * FROM issue_routing WHERE issue_id IN (SELECT issue_id FROM iteration_item WHERE iteration_id=?)',(iteration_id,))] if conn.execute("SELECT 1 FROM sqlite_master WHERE name='issue_routing'").fetchone() else [],
            "pending_imports": [r["source_key"] for r in conn.execute(
                "SELECT source_key FROM import_pending WHERE iteration_id=? ORDER BY source_key", (iteration_id,))],
            "items": [{key: item[key] for key in evidence_fields} |
                      {"evidence": json.loads(item["evidence"])} for item in items],
            "readiness": _readiness(plan, groups, items)[0] if row["approved_at"] else None,
            "delivery": {"id": delivery["id"], "created_at": json.loads(delivery["manifest"])["created_at"]}
            if delivery else None,
        }


def publish(workspace, iteration_id):
    with workspace.write() as conn:
        row = _iteration(conn, iteration_id)
        if not row["approved_at"]:
            raise WorkflowError("请先批准生产计划")
        existing = conn.execute("SELECT id FROM batch_delivery WHERE iteration_id=?",
                                (iteration_id,)).fetchone()
        if existing:
            return existing["id"]
        plan = json.loads(row["plan"])
        groups, items = _groups(conn, iteration_id), _items(conn, iteration_id)
        readiness, approved = _readiness(plan, groups, items)
        if not readiness["ready"]:
            raise WorkflowError("存在待制作、待审核或返工样本，或覆盖不足")
        release_id = uuid.uuid4().hex
        members = []
        for item in approved:
            stages=[]
            if conn.execute("SELECT 1 FROM sqlite_master WHERE name='task_review_stage'").fetchone():
                stages=[dict(r) for r in conn.execute('''SELECT r.version,r.stage,r.decision,r.reason,r.created_at
                    FROM task_review_stage r JOIN collab_task t ON t.id=r.task_id WHERE t.issue_id=? AND r.version=? ORDER BY r.stage''',
                    (item['issue_id'],item['version']))]
            members.append({
                "source_key": item["source_key"], "issue_id": item["issue_id"], "group": item["group_name"],
                "version": item["version"], "sample": json.loads(item["payload"]),
                "source": json.loads(item["evidence"]), "asset_sha256": item["asset_hash"],
                "asset_path": f"images/{item['asset_hash']}.{item['extension']}",
                "review": {key: item[key] for key in ("actor", "review_reason", "created_at")},
                "review_stages":stages,
            })
        manifest = {"schema_version": 1, "id": release_id, "iteration_id": iteration_id,
                    "title": row["title"], "kind": row["kind"], "plan": plan,
                    "approved_at": row["approved_at"], "approved_by": row["approved_by"],
                    "created_at": now(), "members": members}
        conn.execute("INSERT INTO batch_delivery VALUES (?,?,?)", (iteration_id, release_id, canonical(manifest)))
        return release_id


def bundle(workspace, iteration_id):
    with closing(workspace._connect()) as conn:
        row = conn.execute("SELECT manifest FROM batch_delivery WHERE iteration_id=?",
                           (iteration_id,)).fetchone()
        if not row:
            raise WorkflowError("请先发布批次数据版本")
        raw = row["manifest"]
        output = io.BytesIO()
        with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            archive.writestr(zipfile.ZipInfo("manifest.json"), raw.encode("utf-8"), compress_type=zipfile.ZIP_DEFLATED)
            written = set()
            for item in json.loads(raw)["members"]:
                if item["asset_path"] in written:
                    continue
                content = conn.execute("SELECT bytes FROM asset WHERE hash=?",
                                       (item["asset_sha256"],)).fetchone()["bytes"]
                if digest(content) != item["asset_sha256"]:
                    raise WorkflowError("图像文件与交付清单不一致")
                archive.writestr(zipfile.ZipInfo(item["asset_path"]), content, compress_type=zipfile.ZIP_DEFLATED)
                written.add(item["asset_path"])
        return output.getvalue()


def handoff(workspace, iteration_id, data):
    note = require_text(data, "note")
    with workspace.write() as conn:
        _iteration(conn, iteration_id)
        if not conn.execute("SELECT 1 FROM batch_delivery WHERE iteration_id=?", (iteration_id,)).fetchone():
            raise WorkflowError("请先发布批次")
        conn.execute("UPDATE iteration SET handoff=? WHERE id=?", (note, iteration_id))


def demo_records():
    for number, (shape, group, centers, ref) in enumerate((
        ("橙色圆形", "参照物选错", (100, 230), "蓝色方块在橙色圆形右侧。"),
        ("绿色圆形", "参照物选错", (229, 105), "蓝色方块在绿色圆形左侧。"),
        ("紫色圆形", "参考答案疑似有误", (90, 239), "紫色圆形在蓝色方块右侧。"),
    ), 1):
        color = ("#d77442", "#258964", "#8058a3")[number - 1]
        image = Image.new("RGB", (320, 210), "#f4efe5")
        shape_x, block_x = centers
        draw = ImageDraw.Draw(image)
        draw.ellipse((shape_x-32, 73, shape_x+32, 137), fill=color)
        draw.rounded_rectangle((block_x-28, 76, block_x+28, 132), radius=5, fill="#386eaa")
        output = io.BytesIO()
        image.save(output, format="PNG")
        model = ("蓝色方块是相对于图中另一个对象的左侧。", "蓝色方块以画面边缘为参照，在右侧。",
                 "紫色圆形在蓝色方块左侧。")[number - 1]
        content = output.getvalue()
        yield content, {
            "key": f"demo-{number}", "group": group, "title": f"证据 {number:02} · {shape}",
            "family": f"synthetic-reference-{number}", "image_file": f"evidence-{number}.png",
            "origin": "synthetic", "source": "SampleCraft 自制静态图", "license": "原创合成素材",
            "observation_kind": "synthetic_demo", "observed_output": model,
            "accepted_fact": ref, "fact_basis": "以观看者视角，比较两个图形主体在画面中的水平位置。",
        }


def demo(workspace):
    with workspace.write() as conn:
        row = conn.execute("SELECT id FROM iteration WHERE kind='demo' LIMIT 1").fetchone()
        if row:
            return row["id"]
        iteration_id = _create(conn, "商品图文一致性 · 练习批次", "demo")
        for content, record in demo_records():
            _add_item(workspace, conn, iteration_id, verify_image(content), record)
        return iteration_id


def example_bundle():
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        records = []
        for content, record in demo_records():
            records.append(record)
            archive.writestr(record["image_file"], content)
        archive.writestr("records.json", canonical(records))
    return output.getvalue()
