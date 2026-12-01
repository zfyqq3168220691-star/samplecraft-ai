"""Current-identity resource policy shared by HTTP, knowledge and future AI tools.

No administrator bypass. Decisions are recomputed, never cached with content.
"""
import json
import re
from dataclasses import dataclass, asdict
from . import identity
from .core import now

KINDS={'document','task','issue','sample','batch','delivery','evaluation','conversation','draft','project','account'}
ACTIONS={'discover','read','summarize','export','create_draft','execute','approve','publish','manage'}

@dataclass(frozen=True)
class Decision:
    allowed: bool
    reason: str
    project_id: str | None = None
    scope: str = 'none'


def decide(conn, actor, kind, key, action):
    active=conn.execute('SELECT admin FROM account WHERE id=? AND enabled=1',(actor,)).fetchone()
    no=Decision(False,'not_authorized')
    if not active or kind not in KINDS or action not in ACTIONS: return no
    if kind=='account':
        ok=key==actor or (action=='manage' and bool(active['admin']))
        return Decision(ok,'self_or_platform' if ok else 'not_authorized',scope='profile' if ok else 'none')
    if kind in ('conversation','document'):
        table='ai_conversation' if kind=='conversation' else 'knowledge_document'
        row=conn.execute(f'SELECT * FROM {table} WHERE id=?',(key,)).fetchone()
        if not row: return no
        project=row['project_id']; roles=identity.roles(conn,actor,project) if project else set()
        member=bool(roles) or identity.is_manager(conn,actor,project)
        if project and not member: return Decision(False,'membership_revoked',project)
        if kind=='document' and row['classification']=='holdout_gold': return Decision(False,'offline_gold_only',project)
        own=row['owner']==actor
        if action in ('manage','create_draft','execute','approve','publish'):
            # Knowledge publication is explicit and separate from personal draft creation.
            ok=own if action in ('manage','create_draft','execute') else bool(kind=='document' and row['status']=='submitted' and row['access_scope']!='private' and project and 'operations' in roles)
        elif own: ok=True
        elif kind=='document' and row['status']=='submitted' and 'operations' in roles: ok=row['access_scope']!='private'
        elif kind=='document' and row['status']!='approved': ok=False
        elif row['access_scope']=='platform': ok=kind=='document' and row['status']=='approved'
        elif row['access_scope']=='project': ok=member
        elif kind=='document' and row['access_scope']=='roles': ok=bool(roles & set(json.loads(row['allowed_roles'])))
        elif kind=='document' and row['access_scope']=='task':
            ok=bool(row['task_id'] and decide(conn,actor,'task',row['task_id'],'read').allowed)
        else: ok=False
        return Decision(ok,'resource_scope' if ok else 'not_authorized',project,'content' if ok else 'none')
    if kind=='draft':
        row=conn.execute('SELECT owner,task_id FROM private_draft WHERE task_id=? AND owner=?',(key,actor)).fetchone()
        if not row: return no
        task=decide(conn,actor,'task',row['task_id'],'create_draft')
        return Decision(task.allowed,task.reason,task.project_id,'own_draft' if task.allowed else 'none')
    if kind=='project':
        project=key
        if not conn.execute('SELECT 1 FROM project WHERE id=?',(key,)).fetchone(): return no
        roles=identity.roles(conn,actor,key)
        ok=identity.is_manager(conn,actor,key) if action=='manage' else bool(roles) if action in ('execute','create_draft','publish','approve') else bool(roles) or identity.is_manager(conn,actor,key)
        return Decision(ok,'project_scope' if ok else 'not_authorized',project,'metadata' if ok else 'none')
    task=None; project=None
    if kind=='task':
        task=conn.execute('SELECT * FROM collab_task WHERE id=?',(key,)).fetchone()
        if task: project=task['project_id']
    elif kind in ('issue','sample'):
        row=conn.execute('SELECT project_id FROM project_issue WHERE issue_id=? UNION '
            'SELECT p.project_id FROM project_iteration p JOIN iteration_item i ON i.iteration_id=p.iteration_id WHERE i.issue_id=?',(key,key)).fetchone()
        if row: project=row[0]
        task=conn.execute('SELECT * FROM collab_task WHERE issue_id=?',(key,)).fetchone()
    elif kind=='batch':
        row=conn.execute('SELECT project_id FROM project_iteration WHERE iteration_id=?',(key,)).fetchone()
        if row: project=row[0]
    elif kind in ('delivery','evaluation'):
        column='delivery_id' if kind=='delivery' else 'id'
        if kind=='evaluation':
            r=conn.execute('SELECT project_id,task_id FROM batch_evaluation WHERE id=?',(key,)).fetchone()
            if r: project=r['project_id']; task=conn.execute('SELECT * FROM collab_task WHERE id=?',(r['task_id'],)).fetchone()
        else:
            r=conn.execute('SELECT p.project_id FROM batch_delivery d JOIN project_iteration p ON p.iteration_id=d.iteration_id WHERE d.id=?',(key,)).fetchone()
            if r: project=r[0]
            task=conn.execute('SELECT * FROM collab_task WHERE delivery_id=?',(key,)).fetchone()
    if not project: return no
    roles=identity.roles(conn,actor,project)
    ops='operations' in roles
    execute=bool(task and task['assignee']==actor and task['role'] in roles)
    review=bool(task and task['reviewer']==actor and 'qa' in roles and actor not in (task['assignee'],task['producer']))
    if action in ('read','discover','summarize','export'):
        ok=ops or bool(task and (execute or review))
        if kind=='batch': ok=ops
    elif action=='manage': ok=ops and kind=='task'
    elif action=='approve': ok=review if kind in ('task','sample') else ops
    elif action=='publish': ok=ops
    elif action=='create_draft': ok=execute or (ops and kind in ('issue','batch'))
    else: ok=execute if kind=='task' else ops
    return Decision(ok,'business_relation' if ok else 'not_authorized',project,'blind_review' if review and not ops and not execute else 'business' if ok else 'none')


def require(conn,actor,kind,key,action):
    result=decide(conn,actor,kind,key,action)
    if not result.allowed:
        error=identity.AccessError(403,'无权访问此资源或执行此操作')
        error.reason_category=result.reason
        raise error
    return result


def redact_task(task, actor, decision):
    if decision.scope!='blind_review': return task
    result=dict(task)
    for key in ('assignee','producer','created_by','assignee_name'):
        result[key]='盲审已隐藏' if key=='assignee_name' else None
    history=[]
    for event in result.get('history',[]):
        event=dict(event)
        if event.get('actor_id')!=actor: event['actor_id']=None; event['username']='盲审已隐藏'
        detail=json.loads(event.get('detail') or '{}')
        detail.pop('assignee',None); event['detail']=json.dumps(detail,ensure_ascii=False)
        history.append(event)
    if 'history' in result: result['history']=history
    return result


def preflight(conn,actor,path,method):
    """Mandatory resource gate before legacy handlers and their state checks."""
    match=re.fullmatch(r'/api/(tasks|issues|iterations|documents|conversations)/([a-f0-9]{32})(?:/(.*))?',path)
    if not match: return
    family,key,suffix=match.groups(); kind={'tasks':'task','issues':'issue','iterations':'batch','documents':'document','conversations':'conversation'}[family]
    action='read' if method=='GET' else 'execute'
    if suffix=='zip': action='export'
    if method=='POST' and suffix in ('publish','approve'): action='publish' if suffix=='publish' else 'approve'
    if family=='tasks' and method=='POST':
        action='approve' if suffix in ('begin-review','review','complete') else 'manage' if suffix in ('block','unblock','reassign') else 'create_draft' if suffix=='draft' else 'execute'
        if suffix and suffix.startswith('evaluation/'):
            # Independent operations source verification is a business permission.
            action='read' if suffix=='evaluation/review' else 'execute'
    if family in ('documents','conversations') and method=='POST': action='approve' if family=='documents' and suffix=='publish' else 'manage'
    if family=='documents' and method=='POST' and suffix=='suggest-revision': action='read'
    if family=='tasks' and suffix=='draft' and method=='GET': action='create_draft'
    # A batch export is checked against its assigned delivery in the handler.
    if family=='iterations' and suffix=='zip': return None
    return require(conn,actor,kind,key,action)
