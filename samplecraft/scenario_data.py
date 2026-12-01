"""Controlled business scenarios using individually attributed public photographs.

Does not invoke models, make gold labels, or alter the historical experience.seed fixture.
"""
import base64
import json
import uuid
from pathlib import Path
from . import batches, identity, tasks, workbench
from .core import canonical, digest, now, WorkflowError

SPEC_ROOT = Path(__file__).resolve().parents[1] / 'docs' / 'guidelines'
SCENARIOS = [
    ('scene_caption_v1.md', '生活场景图像描述标注规范 V1.0', '生活场景描述 · 十一月交付批',
     '制作可核对的生活物品描述和单变量错误对照，供图文一致性评测准备。', [
        ('kitchen', '厨房器具陈列', 'PENDING', {
            'caption':'金属打蛋器悬挂在多件厨房器具之间。', 'contrast':'金属打蛋器平放在多件厨房器具之间。',
            'fact':'打蛋器呈竖向悬挂状态。', 'evidence':'画面中央可见上部手柄及下部金属丝网，整体竖向悬挂。'}),
        ('fruit', '台面水果碗', 'QA_REVIEW', {
            'caption':'水果盛放在台面上的玻璃碗中。', 'contrast':'水果盛放在台面上的金属碗中。',
            'fact':'盛放水果的碗有透明玻璃边缘。', 'evidence':'前景碗沿及侧面可透光，可见玻璃条纹。'}),
        ('chair', '编织座面木椅', 'REWORK', {
            'caption':'黑色椅架的座面带有浅色编织纹理。', 'contrast':'红色椅架的座面为光滑实面。',
            'fact':'椅架为黑色，座面可见浅色编织纹理。', 'evidence':'图像中下部座面呈网格状纹理，靠背和椅腿为黑色。'}),
     ]),
    ('spatial_relation_v1.md', '多对象空间关系标注规范 V1.0', '空间关系对照 · 街景与座椅批',
     '按观看者视角制作指代唯一的左右关系及反向对照，保留对象和其余事实。', [
        ('bicycle', '楼道自行车与窗户', 'COMPLETED', {
            'caption':'自行车位于画面右上方带横栏窗户的左侧。', 'contrast':'自行车位于画面右上方带横栏窗户的右侧。',
            'fact':'自行车主体在右上方窗户左侧。', 'evidence':'自行车主体横跨画面左半部，参照窗户位于右上区域。'}),
        ('chairs', '庭院黄色座椅', 'COMPLETED', {
            'caption':'带深色装饰图案的黄色椅子位于另一把黄色椅子的左侧。', 'contrast':'带深色装饰图案的黄色椅子位于另一把黄色椅子的右侧。',
            'fact':'带深色图案的黄色椅子在画面左侧。', 'evidence':'左侧椅子的画面右方扶手上可见深色图案；另一把椅子在其右侧。'}),
     ]),
]


def seed(workspace, project, image_directory):
    image_directory = Path(image_directory)
    sources = {row['id']: row for row in json.loads((image_directory/'sources.json').read_text(encoding='utf-8'))}
    with workspace.write() as conn:
        people = {row['username']:dict(row) for row in conn.execute('SELECT id,username FROM account')}
        actors = {role: people['demo-'+role] for role in identity.ROLES}
        owner = actors['operations']
        record = {'record_kind':'synthetic_control', 'project_id':project, 'iterations':[], 'tasks':{},
            'guidelines':[], 'model_requests':0, 'facts':'curated drafts, NOT_HUMAN_CONFIRMED', 'sources':[]}
        for filename, title, batch_title, objective, examples in SCENARIOS:
            doc = workbench.post(workspace,conn,owner,'/api/projects/'+project+'/standards',{
                'title':title,'body':(SPEC_ROOT/filename).read_text(encoding='utf-8'),
                'source':'项目原创生产规范，公开研究背景见正文；受控体验项目'})['id']
            workbench.post(workspace,conn,owner,'/api/documents/'+doc+'/standard-publish',{'version':1,'confirm':True})
            record['guidelines'].append(doc)
            inputs=[]
            for key,label,_,_ in examples:
                source=sources[key]; raw=(image_directory/source['filename']).read_bytes()
                if digest(raw)!=source['sha256']:raise WorkflowError('素材哈希改变')
                inputs.append({'title':label,'family':source['family'],'origin':'public',
                    'source':source['source_url']+' | '+source['author']+' | '+source['changes'],
                    'license':source['license']+' '+source['license_url'],'image':base64.b64encode(raw).decode('ascii')})
                record['sources'].append(source)
            batch=workbench.post(workspace,conn,owner,'/api/projects/'+project+'/annotation-batches',{
                'title':batch_title,'document_id':doc,'version':1,'annotation_request':objective,'items':inputs})['id']
            record['iterations'].append(batch)
            batches.save_plan(workspace,batch,{'objective':objective,'vary':'只改变一个可核对的对象属性或左右关系。',
                'preserve':'保留原图、对象指代、视角和非目标事实。','stop_condition':'全部最新版本经独立质检并完成任务；覆盖全部独立图片。',
                'coverage':{'图文标注':len(examples)}})
            batches.approve(workspace,batch,{'actor':owner['username']})
            members=batches._items(conn,batch)
            for item,(_,_,target,payload) in zip(members,examples):
                evidence=json.loads(item['evidence']);evidence['record_kind']='synthetic_control'
                conn.execute('UPDATE issue SET evidence=? WHERE id=?',(canonical(evidence),item['issue_id']))
                task=tasks.assign(conn,owner['id'],batch,{'kind':'sample','issue_id':item['issue_id'],
                    'assignee':actors['production']['id'],'reviewer':actors['qa']['id'],
                    'notes':'受控体验任务；公开照片，参考稿与进度为模拟，不是人工金标准或模型实测。'})
                record['tasks'][task]=target
                if target=='PENDING':continue
                for action in ('accept','start'): tasks.action(workspace,conn,actors['production'],task,action,{})
                tasks.action(workspace,conn,actors['production'],task,'submit',{'payload':payload})
                tasks.action(workspace,conn,actors['qa'],task,'begin-review',{})
                if target=='QA_REVIEW':continue
                if target=='REWORK':
                    tasks.action(workspace,conn,actors['qa'],task,'review',{'version':1,'decision':'REWORK','fields':['contrast'],
                        'reason':'对照同时改变了椅架颜色和座面纹理。按规范第7节只改变座面纹理，保留黑色椅架及其他字段。'})
                else:
                    tasks.action(workspace,conn,actors['qa'],task,'review',{'version':1,'decision':'APPROVE','fields':[],
                        'reason':'受控流程演练：关系与指代一致，单变量反转。此演练记录不构成人工金标准。'})
                    tasks.action(workspace,conn,actors['qa'],task,'review',{'version':1,'stage':2,'decision':'APPROVE','fields':[],
                        'reason':'受控流程演练：同一质检账号二审；不构成人工金标准。'})
        identity.audit(conn,owner['id'],project,'scenario.seed',uuid.uuid4().hex,{'synthetic_control':True,'model_requests':0,'images':len(record['sources'])})
        return record
