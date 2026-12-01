"""Bounded Commons discovery for the approved static-photo showcase batches.

Only individual JPEG/PNG photos explicitly marked CC0 are downloaded. No model
calls. Results are candidates, never human gold or real model failures.
"""
import hashlib,html,io,json,re,sys,urllib.parse
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from PIL import Image,ImageDraw
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from tools.prepare_scenario_images import fetch

QUERIES=['table','chairs','bicycle','bench','kitchen','fruit','desk','cups','shelves','books']


def search(term):
    params=urllib.parse.urlencode({'action':'query','format':'json','generator':'search','gsrnamespace':6,
        'gsrsearch':'incategory:"CC-Zero" filetype:bitmap intitle:'+term,'gsrlimit':5,
        'prop':'imageinfo','iiprop':'url|extmetadata','iiurlwidth':960})
    raw=fetch('https://commons.wikimedia.org/w/api.php?'+params,600_000)
    data=json.loads(raw)
    return term,raw,list(data.get('query',{}).get('pages',{}).values())


def main(destination):
    dest=Path(destination).resolve();dest.mkdir(parents=True,exist_ok=True)
    pages={}
    with ThreadPoolExecutor(max_workers=3) as pool:
        for term,raw,items in pool.map(search,QUERIES):
            (dest/('search-'+term+'.json')).write_bytes(raw)
            for page in items:pages.setdefault(page['pageid'],page|{'query':term})
    records=[];failures=[]
    for page in pages.values():
        key='WM-'+str(page['pageid']);info=page.get('imageinfo',[{}])[0];details=info.get('extmetadata',{})
        value=lambda name:html.unescape(re.sub('<[^>]+>','',details.get(name,{}).get('value','')))
        if value('LicenseShortName')!='CC0' or not re.search(r'\.(jpg|jpeg|png)$',page['title'],re.I):continue
        if len(records)>=40:break
        url=info.get('thumburl') or info['url'];file=dest/(key+('.png' if page['title'].lower().endswith('.png') else '.jpg'))
        try:
            raw=file.read_bytes() if file.exists() else fetch(url,2_000_000)
            with Image.open(io.BytesIO(raw)) as image:
                if image.format not in ('JPEG','PNG') or getattr(image,'n_frames',1)!=1 or min(image.size)<250:continue
                size=image.size;image.verify()
            file.write_bytes(raw)
            metadata=dest/(key+'.source.json');metadata.write_bytes(json.dumps(page,ensure_ascii=False,indent=2).encode('utf-8'))
            records.append({'id':key,'filename':file.name,'title':page['title'],'family':'commons:'+str(page['pageid']),
                'source_url':info['descriptionurl'],'download_url':url,'original_url':info['url'],
                'license':'CC0','license_url':value('LicenseUrl'),'author':value('Artist'),
                'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw),'dimensions':size,
                'source_metadata':metadata.name,'source_metadata_sha256':hashlib.sha256(metadata.read_bytes()).hexdigest(),
                'changes':'Commons-provided thumbnail; no local crop, mirror or content edit','query':page['query'],
                'external_model_transmission':'NOT_AUTHORIZED','gold_status':'NOT_HUMAN_CONFIRMED'})
            print(key,page['title'],flush=True)
        except Exception as exc:failures.append({'id':key,'reason':type(exc).__name__+': '+str(exc)})
    (dest/'candidates.json').write_bytes(json.dumps({'items':records,'failures':failures},ensure_ascii=False,indent=2).encode('utf-8'))
    for start in range(0,len(records),12):
        sheet=Image.new('RGB',(1440,1080),'#f5f7fa');draw=ImageDraw.Draw(sheet)
        for j,item in enumerate(records[start:start+12]):
            with Image.open(dest/item['filename']) as image:
                image=image.convert('RGB');image.thumbnail((345,310))
                x=(j%4)*360;y=(j//4)*360;sheet.paste(image,(x+(350-image.width)//2,y+25))
                draw.text((x+8,y+4),str(start+j+1)+' '+item['id'],fill='#142336')
        sheet.save(dest/('contact-'+str(start//12+1)+'.jpg'))
    print('Candidates',len(records),'failures',len(failures),flush=True)


if __name__=='__main__':main(sys.argv[1])
