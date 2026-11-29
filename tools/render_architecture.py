"""Render static project documentation with existing Pillow. No app/API code."""
from pathlib import Path
from html import escape
import math,json
from PIL import Image,ImageDraw,ImageFont

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'docs/diagrams'
W,H=1920,1550
INK='#18334d';BLUE='#245f96';MUTED='#53677b';PALE='#edf4fa'
im=Image.new('RGB',(W,H),'white');draw=ImageDraw.Draw(im)
svg=[f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" role="img"><title>简化运行架构</title><desc>五个内部运行或存储单元，以及按任务路由的外部模型接口。独立评价不作为常驻服务。</desc><rect width="100%" height="100%" fill="white"/>']
nodes={};bounds=[]
def text(x,y,s,size=24,bold=False,center=False,color=INK):
    f=ImageFont.truetype('C:/Windows/Fonts/msyhbd.ttc' if bold else 'C:/Windows/Fonts/msyh.ttc',size)
    for i,line in enumerate(s.split('\n')):
        yy=y+i*(size+11);tw=draw.textlength(line,font=f);xx=x-tw/2 if center else x
        assert 0<=xx and xx+tw<W and 0<=yy and yy+size+8<H,(line,xx,yy,tw)
        draw.text((xx,yy),line,font=f,fill=color)
        svg.append(f'<text x="{x}" y="{yy+size}" text-anchor="{"middle" if center else "start"}" fill="{color}" font-family="Microsoft YaHei,sans-serif" font-size="{size}" font-weight="{600 if bold else 400}">{escape(line)}</text>')
        bounds.append([xx,yy,tw,size+8])
def box(k,x,y,w,h,title,body,fill=PALE):
    nodes[k]=(x,y,w,h)
    draw.rounded_rectangle((x,y,x+w,y+h),radius=13,fill=fill,outline=BLUE,width=2)
    svg.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="13" fill="{fill}" stroke="{BLUE}" stroke-width="2"/>')
    lines=body.count('\n')+1;total=37+lines*33
    ty=y+(h-total)/2;text(x+w/2,ty,title,28,True,True)
    text(x+w/2,ty+45,body,22,center=True,color=MUTED)
def line(pts,label='',xy=None):
    draw.line(pts,fill=MUTED,width=3,joint='curve');svg.append('<polyline points="'+' '.join(f'{x},{y}' for x,y in pts)+f'" fill="none" stroke="{MUTED}" stroke-width="2.5"/>')
    x,y=pts[-1];px,py=pts[-2];a=math.atan2(y-py,x-px)
    p=[(x,y),(x-15*math.cos(a)+7*math.sin(a),y-15*math.sin(a)-7*math.cos(a)),(x-15*math.cos(a)-7*math.sin(a),y-15*math.sin(a)+7*math.cos(a))]
    draw.polygon(p,fill=MUTED);svg.append('<polygon points="'+' '.join(f'{xx},{yy}' for xx,yy in p)+f'" fill="{MUTED}"/>')
    if label:text(*xy,label,22,center=True)

text(45,30,'SampleCraft AI｜简化运行架构',38,True)
text(45,95,'候选设计，未实现。运行系统只保留五个内部单元；模型按接口使用，离线评价另行触发。',24,color=MUTED)
draw.rectangle((55,320,1365,1400),outline=BLUE,width=2)
svg.append(f'<rect x="55" y="320" width="1310" height="1080" fill="none" stroke="{BLUE}" stroke-width="2" stroke-dasharray="10 7"/>')
text(80,335,'本项目运行边界｜单人原型',25,True)
box('user',565,165,580,110,'负责人 / 生产者 / 复核者','按职责操作，实际操作者可以是同一人','#eaf5ef')
box('web',580,400,550,120,'网页工作台','问题、生产单、样本、版本、效果记录')
box('api',580,650,550,150,'单体业务后端','权限、版本、审批、审核、导入与交付')
box('worker',580,925,550,160,'一个后台任务进程','固定AI与Agent为内部可切换策略\n持久状态、预算、失败和检查点')
box('db',100,1200,550,160,'SQLite 文件','业务数据与任务队列\n单人原型无需数据库服务器')
box('files',780,1200,550,160,'本地文件存储','原图、版本快照、交付manifest\n实际输出与轨迹')
box('models',1440,685,420,230,'外部模型接口','按任务路由文字 / 静态图\nDeepSeek / 千问为候选\n前端不提供API接入入口','#f1edfa')
line([(855,275),(855,400)],'浏览器访问',(1035,320))
line([(855,520),(855,650)],'请求与进度 [HTTP / JSON]',(1020,570))
line([(580,725),(220,725),(220,1200)],'写业务 / 任务入队 [SQL]',(360,835))
line([(580,1005),(450,1005),(450,1155),(490,1155),(490,1200)],'领任务 / 写结果 [SQL]',(280,1110))
line([(1130,725),(1280,725),(1280,1200)],'上传、预览、发布 [文件读写]',(1110,850))
line([(855,1085),(855,1200)],'素材与任务产物 [文件读写]',(1040,1130))
line([(1130,1005),(1405,1005),(1405,800),(1440,800)],'文字 / 静态图、工具请求与结果 [HTTPS]',(1525,1060))
text(75,1440,'独立评价：冻结输入与金标准 → 按需运行离线脚本 → 保存真实输出与评分 → 人工决定。',24,True)
text(75,1490,'评价权限隔离仍保留；不自建多Agent/模型服务/队列中间件。禁止视频；本轮无产品开发或模型调用。',22,color=MUTED)
svg.append('</svg>');OUT.mkdir(parents=True,exist_ok=True)
(OUT/'runtime-architecture.svg').write_bytes('\n'.join(svg).encode('utf-8'))
im.save(OUT/'runtime-architecture.png')
(OUT/'runtime-architecture.layout.json').write_bytes(json.dumps({'size':[W,H],'nodes':nodes,'text_bounds':bounds,'scope':'STATIC_DOCUMENTATION_ONLY'},ensure_ascii=False,indent=2).encode('utf-8'))
print(json.dumps({'image':[W,H],'nodes_including_actor_and_external_model':len(nodes),'text_items':len(bounds)},ensure_ascii=False))
