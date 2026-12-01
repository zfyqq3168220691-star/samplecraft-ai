"""Append workflow demonstrations, never real model failures or confirmed gold."""
import base64
import json
from pathlib import Path
from . import batches, batch_results, identity, tasks, workbench
from .core import canonical, digest, now, verify_image, WorkflowError


def append(workspace, project, manifest_path, image_root):
    manifest=json.loads(Path(manifest_path).read_bytes());root=Path(image_root).resolve()
    marker='role-showcase-20261201-v1'
    with workspace.write() as conn:
        if conn.execute("SELECT 1 FROM audit_event WHERE project_id=? AND action='role_showcase.seed' AND object_id=?",(project,marker)).fetchone():
            raise WorkflowError('岗位展示包已存在，不重复追加')
        people={r:dict(conn.execute('SELECT id,username FROM account WHERE username=?',('demo-'+r,)).fetchone()) for r in identity.ROLES}
        owner=people['operations'];identity.require_role(conn,owner['id'],project,'operations')
        result={'record_kind':'synthetic_control','model_calls':0,'gold_status':'NOT_HUMAN_CONFIRMED','batches':[],'tasks':[]}
        specs=[('图文差异核查 · 十二月复核批','triage',manifest['batches'][0]),
            ('生活描述补充 · 十二月排产批','planning',manifest['batches'][0]),
            ('室内场景描述 · 十二月交付复核','evaluation_pending',manifest['batches'][0]),
            ('空间关系描述 · 十二月质量回顾','evaluation_complete',manifest['batches'][1])]
        for title,stage,spec in specs:
            doc=conn.execute("SELECT id,version FROM knowledge_document WHERE project_id=? AND title=? AND status='approved'",(project,spec['guideline_title'])).fetchone()
            if not doc:raise WorkflowError('缺少规范')
            inputs=[]
            for case in spec['cases']:
                s=case['source'];path=(root/s['relative_directory']/s['filename']).resolve()
                if not path.is_relative_to(root) or s['license']!='CC0' or digest(path.read_bytes())!=s['sha256']:raise WorkflowError('来源或哈希不符')
                inputs.append({'title':case['title'],'family':s['family'],'source':s['source_url'],'license':'CC0 '+s['license_url'],'origin':'public','image':base64.b64encode(path.read_bytes()).decode()})
            if stage=='triage':
                batch=batches._create(conn,title,'demo');conn.execute('INSERT INTO project_iteration VALUES (?,?)',(batch,project))
                for i,(case,item) in enumerate(zip(spec['cases'],inputs)):
                    # Deliberately injected contrast, explicitly not target-model output.
                    data={k:v for k,v in item.items() if k!='image'}|{'key':str(i+1),'group':['描述事实待核实','对照关系待核实','参考依据待补充'][i//4],
                        'observation_kind':'synthetic_demo','record_kind':'synthetic_control','observed_output':'受控错误陈述（非模型实测）：'+case['payload']['contrast'],
                        'accepted_fact':case['payload']['fact'] if i<8 else '', 'fact_basis':case['payload']['evidence'] if i<8 else ''}
                    batches._add_item(workspace,conn,batch,verify_image(base64.b64decode(item['image'])),data)
                workbench.post(workspace,conn,owner,'/api/iterations/'+batch+'/guideline',{'document_id':doc['id'],'version':doc['version']})
                result['batches'].append({'id':batch,'title':title,'count':12,'stage':stage});continue
            objective='按绑定规范整理描述及单变量对照，保留来源。'
            batch=workbench.post(workspace,conn,owner,'/api/projects/'+project+'/annotation-batches',{'title':title,'document_id':doc['id'],'version':doc['version'],'annotation_request':objective,'items':inputs})['id']
            members=batches._items(conn,batch)
            for row in members:
                evidence=json.loads(row['evidence']);evidence['record_kind']='synthetic_control'
                conn.execute('UPDATE issue SET evidence=? WHERE id=?',(canonical(evidence),row['issue_id']))
            result['batches'].append({'id':batch,'title':title,'count':12,'stage':stage})
            if stage=='planning':continue
            batches.save_plan(workspace,batch,{'objective':objective,'vary':'一次只改变一个明确关系','preserve':'对象、视角和非目标事实','stop_condition':'全部完成两级审核，随后核查交付质量','coverage':{'图文标注':12}})
            batches.approve(workspace,batch,{'actor':owner['username']})
            members=sorted(members,key=lambda r:int(r['source_key']))
            for row,case in zip(members,spec['cases']):
                task=tasks.assign(conn,owner['id'],batch,{'kind':'sample','issue_id':row['issue_id'],'assignee':people['production']['id'],'reviewer':people['qa']['id'],'notes':'受控流程展示；参考稿未经人工金标准确认。'})
                tasks.action(workspace,conn,people['production'],task,'start',{})
                tasks.action(workspace,conn,people['production'],task,'submit',{'payload':case['payload']})
                tasks.action(workspace,conn,people['qa'],task,'begin-review',{})
                for review_stage in (1,2):tasks.action(workspace,conn,people['qa'],task,'review',{'version':1,'stage':review_stage,'decision':'APPROVE','fields':[],'reason':'受控流程展示：模拟两级核查，不代表真实人员复核。'})
            tasks.require_publishable(conn,batch);batches.publish(workspace,batch)
            task=tasks.assign(conn,owner['id'],batch,{'kind':'evaluation','assignee':people['model']['id'],'notes':'交付质量复核演示，不代表真实模型效果实验。'})
            result['tasks'].append({'id':task,'stage':stage})
            if stage=='evaluation_pending':continue
            tasks.action(workspace,conn,people['model'],task,'accept',{});tasks.action(workspace,conn,people['model'],task,'start',{})
            # Explicit synthetic pair record for demonstrating report/review/decline, never adoption.
            suite={'mode':'synthetic','cases':[{'id':'quality-fixture-A','label':'left','family':'quality-fixture-A','asset_sha256':'a'*64}]}
            raw=canonical(suite).encode();setup={'kind':'target_effect','mode':'synthetic','dataset_sha256':digest(raw),'experiment_id':'岗位展示 · 受控质量回顾','intervention':'受控流程样例','baseline_config':'controlled-baseline','candidate_config':'controlled-candidate','model':'NOT_RUN','model_version':'synthetic_control','prompt_version':'controlled-v1'}
            eid=batch_results.operate(conn,people['model'],task,'create',setup)['id']
            run=dict(conn.execute('SELECT * FROM batch_evaluation WHERE id=?',(eid,)).fetchone())
            delivery=json.loads(batch_results.delivery(conn,run['delivery_id'])['manifest'])
            report=batch_results.compare(run,delivery,raw,{'mode':'synthetic','baseline_config':setup['baseline_config'],'candidate_config':setup['candidate_config'],'baseline':{'quality-fixture-A':'left'},'candidate':{'quality-fixture-A':'left'}},'synthetic_control: fixture only, no model inference')
            batch_results.operate(conn,people['model'],task,'import',{'evaluation_id':eid,'report':report})
            batch_results.operate(conn,people['model'],task,'review',{'evaluation_id':eid,'notes':'受控流程演示记录，不冒充用户人工审核。'})
            batch_results.operate(conn,people['model'],task,'decide',{'evaluation_id':eid,'decision':'DECLINE','reason':'只用于展示报告回顾，不构成模型收益或正式采纳依据。'})
        identity.audit(conn,owner['id'],project,'role_showcase.seed',marker,result)
        return result
