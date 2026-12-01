"""Reproducible, isolated release showcase. No inference or historical data changes."""
import base64
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import uuid
from . import batches, identity, tasks, workbench, resources, agents
from .core import canonical, digest, now, verify_image, WorkflowError
from .store import CollaborativeWorkspace, backup

ROOT = Path(__file__).resolve().parents[1]
MARKER = 'release-showcase-v1'
BATCHES = [
 ('图文差异核查 · 场景属性复核',0,'triage'),
 ('空间关系补充 · 对照生产计划',1,'planning'),
 ('生活场景描述 · 首轮制作',0,'annotation'),
 ('空间关系对照 · 定向返修',1,'rework'),
 ('生活场景描述 · 一审核查',0,'first_review'),
 ('空间关系对照 · 二审复核',1,'second_review'),
 ('生活场景描述 · 交付验收',0,'delivery'),
 ('空间关系对照 · 交付资料核验',1,'evaluation'),
 ('生活场景描述 · 来源与字段复核',0,'evaluation'),
 ('空间关系对照 · 质量归档',1,'archived'),
]

def materials(manifest_path, image_root):
    manifest = json.loads(Path(manifest_path).read_bytes())
    root = Path(image_root).resolve()
    cases = [c for b in manifest['batches'] for c in b['cases']]
    if len(cases)!=24 or len({c['source']['sha256'] for c in cases})!=24:
        raise WorkflowError('展示素材必须为已登记的24张不同照片')
    for case in cases:
        source = case['source']; path = (root/source['relative_directory']/source['filename']).resolve()
        if not path.is_relative_to(root) or source['license']!='CC0' or digest(path.read_bytes())!=source['sha256']:
            raise WorkflowError('素材路径、许可或哈希不符合登记记录')
        meta=(root/source['relative_directory']/source['source_metadata']).read_bytes()
        if digest(meta)!=source['source_metadata_sha256'] or json.loads(meta)['imageinfo'][0]['extmetadata']['LicenseShortName']['value']!='CC0':
            raise WorkflowError('图片的原始许可证据不符')
        verify_image(path.read_bytes())
        if not all(isinstance(case['payload'].get(k),str) and case['payload'][k].strip() for k in ('caption','contrast','fact','evidence')):
            raise WorkflowError('缺少已整理的参考稿，不自动补造事实')
    return manifest

def _fault(payload, index):
    p = dict(payload)
    field = ('contrast','caption','evidence')[index%3]
    if field=='contrast':
        p[field]='画面显示，'+p['caption'];reason='规范第7、9节：对照与正确描述语义相同，未形成单变量反例。仅修改对照描述，其余字段保留。'
        if index%2:
            p[field]=p['contrast'].rstrip('。')+'，其中被描述对象为蓝色。'
            reason='规范第7、9节：对照除目标关系外又增加了颜色判断，同时改变多个变量。只保留目标关系变化，保留对象与原有属性。'
    elif field=='caption':
        p[field]='画面中，'+p['contrast'];reason='规范第4、9节：正确描述与图中已整理事实方向不一致。核对对象与原图，仅修订正确描述，其他字段保留。'
    else:
        p[field]='根据图片可以判断。';reason='规范第6、9节：依据没有定位到可见区域或对象。补充图中位置与可见依据，不改变已登记的描述与事实。'
    return p,field,reason

def create(database, accounts_from, manifest_path, image_root):
    target=Path(database).resolve();source=Path(accounts_from).resolve()
    if target.exists() or target==source:
        raise WorkflowError('展示库必须使用全新路径，不覆盖现有库')
    manifest=materials(manifest_path,image_root)
    with closing(sqlite3.connect(source.as_uri()+'?mode=ro',uri=True)) as src:
        src.row_factory=sqlite3.Row
        accounts=[dict(r) for r in src.execute("SELECT * FROM account WHERE username IN ('demo-platform_admin','demo-project_admin','demo-operations','demo-production','demo-qa','demo-model')")]
    if len(accounts)!=6:raise WorkflowError('需要已有的六个展示账号，未创建或猜测密码')
    ws=CollaborativeWorkspace(target)
    result={'version':MARKER,'record_kind':'synthetic_control','gold_status':'NOT_HUMAN_CONFIRMED',
        'unique_images':24,'model_calls':0,'batches':[],'guidelines':[],'agent_replays':[], 'preset_events':True}
    nicknames={'demo-operations':'林可','demo-production':'许宁','demo-qa':'陈予','demo-model':'周然',
               'demo-platform_admin':'平台管理员','demo-project_admin':'项目管理员'}
    with ws.write() as conn:
        for a in accounts:
            # Only the approved six accounts; preserve login hashes, omit private avatars/sessions.
            a.update(nickname=nicknames[a['username']],avatar=None,avatar_type=None)
            keys=list(a);conn.execute('INSERT INTO account('+','.join(keys)+') VALUES ('+','.join('?' for _ in keys)+')',[a[k] for k in keys])
        people={a['username']:a for a in accounts};actors={role:people['demo-'+role] for role in identity.ROLES}
        manager=people['demo-project_admin'];owner=actors['operations']
        project=identity.create_project(conn,manager['id'],'视觉语言数据生产')
        result['project_id']=project
        for role,user in actors.items():identity.add_member(conn,manager['id'],project,user['id'],role)
        docids=[]
        for index,filename in enumerate(('release_scene_caption_v1.md','release_spatial_relation_v1.md')):
            body=(ROOT/'docs/guidelines'/filename).read_text(encoding='utf-8')
            title=body.splitlines()[0].lstrip('# ').strip()
            doc=workbench.post(ws,conn,owner,'/api/projects/'+project+'/standards',{'title':title,'body':body,'source':'SampleCraft原创展示规范；来源许可和预置属性见正文'})['id']
            workbench.post(ws,conn,owner,'/api/documents/'+doc+'/standard-publish',{'version':1,'confirm':True})
            # A real second revision in the fixture, not a fabricated historical timestamp.
            revised=body+'\n\n## 附录：本轮修订说明\n\nV1.1补充：返修必须保留未被驳回字段；新版本重新一审、二审，交付清单须附来源与规范版本。预置修订，非真实团队历史。\n'
            v=workbench.post(ws,conn,owner,'/api/documents/'+doc+'/revise',{'title':title,'body':revised})['version']
            workbench.post(ws,conn,owner,'/api/documents/'+doc+'/standard-publish',{'version':v,'confirm':True})
            docids.append(doc);result['guidelines'].append({'id':doc,'title':title,'version':v})
        for number,(title,family,stage) in enumerate(BATCHES,1):
            cases=manifest['batches'][family]['cases'];doc=docids[family]
            objective=('制作生活场景对象、属性及单变量对照' if family==0 else '制作观看者视角下指代明确的空间关系对照')+'，供后续独立评测准备。'
            if stage=='triage':
                batch=batches._create(conn,title,'demo');conn.execute('INSERT INTO project_iteration VALUES (?,?)',(batch,project))
                for j,case in enumerate(cases):
                    s=case['source'];raw=(Path(image_root)/s['relative_directory']/s['filename']).read_bytes()
                    kind=('属性描述核查','参考答案冲突','可见依据补充','模型评测转交')[j%4]
                    metadata={'key':str(j+1),'title':case['title'],'group':kind,'family':s['family'],'source':s['source_url'],
                        'license':'CC0 '+s['license_url'],'origin':'public','record_kind':'synthetic_control','observation_kind':'synthetic_demo',
                        'observed_output':case['payload']['contrast'],'source_note':'预置待核描述，非真实模型运行输出',
                        'accepted_fact':case['payload']['fact'] if j%4!=2 else '', 'fact_basis':case['payload']['evidence'] if j%4!=2 else '',
                        'reference_status':'NOT_HUMAN_CONFIRMED','review_topic':kind}
                    if j==1:
                        metadata.update(accepted_fact=case['payload']['contrast'],fact_basis=case['payload']['evidence'],scenario_kind='reference_conflict',
                            source_note='预置参考冲突，非金标准；需要核对原图后修订参考')
                    if case['case_id']=='WM-199353258':
                        metadata.update(group='不可见区域补证',observed_output='柜内的管路连接完整。',accepted_fact='',
                            fact_basis='照片展示台面与柜门，未展示柜内管路，不能据此确认内部连接。',scenario_kind='occluded_unknown')
                    batches._add_item(ws,conn,batch,verify_image(raw),metadata)
                workbench.post(ws,conn,owner,'/api/iterations/'+batch+'/guideline',{'document_id':doc,'version':2})
            else:
                inputs=[]
                for case in cases:
                    s=case['source'];raw=(Path(image_root)/s['relative_directory']/s['filename']).read_bytes()
                    inputs.append({'title':case['title'],'family':s['family'],'origin':'public','source':s['source_url']+' | '+s.get('author','')+' | '+s['changes'],
                        'license':'CC0 '+s['license_url'],'image':base64.b64encode(raw).decode()})
                batch=workbench.post(ws,conn,owner,'/api/projects/'+project+'/annotation-batches',{'title':title,'document_id':doc,'version':2,'annotation_request':objective,'items':inputs})['id']
            members=sorted(batches._items(conn,batch),key=lambda r:int(r['source_key']))
            record={'id':batch,'number':number,'title':title,'stage':stage,'count':12,'guideline_id':doc,'items':[]}
            for index,(item,case) in enumerate(zip(members,cases)):
                evidence=json.loads(item['evidence']);evidence.update(record_kind='synthetic_control',reference_status='NOT_HUMAN_CONFIRMED',showcase_version=MARKER)
                if stage=='triage':
                    evidence['source_note']='预置待核描述，非真实模型运行输出'
                    if index==1:evidence['scenario_kind']='reference_conflict'
                    if case['case_id']=='WM-199353258':evidence['scenario_kind']='occluded_unknown'
                conn.execute('UPDATE issue SET evidence=? WHERE id=?',(canonical(evidence),item['issue_id']))
                record['items'].append({'issue_id':item['issue_id'],'case_id':case['case_id'],'title':case['title'],'task_id':None})
            result['batches'].append(record)
            if stage in ('triage','planning'):continue
            batches.save_plan(ws,batch,{'objective':objective,'vary':'只改变一个明确属性、参照关系或指定返修字段。',
                'preserve':'原图、对象指代、观看者视角与未被驳回字段。','stop_condition':'本批12张独立原图，最新版本均完成两级审核，无未解决阻塞。','coverage':{'图文标注':12}})
            batches.approve(ws,batch,{'actor':owner['username']})
            for j,(item,case) in enumerate(zip(members,cases)):
                task=tasks.assign(conn,owner['id'],batch,{'kind':'sample','issue_id':item['issue_id'],
                    'assignee':actors['production']['id'],'reviewer':actors['qa']['id'],'priority':'high' if stage=='rework' else 'normal',
                    'due_at':'2026-12-05','notes':'按绑定规范完成本条图文标注，返修仅修改驳回字段。'})
                record['items'][j]['task_id']=task
                act=lambda role,name,data=None:tasks.action(ws,conn,actors[role],task,name,data or {})
                if stage=='annotation' and j<4:continue
                act('production','start')
                if stage=='annotation' and j<8:
                    resources.post(conn,actors['production'],'/api/tasks/'+task+'/draft',{'payload':case['payload']});continue
                bad,field,reason=_fault(case['payload'],j)
                if stage=='rework':
                    act('production','submit',{'payload':bad});act('qa','begin-review')
                    act('qa','review',{'stage':1,'version':1,'decision':'REWORK','fields':[field],'reason':reason});continue
                if stage=='first_review':
                    act('production','submit',{'payload':bad if j%3==0 else case['payload']})
                    if j>=6:act('qa','begin-review')
                    continue
                if stage=='annotation':act('production','submit',{'payload':case['payload']});continue
                # Include actual V1 -> V2 rework state transitions in the showcase history.
                if j<3:
                    act('production','submit',{'payload':bad});act('qa','begin-review')
                    act('qa','review',{'stage':1,'version':1,'decision':'REWORK','fields':[field],'reason':reason})
                    act('production','submit',{'payload':{field:case['payload'][field]},'base_version':1});version=2
                else:act('production','submit',{'payload':case['payload']});version=1
                act('qa','begin-review');act('qa','review',{'stage':1,'version':version,'decision':'APPROVE','fields':[],
                    'reason':'按规范第6、9节核对四字段、可见事实与单变量对照，当前版本满足本批要求。'})
                if stage=='second_review':continue
                act('qa','review',{'stage':2,'version':version,'decision':'APPROVE','fields':[],
                    'reason':'复核当前版本与一审依据一致，修改范围及来源记录齐套，同一质检账号完成二审。'})
            if stage not in ('evaluation','archived'):continue
            tasks.require_publishable(conn,batch);batches.publish(ws,batch)
            task=tasks.assign(conn,owner['id'],batch,{'kind':'evaluation','assignee':actors['model']['id'],
                'notes':'核对冻结交付的来源、四字段、规范版本与审核记录；模型效果另行独立评价。'})
            record['evaluation_task']=task
            if stage=='archived':
                act_eval=lambda name,data=None:tasks.action(ws,conn,actors['model'],task,name,data or {})
                act_eval('start')
                tasks._transition(conn,tasks.lookup(conn,task),actors['model']['id'],'evaluation_complete','COMPLETED',{'completed_at':now()},
                    {'record_kind':'synthetic_control','quality_only':True,'model_effect':'NOT_RUN','member_count':12,'checks':['来源许可齐套','四字段齐套','两级审核齐套']})
        # Every initial event is a preset fixture event, including document releases and staged reviews.
        for table in ('task_event','audit_event'):
            for row in conn.execute('SELECT id,detail FROM '+table).fetchall():
                value=json.loads(row['detail']);value.update(preset=True,showcase_version=MARKER)
                conn.execute('UPDATE '+table+' SET detail=? WHERE id=?',(canonical(value),row['id']))
        identity.audit(conn,owner['id'],project,'showcase.seed',MARKER,{'batches':result['batches'],'record_kind':'synthetic_control','model_calls':0})
    _seed_replays(ws,result,actors)
    with closing(ws._connect()) as conn:
        if conn.execute('PRAGMA foreign_key_check').fetchall():raise WorkflowError('展示库外键不完整')
        result['counts']={t:conn.execute('SELECT COUNT(*) FROM '+t).fetchone()[0] for t in ('account','iteration','issue','collab_task','sample_version','task_review_stage','batch_delivery','agent_run','knowledge_document')}
    return ws,result

def _seed_replays(ws,result,actors):
    """Explicit read-only narrative fixtures, not model runs or billable requests."""
    with ws.write() as conn:
        for role in identity.ROLES:
            selected=result['batches'][0 if role=='operations' else 3 if role=='production' else 4 if role=='qa' else 7]
            for j in range(3):
                if role=='model':selected=result['batches'][7+j]
                item=selected['items'][j];kind='issue' if role=='operations' else 'task'
                resource=item['issue_id'] if kind=='issue' else selected['evaluation_task'] if role=='model' else item['task_id']
                key=uuid.uuid4().hex;state='WAITING_HUMAN' if j<2 else 'DONE'
                summary={'operations':'已定位描述与参考事实之间的差异；请核对参考事实后选择补产、修订、补证或转交。',
                    'production':'已关联驳回字段与适用规范；返修仅修改指定字段，其余内容保留。',
                    'qa':'已关联原图、当前标注与规范；图像证据不足的事项需要质检员决定。',
                    'model':'已整理冻结交付的来源、字段与两级审核检查项；不生成模型效果结论。'}[role]
                response={'summary':summary,'next_actions':['打开关联业务记录，核对依据后处理。'],'replay_only':True}
                if state=='WAITING_HUMAN':response['question']='请在关联业务记录中核对：'+summary
                policy={'replay_only':True,'record_kind':'synthetic_control','delegate':False}
                conn.execute('INSERT INTO agent_run VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)',(key,actors[role]['id'],result['project_id'],role,kind,resource,state,
                    '规范、图片与处理记录关联核查',canonical({'preset':True}),canonical(policy),'[]',canonical(response),now(),now()))
                for text in ('已登记适用规范及版本。','已关联原图与当前正式业务记录。',summary):
                    agents._event(conn,key,'showcase_replay',{'text':text,'preset':True,'model_call':False})
                result['agent_replays'].append({'id':key,'role':role,'state':state,'resource':resource})

def freeze(ws,result,folder):
    folder=Path(folder);folder.mkdir(parents=True,exist_ok=True)
    snapshot=folder/'baseline.sqlite3'
    if snapshot.exists():raise WorkflowError('展示快照已存在，不覆盖')
    backup(ws.database,snapshot)
    result['snapshot_sha256']=digest(snapshot.read_bytes())
    (folder/'manifest.json').write_bytes((json.dumps(result,ensure_ascii=False,indent=2)+'\n').encode())
    return snapshot
