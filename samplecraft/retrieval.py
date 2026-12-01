"""Small-corpus rule retrieval: atomic paragraphs, parent context, lexical ranking.

No embedding calls, dependencies, document rewrites or permission decisions here.
The caller must filter authorized documents before ranking.
"""
import math
import re
from collections import Counter
from .core import digest

VERSION = 'rule-retrieval-v2'
ALIASES = (
    (('左右','左边','右边','左侧','右侧','前后'), ('空间关系','参照','观察者','视角')),
    (('负例','反例','对照','contrast'), ('单变量','对照','反例')),
    (('看不见','看不清','遮住','遮挡','不可见'), ('遮挡','不确定','可见','证据不足')),
    (('驳回','返修','返工'), ('返工','修改','保留','授权')),
)


def tokens(text):
    result=re.findall(r'[a-z0-9_]+',text.lower())
    for part in re.findall(r'[\u4e00-\u9fff]+',text):
        result.extend(part[i:i+2] for i in range(len(part)-1))
        if len(part)==1:result.append(part)
    return result


def query_terms(query):
    original=set(tokens(query));expanded=set()
    for triggers,terms in ALIASES:
        if any(word in query.lower() for word in triggers):
            for term in terms:expanded.update(tokens(term))
    return {word:1.0 for word in original}|{word:0.25 for word in expanded-original}


def sections(body):
    """Keep exact line references, fenced content, tables and whole paragraphs."""
    result=[];stack=[];current=None;fence=False
    for number,line in enumerate(body.splitlines(),1):
        if line.lstrip().startswith('```'):fence=not fence
        heading=re.match(r'^(#{1,6})\s+(.+)$',line) if not fence else None
        if heading:
            level=len(heading[1])
            while stack and stack[-1]['level']>=level:stack.pop()
            current={'ordinal':len(result),'heading':heading[2].strip(),'level':level,'start':number,
                'lines':[(number,line)],'ancestors':list(stack)}
            result.append(current);stack.append(current)
        else:
            if current is None:
                current={'ordinal':0,'heading':'正文','level':0,'start':number,'lines':[],'ancestors':[]};result.append(current)
            current['lines'].append((number,line))
    return result


def paragraphs(lines):
    result=[];block=[];fence=False
    for item in lines:
        if item[1].lstrip().startswith('```'):fence=not fence
        if not item[1].strip() and not fence:
            if block:result.append(block);block=[]
        else:block.append(item)
    if block:result.append(block)
    return result


def passages(body,child_size=900):
    result=[];source_lines=body.splitlines()
    for section in sections(body):
        blocks=paragraphs(section['lines']);children=[];child=[];size=0
        for block in blocks:
            length=sum(len(line)+1 for _,line in block)
            if child and size+length>child_size:children.append(child);child=[];size=0
            child.extend(block);size+=length
        if child:children.append(child)
        for index,lines in enumerate(children):
            # Retrieval uses the small child. Generation gets the complete parent rule,
            # including its exceptions; overlong rules are flagged instead of sliced.
            parent=section['lines'];parts=[];spans=[]
            for ancestor in section['ancestors']:
                content='\n'.join(line for _,line in ancestor['lines']).strip()
                if content:parts.append(content);spans.append([ancestor['start'],ancestor['lines'][-1][0]])
            parts.append('\n'.join(line for _,line in parent).strip());spans.append([parent[0][0],parent[-1][0]])
            context='\n\n'.join(parts)
            result.append({'heading':section['heading'],'ordinal':section['ordinal'],'child':index,
                'excerpt':'\n'.join(source_lines[lines[0][0]-1:lines[-1][0]]),'body':context,'source_lines':spans,
                'matched_lines':[lines[0][0],lines[-1][0]],'needs_full_rule':len(context)>6000})
    return result


def rank(documents,query,pinned=None,limit=5):
    weights=query_terms(query);rows=[]
    for doc in documents:
        for passage in passages(doc['body']):
            row={k:doc[k] for k in ('document_id','version','title','source','status')}
            row.update(passage,source_sha256=digest(doc['body'].encode()))
            row['citation_id']='rule:'+doc['document_id']+':'+str(doc['version'])+':'+str(passage['ordinal'])+':'+str(passage['child'])
            row['_tokens']=Counter(tokens(doc['title']+' '+passage['heading']+' '+passage['excerpt']))
            rows.append(row)
    if not rows:return []
    average=sum(sum(r['_tokens'].values()) for r in rows)/len(rows) or 1
    frequencies=Counter(word for row in rows for word in row['_tokens'])
    for row in rows:
        counts=row.pop('_tokens');length=sum(counts.values());score=0
        for word,weight in weights.items():
            tf=counts[word]
            if tf:
                idf=math.log(1+(len(rows)-frequencies[word]+.5)/(frequencies[word]+.5))
                score+=weight*idf*(tf*2.2)/(tf+1.2*(.25+.75*length/average))
        row['score']=round(score,6)
    rows=[row for row in rows if row['score']>0]
    rows.sort(key=lambda r:(0 if pinned and r['document_id']==pinned['document_id'] else 1,-r['score'],r['document_id'],r['ordinal'],r['child']))
    output=[];parents=set()
    for row in rows:
        key=(row['document_id'],row['version'],row['ordinal'])
        if key in parents:continue
        parents.add(key);output.append(row)
        if len(output)>=limit:break
    return output
