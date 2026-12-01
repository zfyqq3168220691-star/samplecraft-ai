"""Transactional task states linked to existing production and batch objects."""

import json
import uuid

from . import batches, identity
from .core import WorkflowError, canonical, now, require_text


def project_for_iteration(conn, iteration):
    row = conn.execute("SELECT project_id FROM project_iteration WHERE iteration_id=?", (iteration,)).fetchone()
    if not row:
        identity.forbidden()
    return row[0]


def _worker(conn, project, user, role):
    if role not in identity.roles(conn, user, project):
        raise WorkflowError("执行人须拥有该项目的对应岗位")


def _event(conn, task, actor, action, before, after, detail=None):
    conn.execute("""INSERT INTO task_event(task_id,actor_id,action,from_state,to_state,detail,created_at)
        VALUES (?,?,?,?,?,?,?)""", (task["id"], actor, action, before, after, canonical(detail or {}), now()))
    identity.audit(conn, actor, task["project_id"], "task." + action, task["id"], {"state": after})


def assign(conn, actor, iteration, data):
    project = project_for_iteration(conn, iteration)
    identity.require_role(conn, actor, project, "operations")
    kind = data.get("kind")
    assignee = require_text(data, "assignee")
    priority = data.get("priority", "normal")
    if priority not in ("normal", "high") or kind not in ("sample", "evaluation"):
        raise WorkflowError("任务类型或优先级无效")
    role = "production" if kind == "sample" else "model"
    _worker(conn, project, assignee, role)
    issue = delivery = reviewer = None
    if kind == "sample":
        issue = require_text(data, "issue_id")
        linked = conn.execute("""SELECT i.state FROM issue i JOIN iteration_item x ON x.issue_id=i.id
            WHERE i.id=? AND x.iteration_id=?""", (issue, iteration)).fetchone()
        if not linked or linked["state"] != "APPROVED":
            raise WorkflowError("只能派发该批次已批准的样本")
        reviewer = require_text(data, "reviewer")
        _worker(conn, project, reviewer, "qa")
        if reviewer == assignee:
            raise WorkflowError("制作人与独立质检人必须不同")
    else:
        row = conn.execute("SELECT id FROM batch_delivery WHERE iteration_id=?", (iteration,)).fetchone()
        if not row:
            raise WorkflowError("批次发布后才能移交评价")
        delivery = row[0]
    existing = conn.execute("SELECT id FROM collab_task WHERE issue_id=? OR delivery_id=?", (issue, delivery)).fetchone()
    if existing:
        raise WorkflowError("任务已存在，请在原任务内调整")
    due = data.get("due_at") or None
    if due is not None and (not isinstance(due, str) or len(due) > 40):
        raise WorkflowError("截止时间格式无效")
    notes = data.get("notes", "")
    if not isinstance(notes, str):
        raise WorkflowError("交接说明必须为文本")
    key = uuid.uuid4().hex
    conn.execute("""INSERT INTO collab_task(id,project_id,iteration_id,issue_id,delivery_id,kind,created_by,
        assignee,role,reviewer,state,priority,due_at,notes,created_at)
        VALUES (?,?,?,?,?,?,?,?,?,?, 'PENDING',?,?,?,?)""",
        (key, project, iteration, issue, delivery, kind, actor, assignee, role, reviewer, priority, due, notes, now()))
    policy=data.get('review_policy',2) if kind=='sample' else 1
    if type(policy) is not int or policy not in (1,2):raise WorkflowError('审核流程无效')
    conn.execute('UPDATE collab_task SET review_policy=? WHERE id=?',(policy,key))
    _event(conn, {"id": key, "project_id": project}, actor, "assign", None, "PENDING", {"assignee": assignee})
    return key


def lookup(conn, key):
    row = conn.execute("SELECT * FROM collab_task WHERE id=?", (key,)).fetchone()
    if not row:
        identity.forbidden()
    return dict(row)


def allowed(conn, task, actor):
    from .access import decide
    return {name:decide(conn,actor,'task',task['id'],action).allowed
            for name,action in [('manage','manage'),('execute','execute'),('review','approve')]}


def available(conn, actor, project):
    identity.require_role(conn, actor, project, *identity.ROLES)
    sql = """SELECT t.*, i.title AS iteration_title, COALESCE(u.username,'') AS assignee_name,
        s.evidence AS _source_evidence,
        COALESCE((SELECT MAX(version) FROM sample_version v WHERE v.issue_id=t.issue_id),0) AS version,
        EXISTS(SELECT 1 FROM task_event e WHERE e.task_id=t.id AND e.to_state='REWORK') AS has_rework,
        COALESCE((SELECT MAX(created_at) FROM task_event e WHERE e.task_id=t.id),t.created_at) AS updated_at
        FROM collab_task t JOIN iteration i ON i.id=t.iteration_id JOIN account u ON u.id=t.assignee
        LEFT JOIN issue s ON s.id=t.issue_id
        WHERE t.project_id=? ORDER BY CASE t.priority WHEN 'high' THEN 0 ELSE 1 END,t.created_at"""
    rows = []
    for row in conn.execute(sql, (project,)):
        task = dict(row)
        evidence = task.pop('_source_evidence')
        grants = allowed(conn, task, actor)
        if any(grants.values()):
            task['task_title'] = (json.loads(evidence)['title'] if evidence else '批次效果评价')
            task['display_fact'] = json.loads(evidence).get('accepted_fact','') if evidence else ''
            from .access import decide, redact_task
            rows.append(redact_task(task | {"grants": grants},actor,decide(conn,actor,'task',task['id'],'read')))
    return rows


def _transition(conn, task, actor, action, target, columns=None, detail=None):
    columns = (columns or {}) | {"state": target}
    conn.execute("UPDATE collab_task SET " + ",".join(f"{column}=?" for column in columns) + " WHERE id=?",
                 (*columns.values(), task["id"]))
    _event(conn, task, actor, action, task["state"], target, detail)
    return target


def action(workspace, conn, user, key, name, data):
    task = lookup(conn, key)
    actor = user["id"]
    grants = allowed(conn, task, actor)
    role = {"accept": "execute", "decline": "execute", "start": "execute", "submit": "execute",
            "begin-review": "review", "review": "review", "complete": "review",
            "reassign": "manage", "block": "manage", "unblock": "manage", "report-blocker":"execute"}.get(name)
    if not role or not grants[role]:
        identity.forbidden()
    state = task["state"]
    if task['kind']=='evaluation' and name=='decline':
        raise WorkflowError('已分派的评测任务请直接开始；材料或资源缺失请报告阻碍')
    if task["blocked"] and name not in ("unblock",):
        raise WorkflowError("任务已阻塞，请先解除")
    if name=='report-blocker' and state not in ('COMPLETED','DECLINED'):
        reason=require_text(data,'reason')
        return _transition(conn,task,actor,name,state,{'blocked':reason},{'reason':reason,'needs_operations_coordination':True})
    if name == "block" and state not in ("COMPLETED", "DECLINED"):
        reason = require_text(data, "reason")
        return _transition(conn, task, actor, name, state, {"blocked": reason}, {"reason": reason})
    if name == "unblock" and task["blocked"]:
        reason = require_text(data, "reason")
        return _transition(conn, task, actor, name, state, {"blocked": None}, {"reason": reason})
    if name == "reassign" and state in ("PENDING", "ACCEPTED", "IN_PROGRESS", "DECLINED") and not task["submitted_at"]:
        assignee = require_text(data, "assignee")
        reviewer = data.get("reviewer", task["reviewer"])
        _worker(conn, task["project_id"], assignee, task["role"])
        if task["kind"] == "sample":
            _worker(conn, task["project_id"], reviewer, "qa")
            if assignee == reviewer:
                raise WorkflowError("制作人和质检人必须不同")
        else:
            reviewer = None
        reason = require_text(data, "reason")
        return _transition(conn, task, actor, name, "PENDING",
                           {"assignee": assignee, "reviewer": reviewer, "accepted_at": None}, {"reason": reason})
    if name == "accept" and state == "PENDING":
        return _transition(conn, task, actor, name, "ACCEPTED", {"accepted_at": now()})
    if name == "decline" and state == "PENDING":
        return _transition(conn, task, actor, name, "DECLINED", detail={"reason": require_text(data, "reason")})
    if name == "start" and (state in ("ACCEPTED", "REWORK") or state=='PENDING' and (task['review_policy']==2 or task['kind']=='evaluation')):
        return _transition(conn, task, actor, name, "IN_PROGRESS")
    if task["kind"] == "sample":
        issue = task["issue_id"]
        if name == "submit" and state in ('IN_PROGRESS','REWORK','PENDING','ACCEPTED'):
            if state=='PENDING' and task['review_policy']!=2:raise WorkflowError('旧任务请先开始处理')
            payload = data.get("payload")
            if not isinstance(payload, dict):
                raise WorkflowError("请填写样本字段")
            if workspace._latest(conn, issue):
                workspace.revise(issue, data.get("base_version"), payload)
            else:
                workspace.submit(issue, payload)
            conn.execute('DELETE FROM private_draft WHERE task_id=? AND owner=?',(key,actor))
            return _transition(conn, task, actor, name, "SUBMITTED", {"producer": actor, "submitted_at": now()})
        if name == "begin-review" and state == "SUBMITTED":
            return _transition(conn, task, actor, name, "QA_REVIEW")
        if name == "review" and (state == "QA_REVIEW" or state=='APPROVED' and task['review_policy']==2):
            version, decision, fields = data.get("version"), data.get("decision"), data.get("fields", [])
            if type(version) is not int or not isinstance(fields, list) or not all(isinstance(key, str) for key in fields):
                raise WorkflowError("审核版本或允许字段有误")
            reason = require_text(data, "reason")
            if task['review_policy']==2:
                stage=1 if state=='QA_REVIEW' else 2
                if data.get('stage',1)!=stage:raise WorkflowError('审核阶段已变化，请刷新后按当前阶段提交')
                current=workspace._latest(conn,issue)
                if not current or version!=current['version']:raise WorkflowError('只能审核当前提交版本')
                if decision not in ('APPROVE','REWORK'):raise WorkflowError('审核决定无效')
                if stage==2 and not conn.execute("SELECT 1 FROM task_review_stage WHERE task_id=? AND version=? AND stage=1 AND decision='APPROVE'",(key,version)).fetchone():
                    raise WorkflowError('当前版本必须先通过一审')
                if decision=='APPROVE' and fields:raise WorkflowError('通过时不能填写返修字段')
                if decision=='REWORK':workspace.review(issue,version,decision,user['username'],reason,fields)
                elif stage==2:workspace.review(issue,version,decision,user['username'],reason,[])
                conn.execute('INSERT INTO task_review_stage VALUES (?,?,?,?,?,?,?,?)',
                    (key,version,stage,actor,decision,reason,canonical(fields),now()))
                target='REWORK' if decision=='REWORK' else 'APPROVED' if stage==1 else 'COMPLETED'
                return _transition(conn,task,actor,'review-stage-'+str(stage),target,
                    {'completed_at':now()} if target=='COMPLETED' else {},{'version':version,'stage':stage,'reason':reason,'fields':fields})
            workspace.review(issue, version, decision, user["username"], reason, fields)
            return _transition(conn, task, actor, name, "APPROVED" if decision == "APPROVE" else "REWORK",
                               detail={"version": version, "reason": reason, "fields": fields})
        if name == "complete" and state == "APPROVED" and task['review_policy']==1:
            return _transition(conn, task, actor, name, "COMPLETED", {"completed_at": now()})
    raise WorkflowError(f"不能在 {state} 执行此操作")


def require_publishable(conn, iteration):
    groups, items = batches._groups(conn, iteration), batches._items(conn, iteration)
    production = {row["name"] for row in groups if row["disposition"] == "PRODUCE"}
    corrections = {row["name"] for row in groups if row["disposition"] == "CORRECT"}
    if any(item["group_name"] in corrections and not item["corrected_fact"] for item in items):
        raise WorkflowError("先完成批次内参考答案更正，再发布")
    for item in (item for item in items if item["group_name"] in production):
        row = conn.execute("SELECT id,state,blocked,review_policy FROM collab_task WHERE issue_id=?", (item["issue_id"],)).fetchone()
        if not row or row["state"] != "COMPLETED" or row["blocked"]:
            raise WorkflowError("生产任务尚未完成独立质检，不能发布")
        if row['review_policy']==2:
            count=conn.execute("SELECT COUNT(*) FROM task_review_stage WHERE task_id=? AND version=? AND decision='APPROVE'",(row['id'],item['version'])).fetchone()[0]
            if count!=2:raise WorkflowError('当前版本尚未完成两级审核')
