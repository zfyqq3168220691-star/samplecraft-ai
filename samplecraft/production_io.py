"""Role-scoped CSV/XLSX exchange. Imports are private drafts, never approvals."""
import base64
import csv
import hashlib
import io
import json
import re
import zipfile
from . import access,identity,tasks
from .core import WorkflowError,canonical,now,sample_payload

FIELDS=('caption','contrast','fact','evidence')
HEADERS=('task_id','base_version')+FIELDS
INTAKE_HEADERS=('filename','title','source','license','family')
HEADER_LABELS={HEADERS:('任务编号','原始版本','正确描述','反例描述','标注事实','图中依据'),
    INTAKE_HEADERS:('文件名','任务名称','来源链接或授权记录','许可与使用范围','图片家族')}
MAX_ROWS=500


def encoded(content,name,media):
    return {'filename':name,'media_type':media,'content_base64':base64.b64encode(content).decode('ascii')}


def spreadsheet(headers,rows,fmt,name):
    # Spreadsheet formula injection is prevented in both CSV and XLSX output.
    def safe(v):
        text='' if v is None else str(v)
        return "'"+text if text.lstrip().startswith(('=','+','-','@','\t','\r')) else text
    rows=[[safe(v) for v in row] for row in rows]
    if fmt=='xlsx':
        try:from openpyxl import Workbook
        except ImportError:raise WorkflowError('当前环境不支持Excel读写，请改用CSV')
        book=Workbook();sheet=book.active;sheet.title='Tasks';sheet.append(list(headers))
        for row in rows:sheet.append(row)
        sheet.freeze_panes='A2';sheet.auto_filter.ref=sheet.dimensions
        for col in sheet.columns:sheet.column_dimensions[col[0].column_letter].width=24
        out=io.BytesIO();book.save(out)
        return encoded(out.getvalue(),name+'.xlsx','application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    if fmt!='csv':raise WorkflowError('仅支持CSV或XLSX')
    out=io.StringIO(newline='');writer=csv.writer(out);writer.writerow(headers);writer.writerows(rows)
    return encoded(out.getvalue().encode('utf-8-sig'),name+'.csv','text/csv;charset=utf-8')


def export(workspace,conn,actor,project,params):
    kind=params.get('kind','template');fmt=params.get('format','csv');batch=params.get('batch')
    roles=identity.roles(conn,actor,project)
    identity.require_role(conn,actor,project,*identity.ROLES)
    if kind=='intake-template':
        identity.require_role(conn,actor,project,'operations')
        return spreadsheet(HEADER_LABELS[INTAKE_HEADERS],[],fmt,'image-intake-template')
    if kind=='delivery':
        key=params.get('delivery');access.require(conn,actor,'delivery',key,'export')
        found=conn.execute('''SELECT d.manifest FROM batch_delivery d JOIN project_iteration p ON p.iteration_id=d.iteration_id
            WHERE d.id=? AND p.project_id=?''',(key,project)).fetchone()
        if not found:identity.forbidden()
        members=json.loads(found[0])['members']
        if fmt=='jsonl':
            return encoded(('\n'.join(canonical(m) for m in members)+'\n').encode('utf-8'),'delivered-annotations.jsonl','application/x-ndjson')
        return spreadsheet(('record_id','version')+FIELDS+('image_sha256',),
            [[m['issue_id'],m['version']]+[m['sample'][f] for f in FIELDS]+[m['asset_sha256']] for m in members],fmt,'delivered-annotations')
    if kind=='progress':
        identity.require_role(conn,actor,project,'operations')
        params=[project];where='p.project_id=?'
        if batch:where+=' AND i.id=?';params.append(batch)
        records=conn.execute('''SELECT i.title AS batch,s.evidence,t.id,t.state,t.review_policy,t.blocked,
            a.username AS assignee,q.username AS reviewer,
            COALESCE((SELECT MAX(version) FROM sample_version WHERE issue_id=s.id),0) AS version
            FROM project_iteration p JOIN iteration i ON i.id=p.iteration_id JOIN iteration_item x ON x.iteration_id=i.id
            JOIN issue s ON s.id=x.issue_id LEFT JOIN collab_task t ON t.issue_id=s.id
            LEFT JOIN account a ON a.id=t.assignee LEFT JOIN account q ON q.id=t.reviewer WHERE '''+where+' ORDER BY i.created_at,s.created_at LIMIT 501',params).fetchall()
        if len(records)>MAX_ROWS:raise WorkflowError('单次最多500条，请选择批次')
        if not records:raise WorkflowError('当前没有生产记录')
        return spreadsheet(('任务编号','所属批次','任务名称','当前进度','标注版本','标注人员','质检人员'),
            [[r['id'] or '',r['batch'],json.loads(r['evidence'])['title'],progress(dict(r)) if r['state'] else '待派工',r['version'],r['assignee'],r['reviewer']] for r in records],fmt,'production-progress')
    if kind=='progress' and 'operations' not in roles:identity.forbidden()
    if kind not in ('template','quality','progress','images'):raise WorkflowError('未知导出类型')
    if kind in ('template','images') and 'production' not in roles:identity.forbidden()
    if kind=='quality' and 'qa' not in roles:identity.forbidden()
    available=[t for t in tasks.available(conn,actor,project) if t['kind']=='sample' and (not batch or t['iteration_id']==batch)]
    if kind in ('template','images'):available=[t for t in available if t['assignee']==actor]
    if kind=='template':available=[t for t in available if t['state'] in ('PENDING','ACCEPTED','IN_PROGRESS','REWORK') and not t['blocked']]
    if kind=='quality':available=[t for t in available if t['reviewer']==actor]
    if len(available)>MAX_ROWS:raise WorkflowError('请先选择批次，单次最多500条')
    if not available:raise WorkflowError('当前没有可导出的授权任务')
    if kind=='images':
        out=io.BytesIO();total=0;manifest=[]
        with zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED) as z:
            for t in available:
                access.require(conn,actor,'task',t['id'],'export')
                ext,raw=workspace.asset(t['issue_id']);total+=len(raw)
                if total>48*1024*1024:raise WorkflowError('素材包超过48MB，请按批次拆分')
                z.writestr(t['id']+'.'+ext,raw)
                evidence=json.loads(conn.execute('SELECT evidence FROM issue WHERE id=?',(t['issue_id'],)).fetchone()[0])
                manifest.append({'task_id':t['id'],'filename':t['id']+'.'+ext,'source':evidence['source'],'license':evidence['license']})
            z.writestr('sources.json',json.dumps(manifest,ensure_ascii=False,indent=2))
        return encoded(out.getvalue(),'assigned-images.zip','application/zip')
    rows=[]
    headers=HEADERS if kind=='template' else ('task_id','batch','title','progress','version','review_stage','reason')
    if kind=='progress':headers+=('assignee','reviewer')
    if kind=='quality':headers+=FIELDS
    for t in available:
        access.require(conn,actor,'task',t['id'],'export')
        latest=workspace._latest(conn,t['issue_id']);version=latest['version'] if latest else 0
        value=json.loads(latest['payload']) if latest else {k:'' for k in FIELDS}
        if kind=='template':
            draft=conn.execute('SELECT payload FROM private_draft WHERE task_id=? AND owner=?',(t['id'],actor)).fetchone()
            if draft:value.update(json.loads(draft[0]))
            rows.append([t['id'],version]+[value[k] for k in FIELDS]);continue
        phase=2 if t['state']=='APPROVED' and t['review_policy']==2 else 1 if t['state'] in ('SUBMITTED','QA_REVIEW') else ''
        row=[t['id'],t['iteration_title'],t['task_title'],progress(t),version,phase,t['blocked'] or '']
        if kind=='progress':
            reviewer=conn.execute('SELECT username FROM account WHERE id=?',(t['reviewer'],)).fetchone()
            row += [t.get('assignee_name',''),reviewer[0] if reviewer else '']
        if kind=='quality':row += [value[k] for k in FIELDS]
        rows.append(row)
    display_headers=HEADER_LABELS.get(headers,tuple({'task_id':'任务编号','batch':'所属批次','title':'任务名称','progress':'当前进度','version':'标注版本',
        'review_stage':'审核阶段','reason':'阻塞说明','assignee':'标注人员','reviewer':'质检人员',
        'caption':'正确描述','contrast':'反例描述','fact':'标注事实','evidence':'图中依据'}.get(k,k) for k in headers))
    return spreadsheet(display_headers,rows,fmt,'annotation-template' if kind=='template' else kind+'-tasks')


def progress(task):
    if task.get('blocked'):return '已阻塞'
    if task['state']=='APPROVED':return '待二审' if task.get('review_policy')==2 else '已通过（旧流程）'
    return {'PENDING':'待标注','ACCEPTED':'待标注','IN_PROGRESS':'标注中','SUBMITTED':'待一审',
        'QA_REVIEW':'一审中','REWORK':'待返修','COMPLETED':'已完成','DECLINED':'待重新分派'}.get(task['state'],task['state'])


def parse(data,headers=HEADERS):
    value=data.get('file_base64')
    if not isinstance(value,str) or len(value)>3_000_000:raise WorkflowError('表格最多2MB')
    try:raw=base64.b64decode(value,validate=True)
    except ValueError:raise WorkflowError('表格编码无效')
    if not raw or len(raw)>2*1024*1024:raise WorkflowError('表格最多2MB')
    if data.get('format')=='xlsx':
        try:from openpyxl import load_workbook
        except ImportError:raise WorkflowError('当前环境不支持Excel读写，请改用CSV')
        try:
            with zipfile.ZipFile(io.BytesIO(raw)) as z:
                if len(z.infolist())>100 or sum(x.file_size for x in z.infolist())>12*1024*1024:raise WorkflowError('工作簿解压大小超限')
            book=load_workbook(io.BytesIO(raw),read_only=True,data_only=False,keep_links=False)
            try:
                if len(book.worksheets)!=1:raise WorkflowError('导入模板只允许一个工作表')
                sheet=book.worksheets[0]
                if sheet.max_row>MAX_ROWS+1 or sheet.max_column>len(headers):raise WorkflowError('表格范围超限')
                values=[]
                for row in sheet.iter_rows():
                    if any(c.data_type=='f' for c in row):raise WorkflowError('请将公式转换为实际文字结果后导入')
                    values.append(['' if c.value is None else str(c.value) for c in row])
            finally:book.close()
        except (OSError,ValueError,zipfile.BadZipFile):raise WorkflowError('XLSX格式无效')
    elif data.get('format')=='csv':
        try:values=list(csv.reader(io.StringIO(raw.decode('utf-8-sig'))))
        except (UnicodeError,csv.Error):raise WorkflowError('请使用UTF-8 CSV')
    else:raise WorkflowError('仅支持CSV或XLSX')
    if not values or tuple(values[0]) not in (headers,HEADER_LABELS.get(headers,headers)):raise WorkflowError('请使用平台导出的模板，勿修改列名')
    rows=[r for r in values[1:] if any(str(v).strip() for v in r)]
    if not 1<=len(rows)<=MAX_ROWS:raise WorkflowError('请提供1—500条记录')
    return raw,rows


def prepare(workspace,conn,actor,project,data):
    identity.require_role(conn,actor,project,'production')
    raw,rows=parse(data);errors=[];valid=[];snapshots=[];seen=set()
    for number,row in enumerate(rows,2):
        try:
            if len(row)!=len(HEADERS):raise WorkflowError('列数不匹配')
            values=dict(zip(HEADERS,row));key=values['task_id'].strip()
            if not re.fullmatch('[a-f0-9]{32}',key) or key in seen:raise WorkflowError('任务编号无效或重复')
            seen.add(key);access.require(conn,actor,'task',key,'create_draft');task=tasks.lookup(conn,key)
            if task['project_id']!=project or task['assignee']!=actor or task['kind']!='sample':identity.forbidden()
            if task['state'] not in ('PENDING','ACCEPTED','IN_PROGRESS','REWORK') or task['blocked']:raise WorkflowError('任务不在可编辑阶段')
            latest=workspace._latest(conn,task['issue_id']);version=latest['version'] if latest else 0
            if values['base_version']!=str(version):raise WorkflowError('版本已变化，请重新下载模板')
            payload=sample_payload({k:values[k] for k in FIELDS})
            allowed=set(FIELDS)
            if latest:
                review=conn.execute('SELECT decision,fields FROM review WHERE issue_id=? AND version=?',(task['issue_id'],version)).fetchone()
                if not review or review['decision']!='REWORK':raise WorkflowError('当前提交版本未被退回，不能覆盖')
                allowed=set(json.loads(review['fields']));before=json.loads(latest['payload'])
                if any(payload[k]!=before[k] for k in FIELDS if k not in allowed):raise WorkflowError('修改超出本次返修许可字段')
            draft=conn.execute('SELECT updated_at FROM private_draft WHERE task_id=? AND owner=?',(key,actor)).fetchone()
            snapshots.append([key,version,task['state'],task['blocked'],sorted(allowed),draft[0] if draft else None])
            valid.append({'row':number,'task_id':key,'base_version':version,'payload':payload,'allowed_fields':sorted(allowed)})
        except (WorkflowError,identity.AccessError) as exc:errors.append({'row':number,'error':str(exc)})
    return {'total':len(rows),'valid_count':len(valid),'errors':errors,'rows':valid,
        'input_sha256':hashlib.sha256(raw).hexdigest(),'snapshot_sha256':hashlib.sha256(canonical(snapshots).encode()).hexdigest()}


def import_drafts(workspace,conn,actor,project,data,apply=False):
    result=prepare(workspace,conn,actor,project,data)
    if not apply:return result
    if data.get('confirm') is not True or result['errors'] or data.get('input_sha256')!=result['input_sha256'] or data.get('snapshot_sha256')!=result['snapshot_sha256']:
        raise WorkflowError('预览已过期或含错误，请重新检查后确认保存；没有写入任何记录')
    for row in result['rows']:
        task=tasks.lookup(conn,row['task_id']);payload={k:row['payload'][k] for k in row['allowed_fields']}
        conn.execute('INSERT INTO private_draft VALUES (?,?,?,?) ON CONFLICT(task_id,owner) DO UPDATE SET payload=excluded.payload,updated_at=excluded.updated_at',
            (row['task_id'],actor,canonical(payload),now()))
        if task['state']!='IN_PROGRESS':tasks._transition(conn,task,actor,'import-draft','IN_PROGRESS')
    identity.audit(conn,actor,project,'production.import-drafts',project,{'count':result['valid_count'],'sha256':result['input_sha256']})
    return {'saved':result['valid_count'],'submitted':0}
