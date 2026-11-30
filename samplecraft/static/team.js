"use strict";
const view = document.querySelector("#team-view");
const notice = document.querySelector("#batch-notice");
const nav = document.querySelector("#team-nav");
const account = document.querySelector("#account");
const request = SampleCraftSession.send;
const roles = SampleCraftShell.roleNames;
const states = {PENDING:"待接收",ACCEPTED:"已接收",IN_PROGRESS:"进行中",SUBMITTED:"已提交",
  QA_REVIEW:"审核中",APPROVED:"已通过",REWORK:"已退回",COMPLETED:"已完成",DECLINED:"已拒绝"};
const sampleFields = {caption:"正确描述",contrast:"反例描述",fact:"标注事实",evidence:"图中证据位置"};
const priorities = {normal:"普通优先级",high:"高优先级"};
let rendering = 0;
let listOwner = '';
const listStates = new Map();
const listLabels = {...states,PENDING:'待领取',REWORK:'待修改',APPROVED:'待结单',BLOCKED:'已阻塞'};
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
const projectUrl = (project, suffix="") => "/"+(project ? "?project="+encodeURIComponent(project.id) : "")+suffix;
const operationsUrl = (project) => "/operations?project="+encodeURIComponent(project.id);
const taskUrl = (project,task) => projectUrl(project,"&from="+encodeURIComponent(moduleKey())+"#task/"+task.id);
const moduleKey = () => location.hash.startsWith("#task/") ?
  new URLSearchParams(location.search).get("from") || "overview" : location.hash.slice(1) || "overview";

function login() {
  account.replaceChildren(); nav.replaceChildren();
  document.querySelector("#workspace-context")?.remove();
  view.replaceChildren(el("h1",{},"登录协作工作台"),card("账号登录",form("login","登录",[
    field("username","账号"),field("password","密码",{type:"password"}),
  ],async(data)=>{await request("/api/login",data); await render();})));
}

function workQueues(project, tasks) {
  const filtered = tasks;
  if (!filtered.length) return card("任务进度",hint(project.roles.includes("operations") ?
    "尚无已分派任务。可先进入坏例分流，再批准生产要求并安排标注与质检。" : "尚无分配给你的任务，请等待负责人安排。"));
  const taskList = (items) => items.length ?
    el("ul",{class:"team-queue"},...items.map((task)=>el("li",{},
      el("div",{},el("a",{href:taskUrl(project,task),"data-task-id":task.id},
        SampleCraftShell.taskTitle(task)),
        hint(task.iteration_title)),el("span",{class:"status-badge","data-status":SampleCraftShell.taskStatus(task)},
          listLabels[SampleCraftShell.taskStatus(task)])))) :
    hint("暂无任务");
  const queues = [["待我处理","action"],["被退回或阻塞","blocked"],["等待他人","waiting"],["最近完成","done"]]
    .map(([name,key])=>[name,t=>SampleCraftShell.queueState(t)===key]);
  return el("div",{class:"stack"},...queues.map(([name,accept])=>{
    const items=filtered.filter(accept);
    return card(name+' · '+items.length,taskList(items));
  }));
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
    table(["项目","内容"],[["模型原答",sample.evidence.observed_output],["确认事实",sample.evidence.accepted_fact],
      ["证据",sample.evidence.fact_basis],...Object.entries(sample.brief || {}).map(([key,val])=>[briefLabels[key] || key,typeof val==='object' ? JSON.stringify(val) : showValue(val)])]))];
  const contents = [submitted,review?.decision === "REWORK" ? hint("返工要求 · "+review.reason) : null];
  if (task.grants.execute && task.state === "IN_PROGRESS" && !task.blocked) {
    const fields = last ? review.fields : Object.keys(sampleFields);
    contents.push(SampleCraftSession.proposal(base+"/ai-proposal"));
    const editor=form("submit-sample","提交质检",fields.map((key)=>field(key,sampleFields[key],
      {multiline:true,value:task.private_draft?.[key] ?? last?.payload[key] ?? sample.evidence[key==="fact" ? "accepted_fact" : key==="evidence" ? "fact_basis" : ""]})),
      (payload)=>apply(base+"/submit",{payload,base_version:last?.version}));
    editor.append(perform('save-private-draft','保存私人草稿',async()=>{
      await request(base+'/draft',{payload:Object.fromEntries(new FormData(editor))});
      notice.hidden=false; notice.textContent='私人草稿已保存，仅本人可见。提交质检后才进入正式记录。';
    }));
    contents.push(editor);
  }
  if (task.grants.review && task.state === "QA_REVIEW" && !task.blocked) {
    contents.push(form("approve-sample","批准",[field("reason","审核理由")],
      (data)=>apply(base+"/review",{...data,version:last.version,decision:"APPROVE",fields:[]})),
    form("rework-sample","退回返工",[selection("scope","可修改字段",Object.entries(sampleFields)),
      field("reason","返工理由")],data=>apply(base+"/review",
      {reason:data.reason,version:last.version,decision:"REWORK",fields:[data.scope]})));
  }
  panels.push(card("样本版本",...contents));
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
  const contents = [card("冻结的批次交付",para(task.delivery.id),para("清单 SHA-256 " + task.delivery.sha256),
    para(task.delivery.members+" 个样本 · "+task.delivery.created_at),
    link("下载批次 ZIP","/api/iterations/"+task.iteration_id+"/zip"),
    hint(task.delivery.quality.source),
    table(["生产质量指标","数量","分母"],[["哈希重复",task.delivery.quality.duplicate_images,task.delivery.quality.imports],
      ["退回返工",task.delivery.quality.reworks,task.delivery.quality.review_count]]),
    table(["覆盖范围","已通过独立图片","要求"],task.delivery.quality.coverage.map((x)=>[x.group,x.approved,x.minimum])))];
  const check = (name,label)=>el("label",{},el("input",{name,type:"checkbox",value:"yes"}),label);
  const registration = el("details",{},el("summary",{},"目标效果预登记（可选；正式采纳必需）"),
    field("case_ids","独立评测集题目 ID，每行一个",{multiline:true,optional:true}),
    field("scope","适用范围",{optional:true}),field("source_reference","数据来源与可核对引用",{optional:true}),
    field("min_valid","最少有效配对",{type:"number",optional:true}),field("min_net_gain","最低正确题数净增",{type:"number",optional:true}),
    field("max_regressions","可接受退化数",{type:"number",optional:true}),
    selection("missing_policy","缺失处理",[["reject","存在缺失则不通过"],["count_as_incorrect","保留题目，缺失配对两组均计错"]]),
    check("preregister","我确认尚未查看效果结果，登记即冻结门槛"));
  const create = editable ? form("create-evaluation","登记",[
    selection("kind","评价类型",[["target_effect","目标模型效果"],["production_quality","数据生产质量"]]),
    selection("mode","数据来源",task.delivery.synthetic ? [["synthetic","合成演示"]] :
      [["synthetic","合成演示"],["external","外部真实记录"]]),
    ...Object.entries(setupLabels).map(([key,label])=>field(key,label)),registration,
  ],data=>{
    const payload={kind:data.kind,mode:data.mode,...Object.fromEntries(Object.keys(setupLabels).map((key)=>[key,data[key]]))};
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

function taskScreen(task,project,members) {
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
    if (task.grants.execute && task.state === "PENDING") controls.push(simple("accept","接单"),
      form("decline","拒绝任务",[field("reason","原因")],data=>apply(base+"/decline",data)));
    if (task.grants.execute && ["ACCEPTED","REWORK"].includes(task.state)) controls.push(simple("start","开始执行"));
    if (task.grants.review && task.state === "SUBMITTED") controls.push(simple("begin-review","领取质检"));
    if (task.grants.review && task.state === "APPROVED") controls.push(simple("complete","完成质检"));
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
    el("h1",{},task.kind === "sample" ? task.sample.evidence.title : "批次效果评价"),
    para(states[task.state]+" · "+priorities[task.priority]),hint(task.notes || "无交接说明")),
  el("div",{class:"stack"},controls.length ? card("当前可操作",...controls) : null,
    task.kind === "sample" ? sampleTask(task,base) : evaluationTask(task,base),
    card("任务记录",recentHistory(task))));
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
function recordList(project,key,records,{preview,empty='暂无对应记录。',second='所属批次',first='任务',dateTitle='更新时间',filterBatch=true}={}) {
  const storageKey=['samplecraft-list-v1',listOwner,project.id,key].join(':');
  let state=listStates.get(storageKey);
  if(!state) {
    let saved={};
    try { saved=JSON.parse(sessionStorage.getItem(storageKey) || '{}'); } catch {}
    state={status:'',batch:'',search:'',sort:key==='overview'?'work':'newest',size:10,page:1,...saved};
    listStates.set(storageKey,state);
  }
  const save=()=>{try { sessionStorage.setItem(storageKey,JSON.stringify(state)); } catch {}};
  const root=el('div',{class:'list-workspace','data-list-key':key});
  const panel=el('section',{class:'data-panel','aria-label':'任务列表'});
  const tabs=el('div',{class:'status-tabs','aria-label':'按状态筛选'});
  const search=el('input',{type:'search',id:'task-list-search',placeholder:'搜索任务编号、名称或批次','aria-label':'搜索任务'});
  search.value=state.search;
  const batches=[...new Map(records.map(row=>[row.batchId,row.batch])).entries()];
  const batch=el('select',{id:'task-list-batch','aria-label':second},el('option',{value:''},'全部批次'),
    ...batches.map(([id,title])=>el('option',{value:id},title)));
  batch.value=batches.some(([id])=>id===state.batch) ? state.batch : ''; state.batch=batch.value;
  const sort=el('select',{id:'task-list-sort','aria-label':'任务排序'},
    ...(key==='overview'?[el('option',{value:'work'},'优先待办')]:[]),
    el('option',{value:'newest'},'最近更新'),el('option',{value:'oldest'},'最早更新'),el('option',{value:'title'},'名称排序'));
  sort.value=state.sort;
  const toolbar=el('div',{class:'list-toolbar'},search,batch,sort);
  batch.hidden=!filterBatch;
  const grid=el('table',{class:'data-table'},el('thead',{},el('tr',{},
    ...[first,second,'状态',dateTitle,'操作'].map(label=>el('th',{scope:'col'},label)))));
  const body=el('tbody'); grid.append(body);
  const footer=el('div',{class:'list-pagination','aria-label':'列表分页'});
  const aside=el('aside',{class:'task-preview',hidden:'','aria-label':'任务预览'});
  panel.append(tabs,toolbar,el('div',{class:'data-table-scroll'},grid),footer); root.append(panel,aside);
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
    if(state.status && !records.some(row=>row.status===state.status)) state.status='';
    const result=SampleCraftShell.selectRows(records,state); state.page=result.page; save();
    tabs.replaceChildren(...['',...new Set(records.map(row=>row.status))].map(status=>{
      const count=status ? records.filter(row=>row.status===status).length : records.length;
      const label=status ? records.find(row=>row.status===status).statusLabel || listLabels[status] || status : '全部';
      const control=btn(label+' '+count); control.dataset.status=status; control.setAttribute('aria-pressed',String(state.status===status));
      control.onclick=()=>update('status',status); return control;
    }));
    body.replaceChildren(...result.rows.map(row=>{
      const title=preview ? btn(row.title) : el('a',{href:row.href},row.title);
      title.className='record-title'; title.title=row.title;
      if(preview) {title.dataset.previewId=row.id; title.setAttribute('aria-expanded',String(state.selected===row.id)); title.onclick=()=>open(row);}
      const image=row.image ? el('img',{class:'record-thumb',src:row.image,alt:'',loading:'lazy'}) : el('span',{class:'record-type','aria-hidden':'true'},row.kind==='evaluation'?'评':'批');
      const action=el('a',{href:row.href,class:'row-action',...(row.task ? {'data-task-id':row.id} : {})},row.action);
      action.onclick=()=>{state.scrollY=window.scrollY;save();};
      return el('tr',{'data-row-id':row.id,class:state.selected===row.id?'is-selected':''},
        el('td',{},el('div',{class:'record-identity'},image,el('div',{},title,el('span',{class:'record-meta'},row.subtitle),
          el('span',{class:'record-batch-mobile'},row.batch)))),
        el('td',{},el('span',{class:'record-batch',title:row.batch},row.batch)),
        el('td',{},stateBadge(row.status,row.statusLabel)),el('td',{},el('time',{datetime:row.updated || '',title:row.updated || '未记录'},displayDate(row.updated))),
        el('td',{},action));
    }));
    if(!result.rows.length) body.append(el('tr',{},el('td',{colspan:5,class:'list-empty'},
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
  root.onkeydown=event=>{if(event.key==='Escape' && state.selected){event.preventDefault();close();}};
  const selected=records.find(row=>row.id===state.selected);
  requestAnimationFrame(()=>{
    if(!root.isConnected) return;
    if(selected && preview) open(selected);
    if(state.scrollY) window.scrollTo(0,state.scrollY);
  });
  return root;
}

function taskCards(project,rows,empty='暂无对应任务。',key=moduleKey()) {
  const records=rows.map(task=>({id:task.id,task,kind:task.kind,title:SampleCraftShell.taskTitle(task),
    workRank:({action:0,blocked:1,waiting:2,done:3})[SampleCraftShell.queueState(task)],
    subtitle:task.id.slice(0,8).toUpperCase()+(task.version?' · V'+task.version:''),
    batch:task.iteration_title,batchId:task.iteration_id,status:SampleCraftShell.taskStatus(task),
    updated:task.updated_at || task.history?.at(-1)?.created_at || task.created_at,
    image:task.issue_id?'/api/issues/'+task.issue_id+'/image':null,href:taskUrl(project,task),action:SampleCraftShell.taskAction(task)}));
  return recordList(project,key,records,{empty,preview:async row=>{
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
  const options = {
    triage:["坏例分流","导入并核实原图与原答，确认补生产、修参考答案、待补证或转交。","diagnosis","开始分流"],
    planning:["生产派工","批准生产要求后安排标注与独立质检，跟进任务阻塞。","plan","查看生产计划"],
    delivery:["批次交付","核对覆盖、质检和参考修订，冻结版本；需要时再安排效果评价。","delivery","检查批次交付"],
  };
  const [title,description,step,label]=options[key];
  const list=recordList(project,key,rows.map(row=>({id:row.id,title:row.title,
    subtitle:row.total+' 条记录'+(row.pending?' · '+row.pending+' 组待分流':''),
    batch:row.total+' 条',batchId:'all',status:row.step,statusLabel:row.label,updated:row.updated_at || row.created_at,
    action:row.total===0?'导入记录':label,href:operationsUrl(project)+'#/iteration/'+row.id+'/'+(row.total===0?'import':step)})),
    {first:'批次',second:'记录数量',dateTitle:'创建时间',filterBatch:false,empty:'当前项目尚无批次，请新建迭代并导入有来源的图文材料。'});
  const intake=key==="triage" ? card("新建迭代",form("new-iteration","创建并导入",[
    field("title","迭代名称"),
  ],async(data)=>{
    const result=await request("/api/iterations",{"迭代名称":data.title});
    location.assign(operationsUrl(project)+"#/iteration/"+result.id+"/import");
  }),perform("demo","体验示例",async()=>{
    const result=await request("/api/iteration-demo",{});
    location.assign(operationsUrl(project)+"#/iteration/"+result.id);
  }),hint("内置材料为合成练习，不计入真实坏例。")) : null;
  return [moduleHeading(title,description),list,intake ? el('details',{class:'intake-panel'},el('summary',{},'＋ 新建迭代 / 体验示例'),intake) : null].filter(Boolean);
}

async function taskModule(key,project,tasks) {
  let rows=tasks;
  const own=task=>task.kind==="sample" && task.grants.execute;
  const review=task=>task.kind==="sample" && task.grants.review;
  const model=task=>task.kind==="evaluation" && task.grants.execute;
  const options = {
    annotation:["标注任务","接收分配给你的任务，按生产要求完成图文正反例。",own],
    editor:["样本编辑","选择待接或制作中的任务，打开原图、事实依据与当前样本。",t=>own(t) && ["PENDING","ACCEPTED","IN_PROGRESS","REWORK"].includes(t.state)],
    rework:["返工处理","按质检指定的字段修改，保留其他事实，并提交新版本。",t=>own(t) && t.state==="REWORK"],
    "qa-tasks":["质检任务","查看分配给你的审核任务。标注尚未提交时等待对方完成。",review],
    inspection:["质量审核","领取已提交任务，核对事实、对照和保持项，再批准或退回。",t=>review(t) && ["SUBMITTED","QA_REVIEW","APPROVED"].includes(t.state)],
    "revision-review":["退回复审","查看曾退回的任务，区分等待返工与已经重新提交的内容。",review],
    receive:["交付接收","按需接收冻结数据包，确认如何使用本次交付。",t=>model(t) && ["PENDING","ACCEPTED"].includes(t.state)],
    protocols:["评价协议","在看到结果前登记用途、基线、指标和验收条件。",model],
    effects:["效果对比","查看已导入报告的改善、退化与缺失，记录适用范围和决定。",model],
  };
  const [title,description,accept]=options[key]; rows=rows.filter(accept);
  if (["revision-review","effects"].includes(key)) {
    rows=await Promise.all(rows.map(t=>request("/api/tasks/"+t.id)));
    rows=rows.filter(t=>key==="effects" ? t.evaluations.some(e=>e.report) :
      t.history.some(e=>e.to_state==="REWORK"));
  }
  return [moduleHeading(title,description),taskCards(project,rows)];
}

async function resourceModule(key,project,tasks,status) {
  const samples=new Map(), plans=[], deliveries=[];
  if (project.roles.includes("operations")) {
    const batches=await Promise.all(status.map(row=>request("/api/iterations/"+row.id)));
    for (const batch of batches) {
      if (batch.plan) plans.push({title:batch.title,brief:batch.plan,
        approved:batch.approved_at,href:operationsUrl(project)+"#/iteration/"+batch.id+"/plan"});
      for (const item of batch.items) samples.set(item.issue_id,{id:item.issue_id,
        href:operationsUrl(project)+"#/iteration/"+batch.id+"/diagnosis"});
      if (batch.delivery) deliveries.push({title:batch.title,...batch.delivery,
        href:operationsUrl(project)+"#/iteration/"+batch.id+"/delivery"});
    }
    const singles=await request("/api/issues");
    for (const issue of singles.issues) samples.set(issue.id,{id:issue.id,href:"/single?project="+project.id+"#"+issue.id});
    const records=await Promise.all([...samples.values()].map(async row=>({...row,...await request("/api/issues/"+row.id)})));
    for (const row of records) samples.set(row.id,row);
  } else {
    const details=await Promise.all(tasks.map(async t=>({...t,...await request("/api/tasks/"+t.id)})));
    for (const task of details) {
      if (task.sample) samples.set(task.sample.id,{...task.sample,href:taskUrl(project,task)});
      if (task.delivery) deliveries.push({title:task.iteration_title || "冻结交付",...task.delivery,href:taskUrl(project,task)});
    }
  }
  const rows=[...samples.values()];
  const titles={assets:"数据资产",standards:"标注规范",versions:"版本记录"};
  const contents=[];
  if (key==="assets") {
    contents.push(hint("仅展示当前项目中你有权处理的原图与交付。素材类型和事实依据请逐条核对。"));
    if (rows.length) contents.push(el("div",{class:"asset-grid"},...rows.map(row=>card(row.evidence.title,
      el("img",{src:"/api/issues/"+row.id+"/image",alt:row.evidence.title,loading:"lazy"}),
      para("参考事实 · "+(row.evidence.accepted_fact || "待核实")),
      el('details',{},el('summary',{},'原答、来源与依据'),para('模型原答 · '+row.evidence.observed_output),
        hint("来源 · "+row.evidence.source),hint("许可 · "+row.evidence.license),hint("依据 · "+(row.evidence.fact_basis || "待补充"))),
      link("查看关联工作",row.href)))));
    else contents.push(card("原始材料",hint("暂无获准访问的图文材料。分配任务后可在此查看。")));
  } else if (key==="standards") {
    const labels={objective:"生产目标",vary:"覆盖变化",preserve:"保持不变",stop_condition:"验收条件"};
    const requirements=plans.length ? plans : rows.filter(row=>row.brief).map(row=>({title:row.evidence.title,
      brief:row.brief,approved:row.brief.approved_by,href:row.href}));
    contents.push(card("执行原则",para("以原图及已核实事实为依据。正反例只改变目标变量；遇到证据不足或规范冲突时交回负责人确认。"),
      hint("下方为当前保存的生产要求，按关联任务执行。")));
    for (const item of requirements) contents.push(card(item.title,
      hint(item.approved ? "已批准生产要求" : "生产要求草稿，尚未批准"),
      table(["要求","内容"],Object.entries(labels).map(([field,label])=>[label,item.brief[field] || "未填写"])),
      link("查看关联工作",item.href)));
    if (!requirements.length) contents.push(card("生产要求",hint("暂无获准访问的生产要求，等待负责人确认与分派。")));
  } else {
    for (const row of rows) contents.push(card(row.evidence.title,
      row.samples.length ? table(["版本","正确描述","反例描述","审核结果"],row.samples.map(sample=>[
        "V"+sample.version,sample.payload.caption,sample.payload.contrast,
        ({APPROVE:"通过",REWORK:"退回"})[row.reviews.find(r=>r.version===sample.version)?.decision] || "待审核"])) : hint("尚未提交样本版本。"),
      link("查看关联工作",row.href)));
  }
  if (key!=="standards" && deliveries.length) contents.push(card("冻结交付",...deliveries.map(row=>
    el("div",{},link(row.title,row.href),hint(row.created_at+" · "+row.id)))));
  if (!contents.length) contents.push(card("版本记录",hint("暂无获准访问的样本或交付版本。")));
  return [moduleHeading(titles[key],"原始材料、生产成果和评价资料按权限关联，已批准的历史版本保留。"),el("div",{class:"stack"},...contents)];
}

function overview(project,data,status) {
  const tiles=SampleCraftShell.entries(project,{admin:false}).filter(entry=>
    !["overview","manage","members","accounts","ai-space","model-config","assets","standards","versions"].includes(entry.key));
  const labels={triage:"导入材料，核对事实和处理去向",planning:"确认要求，安排标注与独立质检",delivery:"核对完成情况，冻结并交付",
    annotation:"接收并查看全部标注任务",editor:"继续正在制作的样本",rework:"按审核意见局部修改",
    "qa-tasks":"查看审核任务及提交进度",inspection:"处理已提交的样本", "revision-review":"跟进返工与重新提交",
    receive:"接收需要评价的交付",protocols:"先登记用途与验收条件",effects:"比较结果并记录决定"};
  const batchCounts={triage:status.filter(row=>["import","diagnosis"].includes(row.step)).length,
    planning:status.filter(row=>["plan","quality"].includes(row.step)).length,delivery:status.length};
  const countLabels={triage:" 个批次待导入或核对",planning:" 个批次待确认或跟进",delivery:" 个批次可查看交付进度"};
  const modules=el("div",{class:"module-grid"},...tiles.map(entry=>el("a",{class:"module-tile",href:projectUrl(project,"#"+entry.key)},
    el("strong",{},entry.label),el("span",{},labels[entry.key]),
    entry.key in batchCounts ? el("span",{},batchCounts[entry.key]+countLabels[entry.key]) : null)));
  const batchList=status.length ? el("ul",{class:"team-queue"},...status.map(row=>el("li",{},
    project.roles.includes("operations") ? el("a",{href:operationsUrl(project)+"#/iteration/"+row.id},row.title) : el("span",{},row.title),
    el("span",{class:"tag"},row.label)))) : hint("暂无关联批次");
  const queues=[['待我处理','action'],['退回或阻塞','blocked'],['等待他人','waiting'],['最近完成','done']];
  const counts=el('div',{class:'queue-counts'},...queues.map(([label,state])=>
    el('div',{},el('span',{},label),el('strong',{},String(data.filter(task=>SampleCraftShell.queueState(task)===state).length)))));
  return [moduleHeading("工作总览","先查看待办，再进入具体任务处理。"),counts,
    taskCards(project,data,'尚无分配的任务，请从岗位模块开始或等待负责人安排。','overview'),
    el('details',{class:'overview-more'},el('summary',{},'岗位入口与关联批次'),modules,card('关联批次',batchList))];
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
  if (!session) { login(); return; }
  const projects = await request("/api/projects");
  const selected = new URLSearchParams(location.search).get("project");
  const project = projects.find((row)=>row.id===selected) || projects[0];
  if (stamp !== rendering) return;
  const user = session.user;
  listOwner=user.id;
  const current=moduleKey();
  SampleCraftShell.mount(session,projects,project,current);
  const permitted=['profile','account-settings'].includes(current) || SampleCraftShell.entries(project,user).some(entry=>entry.key===current);
  const task = /^#task\/([a-f0-9]{32})$/.exec(location.hash);
  if (task && project) {
    const data = await request("/api/tasks/"+task[1]);
    if (data.project_id !== project.id) throw Error("请先选择任务所属项目");
    const members = data.grants.manage ? await request("/api/projects/"+project.id+"/workers") : [];
    if (stamp === rendering) taskScreen(data,project,members);
    return;
  }
  if (!permitted) {
    view.replaceChildren(moduleHeading("无法访问","当前工作身份没有此功能权限。"),link("返回工作总览",projectUrl(project,"#overview")));
    return;
  }
  if (["manage","members","accounts"].includes(current)) { await manage(project,user,current); return; }
  if (['profile','account-settings'].includes(current)) {
    view.replaceChildren(moduleHeading(current==='profile'?'个人资料':'账号设置','仅修改本人资料，工作身份由项目管理员授权。'),
      card('账号信息',para('账号 · '+user.username),para('当前身份 · '+(project?.roles.map(r=>roles[r]).join(' / ') || '无业务身份')),
        project?.is_manager ? para('项目管理员') : null,user.admin ? para('平台管理员') : null),
      card('个人资料',form('personal-profile','保存资料',[
        field('nickname','昵称',{value:user.nickname || user.username}),field('avatar','头像（PNG、JPEG、WebP，最多256KB）',{type:'file',optional:true})
      ],async data=>{
        const payload={nickname:data.nickname};
        if (data.avatar?.size) {
          if(data.avatar.size>256*1024) throw Error('头像最多256KB');
          payload.avatar_base64=await new Promise((resolve,reject)=>{
            const reader=new FileReader(); reader.onload=()=>resolve(reader.result.split(',')[1]); reader.onerror=reject; reader.readAsDataURL(data.avatar);
          });
        }
        await request('/api/profile',payload); location.reload();
      })));
    return;
  }
  if(current==='ai-space') {
    view.replaceChildren(moduleHeading('SampleCraft AI','工作空间准备'),card('Assistant · 独立助手',
      para('规划支持多轮图文分析、授权知识查询和选定结论转知识建议。当前未启用聊天与模型推理。')),
      card('Copilot · 岗位协作',para('沿用当前身份与资源权限，生成建议后由有权限的人确认。已接入的本机提案仍需独立模型授权。')),
      card('资料与隐私',para('私人对话、附件和草稿默认仅本人可见。共享与知识发布需要明确确认，保留集金标准不进入模型上下文。')));
    return;
  }
  if (location.hash==="#model-config" && project?.roles.includes("model")) {
    const {configuration} = await request("/api/model-config");
    if (stamp === rendering) view.replaceChildren(el("h1",{},"模型配置"),card("本机推理",
      configuration ? table(["设置","当前值"],Object.entries(configuration)) : hint("当前尚无本机模型配置。"),
      hint("由启动服务的管理员在服务端配置。本页只显示模型和预算信息。")));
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
  const [data,status] = await Promise.all([request("/api/projects/"+project.id+"/tasks"),request("/api/projects/"+project.id+"/status")]);
  if (stamp !== rendering) return;
  let contents;
  if (["triage","planning","delivery"].includes(current)) contents=await operationsModule(current,project,status);
  else if (["assets","standards","versions"].includes(current)) contents=await resourceModule(current,project,data,status);
  else if (current==="overview") contents=overview(project,data,status);
  else contents=await taskModule(current,project,data);
  if (stamp===rendering) view.replaceChildren(...contents);
}

addEventListener("hashchange",()=>{notice.hidden=true;render().catch(failure);});
render().catch(failure);
