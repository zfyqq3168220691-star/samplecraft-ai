/* Role-led, local-only product preview. No production or model API client. */
window.SampleCraftTour=(()=>{
 const M=SampleCraftTourModel,key='samplecraft-guide-v3',instances=new Set(),dialogs=new Set();
 let data;try{data=M.restoreWorkspace(sessionStorage.getItem(key));}catch{data=M.workspace();}
 const titles={overview:'工作总览',triage:'问题分流',planning:'生产管理',delivery:'交付管理',assets:'项目数据',rules:'项目规范',annotation:'标注任务',quality:'质检任务',evaluation:'评测任务',deliveries:'交付数据'};
 const statuses={PREPARING:'待编计划',IN_PROGRESS:'标注中',SUBMITTED:'待一审',REWORK:'待返修',SECOND_REVIEW:'待二审',COMPLETED:'已完成'};
 function h(tag,attrs={},...children){const e=document.createElement(tag);for(const[k,v]of Object.entries(attrs))if(v!==false&&v!==undefined)e.setAttribute(k,v);for(const c of children.flat())if(c!==undefined&&c!==null)e.append(c instanceof Node?c:document.createTextNode(String(c)));return e;}
 function button(text,fn,kind=''){const e=h('button',{type:'button',class:kind},text);e.onclick=fn;return e;}
 function note(text){return h('p',{class:'tour-note'},text);}
 function pane(title,...children){return h('section',{class:'tour-pane'},h('h4',{},title),...children);}
 function field(title,input){return h('label',{class:'tour-field'},h('span',{},title),input);}
 function row(title,value){return h('div',{class:'tour-kv'},h('span',{},title),h('strong',{},value));}
 function select(options,value,change,attrs={}){const e=h('select',attrs,...options.map(([v,t])=>h('option',{value:v},t)));e.value=value;e.onchange=()=>change(e.value);return e;}
 function persist(){try{sessionStorage.setItem(key,JSON.stringify(data));return true;}catch{return false;}}
 function current(i){return data.records.find(r=>r.id===i.selected);}
 function notify(){for(const i of instances)i.render();}
 function act(i,a,next){try{data=M.applyRecord(data,i.selected,i.role,a);i.error=false;i.message=persist()?'已保存':'当前浏览器未能保存进度，请保持页面打开';i.confirm='';i.assist=false;if(next){i.mode=next;i.selected=null;}notify();}catch(e){i.message=e.message;i.error=true;i.render();}}
 function status(r){const s=r.state;return r.kind==='issue'&&r.decision==='PENDING'?'待核实':r.kind==='issue'&&['WAIT','REFER','CORRECT'].includes(r.decision)?{WAIT:'待补证',REFER:'转交调查',CORRECT:'修订参考'}[r.decision]:s.qualityChecked?'已核验':s.delivery?'已交付':statuses[s.status];}
 function badge(r){const code=r.kind==='issue'&&{PENDING:'SUBMITTED',WAIT:'SUBMITTED',REFER:'IN_PROGRESS',CORRECT:'REWORK'}[r.decision]||r.state.delivery&&'COMPLETED'||r.state.status;return h('span',{class:'tour-status status-'+code},status(r));}
 function scene(r){const src=r?.state.source||M.source;return h('figure',{class:'tour-scene'},h('img',{src:src.image,alt:src.title,decoding:'async'}),h('figcaption',{},src.title,' · ',h('a',{href:src.url,target:'_blank',rel:'noopener noreferrer'},src.author+' / '+src.license)));}

 function actionDialog(title,kind){
  const d=h('dialog',{class:'tour-app tour-action-dialog','data-action':kind,'aria-label':title}),body=h('div',{class:'tour-dialog-body'}),error=h('p',{class:'tour-dialog-error',role:'alert',hidden:true});
  d.append(h('header',{class:'tour-dialog-heading'},h('h4',{},title),button('关闭',()=>d.close())),error,body);
  d.onclose=()=>{dialogs.delete(d);d.remove();};dialogs.add(d);document.body.append(d);d.showModal();
  return {dialog:d,body,error,run:fn=>{try{error.hidden=true;fn();}catch(e){error.hidden=false;error.textContent=e.message;}}};
 }
 function saveWorkspace(next){data=next;const saved=persist();notify();return saved;}
 function downloadFile(text,name,type){const url=URL.createObjectURL(new Blob([text],{type})),a=h('a',{href:url,download:name});document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);}
 function exportDialog(i){
  const f=actionDialog('导出资料','export'),batch=select([['','全部可导出批次'],...[...new Set(data.records.filter(r=>r.state.batch).map(r=>r.batch))].map(v=>[v,v])],i.batch||'',()=>{}, {'aria-label':'导出范围'}),format=select([['csv','CSV (.csv)'],['json','JSON (.json)']],'csv',()=>{}, {'aria-label':'导出格式'});
  f.body.append(note('本次下载为独立体验资料。标注模板仅含可编辑任务，质检清单包含已提交内容。'),field('导出范围',batch),field('文件格式',format),button('导出文件',()=>f.run(()=>{
   const result=M.exportRows(data,i.role,batch.value);if(!result.rows.length)throw Error('所选批次没有可导出的记录');
   const kind=i.role==='production'?'annotation':i.role==='qa'?'quality':'delivery',text=format.value==='csv'?M.csv(result.headers,result.rows):JSON.stringify({kind:'guided_example',real_model_run:'NOT_RUN',columns:result.headers,rows:result.rows},null,2);
   downloadFile(text,'samplecraft-guide-'+kind+'.'+format.value,format.value==='csv'?'text/csv;charset=utf-8':'application/json');f.dialog.close();
  }),'tour-primary'));
 }
 function importDialog(i){
  const f=actionDialog('导入标注结果','import'),input=h('input',{type:'file',accept:'.csv,text/csv',hidden:true,'aria-label':'选择标注CSV'}),name=note('使用从本体验导出的标注填写模板。'),preview=h('div',{class:'tour-import-preview'});let result;
  const save=button('确认保存草稿',()=>f.run(()=>{const next=M.applyImport(data,i.role,result);if(!saveWorkspace(next))throw Error('浏览器未能保存进度，请保持页面打开');f.dialog.close();i.message='已保存 '+result.rows.length+' 条草稿，尚未提交审核';i.render();}),'tour-primary');save.disabled=true;
  input.onchange=async()=>{result=null;save.disabled=true;preview.replaceChildren();f.error.hidden=true;try{const file=input.files[0];if(!file)return;if(file.size>2*1024*1024||!file.name.toLowerCase().endsWith('.csv'))throw Error('请选择不超过2MB的CSV文件');result=M.previewImport(data,i.role,await file.text());name.textContent=file.name;
    preview.append(h('strong',{},'共 '+result.total+' 条，可保存 '+result.rows.length+' 条，错误 '+result.errors.length+' 条'),...result.errors.map(e=>note('第'+e.row+'行：'+e.message)),...result.rows.map(r=>h('div',{class:'tour-import-row'},h('strong',{},r.id),note(Object.entries(r.payload).map(([k,v])=>M.fields[k]+'：'+v).join('；')))));save.disabled=!!result.errors.length||!result.rows.length;
   }catch(e){f.error.hidden=false;f.error.textContent=e.message;}};
  f.body.append(note('返修仅允许修改指定字段；导入保存草稿，不提交审核。'),button('选择 CSV 文件',()=>input.click()),input,name,preview,save);
 }
 function agentResults(i,job,frame){
  const f=frame||actionDialog(M.agentModes[job.mode].label,'agent-results');f.dialog.dataset.action='agent-results';
  f.body.replaceChildren(note('预置调查体验 · 关联本例规范、图片与处理记录，不发起模型请求。'));
  for(const result of job.results){const r=data.records.find(r=>r.id===result.id);if(!r)continue;
   const card=h('article',{class:'tour-agent-result','data-result':result.id},h('div',{class:'tour-list-heading'},h('strong',{},r.title),h('span',{'data-result-status':''},result.status)),note(r.batch+' · '+r.id),h('p',{},result.reason),h('details',{},h('summary',{},'查看调查依据'),scene(r),...result.trace.map(t=>row(t.title,t.text))));
   if(result.payload&&!result.applied)card.append(h('div',{class:'tour-suggested-fields'},...Object.entries(result.payload).map(([k,v])=>row(M.fields[k],v))),button('保存建议为草稿',()=>f.run(()=>{
    const next=M.applyAgentResult(data,i.role,result),found=next.agentJobs?.find(j=>j.id===job.id),stored=found?.results.find(x=>x.id===result.id);if(stored){stored.applied=true;stored.status='已保存草稿';}
    if(!saveWorkspace(next))throw Error('浏览器未能保存进度，请保持页面打开');job=data.agentJobs.find(j=>j.id===job.id);agentResults(i,job,f);
   }),'tour-primary'));
   card.append(button(result.status==='待人工确认'?'人工处理':'查看任务',()=>{f.dialog.close();open(i,r,recordMode(i.role,i.bucket));}));f.body.append(card);
  }
 }
 function agentHistory(i){const f=actionDialog('处理记录','agent-history');const jobs=(data.agentJobs||[]).filter(j=>j.role===i.role);f.body.append(...jobs.slice().reverse().map(j=>button(M.agentModes[j.mode].label+' · '+j.results.length+' 条',()=>{f.dialog.close();agentResults(i,j);})));if(!jobs.length)f.body.append(note('尚无处理记录'));}
 function agentPicker(i,mode){
  const f=actionDialog(M.agentModes[mode].label,'agent-picker'),selected=new Set(),candidate=M.agentCandidates(data,i.role,mode),results=h('div',{class:'tour-agent-options'}),search=h('input',{type:'search',placeholder:'搜索任务或批次','aria-label':'搜索可处理记录'});
  search.value=i.query||'';const batch=select([['','全部批次'],...[...new Set([...candidate.map(r=>r.batch),...(i.batch?[i.batch]:[])])].map(v=>[v,v])],i.batch||'',()=>draw(),{'aria-label':'选择所属批次'});
  const count=note(''),start=button(mode==='qa'?'调查并处理一审':mode==='evaluation'?'调查并核验交付':'生成建议',()=>f.run(()=>{
   if(!selected.size)throw Error('请先选择记录');let next=data;const outcomes=[];
   for(const id of selected){const result=M.investigate(next,i.role,mode,id);if(result.action){next=M.applyAgentResult(next,i.role,result);result.applied=true;result.status=result.action.type==='REJECT'?'已驳回返修':result.action.type==='FIRST_PASS'?'一审通过，待二审':'已登记核验';}outcomes.push(result);}
   const job={id:'guide-'+Date.now()+'-'+Math.random().toString(36).slice(2,6),role:i.role,mode,results:outcomes};next=JSON.parse(JSON.stringify(next));next.agentJobs=[...(next.agentJobs||[]),job].slice(-12);
   if(!saveWorkspace(next))throw Error('浏览器未能保存进度，请保持页面打开');agentResults(i,job,f);
  }),'tour-primary');start.disabled=true;
  function visible(){const q=search.value.trim().toLowerCase();return candidate.filter(r=>(!batch.value||r.batch===batch.value)&&(!q||[r.id,r.title,r.batch].join(' ').toLowerCase().includes(q)));}
  function refresh(){count.textContent='已选择 '+selected.size+' 条';start.disabled=!selected.size;}
  function draw(){results.replaceChildren(...visible().map(r=>{const box=h('input',{type:'checkbox','aria-label':'选择 '+r.id,'data-case':r.id});box.checked=selected.has(r.id);box.onchange=()=>{box.checked?selected.add(r.id):selected.delete(r.id);refresh();};return h('label',{class:'tour-agent-option'},box,h('div',{},h('strong',{},r.title),note(r.batch+' · '+r.id)),badge(r));}));if(!visible().length)results.append(note('当前范围没有符合条件的任务，请调整筛选'));refresh();}
  const purpose={qa:'明确问题按本例依据完成一审或驳回；材料不齐交人工，二审保持人工。',evaluation:'核对冻结交付、来源许可和审核记录；资料齐套时登记核验，疑点交人工，不生成模型效果分数。',prelabel:'生成标注建议，经本人确认保存草稿，不自动提交审核。',repair:'根据驳回意见生成建议，只修改指定字段，确认后保存返修草稿。'};
  search.oninput=draw;f.body.append(note('预置调查体验 · 只列出本岗符合条件的任务。'+purpose[mode]),h('div',{class:'tour-tool-filters'},search,batch),h('div',{class:'tour-actions'},button('选择当前结果',()=>{visible().forEach(r=>selected.add(r.id));draw();}),button('清空选择',()=>{selected.clear();draw();}),count),results,start);draw();
 }

 function recordMode(role,bucket){return role==='operations'?bucket:role==='production'?'annotation':role==='qa'?'quality':'evaluation';}
 function open(i,r,mode){i.mode=mode;i.selected=r.id;i.message='';i.error=false;i.assist=false;i.confirm='';i.reason='';i.render();i.onNavigate?.(i.role,mode);}
 function table(i,records,bucket,readonly=false){
  if(!records.length)return h('div',{class:'tour-completed-queue'},h('strong',{},'本组事项已处理完'),note('可以切换其他分类继续查看任务。'),button('查看全部记录',()=>{i.mode=i.role==='operations'?'assets':i.role==='model'?'deliveries':i.role==='production'?'annotation':'quality';i.all=true;i.selected=null;i.render();}));
  const body=h('tbody');for(const r of records){const mode=readonly?(i.role==='model'?'deliveries':i.role==='operations'?'assets':recordMode(i.role,bucket)):recordMode(i.role,bucket),name=button(r.title,()=>open(i,r,mode),'tour-record-name');name.dataset.record=r.id;const label=readonly?'查看记录':i.role==='operations'?{triage:'核实问题',planning:r.state.batch?'跟进生产':'编制计划',delivery:'验收交付'}[bucket]:i.role==='production'?(r.state.status==='REWORK'?'继续返修':r.state.status==='IN_PROGRESS'?'开始标注':'查看提交'):i.role==='qa'?(['SUBMITTED','SECOND_REVIEW'].includes(r.state.status)?'进入审核':'查看记录'):r.state.qualityChecked?'查看结果':'开始核验';
   body.append(h('tr',{'data-record':r.id},h('td',{},name,note(r.batch),h('small',{},r.id)),h('td',{},badge(r)),h('td',{},button(label||'查看记录',()=>open(i,r,mode)))));}
  return h('div',{class:'tour-table-wrap'},h('table',{class:'tour-table'},h('thead',{},h('tr',{},...['任务 / 所属批次','状态','操作'].map(t=>h('th',{scope:'col'},t)))),body));
 }
 function overview(i){const groups=M.groups[i.role],active=groups.some(([k])=>k===i.bucket)?i.bucket:groups[0][0],cards=h('div',{class:'tour-metrics','data-count':groups.length});
  for(const[k,t]of groups){const count=M.items(data,i.role,k).length,b=button('',()=>{i.bucket=k;i.render();},'tour-metric'+(active===k?' is-selected':''));b.dataset.bucket=k;b.setAttribute('aria-pressed',String(k===active));b.append(h('span',{},t),h('strong',{},count));cards.append(b);}
  const records=M.items(data,i.role,active),q=(i.query||'').trim().toLowerCase(),visible=records.filter(r=>(!i.batch||r.batch===i.batch)&&(!q||[r.id,r.title,r.batch].join(' ').toLowerCase().includes(q)));
  const tools=h('div',{class:'tour-actions tour-file-tools'});if(i.role==='production')tools.append(button('导入标注结果',()=>importDialog(i)));if(i.role!=='operations')tools.append(button(i.role==='model'?'下载交付资料':'导出',()=>exportDialog(i)));
  const controls=h('div',{class:'tour-work-controls'});
  if(i.role!=='operations'){
   const search=h('input',{type:'search',placeholder:'搜索任务编号、名称或批次','aria-label':'搜索任务'});search.value=i.query||'';search.oninput=()=>{const start=search.selectionStart,end=search.selectionEnd;i.query=search.value;i.render();const next=i.root.querySelector('[aria-label="搜索任务"]');next.focus({preventScroll:true});next.setSelectionRange(start,end);};
   const batches=[...new Set(data.records.filter(r=>r.state.batch&&(i.role!=='model'||r.state.delivery)).map(r=>r.batch))],batch=select([['','全部批次'],...batches.map(v=>[v,v])],i.batch||'',value=>{i.batch=value;i.render();},{'aria-label':'筛选所属批次'});
   const mode=i.role==='production'?(active==='todo'?'prelabel':active==='returned'?'repair':null):i.role==='qa'?(active==='todo'?'qa':null):active==='todo'?'evaluation':null;
   controls.append(h('div',{class:'tour-tool-filters'},search,batch),h('div',{class:'tour-actions'},mode?button(M.agentModes[mode].label,()=>agentPicker(i,mode),'tour-primary'):null,(data.agentJobs||[]).some(j=>j.role===i.role)?button('处理记录',()=>agentHistory(i)):null));
  }
  const body=pane('工作总览',cards,controls,h('div',{class:'tour-list-heading'},h('strong',{},groups.find(([k])=>k===active)[1]),h('span',{},visible.length+' 项')),visible.length?table(i,visible,active):note('当前范围没有匹配任务，请调整筛选。'));
  body.firstChild.replaceWith(h('div',{class:'tour-overview-heading'},h('h4',{},'工作总览'),tools));return body;
 }
 function list(i){
  const groups=i.role==='operations'?[[i.mode,titles[i.mode]]]:M.groups[i.role],all=i.mode==='assets'||i.mode==='deliveries'||i.all,bucket=groups.some(([k])=>k===i.bucket)?i.bucket:groups[0][0];
  let records=all?data.records.filter(r=>i.mode==='deliveries'?!!r.state.delivery:i.role==='production'?!!r.state.batch:i.role==='qa'?r.state.versions.length>0:true):M.items(data,i.role,bucket);
  if(i.mode==='triage')records=data.records.filter(r=>r.kind==='issue');
  const tabs=h('div',{class:'tour-tabs'});if(!all&&groups.length>1)for(const[k,t]of groups)tabs.append(button(t,()=>{i.bucket=k;i.render();},k===bucket?'is-selected':''));
  return pane(titles[i.mode],tabs,table(i,records,bucket,all));
 }
 function rules(i){const docs=window.SampleCraftCatalog?.guidelines;if(!docs)return pane('项目规范',...M.ruleText.map(note));const ix=i.standardIndex||0,doc=docs[ix],body=h('article',{class:'tour-guideline-body'});for(const line of doc.body.split('\n')){if(!line.trim())continue;if(line.startsWith('#'))body.append(h('h5',{},line.replace(/^#+\s*/,'')));else body.append(h('p',{},line));}return pane('项目规范',select(docs.map((d,j)=>[String(j),d.title]),String(ix),v=>{i.standardIndex=Number(v);i.render();},{'aria-label':'选择规范'}),note('已发布 · V'+doc.version+' · 运营维护，制作与审核使用绑定版本'),body);}

 function back(i){return button('← 返回列表',()=>{i.selected=null;if(i.role!=='operations'&&['annotation','quality','evaluation'].includes(i.mode))i.mode='overview';i.assist=false;i.message='';i.render();},'tour-back');}
 function reviewLog(s){return h('div',{class:'tour-history'},h('strong',{},'版本与审核记录'),...s.reviews.map(r=>h('div',{},h('span',{class:'tour-history-dot'}),h('span',{},'V'+r.version+' · '+r.stage+'审 · '+(r.decision==='REWORK'?'驳回':'通过')),note(r.reason))));}
 function triage(i,r){
  const content=[scene(r),row('待核描述',r.state.expected?.contrast||'台面上嵌有圆形水槽。'),row('参考事实',r.state.draft.fact),row('事实依据',r.state.draft.evidence),row('适用规范',r.state.guideline_title||'生活场景图像描述规范')];
  if(r.decision!=='PENDING')return pane('分流处理记录',...content,row('处理结果',status(r)),note(r.decisionReason));
  if(i.assist)content.push(h('div',{class:'tour-callout'},h('strong',{},'Agent分流依据'),note('预置调查：已关联原图、参考事实和图中位置；待核描述与已登记事实不一致，可补充单变量正反对照。'),button('采用补充生产建议',()=>act(i,{type:'DECIDE',disposition:'PRODUCE',reason:'已关联图中依据：'+r.state.draft.evidence+' 按绑定规范补充单变量对照。'}),'tour-primary')));
  const reason=h('textarea',{rows:2,placeholder:'说明证据与处理依据','aria-label':'分流依据'});reason.value=i.reason||'';reason.oninput=()=>i.reason=reason.value;
  return pane('核实图文问题',...content,button('查看Agent分流依据',()=>{i.assist=true;i.render();}),field('处理去向',select([['PRODUCE','补充生产'],['CORRECT','修订参考'],['WAIT','等待补证'],['REFER','转交调查']],i.disposition||'PRODUCE',v=>i.disposition=v)),field('处理依据',reason),button('保存分流决定',()=>act(i,{type:'DECIDE',disposition:i.disposition||'PRODUCE',reason:i.reason||''}),'tour-primary'));
 }
 function planning(i,r){const s=r.state;
  if(s.batch)return pane('生产跟进',row('批次',r.batch),row('标注负责人',s.batch.annotator),row('质检负责人',s.batch.reviewer),row('当前状态',status(r)),row('下一步',s.status==='REWORK'?'标注专员按驳回意见返修':s.status==='IN_PROGRESS'?'标注专员完成标注并提交':'质检专员核对当前版本'),h('div',{class:'tour-document'},...Object.entries({objective:'生产目标',vary:'允许变化',preserve:'保持不变',stop_condition:'验收条件'}).map(([k,t])=>row(t,r.plan[k]))));
  i.planDraft??={};const draft=i.planDraft[r.id]??={...r.plan},inputs={},form=h('div',{class:'tour-annotation-fields'});for(const[k,t]of Object.entries({objective:'生产目标',vary:'允许变化',preserve:'保持不变',stop_condition:'验收条件'})){const e=h('textarea',{rows:2,'aria-label':t});e.value=draft[k];e.oninput=()=>draft[k]=e.value;inputs[k]=e;form.append(field(t,e));}
  return pane('编制生产计划',row('批次',r.batch),row('适用规范',s.guideline_title||'生活场景图像描述规范'),scene(r),form,h('div',{class:'tour-two-cols'},field('标注负责人',select([['林可','林可'],['许宁','许宁']],s.batchDraft.annotator,v=>act(i,{type:'BATCH_DRAFT',values:{annotator:v}}))),field('质检负责人',select([['陈予','陈予'],['周然','周然']],s.batchDraft.reviewer,v=>act(i,{type:'BATCH_DRAFT',values:{reviewer:v}})))),button('确认计划并派发',()=>{try{let n=M.applyRecord(data,r.id,i.role,{type:'PLAN',values:Object.fromEntries(Object.entries(inputs).map(([k,e])=>[k,e.value]))});n=M.applyRecord(n,r.id,i.role,{type:'BATCH'});data=n;i.message='已派发标注任务';i.error=false;persist();notify();}catch(e){i.message=e.message;i.error=true;i.render();}},'tour-primary'));
 }
 function annotation(i,r){const s=r.state,editing=['IN_PROGRESS','REWORK'].includes(s.status),payload=editing?s.draft:s.versions.at(-1),form=h('div',{class:'tour-annotation-fields'});
  for(const[k,t]of Object.entries(M.fields)){const can=editing&&(s.status!=='REWORK'||s.reworkFields.includes(k)),input=h('textarea',{rows:2,maxlength:1200,'aria-label':t});input.value=payload[k];input.readOnly=!can;input.oninput=()=>{data=M.applyRecord(data,r.id,i.role,{type:'EDIT',field:k,value:input.value});persist();};form.append(field(t+(s.status==='REWORK'&&!can?' · 保留不变':''),input));}
  const actions=h('div',{class:'tour-actions'});if(editing)actions.append(button('保存草稿',()=>act(i,{type:'SAVE'})),button(i.confirm==='submit'?'确认提交，进入待一审':'提交标注',()=>{if(i.confirm==='submit')act(i,{type:'SUBMIT'});else{i.confirm='submit';i.render();}},'tour-primary'));
  return pane(s.status==='REWORK'?'标注返修':'图文标注',scene(r),s.status==='REWORK'?h('div',{class:'tour-callout'},h('strong',{},'驳回意见'),note(s.reviews.at(-1)?.reason)):null,form,actions,!editing?note('当前版本已提交，后续审核进度会在本岗“已提交”中更新。'):null);
 }
 function quality(i,r){const s=r.state,p=s.versions.at(-1),details=h('div',{class:'tour-review-fields'},...Object.entries(M.fields).map(([k,t])=>row(t,p[k])));
  if(!['SUBMITTED','SECOND_REVIEW'].includes(s.status))return pane('审核记录',scene(r),details,reviewLog(s));
  const reason=h('textarea',{rows:2,'aria-label':'驳回理由',placeholder:'说明问题与返修范围'});reason.value=i.reason||'';reason.oninput=()=>i.reason=reason.value;
  return pane(s.status==='SUBMITTED'?'一审核查':'二审复核',scene(r),details,field('返修字段',select(Object.entries(M.fields),i.scope||'contrast',v=>i.scope=v)),field('驳回理由',reason),h('div',{class:'tour-actions'},button('驳回返修',()=>act(i,{type:'REJECT',reason:i.reason||'',fields:[i.scope||'contrast']})),button(s.status==='SUBMITTED'?'通过一审':'确认二审完成',()=>act(i,{type:s.status==='SUBMITTED'?'FIRST_PASS':'SECOND_PASS'}),'tour-primary')));
 }
 function download(i,r){const blob=new Blob([JSON.stringify({...M.exportDelivery(r.state),case_id:r.id},null,2)],{type:'application/json'}),url=URL.createObjectURL(blob),a=h('a',{href:url,download:'samplecraft-guide-'+r.id+'.json'});document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),10000);}
 function delivery(i,r){const s=r.state;return pane(s.delivery?'冻结交付记录':'批次交付验收',row('所属批次',r.batch),row('绑定规范',s.guideline_title||'生活场景图像描述规范'),row('制作与审核','标注完成 · 一审通过 · 二审通过'),row('版本','V'+s.versions.length),reviewLog(s),s.delivery?button('下载交付清单',()=>download(i,r),'tour-primary'):button('确认验收并冻结',()=>act(i,{type:'DELIVER'}),'tour-primary'));
 }
 function evaluation(i,r){const s=r.state;return pane('交付资料核验',row('交付批次',r.batch),row('冻结版本','V'+s.delivery.version),row('核验要求','标注字段完整，来源许可与两级审核记录齐套'),scene(r),reviewLog(s),row('模型效果评价','需独立对照资料，本次不生成效果分数'),s.qualityChecked?row('核验结果','资料齐套，已登记'):button('确认资料齐套并登记',()=>act(i,{type:'CHECK_DELIVERY'}),'tour-primary'),button('下载交付清单',()=>download(i,r)));
 }
 function detail(i){const r=current(i);if(!r){i.selected=null;return list(i);}let content;
  if(i.mode==='triage')content=triage(i,r);else if(i.mode==='planning')content=planning(i,r);else if(i.mode==='annotation')content=annotation(i,r);else if(i.mode==='quality')content=quality(i,r);else if(i.mode==='evaluation')content=evaluation(i,r);else if(i.mode==='delivery')content=delivery(i,r);else content=pane('资料记录',scene(r),row('记录编号',r.id),row('所属批次',r.batch),row('内容类型',r.kind==='issue'?'图文差异核查':'图文标注'),row('当前状态',status(r)),row('规范版本',r.state.guideline_title||'生活场景图像描述规范'),r.state.versions.length?reviewLog(r.state):null,r.state.delivery?button('下载交付清单',()=>download(i,r)):null);
  return h('div',{class:'tour-detail'},h('div',{class:'tour-detail-bar'},back(i),badge(r)),h('div',{class:'tour-record-context'},h('strong',{},r.title),note(r.batch+' · '+r.id)),content);
 }
 function mount(root,options={}){
  const scope=options.scope||'hero',viewKey='samplecraft-guide-view-v3-'+scope;let saved={};try{saved=JSON.parse(sessionStorage.getItem(viewKey)||'{}');}catch{}
  const i={root,role:options.role||saved.role||'operations',mode:'overview',bucket:null,selected:null,views:saved.views||{},message:'',error:false,confirm:'',assist:false,all:false,onNavigate:options.onNavigate,render,set,stage};if(!M.roles[i.role])i.role='operations';if(i.views[i.role])Object.assign(i,i.views[i.role]);if(!M.menus[i.role].includes(i.mode)&&!(i.selected&&i.mode===recordMode(i.role,i.bucket))){i.mode='overview';i.selected=null;}
  instances.add(i);
  function remember(){i.views[i.role]={mode:i.mode,bucket:i.bucket,selected:i.selected,query:i.query||'',batch:i.batch||''};try{sessionStorage.setItem(viewKey,JSON.stringify({role:i.role,views:i.views}));}catch{}}
  function set(role,mode){if(!M.roles[role])return;remember();if(role!==i.role){i.role=role;const v=i.views[role]||{mode:'overview',bucket:null,selected:null};Object.assign(i,{query:'',batch:''},v);}if(mode){i.mode=M.menus[role].includes(mode)?mode:'overview';i.selected=null;i.bucket=null;}i.message='';i.assist=false;i.all=false;i.confirm='';render();options.onNavigate?.(i.role,i.mode);}
  function stage(index){const values=[['operations','rules',null],['operations','planning','SC-102'],['production','annotation','SC-103'],['qa','quality','SC-105'],['operations','delivery','SC-107']][index];if(!values)return;i.role=values[0];i.mode=values[1];i.selected=values[2];i.message='';i.assist=false;i.confirm='';i.all=false;render();}
  function render(){remember();root.classList.add('tour-app');root.dataset.role=i.role;root.dataset.mode=i.mode;root.setAttribute('aria-live','off');const top=h('div',{class:'tour-top'},h('span',{class:'tour-brand'},h('span',{},'S'),'SampleCraft'),h('span',{class:'tour-label'},'产品体验'),button(i.confirm==='reset'?'确认重置':'重新体验',()=>{if(i.confirm==='reset'){data=M.workspace();persist();i.mode='overview';i.selected=null;i.bucket=null;i.confirm='';i.message='';for(const instance of instances){instance.assist=false;instance.confirm='';instance.query='';instance.batch='';}notify();}else{i.confirm='reset';render();}},'tour-reset'));
   const toolbar=h('div',{class:'tour-toolbar'},h('span',{},'岗位视角'),options.rolePicker===false?h('strong',{},M.roles[i.role]):select(Object.entries(M.roles),i.role,r=>set(r),{'aria-label':'岗位视角'}),h('span',{class:'tour-project-name'},'生活场景图文项目'));
   const nav=h('nav',{class:'tour-nav','aria-label':'岗位功能模块'});const activeMode=i.role!=='operations'&&['annotation','quality','evaluation'].includes(i.mode)?'overview':i.mode;if(options.navigation!==false)for(const m of M.menus[i.role])nav.append(button(titles[m],()=>{i.mode=m;i.selected=null;i.bucket=null;i.assist=false;i.all=false;i.message='';render();},activeMode===m?'is-selected':''));
   const content=i.selected?detail(i):i.mode==='overview'?overview(i):i.mode==='rules'?rules(i):list(i),body=h('div',{class:'tour-body'},content),foot=h('details',{class:'tour-disclosure'},h('summary',{},'体验资料说明'),note('本地预置任务采用24张逐件登记的CC0照片，展示同一项目的不同工作阶段。初始审核、交付状态为预置快照，非实时企业数据；Agent为预置调查，不调用模型。操作仅保存于当前标签页，不影响正式业务。'));
   root.replaceChildren(top,toolbar,nav,body,...(i.message?[h('p',{class:'tour-feedback'+(i.error?' is-error':''),role:i.error?'alert':'status'},i.message)]:[]),foot);
  }
  render();return {set,stage,location:()=>({role:i.role,mode:i.mode,selected:i.selected}),destroy:()=>instances.delete(i)};
 }
 return {mount,dispose:()=>{for(const d of dialogs)d.close();instances.clear();}};
})();
