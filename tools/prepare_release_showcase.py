"""Build a new showcase DB, static gallery and immutable baseline; never overwrite old DBs."""
import argparse
from contextlib import closing
import json
from pathlib import Path
import shutil
import sqlite3
import sys

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from samplecraft import release_showcase
from samplecraft.core import digest,WorkflowError

APPENDIX='''
## 13. 数据字段与填写口径

|字段|填写要求|提交前核查|
|---|---|---|
|任务名称|围绕可见对象或对象对，避免“图片1”“测试数据”|能在列表中定位工作内容|
|正确描述 caption|只写原图支持的一个核心事实或关系|不依赖文件名、常识或模型答案|
|对照描述 contrast|保留对象与语境，只改变一个关键变量|与正确描述有真实可核对的差别|
|标注事实 fact|简洁陈述本条核对的事实|与正确描述和原图一致|
|图中依据 evidence|指出可见区域、对象与判断理由|不接受仅写“根据图片”|
|来源与许可|来源页、作者、许可链接、原图哈希及家族|每条可追溯，不以公开可见代替授权|
|规范与版本|以任务绑定版本为准|不得偷偷替换成知识库最新版本|

## 14. 驳回类型与最小修改范围

|问题|质检意见应包含|默认处理|
|---|---|---|
|正确描述与可见事实冲突|冲突字段、对象或关系、原图位置、适用条款|只修正caption，其他字段如也有错须明确列出|
|对照与正确描述相同|两个描述为何没有形成对照|只修正contrast|
|对照同时改变多个变量|逐项列出变化的变量及本次目标|仅保留一个目标变化|
|依据不能定位|缺少的区域、对象或可见线索|仅补充evidence，不编造不可见细节|
|指代不唯一|哪些相似对象容易混淆|澄清必要指代，关联字段同步列入返修范围|
|遮挡导致不可判定|遮挡部位与不能得出的结论|报告阻碍或补证，不强行提交确定答案|
|参考答案冲突|原图与参考稿各自表达、证据及冲突点|交运营核对，暂不按错误参考扣分|

返修不是整条重写。标注员先看驳回字段与依据，再看原图和规范，只修改获准字段。若发现范围外还有事实错误，应提出补充问题，请质检调整返修范围，不自行绕过限制。

## 15. 提交与两级审核

标注员保存草稿不等于提交；确认提交后进入待一审。质检专员先核对可见事实、对象与单变量对照，再核对证据和格式。一审通过后进入待二审，由同一被分派质检账号再次确认；这不构成两人独立复核。任一阶段驳回进入待返修，新版本从一审重新开始，旧版本保留。

质检意见必须说清“哪里有问题、依据是什么、改哪些字段、保留什么”，不接受只写“不合格”“重做”“模型觉得有问题”。Agent建议不自动成为人工认可事实或金标准；只有授权的一审可执行，二审与最终交付仍由对应岗位确认。

## 16. 运营分流与边界

- 补充生产：原图和参考事实有清楚依据，问题适合通过定向图文样本处理。
- 修订参考：发现参考稿本身与原图矛盾，先修订并核对依据，不沿错答案继续生产。
- 等待补证：分辨率、遮挡、指代或规范不足，必须写明缺什么、向谁索取。
- 转交调查：更可能涉及模型调用、任务提示、版本或评价设置，需要评测负责人调查；不能直接当作数据缺口。

不得凭材料的“预置”来源标签直接判定该走哪条路线；也不能把待生产的四字段尚未填写当作前置分流失败。真实目标模型错误必须有原始问题、模型版本及可追溯运行记录。本展示包中的待核描述为预置控制内容，不声称来源于目标模型。

## 17. 批次交付与复核

每批12张不同哈希、不同家族原图；同图多句和同源衍生图不得冒充多个独立场景。同一原图可以用于不同生产阶段展示，但跨批复用不能合计成独立图像数量。

交付前确认：覆盖数量满足计划；最新版本均通过一审和二审；无阻塞、待返修或未核实修订；来源许可、规范版本与成员清单齐套。冻结后不得覆盖原成员，新增需求另开一轮。导出的图片、标注、版本及审核记录须与页面一致。

评测岗位首先核对冻结清单和资料质量。模型效果需要另有冻结集合、基线、干预、执行记录和预登记门槛，不能把资料齐套或合成流程成绩宣传为模型提升。正式实验的真实dev/holdout准入门槛不因展示包降低。

## 18. 展示资料属性

本规范与初始工作状态是SampleCraft独立制作的流程展示资料；照片为逐件登记的公开许可素材。参考文本为已有图像整理稿，尚非人工确认金标准。初始派工、审核、交付和调查回放均标记preset/synthetic_control，非真实企业客户、真实专家操作或模型运行成绩。展示者可继续操作，新增版本和实际本机操作另行留痕。
'''

def documents(manifest):
    for i,(original,target,title) in enumerate([
      ('scene_caption_v1.md','release_scene_caption_v1.md','生活场景图像描述标注规范'),
      ('spatial_relation_v1.md','release_spatial_relation_v1.md','多对象空间关系标注规范')]):
        old=(ROOT/'docs/guidelines'/original).read_text(encoding='utf-8')
        body='# '+title+'\n'+old.partition('\n')[2]+APPENDIX+'\n## 19. 图像材料填写示例\n'
        for case in manifest['batches'][i]['cases'][:3]:
            body+='\n### '+case['title']+'\n\n'
            for key,label in [('caption','正确描述'),('contrast','对照描述'),('fact','标注事实'),('evidence','图中依据')]:body+='- '+label+'：'+case['payload'][key]+'\n'
            body+='\n来源：'+case['source']['source_url']+'\n'
        (ROOT/'docs/guidelines'/target).write_bytes(body.encode())

def public_catalog(manifest,image_root):
    examples=[];folder=ROOT/'samplecraft/static/release-images';folder.mkdir(exist_ok=True)
    for i,b in enumerate(manifest['batches']):
        for case in b['cases']:
            source=case['source'];raw=(Path(image_root)/source['relative_directory']/source['filename']).read_bytes()
            if digest(raw)!=source['sha256']:raise WorkflowError('素材哈希不符')
            target=folder/source['filename']
            if target.exists() and target.read_bytes()!=raw:raise WorkflowError('静态图片已存在且不同，不覆盖')
            target.write_bytes(raw)
            examples.append({'title':case['title'],'payload':case['payload'],'family':i,'source':{
                'type':'guided_example','title':case['title'],'image':'/release-images/'+source['filename'],
                'author':source['author'] or 'Wikimedia Commons登记作者见来源页','license':'CC0','url':source['source_url'],
                'sha256':source['sha256'],'gold_status':'NOT_HUMAN_CONFIRMED'}})
    docs=[]
    for f in ('release_scene_caption_v1.md','release_spatial_relation_v1.md'):
        body=(ROOT/'docs/guidelines'/f).read_text(encoding='utf-8');docs.append({'title':body.splitlines()[0].lstrip('# '),'body':body,'version':'1.1'})
    catalog={'version':'release-v1','examples':examples,'guidelines':docs,'record_kind':'synthetic_control','model_calls':0}
    text='/* Licensed public guide material. Never experimental gold or live model output. */\nwindow.SampleCraftCatalog='+json.dumps(catalog,ensure_ascii=False,separators=(',',':'))+';\n'
    (ROOT/'samplecraft/static/release-catalog.js').write_bytes(text.encode())

def main():
    p=argparse.ArgumentParser();p.add_argument('--accounts-from',required=True);p.add_argument('--output',required=True)
    p.add_argument('--manifest',default=str(ROOT/'docs/data/showcase-december-v1.json'));p.add_argument('--images',default=str(ROOT/'.local/showcase-20261201'))
    p.add_argument('--confirm-build',action='store_true');a=p.parse_args()
    if not a.confirm_build:p.error('需要确认仅新建独立展示库')
    folder=Path(a.output).resolve()
    if not folder.is_relative_to(ROOT/'.local') or folder.exists() and any(folder.iterdir()):raise WorkflowError('输出必须为项目.local下不存在或尚未写入数据的新目录')
    manifest=release_showcase.materials(a.manifest,a.images)
    folder.mkdir(parents=True,exist_ok=True);documents(manifest);public_catalog(manifest,a.images)
    ws,result=release_showcase.create(folder/'workspace.sqlite3',a.accounts_from,a.manifest,a.images)
    release_showcase.freeze(ws,result,folder)
    print(json.dumps({'output':str(folder),'counts':result['counts'],'unique_images':24,'batch_records':120,'model_calls':0},ensure_ascii=False))

if __name__=='__main__':main()
