"""Personal profile and permission-first resource contracts. No model inference."""
import base64
import binascii
import io
import json
import re
import uuid
from urllib.parse import parse_qs,urlsplit
from PIL import Image, UnidentifiedImageError
from . import identity,access
from .core import canonical,digest,now,require_text,WorkflowError,verify_image

ID=r'([a-f0-9]{32})'
SCOPES={'platform','project','roles','task','private','restricted'}


def knowledge_context(conn,actor,document_ids):
    """No unauthorised text or citations enter a model context; no cache or inference."""
    for key in document_ids: access.require(conn,actor,'document',key,'summarize')
    result=[]
    for key in document_ids:
        access.require(conn,actor,'document',key,'read')
        row=conn.execute('SELECT id,title,body,version FROM knowledge_document WHERE id=?',(key,)).fetchone()
        result.append(dict(row))
    return result


def _image(value,avatar=False):
    if not isinstance(value,str) or len(value)>(350_000 if avatar else 22_400_000): raise WorkflowError('图片超过大小限制')
    try: raw=base64.b64decode(value,validate=True)
    except (ValueError,binascii.Error): raise WorkflowError('图片编码无效')
    if len(raw)>(256*1024 if avatar else 16*1024*1024): raise WorkflowError('图片超过大小限制')
    verify_image(raw)
    try:
        with Image.open(io.BytesIO(raw)) as image:
            if getattr(image,'n_frames',1)!=1 or image.width*image.height>16_000_000: raise WorkflowError('仅允许受限大小的静态图片')
            if avatar:
                image=image.convert('RGB'); image.thumbnail((96,96))
                output=io.BytesIO(); image.save(output,format='PNG'); raw=output.getvalue()
    except (UnidentifiedImageError,OSError): raise WorkflowError('图片内容无效')
    return raw


def get(conn,user,path,address):
    actor=user['id']; query=parse_qs(urlsplit(address).query)
    if path=='/api/profile':
        return ({'username':user['username'],'nickname':user['nickname'],'has_avatar':bool(user['has_avatar']),
            'platform_admin':bool(user['admin'])},'json')
    if path=='/api/profile/avatar':
        row=conn.execute('SELECT avatar FROM account WHERE id=?',(actor,)).fetchone()
        if not row['avatar']: raise identity.AccessError(404,'资源不可用')
        return (row['avatar'],'image/png')
    match=re.fullmatch(f'/api/tasks/{ID}/draft',path)
    if match:
        access.require(conn,actor,'task',match[1],'create_draft')
        if query.get('owner',[actor])[0]!=actor: identity.forbidden()
        row=conn.execute('SELECT payload,updated_at FROM private_draft WHERE task_id=? AND owner=?',(match[1],actor)).fetchone()
        return ({'draft':json.loads(row['payload']) if row else None,'updated_at':row['updated_at'] if row else None},'json')
    if path in ('/api/documents','/api/knowledge/search','/api/conversations'):
        kind='conversation' if path=='/api/conversations' else 'document'
        table='ai_conversation' if kind=='conversation' else 'knowledge_document'
        result=[]
        for row in conn.execute(f'SELECT * FROM {table} ORDER BY created_at DESC'):
            # Filter before search/ranking/counting or exposing metadata.
            if not access.decide(conn,actor,kind,row['id'],'discover').allowed: continue
            if query.get('project') and row['project_id']!=query['project'][0] and not(kind=='document' and row['access_scope']=='platform'): continue
            if query.get('query') and query['query'][0].lower() not in (row['title']+' '+(row['body'] if kind=='document' else '')).lower(): continue
            access.require(conn,actor,kind,row['id'],'read')
            item=dict(row)
            if kind=='conversation': item.pop('messages')
            else: item.pop('body')
            result.append(item)
        return ({'items':result,'total':len(result)},'json')
    match=re.fullmatch(f'/api/(documents|conversations)/{ID}',path)
    if match:
        kind='document' if match[1]=='documents' else 'conversation'
        access.require(conn,actor,kind,match[2],'read')
        table='knowledge_document' if kind=='document' else 'ai_conversation'
        result=dict(conn.execute(f'SELECT * FROM {table} WHERE id=?',(match[2],)).fetchone())
        if kind=='conversation':
            from .workbench import readable_messages
            result['messages']=readable_messages(conn,actor,json.loads(result['messages']))
            result['attachments']=[dict(r) for r in conn.execute('SELECT id,media_type FROM conversation_attachment WHERE conversation_id=?',(match[2],))]
        return (result,'json')
    match=re.fullmatch(f'/api/chunks/{ID}',path)
    if match:
        row=conn.execute('SELECT * FROM knowledge_chunk WHERE id=?',(match[1],)).fetchone()
        access.require(conn,actor,'document',row['document_id'] if row else '', 'read')
        parent=conn.execute('SELECT version FROM knowledge_document WHERE id=?',(row['document_id'],)).fetchone()
        if row['document_version']!=parent['version']: identity.forbidden()
        return (dict(row),'json')
    match=re.fullmatch(f'/api/conversations/{ID}/attachments/{ID}',path)
    if match:
        access.require(conn,actor,'conversation',match[1],'read')
        row=conn.execute('SELECT content,media_type FROM conversation_attachment WHERE id=? AND conversation_id=?',(match[2],match[1])).fetchone()
        if not row: identity.forbidden()
        return (row['content'],row['media_type'])
    return None


def post(conn,user,path,data):
    actor=user['id']
    if path=='/api/profile':
        nickname=require_text(data,'nickname')
        if len(nickname)>40: raise WorkflowError('昵称最多40字')
        conn.execute('UPDATE account SET nickname=? WHERE id=?',(nickname,actor))
        if data.get('avatar_base64') is not None:
            raw=_image(data['avatar_base64'],True)
            conn.execute("UPDATE account SET avatar=?,avatar_type='image/png' WHERE id=?",(raw,actor))
        identity.audit(conn,actor,None,'profile.update',actor)
        return {'ok':True}
    match=re.fullmatch(f'/api/tasks/{ID}/draft',path)
    if match:
        access.require(conn,actor,'task',match[1],'create_draft')
        task=conn.execute('SELECT * FROM collab_task WHERE id=?',(match[1],)).fetchone()
        if task['state'] not in ('PENDING','ACCEPTED','IN_PROGRESS','REWORK') or task['kind']!='sample' or task['blocked']: raise WorkflowError('当前任务不能保存私人草稿')
        value=data.get('payload')
        if not isinstance(value,dict) or set(value)-{'caption','contrast','fact','evidence'} or any(not isinstance(x,str) or len(x)>12000 for x in value.values()):
            raise WorkflowError('草稿字段无效')
        current=conn.execute('SELECT version,payload FROM sample_version WHERE issue_id=? ORDER BY version DESC LIMIT 1',(task['issue_id'],)).fetchone()
        if current:
            review=conn.execute('SELECT decision,fields FROM review WHERE issue_id=? AND version=?',(task['issue_id'],current['version'])).fetchone()
            if not review or review['decision']!='REWORK':raise WorkflowError('已提交内容须在获准返修后才能修改')
            original=json.loads(current['payload']);allowed=set(json.loads(review['fields']))
            if any(k not in allowed and v!=original.get(k) for k,v in value.items()):raise WorkflowError('草稿包含未授权的返修字段')
        conn.execute('INSERT INTO private_draft VALUES (?,?,?,?) ON CONFLICT(task_id,owner) DO UPDATE SET payload=excluded.payload,updated_at=excluded.updated_at',
            (match[1],actor,canonical(value),now()))
        return {'ok':True}
    if path in ('/api/documents','/api/conversations'):
        project=data.get('project_id') or None
        if project: access.require(conn,actor,'project',project,'read')
        key=uuid.uuid4().hex; title=require_text(data,'title')
        if len(title)>150: raise WorkflowError('标题最多150字')
        if path=='/api/conversations':
            if data.get('mode','assistant') not in ('assistant','copilot'): raise WorkflowError('助手模式无效')
            conn.execute("INSERT INTO ai_conversation(id,owner,project_id,title,created_at,updated_at) VALUES (?,?,?,?,?,?)",(key,actor,project,title,now(),now()))
            conn.execute('UPDATE ai_conversation SET mode=? WHERE id=?',(data.get('mode','assistant'),key))
        else:
            body=require_text(data,'body')
            if len(body)>60000: raise WorkflowError('文档过长')
            classification=data.get('classification','normal')
            if classification not in ('normal','restricted','holdout_gold'): raise WorkflowError('资料分类无效')
            platform=data.get('access_scope')=='platform'
            if platform and (not user['admin'] or data.get('confirm') is not True or classification!='normal' or project): identity.forbidden()
            conn.execute('INSERT INTO knowledge_document VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                (key,actor,project,data.get('document_type','note'),'platform' if platform else 'private','[]',classification,1,'approved' if platform else 'draft',
                 str(data.get('source','user-authored'))[:1000],title,body,None,now(),now()))
        return {'id':key,'status':'draft','inference':'NOT_RUN'}
    match=re.fullmatch(f'/api/(documents|conversations)/{ID}/([a-z-]+)',path)
    if not match: return None
    family,key,action=match.groups(); kind='document' if family=='documents' else 'conversation'
    table='knowledge_document' if kind=='document' else 'ai_conversation'
    access.require(conn,actor,kind,key,'approve' if action=='publish' else 'manage')
    row=conn.execute(f'SELECT * FROM {table} WHERE id=?',(key,)).fetchone()
    if kind=='conversation':
        if action=='message':
            messages=json.loads(row['messages']); text=require_text(data,'text')
            if len(text)>12000 or len(messages)>=100: raise WorkflowError('对话超过准备接口限制')
            messages.append({'role':'user','text':text,'created_at':now()})
            conn.execute('UPDATE ai_conversation SET messages=?,updated_at=? WHERE id=?',(canonical(messages),now(),key))
        elif action=='share':
            if data.get('confirm') is not True or not row['project_id']: raise WorkflowError('明确确认后才能分享至关联项目')
            conn.execute("UPDATE ai_conversation SET access_scope=?,updated_at=? WHERE id=?",('project' if data.get('shared') is True else 'private',now(),key))
        elif action=='archive': conn.execute('UPDATE ai_conversation SET archived=?,updated_at=? WHERE id=?',(int(data.get('archived',True)),now(),key))
        elif action=='delete':
            conn.execute('DELETE FROM conversation_attachment WHERE conversation_id=?',(key,))
            conn.execute('DELETE FROM ai_conversation WHERE id=?',(key,))
        elif action=='attachments':
            raw=_image(data.get('image_base64')); extension=verify_image(raw)[1]
            aid=uuid.uuid4().hex
            conn.execute('INSERT INTO conversation_attachment VALUES (?,?,?,?,?,?)',(aid,key,actor,digest(raw),{'png':'image/png','jpg':'image/jpeg','webp':'image/webp'}[extension],raw))
            return {'id':aid,'sha256':digest(raw),'saved_as_asset':False}
        elif action=='promote':
            if data.get('confirm') is not True or not row['project_id']: raise WorkflowError('需确认选定内容及项目')
            messages=json.loads(row['messages']); indices=data.get('message_indices')
            if not isinstance(indices,list) or not indices or any(type(i) is not int or not 0<=i<len(messages) for i in indices): raise WorkflowError('请选择有效消息')
            text='\n'.join(messages[i]['text'] for i in indices)
            created=post(conn,user,'/api/documents',{'project_id':row['project_id'],'title':require_text(data,'title'),'body':text,
                'source':'selected-conversation-content:'+digest(canonical([messages[i] for i in indices]).encode())})
            # Remains a private knowledge draft; separate scope submission and review are required.
            return created
        else: raise WorkflowError('对话操作无效')
    else:
        if action=='submit':
            scope=data.get('access_scope'); roles=data.get('allowed_roles',[]); task=data.get('task_id')
            if scope not in SCOPES-{'private','platform'} or not row['project_id'] or data.get('confirm') is not True:
                raise WorkflowError('请选择关联项目的访问范围并明确确认')
            if not isinstance(roles,list) or set(roles)-set(identity.ROLES) or (scope=='roles' and not roles): raise WorkflowError('指定岗位无效')
            if scope=='task':
                d=access.require(conn,actor,'task',task,'read')
                if d.project_id!=row['project_id']: identity.forbidden()
            conn.execute('UPDATE knowledge_document SET access_scope=?,allowed_roles=?,task_id=?,status=?,updated_at=? WHERE id=?',
                (scope,canonical(roles),task if scope=='task' else None,'submitted',now(),key))
        elif action=='publish':
            conn.execute("UPDATE knowledge_document SET status='approved',updated_at=? WHERE id=?",(now(),key))
        else: raise WorkflowError('文档操作无效')
    identity.audit(conn,actor,row['project_id'],kind+'.'+action,key)
    return {'ok':True}
