"use strict";
// Uses the existing shell, HTTP session and safe DOM builders from team.js.
window.SampleCraftWorkbench=(()=>{
  const names={PRODUCE:'安排生产',CORRECT:'修正参考',WAIT:'等待补证',REFER:'转交调查'};
  const S=()=>SampleCraftShell;
  function icon(name){
    const paths={plus:'M12 5v14M5 12h14',send:'M12 19V5m-6 6 6-6 6 6',close:'m6 6 12 12M6 18 18 6',camera:'M4 7h4l2-3h4l2 3h4v13H4z M16 13a4 4 0 1 1-8 0a4 4 0 0 1 8 0',menu:'M5 7h14M5 12h14M5 17h14',chevron:'m8 10 4 4 4-4',file:'M6 3h8l4 4v14H6z M14 3v5h4',check:'m5 12 4 4 10-10'};
    const node=document.createElementNS('http://www.w3.org/2000/svg','svg');
    for(const [k,v] of Object.entries({viewBox:'0 0 24 24',width:'20',height:'20',fill:'none',stroke:'currentColor','stroke-width':'1.7','stroke-linecap':'round','stroke-linejoin':'round','aria-hidden':'true'}))node.setAttribute(k,v);
    const path=document.createElementNS(node.namespaceURI,'path');path.setAttribute('d',paths[name] || paths.file);node.append(path);return node;
  }
  const textLink=(label,action)=>{const b=control(label,action);b.className='text-link';return b;};
  function recordName(item){return S().recordTitle(item.evidence.title,item.evidence.accepted_fact,item.issue_id);}
  function groupName(batch,name){const item=batch.items.find(x=>x.group_name===name);return /^问题组\d+$|^证据不足$/.test(name) && item?recordName(item):name;}
  function rowName(row){return row.record_title?S().recordTitle(row.record_title,row.record_fact,row.record_id)+(row.count>1?' 等'+row.count+'条':''):
    (/^问题组\d+$|^证据不足$/.test(row.title)?'图文关系待核实':row.title);}
  function batchLink(project,id,title,key='planning'){return textLink(S().batchTitle(title),()=>batchDetail(project,id,key));}
  async function batchDetail(project,id,key='planning'){
    const batch=await request('/api/iterations/'+id);
    if(batch.delivery){location.assign(projectUrl(project,'#release/'+batch.delivery.id));return;}
    if(key==='triage' || !batch.groups.some(g=>g.disposition==='PRODUCE')){
      const frame=drawer(S().batchTitle(batch.title));
      frame.body.append(para('当前批次待核实记录'),compactTable(['图文记录','当前处理','操作'],batch.items.map(item=>{
        const group=batch.groups.find(g=>g.name===item.group_name),row={id:batch.id+':'+item.group_name,batch_id:id,title:item.group_name};
        return [textLink(recordName(item),()=>{frame.dialog.close();return detail(project,'triage',row);}),names[group?.disposition] || '待核实',control('核实记录',()=>{frame.dialog.close();return detail(project,'triage',row);})];
      })));return;
    }
    return detail(project,key,{batch_id:id,id,title:batch.title});
  }
  function control(label,callback,primary=false){const b=btn(label);if(primary)b.className='primary';b.onclick=()=>run(b,callback);return b;}
  function select(label,items,value=''){const node=el('select',{'aria-label':label},...items.map(([id,name])=>el('option',{value:id},name)));node.value=value;return node;}
  function drawer(title){
    const dialog=el('dialog',{class:'work-drawer'}),body=el('div',{class:'drawer-body'}),close=btn('关闭');
    close.className='drawer-close';close.onclick=()=>dialog.close();
    dialog.append(el('header',{class:'drawer-heading'},el('h2',{},title),close),body);
    dialog.onclose=()=>dialog.remove();document.body.append(dialog);dialog.showModal();return {dialog,body};
  }
  function markdown(body){
    // Text-only Markdown subset: no raw HTML, scripts, remote images or implicit network access.
    const root=el('article',{class:'markdown-document'}),toc=el('nav',{class:'document-toc','aria-label':'章节目录'}),content=el('div',{class:'document-content'});
    let code=null;let index=0;
    const inline=value=>value.split(/(\*\*[^*]+\*\*|`[^`]+`)/).map(text=>text.startsWith('**')?el('strong',{},text.slice(2,-2)):text.startsWith('`')?el('code',{},text.slice(1,-1)):document.createTextNode(text));
    const lines=body.split('\n');
    for(let lineIndex=0;lineIndex<lines.length;lineIndex++){
      const line=lines[lineIndex];
      if(line.startsWith('```')){if(code)code=null;else{code=el('pre');content.append(code);}continue;}
      if(code){code.append(line+'\n');continue;}
      const heading=/^(#{1,6})\s+(.+)$/.exec(line);
      if(heading){const id='section-'+Math.random().toString(16).slice(2)+'-'+index++;const h=el('h'+heading[1].length,{id},heading[2]);
        const a=el('a',{href:'#'+id},heading[2]);a.onclick=e=>{e.preventDefault();h.scrollIntoView({block:'start'});};toc.append(a);content.append(h);}
      else if(/^[-*] /.test(line))content.append(el('p',{class:'md-bullet'},'• ',...inline(line.slice(2))));
      else if(line.startsWith('> '))content.append(el('blockquote',{},line.slice(2)));
      else if(line.includes('|') && /^\s*\|?\s*:?-+/.test(lines[lineIndex+1] || '')){
        const cells=value=>value.trim().replace(/^\||\|$/g,'').split('|').map(x=>x.trim());
        const headers=cells(line),rows=[];lineIndex+=2;
        while(lineIndex<lines.length && lines[lineIndex].includes('|')){rows.push(cells(lines[lineIndex]));lineIndex++;}lineIndex--;
        content.append(compactTable(headers,rows,'markdown-table'));
      }else if(line.trim())content.append(el('p',{},...inline(line)));
    }
    root.append(toc,content);return root;
  }
  function facts(item){return table(['项目','内容'],[
    [item.evidence.observation_kind==='annotation_input'?'标注需求':item.evidence.record_kind==='synthetic_control'?'待核对描述':'模型原答',item.evidence.annotation_request || (item.evidence.observed_output||'').replace(/^受控错误陈述[^：]*：\s*/,'')],
    ['参考事实',item.corrected_fact || item.evidence.accepted_fact || '待标注人员填写、质检复核'],['事实依据',item.correction_basis || item.evidence.fact_basis || '以原图和适用规范为准']]);}
  function statusPill(label){
    const tone=/已完成|已交付|已发布/.test(label)?'green':/返修|驳回|阻塞/.test(label)?'red':/待验收|待交付|待批准|待编制|待核实/.test(label)?'amber':/等待/.test(label)?'gray':'blue';
    return el('span',{class:'business-status '+tone},el('i',{'aria-hidden':'true'}),label);
  }
  function progressCell(row){
    const done=Number(row.completed ?? row.approved ?? 0),count=Number(row.count || 0),percent=count?Math.min(100,Math.round(done/count*100)):0;
    return el('div',{class:'business-progress'},el('div',{},el('strong',{},String(done)),el('span',{},' / '+count)),
      el('progress',{class:'progress-meter',value:done,max:count || 1,'aria-label':'审核完成 '+done+' / '+count}),
      el('small',{},'审核完成'));
  }
  function timeCell(value){const date=new Date(value);return Number.isNaN(date.getTime())?'—':el('div',{class:'business-time'},date.toLocaleDateString('zh-CN'),el('small',{},date.toLocaleTimeString('zh-CN',{hour:'2-digit',minute:'2-digit'})));}
  function businessCells(project,key,row){
    const title=key==='triage'?rowName(row):S().batchTitle(row.batch || row.title);
    const subject=el('div',{class:'business-subject'},textLink(title,()=>detail(project,key,row)),
      el('small',{},key==='triage'?S().batchTitle(row.batch):row.count+' 条图文记录'));
    const norm=el('div',{class:'business-norm'},row.guideline_title?.replace(/\s*V\d+(\.\d+)*$/,''),
      row.guideline_version?el('small',{},'V'+row.guideline_version):null);
    return [subject,norm,key==='triage'?row.count+' 条':progressCell(row),statusPill(names[row.decision] || row.state),timeCell(row.updated_at || row.created_at),
      control(row.action_label || (key==='triage'?'核实问题':key==='planning'?'查看生产单':'查看验收'),()=>detail(project,key,row))];
  }
  function workflow(project,key){
    const heading={triage:['问题分流','核实疑似错误，决定补生产、修参考、补证或转交。'],planning:['生产管理','以生产单跟进要求、人员和样本进度。'],delivery:['交付管理','验收齐套数据并发布固定版本。']}[key];
    const root=el('div'),outlet=el('div'),scope=el('div',{class:'scope-tabs','aria-label':'批次范围'});let all=false;
    const selection=['triage','planning'].includes(key)?SampleCraftBatch.selector(project,[key],row=>row.record_id, row=>!!row.record_id):null;
    const draw=()=>{scope.replaceChildren(...[['本期批次',false],['全部批次',true]].map(([label,value])=>{const b=control(label,()=>{all=value;draw();});b.className=all===value?'active':'';b.setAttribute('aria-pressed',String(all===value));return b;}));outlet.replaceChildren(summaryPage(project,'/api/projects/'+project.id+'/work-items?module='+key+'&history='+(all?'1':'0')+'&period='+(all?'all':'current'),{
      headers:[key==='triage'?'待核实内容':'批次名称','适用规范',key==='triage'?'涉及记录':'完成进度','状态','更新时间','操作'],
      selection,className:'work-items-table business-table',cells:row=>businessCells(project,key,row)}));};
    const actions=key==='planning'?el('div',{class:'module-top-actions'},fileTools(project,'progress'),control('＋ 新建批次',()=>annotationIntake(project),true)):null;
    root.append(el('div',{class:'module-topline'},moduleHeading(...heading),actions),scope,outlet);draw();
    if(key==='delivery')root.append(el('h2',{},'已发布交付'),catalogView(project,'deliveries'));
    return [root];
  }
  async function home(project){
    const definitions=[['triage','待核问题'],['planning','生产跟进'],['delivery','交付验收']];
    const queues=await Promise.all(definitions.map(async([key,label])=>({key,label,...await request('/api/projects/'+project.id+'/work-items?module='+key+'&queue=actionable&period=current&size=10')})));
    const waiting=await request('/api/projects/'+project.id+'/work-items?module=delivery&queue=waiting&period=current&size=10');
    const root=el('div',{class:'home-dashboard'},moduleHeading('工作总览','')),cards=el('div',{class:'queue-counts selectable-counts'}),body=el('div');
    let active=queues.find(q=>q.total)?.key || 'triage';
    const draw=()=>{
      cards.replaceChildren(...queues.map(q=>{const b=control('',()=>{active=q.key;draw();});b.className='queue-choice';b.setAttribute('aria-pressed',String(active===q.key));
        b.append(el('span',{},q.label),el('strong',{},String(q.total)),el('small',{},'查看对应事项 →'));return b;}));
      const q=queues.find(x=>x.key===active);
      body.replaceChildren(el('section',{class:'business-panel'},el('div',{class:'business-panel-heading'},el('h2',{},q.label),el('span',{},'按当前岗位可操作事项排序')),
        summaryPage(project,'/api/projects/'+project.id+'/work-items?module='+active+'&queue=actionable&period=current',{
          search:false,className:'business-table',headers:[active==='triage'?'待核实内容':'批次名称','适用规范',active==='triage'?'涉及记录':'完成进度','状态','更新时间','操作'],
          cells:row=>businessCells(project,active,row)})));
    };
    root.append(cards,body);
    if(waiting.total)root.append(el('details',{class:'waiting-collaboration'},el('summary',{},'等待协作 · '+waiting.total+' 个批次（不计入待办）'),
      compactTable(['所属批次','下一步由谁处理','操作'],waiting.rows.map(row=>[S().batchTitle(row.title),row.next_action,control('查看进度',()=>detail(project,'delivery',row))]))));
    root.append(control('＋ 新建标注批次',()=>annotationIntake(project)));draw();return root;
  }
  async function detail(project,key,row){
    const frame=drawer(key==='triage'?'问题核实':key==='planning'?'生产单详情':'批次验收');frame.body.append(hint('正在读取…'));
    async function load(){
      const batch=await request('/api/iterations/'+row.batch_id);if(!frame.dialog.isConnected)return;
      frame.body.replaceChildren(el('div',{class:'detail-meta'},el('strong',{},S().batchTitle(batch.title)),stateBadge(batch.delivery?'COMPLETED':batch.approved_at?'IN_PROGRESS':'PENDING',batch.label)));
      const save=async(path,data)=>{await request('/api/iterations/'+batch.id+'/'+path,data);await load();};
      if(key==='triage'){
        const group=batch.groups.find(g=>batch.id+':'+g.name===row.id);if(!group)throw Error('记录已变化，请刷新列表');
        const members=batch.items.filter(item=>item.group_name===group.name),evidence=el('div',{class:'routing-evidence'});
        const show=id=>{frame.dialog.dataset.helpKind='issue';frame.dialog.dataset.helpId=id;frame.dialog.dataset.helpProject=project.id;const item=members.find(x=>x.issue_id===id);evidence.replaceChildren(el('img',{class:'task-image',src:'/api/issues/'+id+'/image',alt:item.evidence.title}),facts(item),
          item.evidence.accepted_fact && item.evidence.fact_basis ? control('确认参考事实已核实',async()=>{if(!confirm('确认已由你核对原图、参考事实及依据？'))return;await request('/api/agents/confirm-reference',{issue_id:id,confirm:true});evidence.append(hint('本条参考事实已由你核实。'));}):null);};
        if(members.length){const pick=select('查看关联图文记录',members.map(x=>[x.issue_id,recordName(x)]),members[0].issue_id);pick.onchange=()=>show(pick.value);frame.body.append(pick,evidence);show(pick.value);}

        const legacy=/^\[Agent /.test(group.reason||'');
        const aiHandled=legacy||batch.routing?.some(r=>r.run_id&&members.some(m=>m.issue_id===r.issue_id));
        frame.body.append(el('section',{class:'routing-summary'},el('div',{},statusPill(names[group.disposition]||'待核实'),aiHandled?el('span',{class:'ai-origin'},'✦ Agent处理'):null),para(legacy?'此前按整组登记的意见尚未逐条核实，请重新调查或人工确认。':group.reason||'请根据原图与参考依据核实本条问题。'),SampleCraftHelp.button(project,{resource_type:'issue',resource_id:members[0].issue_id},'询问此问题')));
        frame.body.insertBefore(frame.body.querySelector('.routing-summary'),frame.body.children[1]);
        if(batch.routing?.length)frame.body.append(el('details',{},el('summary',{},'AI逐条调查记录'),compactTable(['图文记录','调查去向','依据'],batch.routing.filter(x=>members.some(m=>m.issue_id===x.issue_id)).map(x=>[recordName(members.find(m=>m.issue_id===x.issue_id)),names[x.decision],x.reason]))));
        if(!batch.approved_at){const choice=select('处理去向',[['','请选择'],...Object.entries(names)],group.disposition || '');
          const reason=el('textarea',{required:'',placeholder:'说明证据、疑点和后续动作','aria-label':'分流依据'});reason.value=/^\[Agent /.test(group.reason||'')?'':SampleCraftBatch.clean(group.reason);
          frame.body.append(el('section',{class:'routing-decision'},el('h3',{},'人工确认处理去向'),hint('此处决定会应用于本组 '+members.length+' 条记录，请先逐条核对。'),choice,reason,
            control('保存分流决定',()=>save('diagnose',{group:group.name,decision:choice.value,reason:reason.value}),true)));
        }else frame.body.append(hint('生产范围已批准，此处查看原始问题和处理决定。'));
        if(group.disposition==='CORRECT' && !batch.delivery){for(const item of members.filter(x=>!x.corrected_fact))frame.body.append(form('correct-'+item.issue_id,'保存参考答案修订',[
          field('corrected_fact','已核实的正确事实',{multiline:true}),field('correction_basis','修订依据',{multiline:true})],d=>save('correct',{issue_id:item.issue_id,...d})));}
        const source=el('details',{},el('summary',{},'来源与处理记录'),...members.map(x=>para(recordName(x)+' · '+(x.evidence.record_kind==='synthetic_control'?'参考稿与问题陈述为受控构造，非真实模型坏例。 ':'')+x.evidence.source+' · '+x.evidence.license)));
        frame.body.append(source);
      }else if(key==='planning'){
        if(!batch.approved_at){
          const standards=await request('/api/projects/'+project.id+'/standards'),bound=await request('/api/iterations/'+batch.id+'/guideline');
          const docs=standards.items.filter(x=>x.status==='approved'),norm=select('适用规范', [['','请选择已发布规范'],...docs.map(x=>[x.id,x.title+' · V'+x.version])],bound.guideline?.document_id || '');
          const coverage=batch.groups.filter(g=>g.disposition==='PRODUCE');
          frame.body.append(el('h3',{},'生产要求'),form('work-plan','保存要求与规范',[
            ...Object.entries({objective:'生产目标',vary:'需要覆盖的变化',preserve:'必须保留的事实',stop_condition:'验收与停止条件'}).map(([name,label])=>field(name,label,{multiline:true,value:batch.plan?.[name] || ''})),
            fieldGroup('适用规范',norm),...coverage.map((g,i)=>field('count_'+i,groupName(batch,g.name)+' · 最低独立图片数',{type:'number',value:batch.plan?.coverage[g.name] || 1}))],async d=>{
              if(!norm.value)throw Error('先在项目规范中发布并选择适用版本');
              const chosen=docs.find(x=>x.id===norm.value);await save('guideline',{document_id:chosen.id,version:chosen.version});
              await save('plan',{...d,coverage:Object.fromEntries(coverage.map((g,i)=>[g.name,Number(d['count_'+i])]))});
            }));
          if(batch.plan && bound.guideline)frame.body.append(control('确认要求并批准生产',()=>save('approve',{}),true));
          else frame.body.append(hint('保存完整要求并绑定已发布规范后，才能在此批准生产。'));
        }else{
          frame.body.append(el('h3',{},'已批准的生产要求'),table(['要求','内容'],Object.entries({objective:'目标',vary:'覆盖变化',preserve:'保持事实',stop_condition:'验收条件'}).map(([k,v])=>[v,batch.plan[k]])));
          const bound=await request('/api/iterations/'+batch.id+'/guideline');frame.body.append(bound.guideline?control('查阅适用规范 · V'+bound.guideline.version,()=>openDocument(project,bound.guideline.document_id,bound.guideline.version)):hint('历史生产单未绑定规范版本；当前仅保留原生产要求。'));
          const [available,people]=await Promise.all([request('/api/projects/'+project.id+'/tasks'),request('/api/projects/'+project.id+'/workers')]);
          const items=batch.items.filter(x=>batch.plan.coverage[x.group_name]);
          frame.body.append(el('h3',{},'制作与质检任务'));
          for(const item of items){const task=available.find(x=>x.issue_id===item.issue_id);
            if(task){frame.body.append(el('div',{class:'assignment-row'},el('strong',{},recordName(item)),stateBadge(task.state),link('查看任务',taskUrl(project,task))));continue;}
            const assignee=select('标注人员',[['','请选择'],...people.filter(p=>p.role==='production' && p.enabled).map(p=>[p.id,p.username])]);
            const reviewer=select('质检人员',[['','请选择'],...people.filter(p=>p.role==='qa' && p.enabled).map(p=>[p.id,p.username])]);
            frame.body.append(card(recordName(item),form('assign-'+item.issue_id,'分派任务',[fieldGroup('标注人员',assignee),fieldGroup('质检人员',reviewer),field('notes','交接说明')],d=>save('tasks',{kind:'sample',issue_id:item.issue_id,assignee:assignee.value,reviewer:reviewer.value,notes:d.notes}))));
          }
        }
      }else{
        const r=batch.readiness;if(!r)throw Error('该批次尚未批准生产');
        const status=await request('/api/iterations/'+batch.id+'/acceptance-status');
        frame.body.append(el('section',{class:'acceptance-status '+(status.can_publish?'ready':'waiting'),role:'status'},
          el('h3',{},status.can_publish?'已齐套，可以验收交付':'等待协作，当前不能交付'),para(status.next_action)));
        if(status.pending.length)frame.body.append(compactTable(['待完成记录','负责人','需要完成'],status.pending.map(x=>[x.title,x.owner,x.action])));
        frame.body.append(table(['验收项','结果'],[['图文质检通过',r.approved+' / '+r.total],['未完成参考修订',r.corrections_pending],['最低覆盖要求',r.coverage.map(x=>groupName(batch,x.group)+' '+x.approved+'/'+x.minimum).join('；')]]));
        if(!batch.delivery && status.can_publish)frame.body.append(control('确认验收并冻结交付',async()=>{
          if(!confirm('确认已完成验收？发布后成员与版本将冻结。'))return;await save('publish',{});
        },true));
        if(batch.delivery)frame.body.append(link('查看冻结清单',projectUrl(project,'#release/'+batch.delivery.id)),link('下载交付包','/api/iterations/'+batch.id+'/zip'));
      }
    }
    frame.dialog.addEventListener('close',()=>render().catch(failure),{once:true});
    try{await load();}catch(error){frame.body.replaceChildren(hint(error.message));}
  }
  async function openDocument(project,key,version){
    const frame=drawer('查阅规范');
    try{const doc=await request('/api/documents/'+key+'/revision?version='+version);
      frame.dialog.dataset.helpKind='document';frame.dialog.dataset.helpId=key;frame.dialog.dataset.helpVersion=doc.version;frame.dialog.dataset.helpProject=project.id;
      frame.body.append(el('div',{class:'document-heading'},el('h2',{},doc.title),SampleCraftHelp.button(project,{resource_type:'document',resource_id:key,version:doc.version},'询问此规范')),hint('V'+doc.version+' · '+(doc.status==='approved'?'已发布':'待审核草稿')),markdown(doc.body));
    }catch(error){frame.body.append(hint(error.message));}
  }
  async function standards(project){
    const result=await request('/api/projects/'+project.id+'/standards'),root=el('div',{},moduleHeading('项目规范','查阅已发布规范；任务使用批准生产时绑定的版本。'));
    root.append(result.items.length?compactTable(['规范','当前版本','状态','操作'],result.items.map(doc=>[
      doc.title,'V'+doc.version,doc.status==='approved'?'已发布':'草稿',el('div',{class:'actions'},
        ...doc.revisions.map(v=>control('查阅 V'+v.version+(v.status==='approved'?'':' 草稿'),()=>openDocument(project,doc.id,v.version))),
        doc.can_edit?control('修订草稿',()=>editDocument(project,doc)):null,
        doc.status==='approved' && project.roles.some(r=>['qa','model'].includes(r))?control('提出修订建议',()=>suggestDocument(project,doc)):null)]),'standards-table'):hint('尚无已发布规范。'));
    if(project.roles.includes('operations'))root.append(control('＋ 导入 / 新建规范',()=>editDocument(project)),control('创建图文规范草稿',async()=>{
      await request('/api/projects/'+project.id+'/standards',{title:'静态图文关系标注规范',template:true});await render();
    }));
    if(result.suggestions?.length)root.append(el('h2',{},'规范修订建议'),compactTable(['建议','状态','操作'],result.suggestions.map(s=>[
      s.title,s.status==='submitted'?'待负责人处理':s.status,control('查看建议',()=>openDocument(project,s.id,1))])));
    return [root];
  }
  async function suggestDocument(project,doc){
    const frame=drawer('规范修订建议');frame.body.append(para(doc.title+' · V'+doc.version),form('suggest-guideline','提交给数据运营负责人',[
      field('title','建议标题'),field('body','对应条款、问题与建议修改内容',{multiline:true})],async data=>{
        if(!confirm('将此建议提交给项目数据运营负责人，确认？'))return;
        await request('/api/documents/'+doc.id+'/suggest-revision',{...data,confirm:true});frame.dialog.close();await render();
      }));
  }
  async function editDocument(project,existing){
    const frame=drawer(existing?'修订规范':'新建项目规范'),draftVersion=existing?.revisions[0]?.version || existing?.version;
    const doc=existing?await request('/api/documents/'+existing.id+'/revision?version='+draftVersion):null;
    const editor=form('guideline-editor','保存为新草稿',[
      field('title','规范名称',{value:doc?.title || ''}),field('source','来源链接或说明',{value:existing?.source || '项目原创规范草稿'}),
      field('body','Markdown 正文',{multiline:true,value:doc?.body || '# 任务规范\n\n## 适用范围\n\n## 操作步骤\n\n## 判断规则\n\n## 示例与边界情况\n\n## 质检与返工\n\n## 提交与修订\n'})],async data=>{
        const saved=await request(existing?'/api/documents/'+existing.id+'/revise':'/api/projects/'+project.id+'/standards',data);
        frame.dialog.close();await render();await editDocument(project,{...(existing||{}),id:existing?.id || saved.id,source:data.source,revisions:[{version:saved.version || 1}]});
      });
    editor.querySelector('[name=body]').classList.add('markdown-editor');
    if(existing)editor.querySelector('[name=source]').readOnly=true;
    const file=el('input',{type:'file',accept:'.md,.txt',hidden:'','aria-label':'导入Markdown文件'});file.onchange=async()=>{try{if(file.files[0]){if(file.files[0].size>180000)throw Error('文件过大');editor.querySelector('[name=body]').value=await file.files[0].text();}}catch(error){failure(error);}};
    frame.body.append(hint('保存草稿后，由数据运营负责人审核发布。'),control('导入 Markdown',()=>file.click()),file,editor,
      control('预览正文',()=>{let preview=frame.body.querySelector('.document-preview');if(!preview){preview=el('div',{class:'document-preview'});frame.body.append(preview);}preview.replaceChildren(markdown(editor.querySelector('[name=body]').value));}));
    if(existing && doc?.status!=='approved')frame.body.append(control('审核并发布此已保存版本',async()=>{
      if(editor.querySelector('[name=body]').value!==doc.body || editor.querySelector('[name=title]').value!==doc.title)throw Error('请先保存修改，再发布对应版本');
      if(!confirm('确认已经审核本版本，并向本项目成员发布？'))return;
      await request('/api/documents/'+existing.id+'/standard-publish',{version:doc.version,confirm:true});frame.dialog.close();await render();
    },true));
  }
  async function taskNorm(project,task){
    const result=await request('/api/tasks/'+task.id+'/guideline');
    return result.guideline?control('查阅任务规范 · V'+result.guideline.version,()=>openDocument(project,result.guideline.document_id,result.guideline.version)):
      hint('适用规范尚未指定，请向负责人确认。');
  }
  async function annotationIntake(project){
    const result=await request('/api/projects/'+project.id+'/standards'),docs=result.items.filter(x=>x.status==='approved');
    const frame=drawer('新建标注批次');
    if(!docs.length){frame.body.append(hint('请先在项目规范发布一份适用规范。'));return;}
    const norm=select('适用规范',docs.map(d=>[d.id,d.title+' · V'+d.version]),docs[0].id);
    const files=el('input',{type:'file',accept:'image/png,image/jpeg,image/webp',multiple:'',hidden:''}),list=el('div',{class:'intake-files'});
    const manifest=el('input',{type:'file',accept:'.csv,.xlsx',hidden:''}),manifestName=hint('可选：按文件名登记各图片的来源与任务名称');
    manifest.onchange=()=>manifestName.textContent=manifest.files[0]?.name || '未选择任务清单';
    const selected=[];
    files.onchange=()=>{selected.splice(0,selected.length,...Array.from(files.files));list.replaceChildren(...selected.map(f=>para(f.name+' · '+Math.round(f.size/1024)+' KB')));};
    frame.body.append(form('annotation-intake','导入并编制生产要求',[
      field('title','批次名称'),field('annotation_request','标注目标与用途',{multiline:true}),fieldGroup('适用规范',norm),
      fieldGroup('待标注图片',el('div',{},control('＋ 添加图片',()=>files.click()),files,list)),
      field('source','统一来源链接 / 授权记录（有清单可留空）',{optional:true}),field('license','统一许可与使用范围（有清单可留空）',{optional:true}),
      fieldGroup('图片任务清单',el('div',{},control('下载清单模板',()=>download(project,'intake-template','xlsx')),control('选择任务清单',()=>manifest.click()),manifest,manifestName)),
      fieldGroup('素材来源',select('素材来源',[['authorized','已获授权'],['original','本人原创'],['public','明确许可的公开素材']],'authorized')),
      hint('此入口直接创建正常标注任务，不需要模型错误回答。不同来源或许可的图片请分别导入；参考事实由标注和质检流程确认。')
    ],async d=>{
      if(!selected.length || selected.length>60)throw Error('请选择1—60张静态图片');
      if(selected.reduce((sum,f)=>sum+f.size,0)>10*1024*1024)throw Error('本次上传合计最多10 MB，请拆分批次');
      const origin=frame.body.querySelector('select[aria-label="素材来源"]').value,items=[];
      for(const f of selected){const raw=new Uint8Array(await f.arrayBuffer());let binary='';for(let i=0;i<raw.length;i+=8192)binary+=String.fromCharCode(...raw.subarray(i,i+8192));
        const hash=Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',raw))).map(v=>v.toString(16).padStart(2,'0')).join('');
        items.push({title:f.name,source:d.source,license:d.license,origin,family:'sha256:'+hash,image:btoa(binary)});
      }
      let manifestData=null;if(manifest.files[0]){const f=manifest.files[0];if(f.size>2*1024*1024)throw Error('清单最多2MB');const raw=new Uint8Array(await f.arrayBuffer());let bin='';for(let i=0;i<raw.length;i+=8192)bin+=String.fromCharCode(...raw.subarray(i,i+8192));manifestData={format:f.name.toLowerCase().endsWith('.xlsx')?'xlsx':'csv',file_base64:btoa(bin)};}
      const doc=docs.find(x=>x.id===norm.value),saved=await request('/api/projects/'+project.id+'/annotation-batches',{...d,document_id:doc.id,version:doc.version,items,manifest:manifestData});
      frame.dialog.close();await render();await detail(project,'planning',{batch_id:saved.id});
    }));
  }
  async function download(project,kind,format='csv',batch='',extra={}){
    const file=await request('/api/projects/'+project.id+'/production-files?'+new URLSearchParams({kind,format,batch,...extra}));
    const bytes=Uint8Array.from(atob(file.content_base64),c=>c.charCodeAt(0)),url=URL.createObjectURL(new Blob([bytes],{type:file.media_type}));
    const a=el('a',{href:url,download:file.filename});document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);
  }
  function fileTools(project,kind){
    const box=el('div',{class:'file-exchange actions'});
    if(kind==='template')box.append(control('导入标注结果',()=>importDrafts(project)));
    box.append(control('导出',()=>exportDialog(project,kind)));
    return box;
  }
  async function exportDialog(project,kind){
    const frame=drawer('导出资料');frame.dialog.classList.add('export-dialog');
    const batch=select('导出范围',[['','全部授权批次']]),fmt=select('导出格式',[['xlsx','Excel (.xlsx)'],['csv','CSV (.csv)']],'xlsx');
    const content=select('导出内容',kind==='template'?[['template','标注填写模板'],['images','获派图片与来源包']]:kind==='quality'?[['quality','质检清单与提交内容']]:[['progress','生产进度清单']],kind);content.required=true;
    frame.body.append(para('选择需要的范围和格式，再生成文件。'));
    try{
      const rows=await request(kind==='progress'?'/api/iterations':'/api/projects/'+project.id+'/tasks'),seen=new Set();
      for(const row of rows){const id=kind==='progress'?row.id:row.iteration_id;if(!seen.has(id)){seen.add(id);batch.append(el('option',{value:id},S().batchTitle(kind==='progress'?row.title:row.iteration_title)));}}
      const formatLabel=fieldGroup('文件格式',fmt);content.onchange=()=>{formatLabel.hidden=content.value==='images';};
      frame.body.append(form('export-options','导出文件',[fieldGroup('导出内容',content),fieldGroup('导出范围',batch),formatLabel],async()=>{await download(project,content.value,fmt.value,batch.value);frame.dialog.close();}));
    }catch(error){frame.body.append(hint('无法读取导出范围：'+error.message));}
  }
  function importDrafts(project){
    const frame=drawer('导入标注结果'),file=el('input',{type:'file',accept:'.csv,.xlsx',hidden:''}),name=hint('请选择平台模板填写后的表格'),preview=el('div');
    let data=null,result=null;
    file.onchange=async()=>{try{
      const chosen=file.files[0];if(!chosen)return;if(chosen.size>2*1024*1024)throw Error('表格最多2MB');
      const bytes=new Uint8Array(await chosen.arrayBuffer());let binary='';for(let i=0;i<bytes.length;i+=8192)binary+=String.fromCharCode(...bytes.subarray(i,i+8192));
      data={format:chosen.name.toLowerCase().endsWith('.xlsx')?'xlsx':'csv',file_base64:btoa(binary)};
      name.textContent=chosen.name;result=await request('/api/projects/'+project.id+'/production-import/preview',data);
      preview.replaceChildren(para('共 '+result.total+' 条，可保存 '+result.valid_count+' 条，错误 '+result.errors.length+' 条。'),
        result.errors.length?compactTable(['表格行号','需修正'],result.errors.map(x=>[x.row,x.error])):
          compactTable(['表格行号','任务','导入内容'],result.rows.map(x=>[x.row,x.task_id.slice(0,8).toUpperCase(),Object.entries(x.payload).map(([k,v])=>sampleFields[k]+'：'+v).join('；')])));
      save.disabled=Boolean(result.errors.length);
    }catch(error){result=null;save.disabled=true;failure(error);}};
    const save=control('确认保存为本人草稿',async()=>{
      if(!result || !confirm('将预览内容保存为本人草稿？不会提交审核或改变已交付版本。'))return;
      const saved=await request('/api/projects/'+project.id+'/production-import/apply',{...data,input_sha256:result.input_sha256,snapshot_sha256:result.snapshot_sha256,confirm:true});
      frame.dialog.close();await render();notice.hidden=false;notice.textContent='已保存 '+saved.saved+' 条草稿。请打开任务核对，确认提交后进入一审。';
    },true);save.disabled=true;
    frame.body.append(para('使用任务编号和版本匹配；返修只允许修改本次授权字段。请勿修改模板列名。'),control('选择 Excel / CSV',()=>file.click()),file,name,preview,save);
  }
  return {home,workflow,standards,taskNorm,openDocument,markdown,drawer,control,select,icon,textLink,batchDetail,recordName,fileTools,download};
})();
