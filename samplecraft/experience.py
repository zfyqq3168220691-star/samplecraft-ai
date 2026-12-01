"""Deterministic synthetic business experience built through production services.

Reset creates a new registered generation. It never deletes user or old demo data.
"""
import io
import json
import secrets
import uuid
from PIL import Image, ImageDraw
from . import admin, batches, tasks, identity, batch_results
from .core import canonical, digest, now, verify_image, WorkflowError


def seed(workspace, *, reset=False):
    with workspace.write() as conn:
        prior = conn.execute("SELECT manifest FROM demo_generation ORDER BY rowid DESC LIMIT 1").fetchone()
        if prior and not reset:
            return json.loads(prior[0]), []
        people = {row['username']: dict(row) for row in conn.execute('SELECT id,username FROM account')}
        bootstrap_project=None
        if not people:
            bootstrap_project, roster = admin.demo(workspace)
            people = {row['username']: row for row in roster}
        else:
            roster = []
            if not prior:
                raise WorkflowError('已有账号的库不可自动注入体验数据，请使用独立新库')
        actors = {role: people['demo-'+role]['id'] for role in identity.ROLES}
        generation = conn.execute('SELECT COUNT(*) FROM demo_generation').fetchone()[0]+1
        manager=people['demo-project_admin']['id']
        title=f'SampleCraft Demo · synthetic_demo · 第{generation}轮'
        project = bootstrap_project or identity.create_project(conn, manager, title)
        if bootstrap_project:
            conn.execute('UPDATE project SET name=? WHERE id=?',(title,project))
        for role, actor in actors.items():
            identity.add_member(conn, manager, project, actor, role)
        record = {'generation':uuid.uuid4().hex,'project_id':project,'record_kind':'synthetic_demo',
                  'iterations':[], 'tasks':{}, 'evaluations':[], 'model_requests':0}
        def current(key):
            return {'groups':[dict(row) for row in batches._groups(conn,key)],
                    'items':[dict(row) for row in batches._items(conn,key)]}
        def batch(title, count):
            key = batches._create(conn, title+' · synthetic_demo', 'demo')
            conn.execute('INSERT INTO project_iteration VALUES (?,?)',(key,project))
            source = list(batches.demo_records())
            for i in range(count):
                raw, evidence = source[i % len(source)]
                image = Image.open(io.BytesIO(raw)).convert('RGB')
                ImageDraw.Draw(image).text((6,6),f'SYNTHETIC DEMO {generation}-{len(record["iterations"])}-{i}',fill='black')
                buf=io.BytesIO(); image.save(buf,format='PNG')
                evidence = evidence | {'key':f'case-{i+1}', 'family':f'demo-{key}-{i}',
                    'title':f'{title} · 样本{i+1}（合成）', 'group':f'问题组{i+1}'}
                if i==3 and title.startswith('01'):
                    evidence |= {'accepted_fact':'','fact_basis':'','group':'证据不足'}
                batches._add_item(workspace,conn,key,verify_image(buf.getvalue()),evidence)
            record['iterations'].append(key)
            return key
        def prepare(key):
            data=current(key)
            for group in data['groups']:
                batches.diagnose(workspace,key,{'group':group['name'],'decision':'PRODUCE','reason':'合成流程演练'})
            plan={'objective':'合成左右关系与参照物对照生产','vary':'仅改变目标关系',
                  'preserve':'保持原图、对象与视角','stop_condition':'独立质检后交付，不能作为真实效果',
                  'coverage':{group['name']:1 for group in data['groups']}}
            batches.save_plan(workspace,key,plan)
            batches.approve(workspace,key,{'actor':'demo-operations'})
        def act(task,role,name,data=None):
            return tasks.action(workspace,conn,{'id':actors[role],'username':'demo-'+role},task,name,data or {})
        def sample_task(key,item,target):
            task=tasks.assign(conn,actors['operations'],key,{'kind':'sample','issue_id':item['issue_id'],
                'assignee':actors['production'],'reviewer':actors['qa'],'review_policy':1,'notes':'synthetic_demo · 核对图文事实与对照'})
            record['tasks'][task]=target
            if target=='PENDING': return task
            act(task,'production','accept'); act(task,'production','start')
            if target=='BLOCKED':
                act(task,'operations','block',{'reason':'合成阻塞：等待补充生产要求'}); return task
            if target=='IN_PROGRESS': return task
            # Demo references can deliberately contain a wrong answer. Submitted facts use visible geometry.
            fact=['橙色圆形在蓝色方块左侧。','绿色圆形在蓝色方块右侧。','紫色圆形在蓝色方块左侧。'][(int(item['source_key'].split('-')[-1])-1)%3]
            payload={'caption':fact,'contrast':fact.replace('左侧','右侧') if '左侧' in fact else fact.replace('右侧','左侧'),
                     'fact':fact,'evidence':'比较图中圆形和方块主体横坐标，观看者视角。'}
            act(task,'production','submit',{'payload':payload})
            if target=='SUBMITTED': return task
            act(task,'qa','begin-review')
            if target=='QA_REVIEW': return task
            if target in ('REWORK','RESUBMITTED'):
                act(task,'qa','review',{'version':1,'decision':'REWORK','fields':['contrast'],'reason':'请明确反向关系，保持其他字段'})
                if target=='REWORK': return task
                act(task,'production','start')
                act(task,'production','submit',{'base_version':1,'payload':{'contrast':payload['contrast']+'（合成修订）'}})
                return task
            act(task,'qa','review',{'version':1,'decision':'APPROVE','fields':[],'reason':'合成质检流程，已核对原图'})
            if target=='APPROVED': return task
            act(task,'qa','complete'); return task

        intake=batch('01 待分流与补证',5)
        first=current(intake)
        batches.diagnose(workspace,intake,{'group':first['groups'][0]['name'],'decision':'PRODUCE','reason':'合成空间关系错误'})
        batches.diagnose(workspace,intake,{'group':first['groups'][2]['name'],'decision':'CORRECT','reason':'合成参考答案冲突，等待人工核实更正'})
        batches.diagnose(workspace,intake,{'group':'证据不足','decision':'WAIT','reason':'合成缺证场景'})
        production=batch('02 标注质检与返工',9); prepare(production)
        states=['PENDING','IN_PROGRESS','SUBMITTED','QA_REVIEW','APPROVED','REWORK','RESUBMITTED','COMPLETED','BLOCKED']
        for item,state in zip(current(production)['items'],states): sample_task(production,item,state)
        for index,target in enumerate(['PENDING','PROTOCOL','DECIDED']):
            key=batch(f'0{3+index} 冻结交付与评价',2); prepare(key)
            for item in current(key)['items']: sample_task(key,item,'COMPLETED')
            tasks.require_publishable(conn,key); batches.publish(workspace,key)
            task=tasks.assign(conn,actors['operations'],key,{'kind':'evaluation','assignee':actors['model'],'notes':'合成评价按需接收，禁止用于真实效果声明'})
            record['tasks'][task]=target
            if target=='PENDING': continue
            act(task,'model','accept'); act(task,'model','start')
            suite=canonical({'mode':'synthetic','cases':[{'id':x,'label':'left','family':'synthetic-eval-'+x,'asset_sha256':x.lower()*64} for x in ['A','B']]})
            setup={'kind':'target_effect','mode':'synthetic','dataset_sha256':digest(suite.encode()),'experiment_id':'合成评价协议 '+target,
                'intervention':'合成上下文对照','baseline_config':'demo-base','candidate_config':'demo-candidate',
                'model':'synthetic-not-a-real-model','model_version':'synthetic_demo','prompt_version':'demo-v1',
                'confirm_before_results':True,'protocol':{'case_ids':['A','B'],'metric':'net_correct_gain','scope':'仅合成流程',
                    'min_valid':2,'min_net_gain':1,'max_regressions':0,'missing_policy':'reject','source_reference':'原创合成测试，不含真实模型输出'}}
            user={'id':actors['model'],'username':'demo-model'}
            eid=batch_results.operate(conn,user,task,'create',setup)['id']; record['evaluations'].append(eid)
            if target=='PROTOCOL': continue
            run=conn.execute('SELECT * FROM batch_evaluation WHERE id=?',(eid,)).fetchone()
            manifest=json.loads(batch_results.delivery(conn,run['delivery_id'])['manifest'])
            report=batch_results.compare(run,manifest,suite.encode(),{'mode':'synthetic','baseline_config':'demo-base',
                'candidate_config':'demo-candidate','baseline':{'A':'right','B':'left'},'candidate':{'A':'left','B':'left'}},'synthetic_demo: no inference')
            batch_results.operate(conn,user,task,'import',{'evaluation_id':eid,'report':report})
            batch_results.operate(conn,user,task,'review',{'evaluation_id':eid,'notes':'合成演练人工检查记录'})
            batch_results.operate(conn,user,task,'decide',{'evaluation_id':eid,'decision':'DECLINE','reason':'合成演示不能证明真实效果'})
        conn.execute('INSERT INTO demo_generation VALUES (?,?,?,?)',(record['generation'],project,canonical(record),now()))
        identity.audit(conn,actors['operations'],project,'demo.seed',record['generation'],{'synthetic_demo':True})
        return record, roster
