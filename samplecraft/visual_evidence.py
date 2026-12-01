"""Static visual evidence contracts and reproducible, non-generative crops.

Coordinates are normalized in the EXIF-corrected display image. Validation checks
provenance and completeness; it cannot establish the semantic truth of model facts.
"""
import io
import math
import re
from PIL import Image, ImageOps
from .core import WorkflowError, digest, verify_image

VERSION='visual-evidence-v4'
FIELDS={'caption','contrast','fact','evidence'}


def box(value):
    if (not isinstance(value,list) or len(value)!=4 or any(type(x) not in (int,float) or not math.isfinite(x) for x in value)
            or not 0<=value[0]<value[2]<=1 or not 0<=value[1]<value[3]<=1):
        raise WorkflowError('区域须为0—1范围内的有效[x1,y1,x2,y2]，不能为空或越界')
    return [float(x) for x in value]


def image_view(raw,issue_id):
    sha,_,raw=verify_image(raw)
    with Image.open(io.BytesIO(raw)) as im:
        orientation=im.getexif().get(274,1)
        displayed=ImageOps.exif_transpose(im)
        width,height=displayed.size
        if orientation not in (None,1):
            output=io.BytesIO();displayed.convert('RGB').save(output,format='PNG');raw=output.getvalue()
            verify_image(raw)
    return raw,{'issue_id':issue_id,'source_sha256':sha,'view_sha256':digest(raw),'width':width,'height':height,
        'source_box':[0.,0.,1.,1.],'coordinate_space':'exif_display_normalized','view_type':'full',
        'transform':'EXIF display orientation' if orientation not in (None,1) else 'none',
        'quality_flags':['low_resolution'] if min(width,height)<128 else []}


def crop_view(raw,issue_id,region):
    region=box(region);full,meta=image_view(raw,issue_id)
    with Image.open(io.BytesIO(full)) as im:
        w,h=im.size
        pixels=[math.floor(region[0]*w),math.floor(region[1]*h),math.ceil(region[2]*w),math.ceil(region[3]*h)]
        if pixels[2]-pixels[0]<16 or pixels[3]-pixels[1]<16:raise WorkflowError('裁切区域过小，请至少保留16×16原始像素及必要参照物')
        out=io.BytesIO();im.crop(tuple(pixels)).save(out,format='PNG');cut=out.getvalue();verify_image(cut)
    # Rounding is recorded: reproducing the crop uses these actual pixel edges.
    actual=[pixels[0]/w,pixels[1]/h,pixels[2]/w,pixels[3]/h]
    crop=meta|{'view_sha256':digest(cut),'view_type':'crop','source_box':actual,'requested_box':region,
        'pixel_box':pixels,'width':pixels[2]-pixels[0],'height':pixels[3]-pixels[1],
        'quality_flags':meta['quality_flags']+(['small_crop'] if min(pixels[2]-pixels[0],pixels[3]-pixels[1])<128 else []),
        'transform':'pixel crop; no enhancement or upscaling'}
    return [full,cut],[meta,crop]


def _text(value,name,limit=1000):
    if not isinstance(value,str) or not value.strip() or len(value)>limit:raise WorkflowError('视觉字段无效：'+name)
    return value


def normalize(value,views,coordinate_space='normalized_1'):
    if not isinstance(value,dict) or not isinstance(value.get('views'),list):raise WorkflowError('视觉返回缺少分图证据')
    space=value.get('coordinate_space',coordinate_space)
    if space not in ('normalized_1','normalized_1000'):raise WorkflowError('视觉坐标体系未声明或不受支持')
    if len(value['views'])!=len(views):raise WorkflowError('视觉返回的图片数量与实际输入不一致')
    for name in ('uncertainties','conflicts'):
        if not isinstance(value.get(name),list) or any(not isinstance(x,str) for x in value[name]):raise WorkflowError('视觉未知或冲突格式无效')
    if value.get('contrast_check') not in ('valid_conflict','invalid_matches','uncertain','not_provided'):raise WorkflowError('视觉对照核验状态无效')
    seen=set();facts=[];checks=[]
    for result in value['views']:
        if not isinstance(result,dict):raise WorkflowError('分图证据须为对象')
        index=result.get('image_index')
        if type(index) is not int or index<1 or index>len(views) or index in seen:raise WorkflowError('视觉图片编号不匹配或重复')
        seen.add(index);source=views[index-1];local={}
        if not isinstance(result.get('facts'),list) or len(result['facts'])>12:raise WorkflowError('每张图最多记录12条视觉事实')
        for f in result['facts']:
            if not isinstance(f,dict):raise WorkflowError('视觉事实须为对象')
            fid=f.get('id')
            if not isinstance(fid,str) or not re.fullmatch(r'[A-Za-z][A-Za-z0-9_-]{0,31}',fid) or fid in local:raise WorkflowError('视觉事实编号缺失或重复')
            visibility=f.get('visibility');kind=f.get('kind');frame=f.get('frame')
            if visibility not in ('visible','occluded','uncertain','not_visible') or kind not in ('appearance','spatial','count','absence','other') or frame not in ('observer','object','none'):
                raise WorkflowError('视觉事实的可见性、类型或参照视角无效')
            raw_box=f.get('bbox')
            if raw_box is not None and space=='normalized_1000':
                if not isinstance(raw_box,list) or len(raw_box)!=4 or any(type(x) not in (int,float) or not math.isfinite(x) or not 0<=x<=1000 for x in raw_box):raise WorkflowError('千问原生区域坐标无效')
                raw_box=[x/1000 for x in raw_box]
            region=box(raw_box) if raw_box is not None else None
            if visibility=='visible' and region is None:raise WorkflowError('可见事实必须定位原图区域')
            if kind=='spatial' and (frame=='none' or not isinstance(f.get('anchor'),str) or not f['anchor'].strip()):raise WorkflowError('空间关系必须说明参照视角和参照对象')
            b=source['source_box'];original=None if region is None else [round(b[0]+region[0]*(b[2]-b[0]),6),round(b[1]+region[1]*(b[3]-b[1]),6),round(b[0]+region[2]*(b[2]-b[0]),6),round(b[1]+region[3]*(b[3]-b[1]),6)]
            item={'local_id':str(index)+':'+fid,'image_index':index,'issue_id':source['issue_id'],'text':_text(f.get('text'),'事实'),
                'basis':_text(f.get('basis'),'可见依据'),'bbox':original,'view_bbox':region,'visibility':visibility,'kind':kind,'frame':frame,
                'anchor':f.get('anchor',''),'view_type':source['view_type'],'source_sha256':source['source_sha256'],'status':'MODEL_OBSERVATION_NOT_HUMAN_VERIFIED'}
            local[fid]=item;facts.append(item)
        if not isinstance(result.get('checks'),list):raise WorkflowError('缺少逐字段图文核验')
        used_fields=set()
        for check in result['checks']:
            if not isinstance(check,dict):raise WorkflowError('字段核验须为对象')
            field=check.get('field');status=check.get('status');ids=check.get('fact_ids')
            if field not in FIELDS or field in used_fields or status not in ('supported','contradicted','uncertain','not_provided'):
                raise WorkflowError('逐字段判断存在非法或重复字段')
            if not isinstance(ids,list) or any(not isinstance(x,str) or x not in local for x in ids) or len(ids)!=len(set(ids)):raise WorkflowError('字段判断引用了不存在或跨图事实')
            if status in ('supported','contradicted') and (not ids or any(local[i]['visibility']!='visible' for i in ids)):
                raise WorkflowError('确定性字段判断不能依赖遮挡、不可见或未知内容')
            used_fields.add(field)
            checks.append({'image_index':index,'issue_id':source['issue_id'],'field':field,'status':status,
                'local_fact_ids':[local[i]['local_id'] for i in ids],'reason':_text(check.get('reason'),'字段依据'),'view_type':source['view_type']})
    return {'contract':VERSION,'input_coordinate_space':space,'facts':facts,'field_checks':checks,'observations':[f['text'] for f in facts],
        'uncertainties':value['uncertainties'],'conflicts':value['conflicts'],'contrast_check':value['contrast_check'],'views':views}


def cite(result,event_id):
    value=dict(result);facts=[];mapping={}
    for fact in result['facts']:
        key='visual:'+str(event_id)+':'+fact['local_id'];mapping[fact['local_id']]=key;facts.append(fact|{'citation_id':key})
    value['facts']=facts
    value['field_checks']=[c|{'fact_citations':[mapping[i] for i in c['local_fact_ids']]} for c in result['field_checks']]
    value['citations']=['visual:'+str(event_id),*mapping.values()]
    return value


def approval_issues(result,issue,payload_hash):
    reasons=[]
    if result.get('contract')!=VERSION:return ['缺少新版逐条视觉证据']
    if result.get('payload_sha256')!=payload_hash:return ['视觉复核不对应当前标注内容']
    facts={f['citation_id']:f for f in result['facts']}
    expected={'caption':'supported','fact':'supported','evidence':'supported','contrast':'contradicted'}
    for field,status in expected.items():
        candidates=[c for c in result['field_checks'] if c['issue_id']==issue and c['view_type']=='full' and c['field']==field]
        if len(candidates)!=1 or candidates[0]['status']!=status:
            reasons.append(field+' 缺少全图的明确核验');continue
        for citation in candidates[0]['fact_citations']:
            f=facts[citation]
            if f['visibility']!='visible' or not f['bbox']:reasons.append(field+' 存在不可见或未定位事实')
            if f['kind']=='absence':reasons.append(field+' 含不存在断言，须人工确认观察范围')
    return sorted(set(reasons))
