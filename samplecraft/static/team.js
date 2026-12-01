"use strict";
const view = document.querySelector("#team-view");
const notice = document.querySelector("#batch-notice");
const nav = document.querySelector("#team-nav");
const account = document.querySelector("#account");
const request = SampleCraftSession.send;
const roles = SampleCraftShell.roleNames;
const states = {PENDING:"待标注",ACCEPTED:"待标注",IN_PROGRESS:"标注中",SUBMITTED:"待一审",
  QA_REVIEW:"一审中",APPROVED:"已通过",SECOND_REVIEW:"待二审",REWORK:"待返修",COMPLETED:"已完成",DECLINED:"待重新分派"};
const sampleFields = {caption:"正确描述",contrast:"反例描述",fact:"标注事实",evidence:"图中证据位置"};
const priorities = {normal:"普通优先级",high:"高优先级"};
let rendering = 0;
let listOwner = '';
const listStates = new Map();
const listLabels = {...states,APPROVED:'待结单（旧流程）',BLOCKED:'已阻塞'};
const briefLabels = {objective:'生产目标',vary:'允许变化',preserve:'保持不变',stop_condition:'验收条件',approved_by:'批准记录',coverage:'覆盖要求'};

function el(tag, attrs={}, ...children) {
  const node = document.createElement(tag);
  for (const [name,value] of Object.entries(attrs)) if (value !== undefined) node.setAttribute(name,value);
  node.append(...children.filter((child) => child != null));
  return node;
}
const btn = (label) => el("button",{type:"button"},label);
const link = (label, href, id) => el("a",{href,id,class:"button"},label);
const para = (value) => el("p",{},value);
const hint = (value) => el("p",{class:"hint"},value);
const card = (title,...contents) => el("section",{class:"card"},el("h2",{},title),...contents);
const showValue = (value) => value === null || value === undefined ? "未获得" : String(value);
const methods = {manual:"A · 人工 / 模板",ordinary_vlm:"B · 普通 VLM",fixed_pipeline:"C · 固定 AI 流程"};
const table = (headers, rows) => el("table",{class:"metric-table"},
  el("thead",{},el("tr",{},...headers.map((x)=>el("th",{scope:"col"},x)))),
  el("tbody",{},...rows.map((row)=>el("tr",{},...row.map((x)=>el("td",{},showValue(x)))))));

function failure(error) {
  const active=document.querySelector('dialog[open] .drawer-body');
  if(active){let message=active.querySelector('.drawer-error');if(!message){message=el('p',{class:'drawer-error',role:'alert'});active.prepend(message);}message.textContent=error.message || String(error);message.scrollIntoView({block:'nearest'});return;}
  notice.hidden = false;
  notice.textContent = error.message || String(error);
}
function perform(id, label, callback) {
  const button = btn(label);
  button.id = id;
  button.onclick = () => run(button,callback);
  return button;
}
async function run(control, callback) {
  notice.hidden = true;
  control.disabled = true;
  try { await callback(); } catch (error) { failure(error); }
  finally { control.disabled = false; }
}
function field(name, label, options={}) {
  const control = el(options.multiline ? "textarea" : "input", {name,type:options.type || "text",
    required:options.optional ? undefined : "", autocomplete:options.type === "password" ? "current-password" : undefined});
  if (options.type !== "file") control.value = options.value || "";
  return el("label", {}, label, control);
}
function selection(name,label,choices,value) {
  const control = el("select",{name,required:""},
    ...choices.map(([key,label])=>el("option",{value:key},label)));
  if (value !== undefined) control.value = value;
  return el("label",{},label,control);
}
function form(id, label, fields, callback) {
  const control = el("button",{type:"submit",class:"primary"},label);
  const frame = el("form",{id},...fields,el("div",{},control));
  frame.onsubmit = (event) => {
    event.preventDefault();
    run(control,()=>callback(Object.fromEntries(new FormData(frame))));
  };
  return frame;
}
function apply(path, payload={}) { return request(path,payload).then(render); }
const projectUrl = (project, suffix="") => {
  const work=new URLSearchParams(location.search).get('work');
  const context=project && suffix==='#overview' && SampleCraftShell.workModes(project).includes(work)?'&work='+encodeURIComponent(work):'';
  return "/"+(project ? "?project="+encodeURIComponent(project.id) : "")+context+suffix;
};
const operationsUrl = (project) => "/operations?project="+encodeURIComponent(project.id);
const taskUrl = (project,task) => {
  const from=moduleKey(),work=from==='overview'?SampleCraftShell.workKey(project,new URLSearchParams(location.search).get('work')):null;
  return projectUrl(project,'&from='+encodeURIComponent(from)+(work?'&work='+encodeURIComponent(work):'')+'#task/'+task.id);
};
const moduleKey = () => SampleCraftShell.canonicalModule(location.hash.startsWith("#task/") ?
  new URLSearchParams(location.search).get("from") || "overview" : location.hash.slice(1) || "overview");

function login() {
  SampleCraftEntrance.login();
}

function recentHistory(task) {
  return el("details",{},el("summary",{},"操作历史"),table(["时间","账号","动作","变更后"],
    task.history.map((step)=>[step.created_at,step.username,step.action,states[step.to_state]])));
}

function sampleTask(task, base) {
  const sample = task.sample;
  const last = sample.samples.at(-1);
  const review = sample.reviews.find((row)=>row.version===last?.version);
  const submitted = last ? table(["字段","当前 V"+last.version],
    Object.entries(sampleFields).map(([key,label])=>[label,last.payload[key]])) : null;
  const panels = [card("原图与生产要求",el("img",{class:"task-image",src:"/api/issues/"+sample.id+"/image",alt:"原始图片"}),
    table(["项目","内容"],[...(sample.evidence.observation_kind==='annotation_input'?
      [["标注需求",sample.evidence.annotation_request],["参考状态","待标注与独立质检确认"]]:
      [["模型原答",sample.evidence.observed_output],["参考事实",sample.evidence.accepted_fact],["证据",sample.evidence.fact_basis]]),
      ...Object.entries(sample.brief || {}).filter(([key])=>['objective','vary','preserve','stop_condition'].includes(key)).map(([key,val])=>[briefLabels[key],showValue(val)])]))];
  const contents = [!(task.grants.execute && ["PENDING","ACCEPTED","IN_PROGRESS","REWORK"].includes(task.state)) ? submitted : null,review?.decision === "REWORK" ? hint("返修要求 · "+review.reason) : null];
  if (task.grants.execute && ["PENDING","ACCEPTED","IN_PROGRESS","REWORK"].includes(task.state) && !task.blocked) {
    const fields = last ? (review?.decision==='REWORK'?review.fields:[]) : Object.keys(sampleFields);
    const editor=form("submit-sample","提交质检",fields.map((key)=>field(key,sampleFields[key],
      {multiline:true,value:task.private_draft?.[key] ?? last?.payload[key] ?? sample.evidence[key==="fact" ? "accepted_fact" : key==="evidence" ? "fact_basis" : ""]})),
        async(payload)=>{if(!confirm('确认提交当前标注版本？提交后进入待一审，需驳回后才能修改。'))return;await apply(base+"/submit",{payload,base_version:last?.version});});
    editor.append(perform('save-private-draft','保存私人草稿',async()=>{
      await request(base+'/draft',{payload:Object.fromEntries(new FormData(editor))});
      notice.hidden=false; notice.textContent='私人草稿已保存，仅本人可见。提交质检后才进入正式记录。';
    }));
    contents.push(editor);
  }
  if (task.review_stages?.length)contents.push(compactTable(['版本','阶段','决定','理由'],task.review_stages.map(r=>['V'+r.version,r.stage===1?'一审':'二审',r.decision==='APPROVE'?'通过':'驳回',r.reason])));
  if (task.grants.review && (task.state === "QA_REVIEW" || task.state==='APPROVED' && task.review_policy===2) && !task.blocked) {
    const stage=task.state==='APPROVED'?2:1;
    contents.push(para('当前阶段：'+(stage===1?'一审':'二审')),form("approve-sample",stage===1?'通过一审':'通过二审并完成',[field("reason","审核理由")],
      async(data)=>{if(!confirm(stage===1?'确认通过一审，送入待二审？':'确认通过二审并完成当前版本？'))return;await apply(base+"/review",{...data,stage,version:last.version,decision:"APPROVE",fields:[]});}),
    form("rework-sample","驳回返修",[selection("scope","可修改字段",Object.entries(sampleFields)),
      field("reason","返工理由")],data=>apply(base+"/review",
      {reason:data.reason,stage,version:last.version,decision:"REWORK",fields:[data.scope]})));
  }
  panels.push(card("标注内容",...contents));
  return el("div",{class:"task-layout"},...panels);
}

async function importedFile(file) {
  if (!file || file.size === 0 || file.size > 6 * 1024 * 1024) throw Error("请选择不超过 6 MB 的 JSON 报告");
  return JSON.parse(await file.text());
}

function metrics(run) {
  if (!run.report) return hint("等待导入报告。");
  const tables = [];
  if (run.kind==="target_effect") {
    const summary = run.report.summary;
    const acceptance = run.report.acceptance;
    if (acceptance) {
      const states={ENGINEERING_VALID:"工程合格",EXPLORATORY_IMPROVEMENT:"探索性改善",PREREGISTERED_THRESHOLDS_MET:"达到预登记数字标准"};
      tables.push(para(states[acceptance.status]+` · ${acceptance.valid_pairs} 个完整配对`),
        acceptance.reasons.length ? hint(acceptance.reasons.join(" · ")) : null,hint("真实业务价值仍待验证"));
    }
    const resultBars = el("div",{class:"result-bars"},...[["基线",summary.baseline_correct],["候选",summary.candidate_correct]]
      .map(([label,correct])=>el("label",{},`${label} ${correct} / ${summary.total}`,
        el("progress",{value:correct,max:summary.total,"aria-label":`${label}正确数`}))));
    tables.push(resultBars,table(["指标","分子","分母"],[
      ["基线正确",summary.baseline_correct,summary.total],["候选正确",summary.candidate_correct,summary.total],
      ["改善",summary.improvements,summary.total],["退化",summary.regressions,summary.total],
      ["缺失预测",summary.incomplete,summary.total],
    ]),el("details",{},el("summary",{},"逐题改善、退化和缺失"),table(["案例","基线","候选","缺失"],
      run.report.rows.map((row)=>[row.case_id,row.baseline_ok?"正确":"错误",row.candidate_ok?"正确":"错误",row.incomplete?"是":"否"]))));
  } else {
    const comparison = run.report.routing_report;
    tables.push(table(["方法","正确","分母","严重错误","缺失","无效"],Object.entries(comparison.groups).map(
      ([key,group])=>[methods[key],group.correct,group.total,group.severe_cases,group.missing,group.invalid])));
    for (const [key,group] of Object.entries(comparison.groups)) {
      const quality = group.plan_quality;
      const rows = group.rows || [];
      tables.push(el("details",{},el("summary",{},methods[key]+" · 核验与人工工作量"),
        quality ? para(`人工评分 ${quality.rated} / ${quality.expected_produce}。已评分均值 ${showValue(quality.rated_mean_out_of_10)} / 10。`) : null,
        table(["分流","正确","金标准分母","预测分母"],Object.entries(group.by_disposition || {}).map(
          ([route,x])=>[route,x.correct,x.expected,x.predicted])),
        table(["人工指标","已知合计","已知样本","未记录样本"],Object.entries(group.human_cost || {}).map(
          ([metric,entry])=>[metric,entry.known_sum,entry.known_cases,entry.unknown_cases])),
        table(["严重问题","次数"],Object.entries(group.severe_flags || {})),
        rows.length ? table(["开发题","分流结果","生产计划人工核验","得分"],rows.map(
          (row)=>[row.case_id,row.status,row.plan_status,row.plan_score])) : null));
    }
  }
  tables.push(para("原始记录 " + run.report.run_reference),hint("资源记录"),
    el("pre",{},JSON.stringify(run.report.resources || Object.fromEntries(Object.entries(run.report.routing_report.groups)
      .map(([key,row])=>[key,row.model_cost || "UNKNOWN"])),null,2)));
  return el("div",{},...tables);
}

function evaluationTask(task,base) {
  const prefix = base + "/evaluation";
  const editable = task.grants.execute && !task.blocked && ["IN_PROGRESS","COMPLETED"].includes(task.state);
  const setupLabels = {dataset_sha256:"冻结评测输入 SHA‑256",experiment_id:"实验编号",intervention:"干预方式",
    baseline_config:"基线标识",candidate_config:"候选标识",model:"模型",model_version:"模型版本",prompt_version:"提示版本"};
  const contents = [card("交付概况",el("div",{class:"delivery-summary"},el("strong",{},SampleCraftShell.batchTitle(task.iteration_title)),stateBadge(task.state,task.state==="COMPLETED"?"已完成":"待核验"),para(task.delivery.members+" 条图文 · "+displayDate(task.delivery.created_at))),
    el("details",{},el("summary",{},"版本与校验信息"),para("交付版本 "+task.delivery.id),para("清单 SHA-256 "+task.delivery.sha256)),
    link("下载批次 ZIP","/api/iterations/"+task.iteration_id+"/zip"),
    hint(task.delivery.quality.source),
    table(["生产质量指标","数量","分母"],[["哈希重复",task.delivery.quality.duplicate_images,task.delivery.quality.imports],
      ["退回返工",task.delivery.quality.reworks,task.delivery.quality.review_count]]),
    table(["覆盖范围","已通过独立图片","要求"],task.delivery.quality.coverage.map((x)=>[x.group,x.approved,x.minimum])))];
  const check = (name,label)=>el("label",{},el("input",{name,type:"checkbox",value:"yes"}),label);
  if(task.delivery_members?.length)contents.push(el('details',{class:'card'},el('summary',{},'交付内容 · '+task.delivery_members.length+' 条'),compactTable(['图文记录','版本','操作'],task.delivery_members.map(m=>[m.title,'V'+m.version,perform('inspect-delivery-'+m.issue_id,'核对内容',()=>{
    const d=el('dialog',{class:'agent-result-dialog'}),close=btn('关闭');close.onclick=()=>d.close();d.append(el('header',{class:'drawer-heading'},el('h2',{},m.title),close),el('div',{class:'drawer-body'},el('img',{class:'task-image',src:m.image_url,alt:m.title}),table(['字段','冻结内容'],Object.entries(sampleFields).map(([key,label])=>[label,m.sample[key]]))));d.onclose=()=>d.remove();document.body.append(d);d.showModal();
  })]))));
  const registration = el("details",{},el("summary",{},"目标效果预登记（可选；正式采纳必需）"),
    field("case_ids","独立评测集题目 ID，每行一个",{multiline:true,optional:true}),
    field("scope","适用范围",{optional:true}),field("source_reference","数据来源与可核对引用",{optional:true}),
    field("min_valid","最少有效配对",{type:"number",optional:true}),field("min_net_gain","最低正确题数净增",{type:"number",optional:true}),
    field("max_regressions","可接受退化数",{type:"number",optional:true}),
    selection("missing_policy","缺失处理",[["reject","存在缺失则不通过"],["count_as_incorrect","保留题目，缺失配对两组均计错"]]),
    check("preregister","我确认尚未查看效果结果，登记即冻结门槛"));
  const create = editable ? form("create-evaluation","登记",[
    selection("kind","评价类型",[["target_effect","目标模型效果"],["production_quality","数据生产质量"]]),

    ...Object.entries(setupLabels).map(([key,label])=>field(key,label)),registration,
  ],data=>{
    const payload={kind:data.kind,mode:task.delivery.synthetic?"synthetic":"external",...Object.fromEntries(Object.keys(setupLabels).map((key)=>[key,data[key]]))};
    if (data.kind==="target_effect" && data.preregister==="yes") {
      const {case_ids,scope,source_reference,missing_policy,min_valid,min_net_gain,max_regressions}=data;
      if ([min_valid,min_net_gain,max_regressions].some((value)=>value==="")) throw Error("请填齐三个门槛");
      payload.protocol={case_ids:case_ids.split(/\r?\n/).map((key)=>key.trim()).filter(Boolean),scope,source_reference,missing_policy,
        metric:"net_correct_gain",min_valid:Number(min_valid),min_net_gain:Number(min_net_gain),max_regressions:Number(max_regressions)};
      payload.confirm_before_results=true;
    }
    return apply(prefix+"/create",payload);
  }) : null;
  for (const item of task.evaluations) {
    const evaluation_id = item.id;
    const formal = item.kind==="target_effect" && item.setup.mode==="external" && !!item.setup.protocol;
    const output = [para(item.kind === "target_effect" ? "目标模型效果" : "数据生产质量"),
      el("p",{},"评价 ID ",el("code",{},evaluation_id)),
      hint(item.setup.mode === "synthetic" ? "合成演示" : "外部报告"),
      hint(item.review ? "已人工复核" : "等待人工复核"),
      table(["配置","登记值"],Object.entries(setupLabels).map(([key,label])=>[label,item.setup[key]])),metrics(item)];
    if (item.setup.protocol) output.splice(5,0,el("details",{},el("summary",{},"冻结的评价标准"),
      el("pre",{},JSON.stringify(item.setup.protocol,null,2)),para(item.setup.protocol_sha256)));
    if (item.report?.evidence) output.push(el("details",{},el("summary",{},"原始运行来源及报告摘要"),
      el("pre",{},JSON.stringify(item.report.evidence,null,2)),para(item.report_sha256)));
    if (item.review) output.push(para("人工复核 · "+item.review.actor+" · "+item.review.notes));
    if (item.decision) output.push(para("决定 "+item.decision.decision+" · "+item.decision.reason));
    if (editable && !item.report) output.push(form("import-"+evaluation_id,"导入离线评分 JSON",[
      field("report","结果文件",{type:"file"}),
    ],async(data)=>apply(prefix+"/import",{report:await importedFile(data.report),evaluation_id})));
    if ((formal ? task.grants.manage : editable) && item.report && !item.review) output.push(form("review-"+evaluation_id,"确认人工复核",[
      field("notes","复核记录"),
      formal ? check("source_verified","我已独立比对原始运行、哈希、冻结集来源和授权") : null,
    ],data=>apply(prefix+"/review",{...data,source_verified:data.source_verified==="yes",report_sha256:item.report_sha256,evaluation_id})));
    if (editable && item.review && !item.decision) output.push(form("decide-"+evaluation_id,"记录决定",[
      selection("decision","结果",formal && item.review.source_verified && item.report.acceptance?.status==="PREREGISTERED_THRESHOLDS_MET" ?
        [["ADOPT","采纳"],["DECLINE","不采纳"],["STOP","停止"]] : [["DECLINE","不采纳"],["STOP","停止"]]),
      field("reason","决策理由"),
    ],data=>apply(prefix+"/decide",{...data,evaluation_id})));
    contents.push(card(item.setup.experiment_id,...output));
  }
  if (create) contents.push(el("details",{class:"card",open:task.evaluations.length ? undefined : ""},
    el("summary",{},"登记评价"),create));
  return el("div",{class:"stack"},...contents);
}

function taskScreen(task,project,members,siblings=[]) {
  const base = "/api/tasks/"+task.id;
  const selectable = (role,name) => selection(name,name==="reviewer"?"质检人":"执行人",
      members.filter((m)=>m.enabled && m.role===role).map((m)=>[m.id,m.username]));
  const controls = [];
  const simple = (action,label) => perform(action,label,()=>apply(base+"/"+action));
  if (task.blocked) {
    controls.push(para("阻塞 · "+task.blocked));
    if(task.grants.manage) controls.push(form("unblock","解除阻塞",[field("reason","原因")],
      data=>apply(base+"/unblock",data)));
  } else {
    if(task.kind==='evaluation' && task.grants.execute && task.state!=='COMPLETED')controls.push(form('report-evaluation-blocker','报告材料或资源阻碍',[field('reason','需协调的事项')],data=>apply(base+'/report-blocker',data)));
    if (task.kind!=="evaluation" && task.grants.execute && task.state === "PENDING" && task.review_policy!==2) controls.push(simple("accept","接单"),
      form("decline","拒绝任务",[field("reason","原因")],data=>apply(base+"/decline",data)));
    if (task.kind==="evaluation" && task.grants.execute && ["PENDING","ACCEPTED"].includes(task.state)) controls.push(simple("start","开始评测"));
    if (task.grants.review && task.state === "SUBMITTED") controls.push(simple("begin-review","开始一审"));
    if (task.grants.review && task.state === "APPROVED" && task.review_policy!==2) controls.push(simple("complete","完成质检（旧流程）"));
    if (task.grants.manage && !["COMPLETED","DECLINED"].includes(task.state)) controls.push(
      form("block","标记阻塞",[field("reason","原因")],data=>apply(base+"/block",data)));
    if (task.grants.manage && !task.submitted_at && ["PENDING","DECLINED","ACCEPTED","IN_PROGRESS"].includes(task.state)) {
      controls.push(form("reassign","重新分派",[selectable(task.role,"assignee"),
        task.kind==="sample"?selectable("qa","reviewer"):null,field("reason","原因")],
      data=>apply(base+"/reassign",data)));
    }
  }
  const back = moduleKey();
  const entry = SampleCraftShell.entries(project,{admin:false}).find(row=>row.key===back);
  view.replaceChildren(el("div",{class:"heading"},link("返回"+(entry?.label || "工作总览"),projectUrl(project,"#"+(entry?.key || "overview"))),
    el("h1",{},SampleCraftShell.taskTitle(task)),
    para((states[SampleCraftShell.taskStatus(task)] || task.state)+" · "+priorities[task.priority]),task.notes && !task.notes.includes("参考稿与工作进度为受控模拟") ? hint(task.notes) : null),
  el("div",{class:"stack"},controls.length ? card("当前可操作",...controls) : null,
    el('div',{id:'task-guideline-slot'}),

    task.kind === "sample" ? sampleTask(task,base) : evaluationTask(task,base),
    task.sample ? card('版本历史',versionHistory(project,task.issue_id)) : null,
    card("任务记录",recentHistory(task))));
  view.querySelector('.heading').append(SampleCraftHelp.button(project,{resource_type:'task',resource_id:task.id},'询问此任务'));
  const content=view.querySelector('.task-layout');if(content){content.dataset.helpKind='task';content.dataset.helpId=task.id;content.dataset.helpProject=project.id;}
  const normSlot=view.querySelector('#task-guideline-slot');
  SampleCraftWorkbench.taskNorm(project,task).then(node=>{if(normSlot.isConnected)normSlot.replaceChildren(node);}).catch(error=>{if(normSlot.isConnected)normSlot.replaceChildren(hint(error.message));});
  const next=siblings.find(row=>row.id!==task.id && row.kind===task.kind &&
    ['todo','returned','recheck'].includes(SampleCraftShell.taskBucket(row)));
  if(next && !['todo','returned','recheck'].includes(SampleCraftShell.taskBucket(task))) {
    view.append(card('继续工作',para('本条已进入后续流程，可继续处理下一项。'),
      el('a',{id:'next-work-task',class:'button primary',href:taskUrl(project,next)},'处理下一条 · '+SampleCraftShell.taskTitle(next))));
  }
}

function moduleHeading(title,description) {
  return el("div",{class:"heading"},el("h1",{},title),hint(description));
}

function displayDate(value) {
  const date=new Date(value);
  return Number.isNaN(date.getTime()) ? '未记录' : new Intl.DateTimeFormat('zh-CN',{
    month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hour12:false}).format(date);
}

function stateBadge(status,label) {
  return el('span',{class:'status-badge','data-status':status},label || listLabels[status] || status);
}

// A single list vocabulary for tasks and batches. Preview never performs a business mutation.
function recordList(project,key,records,{preview,empty='暂无对应记录。',second='所属批次',first='任务',dateTitle='更新时间',filterBatch=true,
  groups=null,defaultStatus='',compact=false,selection=null,cardGroups=false,actionModes=null}={}) {
  const aiActions=selection;selection=null;
  const storageKey=['samplecraft-list-v2',listOwner,project.id,key].join(':');
  let state=listStates.get(storageKey);
  if(!state) {
    let saved={};
    try { saved=JSON.parse(sessionStorage.getItem(storageKey) || '{}'); } catch {}
    state={status:defaultStatus,batch:'',search:'',sort:key==='overview'||cardGroups?'work':'newest',size:10,page:1,...saved};
    listStates.set(storageKey,state);
  }
  state=Object.assign({status:defaultStatus,batch:'',search:'',sort:'newest',size:10,page:1},state);
  listStates.set(storageKey,state);
  const save=()=>{try { sessionStorage.setItem(storageKey,JSON.stringify(state)); } catch {}};
  const root=el('div',{class:'list-workspace','data-list-key':key});
  const panel=el('section',{class:'data-panel','aria-label':'任务列表'});
  const tabs=el('div',{class:cardGroups?'queue-counts selectable-counts unified-task-cards':'status-tabs','aria-label':'按状态筛选'});
  const search=el('input',{type:'search',id:'task-list-search',placeholder:'搜索任务编号、名称或批次','aria-label':'搜索任务'});
  search.value=state.search;
  const batches=[...new Map(records.map(row=>[row.batchId,row.batch])).entries()];
  const batch=el('select',{id:'task-list-batch','aria-label':second},el('option',{value:''},'全部批次'),
    ...batches.map(([id,title])=>el('option',{value:id},title)));
  batch.value=batches.some(([id])=>id===state.batch) ? state.batch : ''; state.batch=batch.value;
  const sort=el('select',{id:'task-list-sort','aria-label':'任务排序'},
    ...(key==='overview'||cardGroups?[el('option',{value:'work'},'优先待办')]:[]),
    el('option',{value:'newest'},'最近更新'),el('option',{value:'oldest'},'最早更新'),el('option',{value:'title'},'名称排序'));
  sort.value=state.sort;
  const toolbar=el('div',{class:'list-toolbar'},search,batch,sort);
  if(groups && !cardGroups) {
    const history=el('select',{id:'task-list-history','aria-label':'历史与跟进'},
      ...[['','常用任务'],['all','全部记录'],['done','已完成记录'],['attention','异常待协调'],['waiting','等待他人']]
        .map(([value,label])=>el('option',{value},label)));
    history.value=['done','attention','waiting'].includes(state.status)?state.status:state.status===''?'all':'';
    history.onchange=()=>update('status',history.value==='all'?'':history.value || defaultStatus);
    toolbar.append(history);
  }
  if(cardGroups){
    const more=el('details',{class:'task-scope-menu'}),menu=el('div',{class:'task-scope-options'});
    for(const [value,label] of [['','全部记录'],['attention','异常待协调'],['waiting','等待他人'],...(key==='annotation'?[['done','已完成']]:[])]){
      const option=btn(label);option.dataset.scope=value;option.onclick=()=>{more.open=false;update('status',value);};menu.append(option);
    }
    more.append(el('summary',{},'更多记录'),menu);toolbar.append(more);
  }
  const actionSlot=el('div',{class:'unified-agent-actions'});if(cardGroups)toolbar.append(actionSlot);
  batch.hidden=!filterBatch;
  const grid=el('table',{class:'data-table'+(selection?' has-selection':'')},el('thead',{},el('tr',{},
    ...(selection?[selection.head,first,second,'状态',dateTitle,'操作']:[first,second,'状态',dateTitle,'操作']).map(label=>el('th',{scope:'col'},label)))));
  const body=el('tbody'); grid.append(body);
  const footer=el('div',{class:'list-pagination','aria-label':'列表分页'});
  const aside=el('aside',{class:'task-preview',hidden:'','aria-label':'任务预览'});
  panel.append(...(cardGroups?[]:[tabs]),toolbar,...(selection?[selection.bar]:[]),el('div',{class:'data-table-scroll'},grid),footer); root.append(...(cardGroups?[tabs]:[]),panel,aside);if(aiActions)panel.prepend(aiActions.bar);
  window.addEventListener('samplecraft:data-changed',e=>{if(root.isConnected&&e.detail.project_id===project.id)render();});
  let ticket=0;
  const close=()=>{
    const selected=state.selected; state.selected=null; save(); ticket++;
    aside.hidden=true; aside.replaceChildren(); root.classList.remove('has-preview');
    body.querySelectorAll('tr').forEach(row=>row.classList.remove('is-selected'));
    body.querySelectorAll('[data-preview-id]').forEach(button=>button.setAttribute('aria-expanded','false'));
    body.querySelector(`[data-preview-id="${selected}"]`)?.focus();
  };
  const open=async row=>{
    state.selected=row.id; save(); const current=++ticket;
    root.classList.add('has-preview'); aside.hidden=false;
    const dismiss=btn('×'); dismiss.className='preview-close'; dismiss.setAttribute('aria-label','关闭任务预览'); dismiss.onclick=close;
    const heading=el('div',{class:'preview-heading'},el('h2',{},'任务预览'),dismiss);
    const content=el('div',{class:'preview-content'},hint('正在读取获准访问的任务资料…'));
    const previous=btn('上一条'),next=btn('下一条');
    const visible=SampleCraftShell.selectRows(records,state).rows, index=visible.findIndex(item=>item.id===row.id);
    previous.disabled=index<=0; next.disabled=index<0 || index===visible.length-1;
    previous.onclick=()=>open(visible[index-1]); next.onclick=()=>open(visible[index+1]);
    const action=el('a',{class:'button primary',href:row.href},row.action);
    action.onclick=()=>{state.scrollY=window.scrollY;save();};
    aside.replaceChildren(heading,content,el('div',{class:'preview-footer'},el('div',{class:'actions'},previous,next),action));
    dismiss.focus({preventScroll:true});
    body.querySelectorAll('tr').forEach(tr=>tr.classList.toggle('is-selected',tr.dataset.rowId===row.id));
    body.querySelectorAll('[data-preview-id]').forEach(button=>button.setAttribute('aria-expanded',String(button.dataset.previewId===row.id)));
    aside.onkeydown=event=>{if(event.key==='Escape'){event.preventDefault();close();}};
    try {
      const detail=await preview(row);
      if(current===ticket && state.selected===row.id && root.isConnected) content.replaceChildren(...detail);
    } catch(error) {
      if(current===ticket && root.isConnected) content.replaceChildren(hint('预览未能加载：'+error.message),
        para('请重试或从任务操作进入详情。'));
    }
  };
  const update=(key,value)=>{state[key]=value; state.page=1; draw();};
  const draw=()=>{
    if(!groups && state.status && !records.some(row=>row.status===state.status)) state.status='';
    const result=SampleCraftShell.selectRows(records,state); state.page=result.page; save();
    if(selection)selection.head.onclick=()=>{selection.selectPage(result.rows);draw();};
    tabs.replaceChildren(...(groups || ['',...new Set(records.map(row=>row.status))].map(status=>[status,null])).map(([status,name])=>{
      const count=status ? records.filter(row=>row.status===status).length : records.length;
      const label=name || (status ? records.find(row=>row.status===status)?.statusLabel || listLabels[status] || status : '全部');
      const control=btn(cardGroups?'':label+' '+count); control.dataset.status=status; control.setAttribute('aria-pressed',String(state.status===status));
      if(cardGroups){control.className='queue-choice';control.dataset.homeQueue=status;control.append(el('span',{},label),el('strong',{},String(count)),el('small',{},'查看对应事项 →'));}
      control.onclick=()=>update('status',status); return control;
    }));
    if(cardGroups){
      const modes=actionModes?.(state.status)||[];
      actionSlot.replaceChildren(...(modes.length?[SampleCraftBatch.selector(project,modes,{compact:true,showTaskLink:false,batchId:state.batch,batchTitle:batch.selectedOptions[0]?.textContent,search:state.search}).bar]:[]));
      const scope=toolbar.querySelector('.task-scope-menu summary');if(scope)scope.textContent=groups.some(([id])=>id===state.status)?'更多记录':({'':'全部记录',attention:'异常待协调',waiting:'等待他人',done:'已完成'})[state.status]||'更多记录';
    }
    const history=toolbar.querySelector('#task-list-history');
    if(history) history.value=groups?.some(([id])=>id===state.status)?'':state.status || 'all';
    body.replaceChildren(...result.rows.map(row=>{
      const title=preview ? btn(row.title) : el('a',{href:row.href},row.title);
      title.className='record-title'; title.title=row.title;
      if(preview) {title.dataset.previewId=row.id; title.setAttribute('aria-expanded',String(state.selected===row.id)); title.onclick=()=>open(row);}
      const image=row.image ? el('img',{class:'record-thumb',src:row.image,alt:'',loading:'lazy'}) : el('span',{class:'record-type','aria-hidden':'true'},row.kind==='evaluation'?'评':'批');
      const action=el('a',{href:row.href,class:'row-action',...(row.task ? {'data-task-id':row.id} : {})},row.action);
      action.onclick=()=>{state.scrollY=window.scrollY;save();};
      return el('tr',{'data-row-id':row.id,class:state.selected===row.id?'is-selected':''},
        selection?el('td',{class:'selection-cell'},selection.checkbox(row)):null,
        el('td',{},el('div',{class:'record-identity'},image,el('div',{},title,el('span',{class:'record-meta'},row.subtitle),
          el('span',{class:'record-batch-mobile'},row.batch)))),
        el('td',{},el('span',{class:'record-batch',title:row.batch},row.batch)),
        el('td',{},stateBadge(row.badgeStatus || row.status,row.statusLabel)),el('td',{},el('time',{datetime:row.updated || '',title:row.updated || '未记录'},displayDate(row.updated))),
        el('td',{},action));
    }));
    if(!result.rows.length) body.append(el('tr',{},el('td',{colspan:selection?6:5,class:'list-empty'},
      records.length?'没有匹配的任务，请调整筛选条件。':empty)));
    const previous=btn('上一页'),next=btn('下一页'); previous.disabled=result.page===1; next.disabled=result.page===result.pages;
    previous.onclick=()=>{state.page--;draw();}; next.onclick=()=>{state.page++;draw();};
    const size=el('select',{'aria-label':'每页条数'},...[10,20,50].map(n=>el('option',{value:n},'每页 '+n+' 条')));
    size.value=String(result.size); size.onchange=()=>update('size',Number(size.value));
    footer.replaceChildren(el('span',{class:'list-total',role:'status'},'共 '+result.total+' 项'+(records.length!==result.total?' / 全部 '+records.length+' 项':'')),
      size,previous,el('span',{},result.page+' / '+result.pages),next);
    if(state.selected && !result.rows.some(row=>row.id===state.selected)) close();
  };
  search.oninput=()=>update('search',search.value); search.onchange=search.oninput;
  batch.onchange=()=>update('batch',batch.value); sort.onchange=()=>update('sort',sort.value);
  draw();
  if(compact) {tabs.hidden=true; toolbar.hidden=true; footer.hidden=true;}
  root.onkeydown=event=>{if(event.key==='Escape' && state.selected){event.preventDefault();close();}};
  const selected=records.find(row=>row.id===state.selected);
  requestAnimationFrame(()=>{
    if(!root.isConnected) return;
    if(selected && preview) open(selected);
    if(state.scrollY) window.scrollTo(0,state.scrollY);
  });
  return root;
}

function taskCards(project,rows,empty='暂无对应任务。',key=moduleKey(),options={}) {
  const records=rows.map(task=>({id:task.id,task,kind:task.kind,title:SampleCraftShell.taskTitle(task),
    workRank:({action:0,blocked:1,waiting:2,done:3})[SampleCraftShell.queueState(task)],
    subtitle:task.id.slice(0,8).toUpperCase()+(task.version?' · V'+task.version:''),
    batch:SampleCraftShell.batchTitle(task.iteration_title),batchId:task.iteration_id,status:SampleCraftShell.taskBucket(task),badgeStatus:SampleCraftShell.taskStatus(task),
    statusLabel:listLabels[SampleCraftShell.taskStatus(task)],
    updated:task.updated_at || task.history?.at(-1)?.created_at || task.created_at,
    image:task.issue_id?'/api/issues/'+task.issue_id+'/image':null,href:taskUrl(project,task),action:SampleCraftShell.taskAction(task)}));
  const selection=options.compact||options.cardGroups?null:SampleCraftBatch.selector(project,key==='annotation'?['prelabel','repair']:key==='qa-tasks'?['qa']:['evaluation']);
  return recordList(project,key,records,{empty,selection,groups:options.compact?null:SampleCraftShell.workGroups(key),defaultStatus:'todo',...options,preview:async row=>{
    const task=await request('/api/tasks/'+row.id);
    if(task.project_id!==project.id) throw Error('任务不属于当前项目');
    const sample=task.sample,last=sample?.samples.at(-1),review=sample?.reviews.find(item=>item.version===last?.version);
    const contents=[el('h3',{},sample?.evidence.title || row.title),el('div',{class:'actions'},
      hint(row.subtitle),stateBadge(SampleCraftShell.taskStatus(task)))];
    if(sample) {
      contents.push(el('img',{class:'preview-image',src:'/api/issues/'+sample.id+'/image',alt:'原始图片'}));
      if(task.blocked) contents.push(el('div',{class:'preview-warning'},el('strong',{},'当前阻塞'),para(task.blocked)));
      if(review?.decision==='REWORK') contents.push(el('div',{class:'preview-warning'},el('strong',{},'本次返工要求'),
        para(review.reason),hint('可修改：'+review.fields.map(key=>sampleFields[key]).join('、')+'；其他字段保持不变。')));
      contents.push(el('h4',{},'已确认内容'),table(['项目','内容'],[
        ['认可事实',sample.evidence.accepted_fact || '待核实'],['事实依据',sample.evidence.fact_basis || '待补充']]));
      contents.push(el('details',{},el('summary',{},'生产要求'),table(['要求','内容'],
        Object.entries(briefLabels).filter(([key])=>sample.brief?.[key] && key!=='coverage').map(([key,label])=>[label,sample.brief[key]]))),
      el('details',{},el('summary',{},'来源与历史版本'),para('来源：'+sample.evidence.source),para('许可：'+sample.evidence.license),
        para('已提交版本：'+sample.samples.length),hint('预览不会领取、修改或提交任务。')));
    } else {
      contents.push(para(task.delivery?.members+' 个冻结样本'),hint('交付时间：'+displayDate(task.delivery?.created_at)),
        para('已有 '+(task.evaluations?.length || 0)+' 条评价记录'),hint('配置、报告与采纳操作请进入评价详情。'));
    }
    return contents;
  }});
}

async function operationsModule(key,project,rows) {
  return SampleCraftWorkbench.workflow(project,key);
}

async function taskModule(key,project,tasks,{merged=false}={}) {
  const options = {
    annotation:['标注任务','开始标注、保存草稿或确认提交；返修后重新进入一审。',t=>t.kind==='sample' && t.grants.execute],
    'qa-tasks':['质检任务','同一质检账号依次完成一审、二审；任一级均可驳回返修。',t=>t.kind==='sample' && t.grants.review],
    evaluation:['评测任务','核验交付质量；准备独立评测协议、复核目标模型效果。',t=>t.kind==='evaluation' && t.grants.execute],
  };
  const [title,description,accept]=options[key],rows=tasks.filter(accept);
  const query=new URLSearchParams(location.search);
  const legacy=({rework:'returned',effects:'done','revision-review':'recheck'})[location.hash.slice(1)];
  const initial=query.has('queue')?query.get('queue'):legacy;
  if(initial!==undefined && initial!==null) {
    const storageKey=['samplecraft-list-v2',listOwner,project.id,key].join(':');
    let state=listStates.get(storageKey);if(!state){try{state=JSON.parse(sessionStorage.getItem(storageKey)||'{}');}catch{state={};}}
    listStates.set(storageKey,{...state,status:['todo','returned','recheck','submitted','done','attention','waiting',''].includes(initial)?initial:'todo',page:1});
    query.delete('queue');history.replaceState(null,'',location.pathname+'?'+query.toString()+'#'+(merged?'overview':key));
  }
  const tools=key==='evaluation'?null:el('div',{class:'module-top-actions'},SampleCraftWorkbench.fileTools(project,key==='annotation'?'template':'quality'));
  const modes=SampleCraftShell.workModes(project);
  const workSelect=modes.length>1?el('select',{'aria-label':'工作身份'},...modes.map(mode=>el('option',{value:mode},options[mode][0]))):null;
  if(workSelect){workSelect.value=key;workSelect.onchange=()=>{const url=new URL(location.href);url.searchParams.set('work',workSelect.value);url.hash='overview';history.replaceState(null,'',url);render();};}
  const heading=el('div',{class:'module-topline'},moduleHeading(merged?'工作总览':title,description),el('div',{class:'unified-header-actions'},workSelect,tools));
  const list=taskCards(project,rows,'暂无对应任务。',key,{cardGroups:merged,actionModes:bucket=>
    key==='annotation'?(bucket==='todo'?['prelabel']:bucket==='returned'?['repair']:[]):
    key==='qa-tasks'?(bucket==='todo'?['qa']:[]):bucket==='todo'?['evaluation']:[]});
  if(!merged)return [heading,list];
  const notice=el('div',{class:'agent-pending-notice',hidden:''});
  const root=el('div',{class:'unified-role-home','data-work-mode':key},heading,notice,list);
  async function pending(){try{const value=await request('/api/agent-tasks?project_id='+project.id+'&bucket=waiting&size=1');if(!root.isConnected)return;notice.hidden=!value.counts.waiting;notice.replaceChildren(link('待我确认 · '+value.counts.waiting+' 项 Agent任务 →',projectUrl(project,'#agent-tasks')));}catch{notice.hidden=false;notice.replaceChildren(link('查看Agent任务',projectUrl(project,'#agent-tasks')));}}
  requestAnimationFrame(pending);window.addEventListener('samplecraft:data-changed',e=>{if(root.isConnected&&e.detail.project_id===project.id)pending();});
  return [root];
}

function compactTable(headers,rows,cls='') {
  return el('div',{class:'summary-scroll'},el('table',{class:'compact-table '+cls},
    el('thead',{},el('tr',{},...headers.map(label=>el('th',{scope:'col'},label)))),
    el('tbody',{},...rows.map(row=>el('tr',{},...row.map(value=>el('td',{},value instanceof Node?value:showValue(value))))))));
}

function summaryPage(project,endpoint,{headers,cells,className='',search=true,onPage,batchFilter=false,selection=null}={}) {
  const aiActions=selection;selection=null;
  const key=['summary-page',listOwner,project.id,endpoint].join(':');
  let state;try{state=JSON.parse(sessionStorage.getItem(key)||'null');}catch{}
  state=state || {page:1,size:10,q:''};
  const root=el('div',{class:'summary-page'}),content=el('div',{class:'summary-body'},hint('正在读取资料…'));
  const controls=el('div',{class:'list-pagination'}),toolbar=el('div',{class:'list-toolbar'});
  const batchPick=batchFilter?el('select',{'aria-label':'筛选所属批次'},el('option',{value:''},'全部批次')):null;
  if(batchPick){batchPick.onchange=()=>{state.batch=batchPick.value;state.page=1;load();};toolbar.append(batchPick);}
  if(search) {
    const input=el('input',{type:'search',placeholder:'搜索名称或编号','aria-label':'搜索资料'}); input.value=state.q;
    let timer;
    const change=()=>{clearTimeout(timer);timer=setTimeout(()=>{state.q=input.value;state.page=1;load();},180);};
    input.oninput=change;input.onchange=change;toolbar.append(input);root.append(toolbar);
  }
  if(batchPick && !toolbar.parentNode)root.append(toolbar);
  if(aiActions)root.append(aiActions.bar);root.append(content,controls);let stamp=0;
  window.addEventListener('samplecraft:data-changed',e=>{if(root.isConnected&&e.detail.project_id===project.id)load();});
  async function load() {
    const current=++stamp;
    try {
      const result=await request(endpoint+(endpoint.includes('?')?'&':'?')+new URLSearchParams(state));
      if(current!==stamp || !root.isConnected) return;
      state.page=result.page;
      if(batchPick){batchPick.replaceChildren(el('option',{value:''},'全部批次'),...(result.batches||[]).map(b=>el('option',{value:b.id},b.title+'（'+b.count+'）')));batchPick.value=state.batch||'';}
      sessionStorage.setItem(key,JSON.stringify(state));

      const drawRows=()=>content.replaceChildren(result.rows.length?compactTable(selection?[selection.head,...headers]:headers,result.rows.map(row=>selection?[selection.checkbox(row),...cells(row,result)]:cells(row,result)),className+(selection?' has-selection':'')):hint('暂无匹配记录。'));
      if(selection)selection.head.onclick=()=>{selection.selectPage(result.rows);drawRows();};drawRows();
      const previous=btn('上一页'),next=btn('下一页'),size=el('select',{'aria-label':'资料每页条数'},
        ...[10,20,50].map(n=>el('option',{value:n},'每页 '+n+' 条')));
      previous.disabled=result.page<=1;next.disabled=result.page>=result.pages;size.value=String(state.size);
      previous.onclick=()=>{state.page--;load();};next.onclick=()=>{state.page++;load();};size.onchange=()=>{state.size=Number(size.value);state.page=1;load();};
      controls.replaceChildren(el('span',{class:'list-total'},'共 '+result.total+' 条'),size,previous,el('span',{},result.page+' / '+result.pages),next);
      onPage?.(result);
    } catch(error) {
      if(current===stamp && root.isConnected) content.replaceChildren(hint('读取失败：'+error.message),perform('retry-summary','重试',load));
    }
  }
  requestAnimationFrame(()=>{if(root.isConnected) load();});
  return root;
}

function catalogView(project,kind) {
  const release=kind==='deliveries';
  return summaryPage(project,'/api/projects/'+project.id+'/catalog/'+kind,{
    batchFilter:!release,
    headers:release?['交付版本 / 批次','图文条数','状态','操作']:['图文记录','所属批次','当前进度','当前处理人','交付版本','操作'],
    className:'catalog-table',cells:row=>{
      if(release) return [el('div',{},el('a',{href:projectUrl(project,'#release/'+row.id)},'交付版本 · '+row.id.slice(0,8).toUpperCase()),hint(SampleCraftShell.batchTitle(row.title))),row.members,
        stateBadge('COMPLETED','已发布'),link('查看清单',projectUrl(project,'#release/'+row.id))];
      const title=el('div',{class:'record-identity'},el('img',{class:'record-thumb',src:'/api/issues/'+row.id+'/image',alt:'',loading:'lazy'}),
        el('div',{},el('a',{href:projectUrl(project,'#sample/'+row.id)},SampleCraftShell.recordTitle(row.title,row.display_fact,row.id)),hint(row.id.slice(0,8).toUpperCase())));
      const status=SampleCraftShell.taskStatus(row),owner=['SUBMITTED','QA_REVIEW','APPROVED'].includes(row.state)?row.reviewer_name:row.state==='COMPLETED'?'—':row.assignee_name;
      return [title,row.batch_id?SampleCraftWorkbench.textLink(SampleCraftShell.batchTitle(row.batch),()=>SampleCraftWorkbench.batchDetail(project,row.batch_id)): '独立记录',row.state?stateBadge(status):'待派工',owner || '待分派',
        row.delivery_id?el('a',{href:projectUrl(project,'#release/'+row.delivery_id)},row.delivery_id.slice(0,8).toUpperCase()):'尚未交付',
        link('查看记录',projectUrl(project,'#sample/'+row.id))];
    }});
}

function versionHistory(project,issue) {
  const result=el('div',{class:'version-diff',hidden:''});
  const left=el('input',{type:'number',min:'1',value:'1','aria-label':'对比版本A'});
  const right=el('input',{type:'number',min:'1',value:'2','aria-label':'对比版本B'});
  const endpoint='/api/issues/'+issue;
  const compare=async(a,b)=>{
    const pair=await request(endpoint+'/version-pair?'+new URLSearchParams({from:a,to:b}));
    result.hidden=false;
    result.replaceChildren(el('h3',{},'V'+pair.from+' → V'+pair.to),compactTable(['字段','修改前','修改后','变化'],pair.fields.map(field=>[
      sampleFields[field.field] || field.field,field.before,field.after,field.changed?'已修改':'保持不变']),'diff-table'));
  };
  return el('div',{},summaryPage(project,endpoint+'/versions',{
    search:false,className:'version-table',headers:['版本','修改字段','审核结果','操作'],cells:row=>[
      'V'+row.version,row.version===1?'首次提交':row.changed_fields.map(field=>sampleFields[field] || field).join('、'),
      ({APPROVE:'已通过',REWORK:'已退回'})[row.decision] || '待审核',row.version>1?
        perform('compare-version-'+row.version,'对比上一版',()=>compare(row.version-1,row.version)):'初始版本']}),
    el('div',{class:'version-compare-controls'},fieldGroup('版本 A',left),fieldGroup('版本 B',right),
      perform('compare-selected-versions','对比所选版本',()=>compare(left.value,right.value))),result);
}

function fieldGroup(label,input) {return el('label',{},label,input);}

async function sampleScreen(project,issue,stamp) {
  const scope=await request('/api/projects/'+project.id+'/catalog/assets?q='+issue);
  if(!scope.rows.some(row=>row.id===issue)) throw Error('样本不属于当前项目');
  const sample=await request('/api/issues/'+issue),last=sample.samples.at(-1);
  if(stamp!==rendering) return;
  view.replaceChildren(link('返回项目数据',projectUrl(project,'#assets')),moduleHeading(SampleCraftShell.recordTitle(sample.evidence.title,sample.evidence.accepted_fact,issue),''),
    el('div',{class:'task-layout'},card('原图与来源',el('img',{class:'task-image',src:'/api/issues/'+issue+'/image',alt:'原始图片'}),
      para('来源：'+sample.evidence.source),para('许可：'+sample.evidence.license)),card('当前内容',
      table(['项目','内容'],[['模型原答',sample.evidence.observed_output],['认可事实',sample.evidence.accepted_fact],['事实依据',sample.evidence.fact_basis],
        ['当前提交版本',last?'V'+last.version:'尚未提交']]))),card('版本历史',versionHistory(project,issue)));
}

function releaseScreen(project,key) {
  const meta=el('div',{class:'release-meta'});
  view.replaceChildren(link('返回交付记录',projectUrl(project,project.roles.includes('operations')?'#delivery':'#deliveries')),
    moduleHeading('交付清单','以下成员及版本来自发布时冻结的清单。'),meta,
    summaryPage(project,'/api/projects/'+project.id+'/releases/'+key,{search:false,headers:['样本','冻结版本','图片哈希'],className:'release-members',
      cells:row=>[row.title,'V'+row.version,el('code',{},row.sha256.slice(0,16)+'…')],
      onPage:result=>meta.replaceChildren(para(SampleCraftShell.batchTitle(result.title)),hint('交付编号：'+result.id),hint('冻结清单 SHA-256：'+result.sha256),
        link('下载冻结数据包','/api/iterations/'+result.batch_id+'/zip'),
        SampleCraftWorkbench.control('导出交付CSV',()=>SampleCraftWorkbench.download(project,'delivery','csv','',{delivery:key})),
        SampleCraftWorkbench.control('导出交付JSONL',()=>SampleCraftWorkbench.download(project,'delivery','jsonl','',{delivery:key})))}));
}


async function overview(project,data) {
  return taskModule(SampleCraftShell.workKey(project,new URLSearchParams(location.search).get('work')),project,data,{merged:true});
}

// Keep bookmarked task modules and old detail links within the unified workspace.
// Only aliases belonging to the current role are redirected; permission checks remain intact.
function normalizeWorkAddress(project) {
  const url=new URL(location.href),raw=url.hash.slice(1),allowed=SampleCraftShell.workModes(project);
  const key=SampleCraftShell.canonicalModule(raw),from=SampleCraftShell.canonicalModule(url.searchParams.get('from')||'');
  if(allowed.includes(key)){
    const queue=({rework:'returned','revision-review':'recheck',effects:'done'})[raw];
    if(queue&&!url.searchParams.has('queue'))url.searchParams.set('queue',queue);
    url.searchParams.set('work',key);url.hash='overview';
    history.replaceState(null,'',url);
  }else if(raw.startsWith('task/')&&allowed.includes(from)){
    url.searchParams.set('from','overview');url.searchParams.set('work',from);history.replaceState(null,'',url);
  }
}


function profileView(project,user) {
  const W=SampleCraftWorkbench,input=el('input',{name:'avatar',type:'file',accept:'image/png,image/jpeg,image/webp',hidden:'','aria-label':'上传头像'});
  const picture=user.has_avatar?el('img',{src:'/api/profile/avatar',alt:'当前头像'}):el('span',{},(user.nickname || user.username).slice(0,1).toUpperCase());
  const avatar=el('button',{type:'button',class:'profile-avatar-picker','aria-label':'更换头像',title:'更换头像'},picture,el('span',{class:'avatar-camera'},W.icon('camera')));
  let preview=null;avatar.onclick=()=>input.click();input.onchange=()=>{
    const file=input.files[0];if(!file)return;
    if(file.size>256*1024 || !['image/png','image/jpeg','image/webp'].includes(file.type)){input.value='';failure(Error('请选择不超过256KB的PNG、JPEG或WebP图片。'));return;}
    if(preview)URL.revokeObjectURL(preview);preview=URL.createObjectURL(file);
    avatar.replaceChildren(el('img',{src:preview,alt:'头像预览'}),el('span',{class:'avatar-camera'},W.icon('camera')));
  };
  const editor=form('personal-profile','保存修改',[
    el('div',{class:'profile-avatar-row'},avatar,input,el('div',{},el('strong',{},user.nickname || user.username),hint('点击头像更换图片'))),
    field('nickname','昵称',{value:user.nickname || user.username})],async data=>{
      const payload={nickname:data.nickname};if(data.avatar?.size){
        if(data.avatar.size>256*1024)throw Error('头像不能超过256KB');
        payload.avatar_base64=await new Promise((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>resolve(reader.result.split(',')[1]);reader.onerror=reject;reader.readAsDataURL(data.avatar);});
      }
      await request('/api/profile',payload);if(preview)URL.revokeObjectURL(preview);location.reload();
    });
  view.replaceChildren(moduleHeading('个人资料',''),el('section',{class:'profile-panel'},editor,
    el('div',{class:'profile-readonly'},para('账号 · '+user.username),para('工作身份 · '+(project?.roles.map(r=>roles[r]).join(' / ') || (user.admin?'平台管理员':project?.is_manager?'项目管理员':'待分配'))))));
}

async function manage(project,user,key="manage") {
  const screens = [];
  if (user.admin && key==="accounts") {
    const users = await request("/api/accounts");
    screens.push(card("用户管理",form("new-account","创建账号",[
      field("username","账号"),field("password","初始密码",{type:"password"}),],data=>apply("/api/accounts",data)),
    el("div",{class:"module-list"},...users.filter((u)=>u.id!==user.id).map((u)=>el("div",{class:"actions"},
      para(u.username+" · 当前"+(u.enabled?"已启用":"已停用")),perform("user-"+u.id,
        u.enabled?"停用账号":"启用账号",async()=>{
          if (confirm("确认"+(u.enabled?"停用":"启用")+"账号 "+u.username+"？")) await apply("/api/accounts/"+u.id+"/status",{enabled:!u.enabled});
        })))),
    form("new-project","新建项目",[field("name","项目名称")],async(data)=>{
      const added=await request("/api/projects",data);location.href=projectUrl(added,"#manage");
    })));
  }
  if (project?.is_manager && key==="members") {
    const base = "/api/projects/"+project.id;
    const [members,audit,managers] = await Promise.all([request(base+"/members"),request(base+"/audit"),request(base+'/managers')]);
    screens.push(card("成员和岗位",form("new-member","添加岗位",[
      field("username","已创建的账号"),selection("role","岗位",Object.entries(roles)),
    ],data=>apply(base+"/members",data)),table(["账号","岗位","状态"],
      members.map((m)=>[m.username,roles[m.role],m.enabled?"启用":"停用"])),
      ...members.map(m=>perform('revoke-'+m.id+'-'+m.role,'撤销 '+m.username+' 的'+roles[m.role],()=>
        apply(base+'/members',{username:m.username,role:m.role,action:'remove'})))),
    card('项目管理员授权',table(['管理员','状态'],managers.map(m=>[m.username,m.enabled?'启用':'停用'])),form('grant-manager','授权项目管理',[
      field('username','已创建的账号'),selection('action','操作',[['add','授予项目管理'],['remove','撤销项目管理']])
    ],data=>apply(base+'/managers',data))),
    card("操作审计",table(["时间","账号","动作","记录 ID"],
      audit.map((row)=>[row.created_at,row.username,row.action,row.object_id]))));
  }
  if (key==="manage" && project) screens.unshift(card("当前项目",para(project.name),
    hint("日常业务请使用岗位功能入口。成员与工作身份在「成员权限」中维护。"),
    link("管理成员权限",projectUrl(project,"#members")),form('project-settings','保存项目名称',[
      field('name','项目名称',{value:project.name})
    ],data=>apply('/api/projects/'+project.id+'/settings',data))));
  if(key==='manage' && project?.demo_active) screens.push(card('恢复演示轮次',
    hint('新建一套合成业务状态，保留旧轮次和所有上传资料。'),perform('restore-demo','恢复演示数据',async()=>{
      if(!confirm('新建演示轮次并保留全部历史？')) return;
      const result=await request('/api/demo/restore',{project_id:project.id});
      location.assign(projectUrl({id:result.project_id}));
    })));
  view.replaceChildren(moduleHeading(key==="members"?"成员权限":key==="accounts"?'平台账号':"项目设置","管理身份与业务身份分离，业务数据按授权访问。"),
    el("div",{class:"stack"},...screens));
}

async function render() {
  const stamp = ++rendering;
  const session = await SampleCraftSession.session();
  if(stamp!==rendering)return;
  if(location.hash==='#welcome' || !session&&!location.hash){SampleCraftEntrance.welcome(session);return;}
  if (!session) { login(); return; }
  if(location.hash==='#login')history.replaceState(null,'',location.pathname+location.search+'#overview');
  SampleCraftEntrance.leave();
  const projects = await request("/api/projects");
  const selected = new URLSearchParams(location.search).get("project");
  const project = projects.find((row)=>row.id===selected) || projects[0];
  if (stamp !== rendering) return;
  const user = session.user;
  listOwner=user.id;
  normalizeWorkAddress(project);
  const current=moduleKey();
  document.querySelector('main').classList.toggle('chat-view',current==='ai-space');
  SampleCraftShell.mount(session,projects,project,current.startsWith('sample/')?'assets':current.startsWith('release/')?
    (project?.roles.includes('operations')?'delivery':'deliveries'):current);
  const permitted=['profile','account-settings'].includes(current) || SampleCraftShell.entries(project,user).some(entry=>entry.key===current);
  const task = /^#task\/([a-f0-9]{32})$/.exec(location.hash);
  if (task && project) {
    const data = await request("/api/tasks/"+task[1]);
    if (data.project_id !== project.id) throw Error("请先选择任务所属项目");
    const [members,siblings] = await Promise.all([data.grants.manage ? request("/api/projects/"+project.id+"/workers") : [],
      request('/api/projects/'+project.id+'/tasks')]);
    if (stamp === rendering) taskScreen(data,project,members,siblings);
    return;
  }
  const sample=/^#sample\/([a-f0-9]{32})$/.exec(location.hash),release=/^#release\/([a-f0-9]{32})$/.exec(location.hash);
  if(sample && project?.roles.includes('operations')) {await sampleScreen(project,sample[1],stamp);return;}
  if(release && project && project.roles.some(role=>['operations','model'].includes(role))) {releaseScreen(project,release[1]);return;}
  if (!permitted) {
    view.replaceChildren(moduleHeading("无法访问","当前工作身份没有此功能权限。"),link("返回工作总览",projectUrl(project,"#overview")));
    return;
  }
  if (["manage","members","accounts"].includes(current)) { await manage(project,user,current); return; }
  if(current==='profile') {profileView(project,user);return;}
  if(current==='ai-space') {
    const workspace=await SampleCraftAssistant.screen(project,user);if(stamp===rendering)view.replaceChildren(workspace);
    return;
  }
  if(current==='agent-tasks') {
    const screen=SampleCraftBatch.tasks(project);if(stamp===rendering)view.replaceChildren(screen);
    return;
  }
  if (location.hash==="#model-config" && user.admin) {
    const configuration = await request("/api/agents/status");
    if (stamp === rendering) view.replaceChildren(el("h1",{},"模型服务"),card("已配置服务",
      table(["服务","当前状态"],[["文字规划",configuration.model?.model || "待连接"],["静态视觉",configuration.vision?.model || "待连接"],["本轮请求",String(configuration.calls || 0)+" / "+String(configuration.max_calls || 0)]]),
      hint("模型凭据由服务端管理。此处用于查看服务状态与本轮预算。")));
    return;
  }
  if (!project) {
    view.replaceChildren(moduleHeading('工作总览',user.admin?'请从平台账号管理开始，项目业务需要单独授权。':'等待项目管理员为你添加项目和工作身份。'));
    return;
  }
  if(!project.roles.length) {
    view.replaceChildren(moduleHeading('工作总览','你拥有项目管理身份，尚无业务工作身份。'),
      card('项目管理',link('成员权限',projectUrl(project,'#members')),link('项目设置',projectUrl(project,'#manage')),
        hint('管理权限不会自动开放业务资料。')));
    return;
  }
  if(current==='assets' || current==='deliveries') {
    view.replaceChildren(moduleHeading(current==='assets'?'项目数据':'交付数据',current==='assets'?
      '管理原图、来源、处理进度和交付引用；打开样本后查看内容与版本。':'只展示获准接收的冻结交付，查看清单和固定版本。'),
      catalogView(project,current));return;
  }
  if(current==='standards') {
    const contents=await SampleCraftWorkbench.standards(project);if(stamp===rendering) view.replaceChildren(...contents);return;
  }
  if(current==='overview' && project.roles.includes('operations') && !SampleCraftShell.workModes(project).includes(new URLSearchParams(location.search).get('work'))) {
    const home=await SampleCraftWorkbench.home(project);if(stamp===rendering)view.replaceChildren(home);return;
  }
  const [data,status] = await Promise.all([request("/api/projects/"+project.id+"/tasks"),request("/api/projects/"+project.id+"/status")]);
  if (stamp !== rendering) return;
  let contents;
  if (["triage","planning","delivery"].includes(current)) contents=await operationsModule(current,project,status);
  else if (current==="overview") contents=await overview(project,data);
  else contents=await taskModule(current,project,data);
  if (stamp===rendering) view.replaceChildren(...contents);
}

addEventListener("hashchange",()=>{notice.hidden=true;render().catch(failure);});
render().catch(failure);
