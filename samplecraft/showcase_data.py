"""Append reviewed, licensed showcase inputs through the existing business services."""
import base64,json
from pathlib import Path
from . import batches,identity,tasks,workbench
from .core import canonical,digest,now,WorkflowError


def append(workspace,project,manifest_path,image_root):
    manifest_path=Path(manifest_path);image_root=Path(image_root).resolve()
    frozen=manifest_path.read_bytes();manifest=json.loads(frozen);fingerprint=digest(frozen)
    sets=manifest.get('batches',[]);cases=[c for b in sets for c in b.get('cases',[])]
    if len(sets)!=2 or any(len(b['cases'])!=12 for b in sets) or len(cases)!=24:raise WorkflowError('本次展示包应为两批各12条')
    if len({c['source']['sha256'] for c in cases})!=24 or len({c['source']['family'] for c in cases})!=24:
        raise WorkflowError('展示包有重复图片或图片家族')
    for case in cases:
        source=case['source'];path=(image_root/source['relative_directory']/source['filename']).resolve()
        if not path.is_relative_to(image_root) or source['license']!='CC0' or digest(path.read_bytes())!=source['sha256']:
            raise WorkflowError('图片范围、许可或哈希不符')
    with workspace.write() as conn:
        prior=conn.execute("SELECT detail FROM audit_event WHERE project_id=? AND action='showcase.seed' AND object_id=?",(project,fingerprint)).fetchone()
        if prior:raise WorkflowError('这个展示包已追加，不重复创建')
        actors={role:dict(conn.execute('SELECT id,username FROM account WHERE username=?',('demo-'+role,)).fetchone()) for role in identity.ROLES}
        owner=actors['operations'];identity.require_role(conn,owner['id'],project,'operations')
        result={'manifest_sha256':fingerprint,'record_kind':'synthetic_control','project_id':project,'batches':[],'model_calls':0}
        for spec in sets:
            doc=conn.execute("SELECT id,version FROM knowledge_document WHERE project_id=? AND title=? AND document_type='guideline' AND status='approved'",(project,spec['guideline_title'])).fetchone()
            if not doc:raise WorkflowError('缺少已发布规范：'+spec['guideline_title'])
            inputs=[]
            for case in spec['cases']:
                source=case['source'];raw=(image_root/source['relative_directory']/source['filename']).read_bytes()
                inputs.append({'title':case['title'],'family':source['family'],'origin':'public',
                    'source':source['source_url']+' | '+source['author']+' | '+source['changes'],
                    'license':'CC0 '+source['license_url'],'image':base64.b64encode(raw).decode('ascii')})
            objective='按'+spec['guideline_title']+'制作可核对描述及单变量对照。'
            key=workbench.post(workspace,conn,owner,'/api/projects/'+project+'/annotation-batches',{
                'title':spec['title'],'document_id':doc['id'],'version':doc['version'],'annotation_request':objective,'items':inputs})['id']
            batches.save_plan(workspace,key,{'objective':objective,'vary':'仅改变一个明确属性或空间关系，避免主观评价。',
                'preserve':'保留原图、对象指代和非目标事实，沿用绑定规范版本。',
                'stop_condition':'12张独立图片全部完成同账号一审、二审；无阻塞、未完成修订或返修。','coverage':{'图文标注':12}})
            batches.approve(workspace,key,{'actor':owner['username']})
            members={int(r['source_key'])-1:r for r in batches._items(conn,key)}
            batch_result={'id':key,'title':spec['title'],'count':12,'tasks':[]}
            for index,case in enumerate(spec['cases']):
                item=members[index];evidence=json.loads(item['evidence'])
                if evidence['title']!=case['title'] or item['asset_hash']!=case['source']['sha256']:raise WorkflowError('输入顺序与素材绑定不符')
                evidence['record_kind']='synthetic_control'
                conn.execute('UPDATE issue SET evidence=? WHERE id=?',(canonical(evidence),item['issue_id']))
                task=tasks.assign(conn,owner['id'],key,{'kind':'sample','issue_id':item['issue_id'],
                    'assignee':actors['production']['id'],'reviewer':actors['qa']['id'],
                    'notes':'演示任务 · 公开许可照片，参考稿与工作进度为受控模拟。'})
                target=case['state'];batch_result['tasks'].append({'id':task,'issue_id':item['issue_id'],'state':target,'source_id':case['case_id']})
                act=lambda role,name,data=None:tasks.action(workspace,conn,actors[role],task,name,data or {})
                if target=='PENDING':continue
                act('production','start')
                if target=='IN_PROGRESS':continue
                payload=case['payload'].copy()
                if target=='REWORK':payload['contrast']='图中可见，'+payload['caption']
                act('production','submit',{'payload':payload})
                if target=='SUBMITTED':continue
                act('qa','begin-review')
                if target=='QA_REVIEW':continue
                if target=='REWORK':
                    act('qa','review',{'stage':1,'version':1,'decision':'REWORK','fields':['contrast'],
                        'reason':'反例与正确描述语义相同，尚未形成有效对照。保持其他字段，只修改对照内容。'})
                    continue
                act('qa','review',{'stage':1,'version':1,'decision':'APPROVE','fields':[],
                    'reason':'演示流程一审：按绑定规范检查对象、事实和单变量对照。此为模拟操作记录。'})
                if target=='SECOND_REVIEW':continue
                if target!='COMPLETED':raise WorkflowError('未知展示状态')
                act('qa','review',{'stage':2,'version':1,'decision':'APPROVE','fields':[],
                    'reason':'演示流程二审：复核描述、图像依据与对照一致性，记录由同一质检账号生成。此为模拟操作记录。'})
            result['batches'].append(batch_result)
        identity.audit(conn,owner['id'],project,'showcase.seed',fingerprint,result)
        return result
