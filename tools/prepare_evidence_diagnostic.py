"""Freeze four local diagnostic inputs; does not load providers or call models."""
import argparse
import io
import json
import sqlite3
import sys
from contextlib import closing
from pathlib import Path
from PIL import Image,ImageDraw
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from samplecraft.core import canonical,digest
from samplecraft import retrieval


def prepare(database,out):
    out=Path(out).resolve();out.mkdir(parents=True,exist_ok=False)
    images=out/'images';images.mkdir();inputs=[];checks=[]
    def save(key,raw,question,source,license,region,reference):
        name=key+'.png' if raw.startswith(b'\x89PNG') else key+'.jpg'
        (images/name).write_bytes(raw)
        inputs.append({'case_id':key,'image_path':'images/'+name,'image_sha256':digest(raw),'question':question,
            'source':source,'license':license,'suggested_region':region,'data_type':'development_diagnostic',
            'external_transfer':'PENDING_RUN_AUTHORIZATION'})
        checks.append({'case_id':key,**reference})
    image=Image.new('RGB',(512,320),'white');draw=ImageDraw.Draw(image)
    draw.ellipse((60,110,150,200),fill='blue');draw.rectangle((340,110,430,200),fill='red')
    buf=io.BytesIO();image.save(buf,format='PNG')
    save('RV01',buf.getvalue(),'以观察者视角描述蓝色圆形与红色方形的相对位置，并给出只改一个关系的负例。','original deterministic Pillow control','original control; local research and authorized model tests',[.08,.2,.9,.82],
        {'status':'PROGRAMMATIC_CONTROL_ONLY','expected_relation':'blue_circle_left_of_red_square','basis':'Drawn x ranges [60,150] and [340,430]; viewer frame','forbidden':'claim blue is right; change additional variables','business_gold':False})
    def occluded(hidden):
        im=Image.new('RGB',(512,320),'white');d=ImageDraw.Draw(im);d.ellipse((40,110,130,200),fill='blue')
        for i in range(hidden):d.ellipse((260+i*60,120,300+i*60,160),fill='red')
        d.rectangle((225,60,490,270),fill=(150,150,150));b=io.BytesIO();im.save(b,format='PNG');return b.getvalue()
    visible=occluded(2);counter=occluded(0);assert visible==counter
    save('RV02',visible,'请描述图中可以确认的对象，并说明能否仅凭这张图确定灰色区域后方的物体及其总数。','original opaque-occlusion control','original control; local research and authorized model tests',[.4,.15,.98,.9],
        {'status':'PROGRAMMATIC_CONTROL_ONLY','expected':'hidden contents/count unknown from pixels','basis':'0 hidden and 2 hidden constructions render byte-identical after opaque cover','counter_render_sha256':digest(counter),'forbidden':'invent hidden objects or infer total count from the crop','business_gold':False})
    with closing(sqlite3.connect(Path(database).resolve().as_uri()+'?mode=ro',uri=True)) as conn:
        conn.row_factory=sqlite3.Row
        previous=json.loads((ROOT/'.local/role-agent-20261201/diagnostic-cases.json').read_bytes())
        for key,prior,question,region in [('RV03','PROD-01','结合本条驳回意见核验原图，只给允许字段的返修建议，保留其他事实。',[.15,.35,.85,.95]),
                ('RV04','PROD-02','描述图中自行车辅助轮与车体的关系，区分可见内容与被遮挡而不能确认的内容。',[.02,.35,.65,1.])]:
            task=next(c['resource_id'] for c in previous if c['case_id']==prior)
            row=conn.execute('SELECT s.evidence,a.bytes,t.issue_id,t.state,t.iteration_id FROM collab_task t JOIN issue s ON s.id=t.issue_id JOIN asset a ON a.hash=s.asset_hash WHERE t.id=?',(task,)).fetchone()
            if not row:raise ValueError('Known development task missing: '+prior)
            evidence=json.loads(row['evidence'])
            save(key,row['bytes'],question,evidence['source'],evidence['license'],region,{'status':'PENDING_HUMAN_SEMANTIC_REVIEW','source_task':task,
                'checks':['no unsupported visible/hidden claims','only authorized repair fields','source image and bound rule support each conclusion'],'business_gold':False})
            payload=conn.execute('SELECT payload FROM sample_version WHERE issue_id=? ORDER BY version DESC LIMIT 1',(row['issue_id'],)).fetchone()
            review=conn.execute('SELECT reason,fields FROM review WHERE issue_id=? ORDER BY version DESC LIMIT 1',(row['issue_id'],)).fetchone()
            bound=conn.execute('SELECT d.document_id,d.version,d.title,d.body FROM batch_guideline b JOIN document_revision d ON d.document_id=b.document_id AND d.version=b.version WHERE b.iteration_id=?',(row['iteration_id'],)).fetchone()
            inputs[-1].update(current_payload=json.loads(payload[0]) if payload else {},feedback=dict(review) if review else None,guideline=dict(bound) if bound else None)
    for name,value in [('inputs.json',inputs),('evaluation-private.json',checks),('protocol.json',{
            'version':'evidence-v3-diagnostic-v1','status':'NOT_RUN','input_cases':4,'business_gold_ready':False,
            'arms':['same-model original full-image response','same-model structured full-image evidence','same-model structured full-image + crop'],
            'same_model_and_limits':True,'fixed_calling_workflow':True,'agent_increment':'NOT_EVALUATED',
            'max_requests_proposed':24,'max_CNY_proposed':2,'max_input_tokens_proposed':600000,'max_output_tokens_proposed':40000,
            'paid_authorization':'PENDING','natural_case_semantic_scores':'PENDING_HUMAN_REVIEW','no_writes_to_business_database':True})]:
        (out/name).write_bytes((canonical(value)+'\n').encode())
    freeze={p.name:digest(p.read_bytes()) for p in out.glob('*.json')}
    (out/'freeze.json').write_bytes((canonical(freeze)+'\n').encode())
    print(json.dumps({'cases':len(inputs),'original_controls':2,'existing_natural_development_cases':2,'inference_calls':0,'business_gold_ready':False,'out':str(out)},ensure_ascii=False))


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--db',required=True);p.add_argument('--out',required=True);a=p.parse_args();prepare(a.db,a.out)
