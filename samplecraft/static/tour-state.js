/* Controlled public walkthrough. No HTTP, model, account or production workspace. */
window.SampleCraftTourModel=(()=>{
 const fields={caption:'正确描述',contrast:'对照描述',fact:'标注事实',evidence:'图中依据'};
 const source={type:'guided_example',title:'转角台面水槽',image:'/guide-scene.jpg',author:'Vikebe',license:'CC0',url:'https://commons.wikimedia.org/wiki/File:Futuro_House_no._001,_kitchen_area,_sink,_kitchen_table.jpg',sha256:'c122b7227de1d7617a6899ebe46f68fcd56c83b6a3600d2f4505103d0b75f9d8',gold_status:'NOT_HUMAN_CONFIRMED'};
 const ruleText=['仅描述原图中可见的物体、结构与位置，不推断柜内或遮挡区域。','正确描述与图中事实一致；对照描述只改变一个关键事实，形成明确反例。','提交四项内容，审核驳回后只修改指定字段；新版本重新进行一审、二审。'];
 const clone=x=>JSON.parse(JSON.stringify(x));
 function initial(){return {schema:1,rule:false,batch:null,batchDraft:{title:'生活场景描述 · 引导批次',selected:true,annotator:'林可',reviewer:'陈予'},status:'PREPARING',draft:{caption:'台面上嵌有长方形水槽。',contrast:'台面上嵌有长方形水槽。',fact:'水槽开口呈带圆角的长方形。',evidence:'图像左上方的金属水槽轮廓有四条边和圆角。'},versions:[],reviews:[],reworkFields:[],agent:{phase:'idle',confirmed:false},delivery:null,qualityChecked:false,history:[]};}
 function errors(payload,expected){const result=[];for(const key of Object.keys(fields))if(!payload[key]?.trim())result.push('请填写'+fields[key]);if(expected){for(const k of Object.keys(fields))if(payload[k]?.trim()!==expected[k].trim())result.push(fields[k]+'尚需按本例已登记的对照要求核对');return result;}if(payload.caption&&!/长方|矩形/.test(payload.caption))result.push('本例正确描述应核对水槽的长方形轮廓');if(payload.contrast&&!/圆形|圆的/.test(payload.contrast))result.push('本例对照描述尚未形成形状反例，可将长方形改为圆形');return result;}
 function require(value,message){if(!value)throw Error(message);}
 function record(s,role,text){s.history.push({sequence:s.history.length+1,role,text});s.history=s.history.slice(-60);}
 function transition(old,a){
  require(a&&typeof a.type==='string','操作无效');const s=clone(old),version=s.versions.length;
  if(a.type==='RESET')return initial();
  if(a.type==='RULE'){require(!s.batch,'本批次已绑定规范，重新开始请重置体验');s.rule=true;record(s,'运营','确认使用生活场景图像描述规范 V1');}
  else if(a.type==='BATCH_DRAFT'){
   require(!s.batch,'批次已创建');for(const [k,v]of Object.entries(a.values||{})){require(['title','selected','annotator','reviewer'].includes(k),'批次字段无效');require(k==='selected'?typeof v==='boolean':typeof v==='string'&&v.length<=100,'批次内容无效');s.batchDraft[k]=v;}
  }
  else if(a.type==='BATCH'){
   require(s.rule,'请先确认本案例使用的规范');require(!s.batch,'批次已创建，无需重复派发');require(s.batchDraft.selected,'请先选择原图');require(s.batchDraft.title.trim()&&s.batchDraft.annotator&&s.batchDraft.reviewer,'请补全批次名称与负责人');
   s.batch=clone(s.batchDraft);s.status='IN_PROGRESS';record(s,'运营','创建批次并分派标注与质检任务');
  }
  else if(a.type==='EDIT'){
   require(s.batch&&['IN_PROGRESS','REWORK'].includes(s.status),'当前标注不可修改');require(Object.hasOwn(fields,a.field)&&typeof a.value==='string'&&a.value.length<=1200,'标注字段无效或过长');require(s.status!=='REWORK'||s.reworkFields.includes(a.field),'此字段不在本次返修范围内');s.draft[a.field]=a.value;
  }
  else if(a.type==='SAVE'){require(s.batch&&['IN_PROGRESS','REWORK'].includes(s.status),'当前不能保存草稿');record(s,'标注','保存当前标注草稿');}
  else if(a.type==='SUBMIT'){
   require(s.batch&&['IN_PROGRESS','REWORK'].includes(s.status),'当前版本已经提交');require(Object.keys(fields).every(k=>s.draft[k].trim()),'四项标注内容需填写完整');s.versions.push(clone(s.draft));s.status='SUBMITTED';s.agent={phase:'idle',confirmed:false};record(s,'标注','提交 V'+(version+1)+'，等待一审');
  }
  else if(a.type==='AGENT_START'){require(s.status==='SUBMITTED','请先提交标注，再体验调查核查');s.agent={phase:'waiting',confirmed:false};record(s,'导览','展示预置的规范、原图与标注核对轨迹');}
  else if(a.type==='AGENT_CONFIRM'){require(s.agent.phase==='waiting'&&s.status==='SUBMITTED','当前没有等待确认的调查');s.agent={phase:'ready',confirmed:true};record(s,'质检','确认仅核对可见结构，不推断不可见区域');}
  else if(a.type==='REJECT'){
   require(['SUBMITTED','SECOND_REVIEW'].includes(s.status),'当前不是待审核版本');require(typeof a.reason==='string'&&a.reason.trim()&&a.reason.length<=1200,'请说明驳回依据');require(Array.isArray(a.fields)&&a.fields.length&&a.fields.every(k=>Object.hasOwn(fields,k)),'请选择返修字段');
   s.reviews.push({version,stage:s.status==='SECOND_REVIEW'?2:1,decision:'REWORK',reason:a.reason,fields:[...a.fields]});s.reworkFields=[...a.fields];s.status='REWORK';record(s,'质检','驳回 V'+version+'，仅返修'+a.fields.map(k=>fields[k]).join('、'));
  }
  else if(a.type==='REPAIR'){
   require(s.status==='REWORK'&&s.reworkFields.includes('contrast'),'当前不允许修改对照描述');s.draft.contrast=s.expected?.contrast||'台面上嵌有圆形水槽。';record(s,'标注','采纳本例返修提示，仅修改对照描述');
  }
  else if(a.type==='FIRST_PASS'){
   require(s.status==='SUBMITTED','请先提交当前版本');require(errors(s.versions.at(-1),s.expected).length===0,'本例对照或描述仍需核对，请先驳回返修');s.reviews.push({version,stage:1,decision:'APPROVE',reason:'按本例规范复核图文事实与单变量对照'});s.status='SECOND_REVIEW';record(s,'质检','V'+version+' 通过一审，等待二审');
  }
  else if(a.type==='SECOND_PASS'){
   require(s.status==='SECOND_REVIEW','当前版本尚未通过一审');s.reviews.push({version,stage:2,decision:'APPROVE',reason:'确认当前版本内容与一审依据一致'});s.status='COMPLETED';record(s,'质检','V'+version+' 通过二审，标注完成');
  }
  else if(a.type==='DELIVER'){
   require(!s.delivery,'交付已冻结');require(s.status==='COMPLETED'&&s.rule&&s.batch,'标注与两级审核尚未齐套');s.delivery={title:s.batch.title,version,payload:clone(s.versions.at(-1)),guideline_version:s.guideline_version||1};record(s,'运营','冻结当前版本，生成引导交付清单');
  }
  else if(a.type==='CHECK_DELIVERY'){require(s.delivery,'请先完成冻结交付');s.qualityChecked=true;record(s,'评测','核对引导清单字段与审核齐套，不生成模型效果分数');}
  else throw Error('未知引导操作');
  return s;
 }
 function summary(s){return {done:[s.rule,!!s.batch,s.versions.length>0,s.status==='COMPLETED',!!s.delivery].filter(Boolean).length,preparing:s.batch?0:1,annotation:s.batch&&['IN_PROGRESS','REWORK'].includes(s.status)?1:0,review:['SUBMITTED','SECOND_REVIEW'].includes(s.status)?1:0,delivery:s.status==='COMPLETED'&&!s.delivery?1:0};}
 function exportDelivery(s){require(s.delivery,'请先冻结交付');return {kind:'guided_example',real_model_run:'NOT_RUN',agent_mode:'preset_walkthrough',source:clone(s.source||source),guideline:{title:s.guideline_title||'生活场景图像描述规范',version:s.guideline_version||1,rules:[...ruleText]},delivery:clone(s.delivery),reviews:clone(s.reviews),history:clone(s.history),notice:'独立导览资料，不是正式交付、真实模型坏例或人工确认金标准'};}
 function restore(raw){try{if(typeof raw!=='string'||raw.length>120000)return initial();const s=JSON.parse(raw),payload=p=>p&&Object.keys(fields).every(k=>typeof p[k]==='string'&&p[k].length<=1200);if(s.schema!==1||typeof s.rule!=='boolean'||!['PREPARING','IN_PROGRESS','SUBMITTED','REWORK','SECOND_REVIEW','COMPLETED'].includes(s.status)||!Array.isArray(s.versions)||!s.versions.every(payload)||!Array.isArray(s.reviews)||!s.reviews.every(r=>r&&typeof r.reason==='string'&&['APPROVE','REWORK'].includes(r.decision))||!Array.isArray(s.history)||!s.history.every(r=>r&&typeof r.text==='string')||!s.agent||!['idle','waiting','ready'].includes(s.agent.phase)||!s.batchDraft||typeof s.batchDraft.title!=='string'||!Array.isArray(s.reworkFields)||!s.reworkFields.every(k=>Object.hasOwn(fields,k))||!payload(s.draft)||s.versions.length>30||s.history.length>60)return initial();if(s.batch&&(!s.rule||typeof s.batch.title!=='string')||s.status!=='PREPARING'&&!s.batch||['SUBMITTED','SECOND_REVIEW','REWORK','COMPLETED'].includes(s.status)&&!s.versions.length||s.delivery&&(s.status!=='COMPLETED'||!payload(s.delivery.payload)))return initial();return s;}catch{return initial();}}
 const roles={operations:'数据运营负责人',production:'数据标注专员',qa:'数据质检专员',model:'模型评测人员'};
 const menus={operations:['overview','triage','planning','delivery','assets','rules'],production:['overview','rules'],qa:['overview','rules'],model:['overview','deliveries','rules']};
 const groups={operations:[['triage','待核问题'],['planning','生产跟进'],['delivery','交付验收']],production:[['todo','待处理'],['returned','待返修'],['submitted','已提交']],qa:[['todo','待一审'],['recheck','待二审'],['done','已完成']],model:[['todo','待评测'],['done','已完成']]};
 function workspace(){
  const definitions=[['SC-101','图文差异复核 · 厨房场景','issue','issue'],['SC-102','厨房场景描述 · 第六批','plan','plan'],['SC-103','厨房场景描述 · 第五批','sample','first'],['SC-104','形状对照修订 · 第三批','sample','repair'],['SC-105','可见结构核查 · 第二批','sample','review'],['SC-106','图文一致性复核 · 第四批','sample','second'],['SC-107','场景描述交付 · 第一批','sample','delivery'],['SC-108','厨房图文复核 · 首轮交付','sample','evaluation'],['SC-109','厨房图文复核 · 归档交付','sample','completed']];
  const gallery=window.SampleCraftCatalog?.examples||[];
  const entries=gallery.length?gallery.map((example,j)=>{const d=definitions[j%definitions.length];return ['SC-'+(101+j),['图文差异核查','对照生产计划','图文标注制作','定向返修复核','图文一审核查','图文二审复核','图文交付验收','交付资料核验','质量归档'][j%definitions.length]+' · '+(example.family?'空间关系':'生活场景')+'第'+(Math.floor(j/9)+1)+'批',d[2],d[3],example];}):definitions;
  const records=entries.map(([id,batch,kind,stage,example])=>{
   let s=initial();s.rule=true;s.batchDraft.title=batch;
   if(example){s.expected=clone(example.payload);s.draft=clone(example.payload);s.draft.contrast='画面显示，'+example.payload.caption;s.source=clone(example.source);s.guideline_index=example.family;s.guideline_title=window.SampleCraftCatalog.guidelines[example.family].title;s.guideline_version='1.1';}
   if(!['issue','plan'].includes(stage))s=transition(s,{type:'BATCH'});
   if(['review','repair','second','delivery','evaluation','completed'].includes(stage)){
    s=transition(s,{type:'SUBMIT'});
    if(stage!=='review')s=transition(s,{type:'REJECT',reason:'正反描述未形成有效对照；只修改对照描述，保留其他字段。',fields:['contrast']});
    if(['second','delivery','evaluation','completed'].includes(stage)){s=transition(s,{type:'REPAIR'});s=transition(s,{type:'SUBMIT'});s=transition(s,{type:'FIRST_PASS'});}
    if(['delivery','evaluation','completed'].includes(stage))s=transition(s,{type:'SECOND_PASS'});
    if(['evaluation','completed'].includes(stage))s=transition(s,{type:'DELIVER'});
    if(stage==='completed')s=transition(s,{type:'CHECK_DELIVERY'});
   }
   // Initial lifecycle records are disclosed preset snapshots, never new user actions.
   s.history=s.history.map(r=>({...r,preset:true}));
   s.reviews=s.reviews.map(r=>({...r,preset:true}));if(s.delivery)s.delivery.preset=true;
   return {id,title:example?.title||'转角台面水槽',batch,kind,decision:kind==='issue'?'PENDING':'PRODUCE',decisionReason:'',plan:{objective:'围绕'+(example?.title||'水槽形状')+'补齐图文正反对照',vary:'仅改变对照中的一个明确属性或关系',preserve:'保持原图、对象指代及其他可见事实',stop_condition:'四项标注完整，新版本通过两级审核'},state:s};
  });return {schema:gallery.length?3:2,records};
 }
 function items(w,role,bucket){return w.records.filter(r=>{const s=r.state;if(role==='operations'){if(bucket==='triage')return r.kind==='issue'&&r.decision==='PENDING';if(bucket==='planning')return r.decision==='PRODUCE'&&(!s.batch||['IN_PROGRESS','REWORK','SUBMITTED','SECOND_REVIEW'].includes(s.status));if(bucket==='delivery')return s.status==='COMPLETED'&&!s.delivery;}
   if(r.kind==='issue'&&r.decision!=='PRODUCE'||!s.batch)return false;
   if(role==='production')return bucket==='todo'?s.status==='IN_PROGRESS':bucket==='returned'?s.status==='REWORK':bucket==='submitted'?s.versions.length>0&&s.status!=='REWORK':false;
   if(role==='qa')return bucket==='todo'?s.status==='SUBMITTED':bucket==='recheck'?s.status==='SECOND_REVIEW':bucket==='done'?s.status==='COMPLETED':false;
   if(role==='model')return bucket==='todo'?!!s.delivery&&!s.qualityChecked:bucket==='done'?s.qualityChecked:false;return false;});}
 function applyRecord(w,id,role,a){
  const n=clone(w),r=n.records.find(r=>r.id===id);require(r,'任务不存在');
  if(a.type==='DECIDE'){require(role==='operations'&&r.kind==='issue'&&r.decision==='PENDING','当前不可分流');require(['PRODUCE','CORRECT','WAIT','REFER'].includes(a.disposition)&&typeof a.reason==='string'&&a.reason.trim(),'请选择去向并说明依据');r.decision=a.disposition;r.decisionReason=a.reason;return n;}
  if(a.type==='PLAN'){require(role==='operations'&&!r.state.batch&&r.decision==='PRODUCE','当前不可编制计划');require(['objective','vary','preserve','stop_condition'].every(k=>typeof a.values?.[k]==='string'&&a.values[k].trim()&&a.values[k].length<=1200),'请补全生产计划');r.plan=clone(a.values);return n;}
  const allow={operations:['RULE','BATCH_DRAFT','BATCH','DELIVER'],production:['EDIT','SAVE','SUBMIT','REPAIR'],qa:['AGENT_START','AGENT_CONFIRM','REJECT','FIRST_PASS','SECOND_PASS'],model:['CHECK_DELIVERY']};
  require(allow[role]?.includes(a.type),'当前岗位不能执行此操作');require(r.decision==='PRODUCE','该问题尚未进入生产');r.state=transition(r.state,a);return n;
 }
 function restoreWorkspace(raw){try{if(typeof raw!=='string'||raw.length>600000)return workspace();const w=JSON.parse(raw),seed=workspace();if(w.schema!==seed.schema||!Array.isArray(w.records)||w.records.length!==seed.records.length)return seed;const ids=new Set();for(const r of w.records){if(!seed.records.some(x=>x.id===r.id)||ids.has(r.id)||typeof r.batch!=='string'||!['PENDING','PRODUCE','CORRECT','WAIT','REFER'].includes(r.decision))return seed;ids.add(r.id);const s=restore(JSON.stringify(r.state));if(JSON.stringify(s)!==JSON.stringify(r.state))return seed;if(!r.plan||['objective','vary','preserve','stop_condition'].some(k=>typeof r.plan[k]!=='string'))return seed;}return w;}catch{return workspace();}}
 // Independent walkthrough tools. No network, model inference or production data.
 const agentModes={prelabel:{role:'production',bucket:'todo',label:'Agent辅助标注'},repair:{role:'production',bucket:'returned',label:'生成返修建议'},qa:{role:'qa',bucket:'todo',label:'Agent批量一审'},evaluation:{role:'model',bucket:'todo',label:'Agent交付核验'}};
 const snapshot=r=>JSON.stringify(r.state);
 function agentCandidates(w,role,mode){const m=agentModes[mode];require(m&&m.role===role,'当前岗位不能执行此操作');return items(w,role,m.bucket);}
 function investigate(w,role,mode,id){
  const r=agentCandidates(w,role,mode).find(r=>r.id===id);require(r,'当前记录不符合处理条件');const s=r.state;
  const result={id,mode,snapshot:snapshot(r),status:'待人工确认',reason:'',trace:[{title:'查阅绑定规范',text:(s.guideline_title||'生活场景图像描述规范')+' · V'+(s.guideline_version||1)},{title:'核对图像资料',text:s.draft.evidence||'缺少图中依据'}]};
  if(!s.source?.license||!s.draft.evidence?.trim()||!s.rule){result.reason='来源许可、图中依据或绑定规范不完整，请人工补充。';return result;}
  if(mode==='prelabel'||mode==='repair'){
   if(!s.expected){result.reason='本例未登记完整参考内容，请人工核对原图后填写。';return result;}
   const keys=mode==='repair'?s.reworkFields:Object.keys(fields);result.payload=Object.fromEntries(keys.map(k=>[k,s.expected[k]]));
   result.status='建议待采纳';result.reason=mode==='repair'?'仅建议修改'+keys.map(k=>fields[k]).join('、')+'，其余内容保持不变。':'已关联本例规范和图中依据，生成四项标注建议，保存后仍需本人核对提交。';
   result.trace.push({title:mode==='repair'?'对照驳回意见':'整理标注建议',text:mode==='repair'?s.reviews.at(-1)?.reason||'按指定字段返修':'正确描述、单变量对照、标注事实与图中依据'});return result;
  }
  if(mode==='qa'){
   const submitted=s.versions.at(-1);if(!s.expected||!submitted){result.reason='缺少已登记参考内容或提交版本，请人工审核。';return result;}
   const changed=Object.keys(fields).filter(k=>submitted[k]?.trim()!==s.expected[k]?.trim());
   result.action=changed.length?{type:'REJECT',fields:changed,reason:changed.map(k=>fields[k]).join('、')+'与本例登记要求不一致；按图中依据修订，仅修改指定字段。'}:{type:'FIRST_PASS'};
   result.reason=changed.length?result.action.reason:'四项标注与本例登记要求一致，可完成一审；二审由质检专员人工复核。';result.status=changed.length?'可驳回返修':'可通过一审';
   result.trace.push({title:'比对当前提交版本',text:'V'+s.versions.length+' · '+(changed.length?'需修订'+changed.length+'项':'图文描述与对照齐套')});return result;
  }
  const version=s.delivery?.version,checked=[1,2].every(stage=>s.reviews.some(r=>r.version===version&&r.stage===stage&&r.decision==='APPROVE'));
  if(!version||!checked||Object.keys(fields).some(k=>!s.delivery.payload[k]?.trim())){result.reason='冻结版本、标注字段或两级审核记录不齐套，请评测人员复核。';return result;}
  result.action={type:'CHECK_DELIVERY'};result.status='可登记核验';result.reason='冻结版本V'+version+'、来源许可和两级审核记录齐套；仅核验交付资料，不生成模型效果分数。';result.trace.push({title:'核对冻结交付',text:'V'+version+' · 两级审核齐套'});return result;
 }
 function applyAgentResult(w,role,result){
  const r=w.records.find(r=>r.id===result.id);require(r&&snapshot(r)===result.snapshot,'记录已变化，请重新调查');
  const fresh=investigate(w,role,result.mode,result.id);let n=clone(w);
  if(fresh.payload){for(const[k,value]of Object.entries(fresh.payload))n=applyRecord(n,result.id,role,{type:'EDIT',field:k,value});n=applyRecord(n,result.id,role,{type:'SAVE'});}
  else{require(fresh.action,'当前事项需要人工判断，不能自动处理');n=applyRecord(n,result.id,role,fresh.action);}
  const state=n.records.find(r=>r.id===result.id).state;record(state,'导览','采用预置Agent处理：'+agentModes[result.mode].label);state.history.at(-1).preset=true;
  return n;
 }
 const importHeaders=['任务编号','原始版本','正确描述','反例描述','标注事实','图中依据'];
 function parseCSV(text){
  require(typeof text==='string'&&text.length<=2*1024*1024,'CSV最多2MB');text=text.replace(/^\uFEFF/,'');
  const rows=[];let cells=[],value='',quoted=false,closed=false;
  function cell(){cells.push(value);value='';closed=false;}
  function line(){cell();if(cells.some(v=>v!==''))rows.push(cells);cells=[];require(rows.length<=201,'单次最多200条记录');}
  for(let j=0;j<text.length;j++){const c=text[j];if(quoted){if(c==='"'){if(text[j+1]==='"'){value+='"';j++;}else{quoted=false;closed=true;}}else value+=c;continue;}
   if(c===','){cell();continue;}if(c==='\n'||c==='\r'){line();if(c==='\r'&&text[j+1]==='\n')j++;continue;}
   require(!closed,'引号后只能是逗号或换行');if(c==='"'){require(value==='','引号必须位于字段开头');quoted=true;}else value+=c;
  }require(!quoted,'CSV引号未闭合');if(value!==''||cells.length||closed)line();return rows;
 }
 function csv(headers,rows){const quote=v=>'"'+String(v??'').replace(/"/g,'""')+'"';return '\uFEFF'+[headers,...rows].map(r=>r.map(quote).join(',')).join('\r\n');}
 function previewImport(w,role,text){
  require(role==='production','只有标注岗位可以导入草稿');const rows=parseCSV(text),head=rows.shift();
  const english=['task_id','base_version',...Object.keys(fields)];require(head&&head.length===6&&head.every((h,j)=>h===importHeaders[j]||h===english[j]),'列名不匹配，请先导出标注填写模板');require(rows.length>0,'表格没有数据');
  const seen=new Set(),valid=[],failures=[];
  for(let j=0;j<rows.length;j++){try{const values=rows[j];require(values.length===6,'列数必须为6');const id=values[0].trim(),r=w.records.find(r=>r.id===id);require(!seen.has(id),'任务编号重复');seen.add(id);require(r&&items(w,role,'todo').concat(items(w,role,'returned')).some(x=>x.id===id),'任务不存在或当前不可编辑');require(values[1]===String(r.state.versions.length),'原始版本已变化，请重新导出');
    const payload=Object.fromEntries(Object.keys(fields).map((k,n)=>[k,values[n+2]])),allowed=r.state.status==='REWORK'?r.state.reworkFields:Object.keys(fields);
    for(const[k,v]of Object.entries(payload)){require(v.length<=1200,fields[k]+'超过1200字');if(!allowed.includes(k))require(v===''||v===r.state.draft[k],fields[k]+'不在返修范围内');}
    valid.push({id,payload:Object.fromEntries(allowed.map(k=>[k,payload[k]])),snapshot:snapshot(r),row:j+2});
   }catch(e){failures.push({row:j+2,message:e.message});}}
  return {text,rows:valid,errors:failures,total:rows.length};
 }
 function applyImport(w,role,preview){
  require(role==='production'&&preview&&preview.errors.length===0&&preview.rows.length>0,'请先修正导入错误');
  const fresh=previewImport(w,role,preview.text);require(!fresh.errors.length,'任务状态或版本已变化，请重新预览');
  require(fresh.rows.every((r,j)=>r.snapshot===preview.rows[j]?.snapshot),'草稿已变化，请重新预览');let n=clone(w);
  for(const r of fresh.rows){for(const[k,value]of Object.entries(r.payload))n=applyRecord(n,r.id,role,{type:'EDIT',field:k,value});n=applyRecord(n,r.id,role,{type:'SAVE'});}return n;
 }
 function exportRows(w,role,batch=''){
  require(['production','qa','model'].includes(role),'当前岗位没有此导出入口');
  const available=w.records.filter(r=>r.state.batch&&(role!=='model'||r.state.delivery)&&(role!=='qa'||r.state.versions.length)&&(role!=='production'||['IN_PROGRESS','REWORK'].includes(r.state.status))&&(!batch||r.batch===batch));
  if(role==='production')return {headers:importHeaders,rows:available.map(r=>[r.id,r.state.versions.length,...Object.keys(fields).map(k=>r.state.draft[k])])};
  return {headers:['任务编号','所属批次','当前状态','标注版本','正确描述','反例描述','审核记录','资料类型'],rows:available.map(r=>{const s=r.state,p=s.delivery?.payload||s.versions.at(-1);return [r.id,r.batch,s.status,s.delivery?.version||s.versions.length,p.caption,p.contrast,s.reviews.map(v=>'V'+v.version+' '+v.stage+'审 '+v.decision+' '+v.reason).join('；'),'guided_example'];})};
 }
 return {initial,transition,summary,errors,exportDelivery,restore,fields,source,ruleText,roles,menus,groups,workspace,items,applyRecord,restoreWorkspace,agentModes,agentCandidates,investigate,applyAgentResult,previewImport,applyImport,exportRows,csv,parseCSV};
})();
