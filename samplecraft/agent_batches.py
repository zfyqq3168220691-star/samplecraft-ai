"""Durable, owner-scoped batches over the existing bounded role runtime.

Queued work is never replayed after a restart. A batch is a user selection, not
permission to browse all projects. The ordinary runtime rechecks every action.
"""
import json
import re
import threading
import time
import uuid
from contextlib import closing
from urllib.parse import parse_qs, urlsplit
from . import agents, identity, tasks
from .core import WorkflowError, now

MODES={
    'prelabel':('production','task','根据绑定规范和原图调查，生成首次标注的四字段草稿。已有内容保留，不能自动提交。'),
    'repair':('production','task','调查驳回意见、绑定规范、原图及关联图片，只对获准字段提出必要返修草稿；不能自动提交。'),
    'qa':('qa','task','调查适用规范、原图及四字段内容，证据明确时执行一审通过或驳回；疑点交人工，不执行二审。'),
    'evaluation':('model','task','先执行 evaluate_delivery 核验冻结清单和生产质量，再调查规范和必要图片，指出语义待核项；没有独立评测集和真实两组运行则不得声称模型效果已评测。'),
    'triage':('operations','issue','调查当前问题与规范，按证据决定去向；参考修订、事实未核实或组内证据不齐时交运营。'),
    'planning':('operations','issue','调查本批规范、问题和图片，提出可执行的生产计划，调用 propose_plan 保存建议；不批准范围或派工。'),
}
ACTIVE=set()
LOCK=threading.Lock()

def _check(conn,user,kind,key,role,mode):
    if kind=='issue':
        row=conn.execute('SELECT b.approved_at,x.iteration_id,g.disposition,i.evidence FROM iteration_item x JOIN iteration b ON b.id=x.iteration_id JOIN issue_group g ON g.iteration_id=x.iteration_id AND g.name=x.group_name JOIN issue i ON i.id=x.issue_id WHERE x.issue_id=?',(key,)).fetchone()
        if not row or row['approved_at']:raise WorkflowError('该批次生产范围已批准，不能重新分流或编制计划')
        if mode=='triage' and (json.loads(row['evidence']).get('observation_kind')=='annotation_input' or row['disposition'] in ('PRODUCE','CORRECT')):raise WorkflowError('本条不属于待核实问题')
        if mode=='planning':
            if not conn.execute("SELECT 1 FROM issue_group WHERE iteration_id=? AND disposition='PRODUCE'",(row['iteration_id'],)).fetchone():raise WorkflowError('当前没有待生产范围')
            if not conn.execute('SELECT 1 FROM batch_guideline WHERE iteration_id=?',(row['iteration_id'],)).fetchone():raise WorkflowError('请先绑定已发布规范')
    if kind=='task':
        t=tasks.lookup(conn,key)
        grant=tasks.allowed(conn,t,user['id'])
        if t['blocked']:raise WorkflowError('所选任务存在阻塞，请先协调')
        if mode in ('prelabel','repair'):
            if not grant['execute'] or t['kind']!='sample':identity.forbidden()
            if mode=='repair' and t['state']!='REWORK':raise WorkflowError('返修建议只能用于待返修任务')
            if mode=='prelabel' and t['state'] not in ('PENDING','ACCEPTED','IN_PROGRESS'):raise WorkflowError('预标注只能用于尚未提交的标注任务')
        elif mode=='qa':
            if not grant['review']:identity.forbidden()
            if t['state'] not in ('SUBMITTED','QA_REVIEW') or t['review_policy']!=2:raise WorkflowError('只能选择待一审任务；二审保留人工')
        elif mode=='evaluation':
            if not grant['execute'] or t['kind']!='evaluation':identity.forbidden()
            if t['state'] not in ('PENDING','ACCEPTED','IN_PROGRESS','COMPLETED'):raise WorkflowError('评测任务当前不可执行')

def _load(conn,user,key):
    row=conn.execute('SELECT * FROM agent_batch WHERE id=? AND owner=?',(key,user['id'])).fetchone()
    if not row:identity.forbidden()
    identity.require_role(conn,user['id'],row['project_id'],MODES[row['mode']][0])
    return dict(row)

def detail(workspace,conn,user,key):
    batch=_load(conn,user,key)
    with LOCK:active=key in ACTIVE
    rows=[]
    for row in conn.execute('SELECT * FROM agent_batch_item WHERE batch_id=? ORDER BY ordinal',(key,)):
        item=dict(row)
        if item['run_id']:
            run=agents.status(conn,user,item['run_id'])
            item.update(state=run['state'],run=run)
            if run['state']=='DONE' and (run.get('result') or {}).get('unresolved'):item['state']='WAITING_REVIEW'
            if run['state']=='DONE' and (run.get('result') or {}).get('requires_human_approval'):item['state']='PLAN_REVIEW'
        elif item['state']=='QUEUED' and not active and batch['state']=='RUNNING':item['state']='INTERRUPTED_UNKNOWN'
        rows.append(item)
    if batch['state']=='RUNNING' and not active:batch['state']='INTERRUPTED_UNKNOWN'
    return batch|{'items':rows}

def start(workspace,user,data):
    config=agents.settings();agents.provider(config)
    mode=data.get('mode');ids=data.get('resource_ids');project=data.get('project_id')
    if mode not in MODES or not isinstance(ids,list) or not 1<=len(ids)<=15 or any(not isinstance(x,str) for x in ids) or len(set(ids))!=len(ids):
        raise WorkflowError('请选择1至15条不同的工作记录')
    if data.get('confirm') is not True:raise WorkflowError('需要确认本批处理范围及执行权限')
    role,kind,_=MODES[mode];key=uuid.uuid4().hex
    with workspace.write() as conn:
        identity.require_role(conn,user['id'],project,role)
        checked=[]
        for resource in ids:
            actual,context,_=agents._context(workspace,conn,user,kind,resource,role)
            if actual!=project:identity.forbidden()
            _check(conn,user,kind,resource,role,mode)
            pending=conn.execute("SELECT b.id,i.run_id,i.state FROM agent_batch_item i JOIN agent_batch b ON b.id=i.batch_id WHERE b.owner=? AND i.resource_id=? AND b.state='RUNNING'",(user['id'],resource)).fetchall()
            conflict=any(r['id'] in ACTIVE or r['run_id'] in agents.ACTIVE for r in pending)
            if conflict:raise WorkflowError('所选记录已有批处理进行中')
            title=context.get('evidence',{}).get('title') or '交付质量核验'
            checked.append((resource,title))
        conn.execute('INSERT INTO agent_batch VALUES (?,?,?,?,?,?,?)',(key,user['id'],project,mode,'RUNNING',now(),now()))
        for ordinal,(resource,title) in enumerate(checked):
            conn.execute('INSERT INTO agent_batch_item VALUES (?,?,?,?,?,?,?,?)',(key,ordinal,kind,resource,title,'QUEUED',None,None))
        identity.audit(conn,user['id'],project,'agent.batch.start',key,{'mode':mode,'selected_count':len(ids)})
    with LOCK:ACTIVE.add(key)
    _launch(workspace,user,key)
    return {'id':key,'state':'RUNNING'}

def _launch(workspace,user,key):
    threading.Thread(target=_worker,args=(workspace,dict(user),key),daemon=True).start()

def _worker(workspace,user,key):
    try:
        with closing(workspace._connect()) as conn:
            batch=_load(conn,user,key);items=list(conn.execute('SELECT * FROM agent_batch_item WHERE batch_id=? ORDER BY ordinal',(key,)))
        role,kind,goal=MODES[batch['mode']]
        for item in items:
            with workspace.write() as conn:
                if _load(conn,user,key)['state']!='RUNNING':break
                _check(conn,user,kind,item['resource_id'],role,batch['mode'])
            try:
                run=agents.start(workspace,user,{'role':role,'resource_type':kind,'resource_id':item['resource_id'],'goal':goal,'delegate':batch['mode'] in ('qa','triage')})
                with workspace.write() as conn:conn.execute("UPDATE agent_batch_item SET state='RUNNING',run_id=? WHERE batch_id=? AND ordinal=?",(run['id'],key,item['ordinal']))
                while True:
                    with closing(workspace._connect()) as conn:
                        state=agents.status(conn,user,run['id'])['state'];cancelled=_load(conn,user,key)['state']=='CANCELLED'
                    if cancelled and state=='RUNNING':agents.command(workspace,user,run['id'],'cancel',{})
                    if state!='RUNNING' or cancelled:break
                    time.sleep(.25)
                with workspace.write() as conn:conn.execute('UPDATE agent_batch_item SET state=? WHERE batch_id=? AND ordinal=?',(state,key,item['ordinal']))
            except Exception as exc:
                with workspace.write() as conn:
                    conn.execute("UPDATE agent_batch_item SET state='FAILED_OR_UNKNOWN',error=? WHERE batch_id=? AND ordinal=?",(str(exc)[:350],key,item['ordinal']))
            # A configuration/contract/budget failure must not burn the rest of a batch.
            with closing(workspace._connect()) as conn:
                row=conn.execute('SELECT run_id,state,error FROM agent_batch_item WHERE batch_id=? AND ordinal=?',(key,item['ordinal'])).fetchone()
                r=agents.status(conn,user,row['run_id']) if row['run_id'] else {}
                stop=row['state']=='FAILED_OR_UNKNOWN' or (r.get('result') or {}).get('category') in ('MODEL_CONTRACT_ERROR','STRUCTURED_RESPONSE_FAILED')
            if stop:break
        with workspace.write() as conn:
            conn.execute("UPDATE agent_batch_item SET state='NOT_STARTED',error='本批已停止；未发出请求' WHERE batch_id=? AND state='QUEUED'",(key,))
            conn.execute("UPDATE agent_batch SET state=CASE WHEN state='CANCELLED' THEN state ELSE 'FINISHED' END,updated_at=? WHERE id=?",(now(),key))
    except Exception as exc:
        with workspace.write() as conn:
            conn.execute("UPDATE agent_batch SET state='FAILED_OR_UNKNOWN',updated_at=? WHERE id=?",(now(),key))
            conn.execute("UPDATE agent_batch_item SET state='NOT_STARTED',error=? WHERE batch_id=? AND state='QUEUED'",(str(exc)[:350],key))
    finally:
        with LOCK:ACTIVE.discard(key)

def get(workspace,conn,user,path,address):
    if path=='/api/agent-tasks':
        q=parse_qs(urlsplit(address).query);project=q.get('project_id',[''])[0]
        identity.require_role(conn,user['id'],project,'operations','production','qa','model')
        bucket=q.get('bucket',['waiting'])[0];text=q.get('q',[''])[0].strip().lower()
        if bucket not in ('waiting','running','completed','exception','all'):raise WorkflowError('任务分类无效')
        try:page=max(1,int(q.get('page',['1'])[0]));size=max(1,min(50,int(q.get('size',['10'])[0])))
        except ValueError:raise WorkflowError('分页参数无效')
        counts=dict.fromkeys(('waiting','running','completed','exception'),0);items=[]
        for row in conn.execute('SELECT id FROM agent_run WHERE owner=? AND project_id=? ORDER BY updated_at DESC,id',(user['id'],project)):
            try:run=agents._load(conn,user['id'],row[0])
            except identity.AccessError:continue
            state=run['state'];result=run['result'] or {}
            if state=='RUNNING' and run['id'] not in agents.ACTIVE:state='INTERRUPTED_UNKNOWN'
            if state=='DONE' and result.get('requires_human_approval'):state='PLAN_REVIEW'
            elif state=='DONE' and result.get('unresolved'):state='WAITING_REVIEW'
            group='waiting' if state in ('WAITING_HUMAN','AWAITING_ADOPTION','PLAN_REVIEW','WAITING_REVIEW') else 'running' if state=='RUNNING' else 'exception' if state in ('FAILED_OR_UNKNOWN','INTERRUPTED_UNKNOWN') else 'completed'
            linked=conn.execute('SELECT i.title,b.mode FROM agent_batch_item i JOIN agent_batch b ON b.id=i.batch_id WHERE i.run_id=? AND b.owner=? LIMIT 1',(run['id'],user['id'])).fetchone()
            batch=conn.execute('SELECT b.title FROM iteration b JOIN iteration_item x ON x.iteration_id=b.id WHERE x.issue_id=?',(run['resource_id'],)).fetchone() if run['resource_type']=='issue' else conn.execute('SELECT b.title FROM iteration b JOIN collab_task t ON t.iteration_id=b.id WHERE t.id=?',(run['resource_id'],)).fetchone()
            evidence=conn.execute('SELECT evidence FROM issue WHERE id=?',(run['resource_id'],)).fetchone() if run['resource_type']=='issue' else None
            task_source=conn.execute('SELECT i.evidence FROM issue i JOIN collab_task t ON t.issue_id=i.id WHERE t.id=?',(run['resource_id'],)).fetchone() if run['resource_type']=='task' else None
            title=linked['title'] if linked else json.loads(evidence[0]).get('title','问题核实') if evidence else json.loads(task_source[0]).get('title','岗位调查') if task_source else '交付资料核验'
            item={'id':run['id'],'run_id':run['id'],'title':title,'batch':batch[0] if batch else '关联交付','state':state,'bucket':group,'mode':linked['mode'] if linked else None,'role':run['role'],'resource_type':run['resource_type'],'resource_id':run['resource_id'],'updated_at':run['updated_at'],'question':result.get('question') or result.get('reason') or result.get('summary') or result.get('error') or '', 'next_actions':result.get('next_actions',[])}
            item['replay_only']=run['policy'].get('replay_only') is True
            counts[group]+=1
            if (bucket=='all' or bucket==group) and (not text or text in (title+' '+item['batch']+' '+item['question']).lower()):items.append(item)
        total=len(items);page=min(page,max(1,(total+size-1)//size))
        return {'rows':items[(page-1)*size:page*size],'counts':counts,'total':total,'page':page,'size':size}
    if path=='/api/agent-batches/candidates':
        q=parse_qs(urlsplit(address).query);mode=q.get('mode',[''])[0];project=q.get('project_id',[''])[0]
        if mode not in MODES:raise WorkflowError('处理类型无效')
        role,kind,_=MODES[mode];identity.require_role(conn,user['id'],project,role)
        if kind=='task':keys=[r[0] for r in conn.execute('SELECT id FROM collab_task WHERE project_id=? ORDER BY created_at DESC',(project,))]
        else:keys=[r[0] for r in conn.execute('SELECT x.issue_id FROM iteration_item x JOIN project_iteration p ON p.iteration_id=x.iteration_id WHERE p.project_id=? ORDER BY x.issue_id',(project,))]
        rows=[];seen=set()
        for key in keys:
            try:
                _check(conn,user,kind,key,role,mode)
                actual,ctx,_=agents._context(workspace,conn,user,kind,key,role)
                if actual!=project:continue
            except (WorkflowError,identity.AccessError):continue
            batch=ctx['batch_id']
            if mode=='planning' and batch in seen:continue
            pending=conn.execute("SELECT id FROM agent_run WHERE resource_id=? AND owner=? AND state='RUNNING'",(key,user['id'])).fetchall()
            if any(r[0] in agents.ACTIVE for r in pending):continue
            seen.add(batch)
            title=ctx.get('evidence',{}).get('title') or '交付质量核验'
            b=conn.execute('SELECT title FROM iteration WHERE id=?',(batch,)).fetchone()[0]
            if mode=='planning':title=b
            rows.append({'id':key,'title':title,'batch':b,'batch_id':batch,'state':ctx.get('task',{}).get('state') or ('待编制计划' if mode=='planning' else '待核实'),'resource_type':kind})
        text=q.get('q',[''])[0].strip().lower()
        if text:rows=[r for r in rows if text in (r['title']+' '+r['batch']).lower()]
        return {'items':rows,'total':len(rows),'mode':mode}
    if path=='/api/agent-batches':
        project=parse_qs(urlsplit(address).query).get('project_id',[''])[0]
        rows=conn.execute('SELECT id FROM agent_batch WHERE owner=? AND project_id=? ORDER BY created_at DESC LIMIT 20',(user['id'],project))
        return [detail(workspace,conn,user,row[0]) for row in rows]
    match=re.fullmatch('/api/agent-batches/([a-f0-9]{32})',path)
    if match:return detail(workspace,conn,user,match[1])
    return None

def post(workspace,user,path,data):
    if path=='/api/agent-batches/start':return start(workspace,user,data)
    match=re.fullmatch('/api/agent-batches/([a-f0-9]{32})/cancel',path)
    if match:
        with workspace.write() as conn:
            _load(conn,user,match[1]);conn.execute("UPDATE agent_batch SET state='CANCELLED',updated_at=? WHERE id=?",(now(),match[1]))
            conn.execute("UPDATE agent_batch_item SET state='CANCELLED',error='已取消，未发出请求' WHERE batch_id=? AND state='QUEUED'",(match[1],))
            runs=[r[0] for r in conn.execute("SELECT i.run_id FROM agent_batch_item i JOIN agent_run r ON r.id=i.run_id WHERE i.batch_id=? AND r.state='RUNNING'",(match[1],))]
        for key in runs:agents.command(workspace,user,key,'cancel',{})
        return {'state':'CANCELLED'}
    raise WorkflowError('未知批处理操作')
