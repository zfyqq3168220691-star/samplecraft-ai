"""Read-only, project-scoped summary pages; full payloads are loaded on demand."""
import json
import hashlib
from . import access,identity,tasks
from .core import WorkflowError


def bounds(params,total):
    try:
        size=int(params.get('size','10')); page=int(params.get('page','1'))
    except (TypeError,ValueError):
        raise WorkflowError('分页参数无效')
    if size not in (10,20,50) or page<1:
        raise WorkflowError('每页应为10、20或50条，页码从1开始')
    pages=max(1,(total+size-1)//size); page=min(page,pages)
    return {'page':page,'size':size,'pages':pages,'total':total}


def project_page(conn,actor,project,kind,params):
    if kind=='assets':
        identity.require_role(conn,actor,project,'operations')
        source='''FROM issue s LEFT JOIN iteration_item x ON x.issue_id=s.id
            LEFT JOIN project_iteration p ON p.iteration_id=x.iteration_id
            LEFT JOIN project_issue pi ON pi.issue_id=s.id
            LEFT JOIN iteration b ON b.id=x.iteration_id
            LEFT JOIN collab_task t ON t.issue_id=s.id
            LEFT JOIN batch_delivery d ON d.iteration_id=b.id'''
        where='(p.project_id=? OR pi.project_id=?)'; args=[project,project]
        title="json_extract(s.evidence,'$.title')"
        fields=f'''s.id,{title} AS title,s.created_at,b.id AS batch_id,b.title AS batch,
            json_extract(s.evidence,'$.source') AS source,json_extract(s.evidence,'$.license') AS license,
            json_extract(s.evidence,'$.observation_kind') AS observation_kind,
            json_extract(s.evidence,'$.accepted_fact') AS display_fact,
            t.id AS task_id,t.state,t.blocked,t.review_policy,
            (SELECT username FROM account WHERE id=t.assignee) AS assignee_name,
            (SELECT username FROM account WHERE id=t.reviewer) AS reviewer_name,
            COALESCE((SELECT MAX(version) FROM sample_version v WHERE v.issue_id=s.id),0) AS version,
            CASE WHEN EXISTS(SELECT 1 FROM json_each(d.manifest,'$.members') m
                WHERE json_extract(m.value,'$.issue_id')=s.id) THEN d.id ELSE NULL END AS delivery_id'''
        key='s.id'; date='s.created_at'
    elif kind=='deliveries':
        identity.require_role(conn,actor,project,'operations','model')
        source='''FROM batch_delivery d JOIN project_iteration p ON p.iteration_id=d.iteration_id
            JOIN iteration b ON b.id=d.iteration_id LEFT JOIN collab_task t ON t.delivery_id=d.id'''
        where='p.project_id=?'; args=[project]
        if 'operations' not in identity.roles(conn,actor,project):
            # A model role by itself does not grant access to every delivery in the project.
            where+=' AND t.assignee=?'; args.append(actor)
        title='b.title'; key='d.id'; date="json_extract(d.manifest,'$.created_at')"
        fields=f'''d.id,b.title,d.iteration_id AS batch_id,t.id AS task_id,{date} AS created_at,
            json_array_length(d.manifest,'$.members') AS members'''
    else:
        raise WorkflowError('未知资料类型')
    batch_options=[]
    if kind=='assets':
        batch_options=[dict(r) for r in conn.execute('''SELECT b.id,b.title,COUNT(s.id) AS count
            FROM iteration b JOIN project_iteration p ON p.iteration_id=b.id
            LEFT JOIN iteration_item x ON x.iteration_id=b.id LEFT JOIN issue s ON s.id=x.issue_id
            WHERE p.project_id=? GROUP BY b.id ORDER BY b.created_at DESC''',(project,))]
        chosen=params.get('batch','')
        if chosen:
            if chosen not in {b['id'] for b in batch_options}:raise WorkflowError('批次不属于当前项目')
            where+=' AND b.id=?';args.append(chosen)
    query=params.get('q','').strip()
    if len(query)>200: raise WorkflowError('搜索内容过长')
    if query:
        where+=f' AND (instr(lower({title}),lower(?))>0 OR instr({key},lower(?))>0)'
        args.extend([query,query])
    total=conn.execute(f'SELECT COUNT(*) {source} WHERE {where}',args).fetchone()[0]
    page=bounds(params,total)
    rows=[dict(row) for row in conn.execute(f'SELECT {fields} {source} WHERE {where} ORDER BY {date} DESC,{key} LIMIT ? OFFSET ?',
        (*args,page['size'],(page['page']-1)*page['size']))]
    return page | {'rows':rows,'kind':kind,'batches':batch_options}


def versions(conn,actor,issue,params):
    access.require(conn,actor,'issue',issue,'read')
    total=conn.execute('SELECT COUNT(*) FROM sample_version WHERE issue_id=?',(issue,)).fetchone()[0]
    page=bounds(params,total)
    rows=[]
    for row in conn.execute('''SELECT v.version,v.payload,v.created_at,r.decision,r.reason,r.fields
        FROM sample_version v LEFT JOIN review r ON r.issue_id=v.issue_id AND r.version=v.version
        WHERE v.issue_id=? ORDER BY v.version DESC LIMIT ? OFFSET ?''',
        (issue,page['size'],(page['page']-1)*page['size'])):
        current=json.loads(row['payload'])
        previous=conn.execute('SELECT payload FROM sample_version WHERE issue_id=? AND version=?',(issue,row['version']-1)).fetchone()
        previous=json.loads(previous[0]) if previous else {}
        rows.append({'version':row['version'],'created_at':row['created_at'],'decision':row['decision'],
            'changed_fields':[field for field in current if current[field]!=previous.get(field)],
            'reason':row['reason'],'allowed_fields':json.loads(row['fields']) if row['fields'] else []})
    return page | {'rows':rows}


def compare(conn,actor,issue,params):
    access.require(conn,actor,'issue',issue,'read')
    try: left,right=int(params['from']),int(params['to'])
    except (KeyError,ValueError,TypeError): raise WorkflowError('请选择两个有效版本')
    if left<1 or right<1 or left==right: raise WorkflowError('请选择两个不同的历史版本')
    payloads=[]
    for version in (left,right):
        row=conn.execute('SELECT payload FROM sample_version WHERE issue_id=? AND version=?',(issue,version)).fetchone()
        if not row: raise WorkflowError('样本版本不存在')
        payloads.append(json.loads(row[0]))
    a,b=payloads
    return {'from':left,'to':right,'fields':[{'field':key,'before':a.get(key,''),'after':b.get(key,''),
        'changed':a.get(key)!=b.get(key)} for key in sorted(a.keys() | b.keys())]}


def release_page(conn,actor,project,key,params):
    identity.require_role(conn,actor,project,'operations','model')
    row=conn.execute('''SELECT d.*,b.title FROM batch_delivery d JOIN project_iteration p ON p.iteration_id=d.iteration_id
        JOIN iteration b ON b.id=d.iteration_id WHERE p.project_id=? AND d.id=?''',(project,key)).fetchone()
    if not row: identity.forbidden()
    if 'operations' not in identity.roles(conn,actor,project):
        task=conn.execute('SELECT id FROM collab_task WHERE delivery_id=? AND assignee=?',(key,actor)).fetchone()
        if not task: identity.forbidden()
        access.require(conn,actor,'task',task[0],'read')
    total=conn.execute("SELECT json_array_length(?,'$.members')",(row['manifest'],)).fetchone()[0]
    page=bounds(params,total)
    members=[dict(item) for item in conn.execute('''SELECT json_extract(value,'$.issue_id') AS issue_id,
        json_extract(value,'$.source.title') AS title,json_extract(value,'$.version') AS version,
        json_extract(value,'$.asset_sha256') AS sha256 FROM json_each(?,'$.members') LIMIT ? OFFSET ?''',
        (row['manifest'],page['size'],(page['page']-1)*page['size']))]
    return page | {'rows':members,'id':key,'title':row['title'],'batch_id':row['iteration_id'],
        'sha256':hashlib.sha256(row['manifest'].encode()).hexdigest()}


def guidelines(conn,actor,project):
    identity.require_role(conn,actor,project,*identity.ROLES)
    allowed=None if 'operations' in identity.roles(conn,actor,project) else {
        task['iteration_id'] for task in tasks.available(conn,actor,project)}
    result=[]
    for row in conn.execute('''SELECT b.id,b.title,b.plan,b.approved_at FROM iteration b
        JOIN project_iteration p ON p.iteration_id=b.id WHERE p.project_id=? AND b.plan IS NOT NULL ORDER BY b.created_at DESC''',(project,)):
        if allowed is None or row['id'] in allowed:
            result.append({'id':row['id'],'title':row['title'],'approved_at':row['approved_at'],'plan':json.loads(row['plan'])})
    return result
