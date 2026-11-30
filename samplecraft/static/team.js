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
const listLabels = {...states,PENDING:'待接收',REWORK:'待修改',APPROVED:'待结单',BLOCKED:'已阻塞'};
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
const moduleKey = () => SampleCraftShell.canonicalModule(location.hash.startsWith("#task/") ?
  new URLSearchParams(location.search).get("from") || "overview" : location.hash.slice(1) || "overview");

function login() {
  account.replaceChildren(); nav.replaceChildren();
  document.querySelector("#workspace-context")?.remove();
  view.replaceChildren(el("h1",{},"登录协作工作台"),card("账号登录",form("login","登录",[
    field("username","账号"),field("password","密码",{type:"password"}),
  ],async(data)=>{await request("/api/login",data); await render();})));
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
    task.sample ? card('版本历史',versionHistory(project,task.issue_id)) : null,
    card("任务记录",recentHistory(task))));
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
  groups=null,defaultStatus='',compact=false}={}) {
  const storageKey=['samplecraft-list-v2',listOwner,project.id,key].join(':');
  let state=listStates.get(storageKey);
  if(!state) {
    let saved={};
    try { saved=JSON.parse(sessionStorage.getItem(storageKey) || '{}'); } catch {}
    state={status:defaultStatus,batch:'',search:'',sort:key==='overview'?'work':'newest',size:10,page:1,...saved};
    listStates.set(storageKey,state);
  }
  state=Object.assign({status:defaultStatus,batch:'',search:'',sort:'newest',size:10,page:1},state);
  listStates.set(storageKey,state);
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
  if(groups) {
    const history=el('select',{id:'task-list-history','aria-label':'历史与跟进'},
      ...[['','常用任务'],['all','全部记录'],['done','已完成记录'],['attention','异常待协调'],['waiting','等待他人']]
        .map(([value,label])=>el('option',{value},label)));
    history.value=['done','attention','waiting'].includes(state.status)?state.status:state.status===''?'all':'';
    history.onchange=()=>update('status',history.value==='all'?'':history.value || defaultStatus);
    toolbar.append(history);
  }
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
    if(!groups && state.status && !records.some(row=>row.status===state.status)) state.status='';
    const result=SampleCraftShell.selectRows(records,state); state.page=result.page; save();
    tabs.replaceChildren(...(groups || ['',...new Set(records.map(row=>row.status))].map(status=>[status,null])).map(([status,name])=>{
      const count=status ? records.filter(row=>row.status===status).length : records.length;
      const label=name || (status ? records.find(row=>row.status===status)?.statusLabel || listLabels[status] || status : '全部');
      const control=btn(label+' '+count); control.dataset.status=status; control.setAttribute('aria-pressed',String(state.status===status));
      control.onclick=()=>update('status',status); return control;
    }));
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
        el('td',{},el('div',{class:'record-identity'},image,el('div',{},title,el('span',{class:'record-meta'},row.subtitle),
          el('span',{class:'record-batch-mobile'},row.batch)))),
        el('td',{},el('span',{class:'record-batch',title:row.batch},row.batch)),
        el('td',{},stateBadge(row.badgeStatus || row.status,row.statusLabel)),el('td',{},el('time',{datetime:row.updated || '',title:row.updated || '未记录'},displayDate(row.updated))),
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
    batch:task.iteration_title,batchId:task.iteration_id,status:SampleCraftShell.taskBucket(task),badgeStatus:SampleCraftShell.taskStatus(task),
    statusLabel:task.grants.review && !task.grants.execute ?
      ({PENDING:'等待标注',ACCEPTED:'等待标注',IN_PROGRESS:'标注中',REWORK:'等待返工',SUBMITTED:task.has_rework?'待复审':'待审核'})[task.state] || listLabels[task.state] :
      listLabels[SampleCraftShell.taskStatus(task)],
    updated:task.updated_at || task.history?.at(-1)?.created_at || task.created_at,
    image:task.issue_id?'/api/issues/'+task.issue_id+'/image':null,href:taskUrl(project,task),action:SampleCraftShell.taskAction(task)}));
  return recordList(project,key,records,{empty,groups:options.compact?null:SampleCraftShell.workGroups(key),defaultStatus:'todo',...options,preview:async row=>{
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
    planning:["生产管理","批准生产要求后安排标注与独立质检，跟进任务阻塞。","plan","查看生产计划"],
    delivery:["交付管理","核对覆盖、质检和参考修订，冻结版本；需要时再安排效果评价。","delivery","检查批次交付"],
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
  return [moduleHeading(title,description),list,
    key==='delivery'?el('section',{class:'release-section'},el('h2',{},'发布记录'),catalogView(project,'deliveries')):null,
    intake ? el('details',{class:'intake-panel'},el('summary',{},'＋ 新建迭代 / 体验示例'),intake) : null].filter(Boolean);
}

async function taskModule(key,project,tasks) {
  const options = {
    annotation:['标注任务','接收、制作和返工在同一任务内完成。',t=>t.kind==='sample' && t.grants.execute],
    'qa-tasks':['质检任务','先处理已提交样本；返工重新提交后进入待复审。',t=>t.kind==='sample' && t.grants.review],
    evaluation:['评测任务','打开任务后接收交付、登记协议并查看评价结果。',t=>t.kind==='evaluation' && t.grants.execute],
  };
  const [title,description,accept]=options[key],rows=tasks.filter(accept);
  const query=new URLSearchParams(location.search);
  const legacy=({rework:'returned',effects:'done','revision-review':'recheck'})[location.hash.slice(1)];
  const initial=query.has('queue')?query.get('queue'):legacy;
  if(initial!==undefined && initial!==null) {
    const storageKey=['samplecraft-list-v2',listOwner,project.id,key].join(':');
    let state=listStates.get(storageKey);if(!state){try{state=JSON.parse(sessionStorage.getItem(storageKey)||'{}');}catch{state={};}}
    listStates.set(storageKey,{...state,status:['todo','returned','recheck','submitted','done','attention','waiting',''].includes(initial)?initial:'todo',page:1});
    query.delete('queue');history.replaceState(null,'',location.pathname+'?'+query.toString()+'#'+key);
  }
  return [moduleHeading(title,description),taskCards(project,rows)];
}

function compactTable(headers,rows,cls='') {
  return el('div',{class:'summary-scroll'},el('table',{class:'compact-table '+cls},
    el('thead',{},el('tr',{},...headers.map(label=>el('th',{scope:'col'},label)))),
    el('tbody',{},...rows.map(row=>el('tr',{},...row.map(value=>el('td',{},value instanceof Node?value:showValue(value))))))));
}

function summaryPage(project,endpoint,{headers,cells,className='',search=true,onPage}={}) {
  const key=['summary-page',listOwner,project.id,endpoint].join(':');
  let state;try{state=JSON.parse(sessionStorage.getItem(key)||'null');}catch{}
  state=state || {page:1,size:10,q:''};
  const root=el('div',{class:'summary-page'}),content=el('div',{class:'summary-body'},hint('正在读取资料…'));
  const controls=el('div',{class:'list-pagination'}),toolbar=el('div',{class:'list-toolbar'});
  if(search) {
    const input=el('input',{type:'search',placeholder:'搜索名称或编号','aria-label':'搜索资料'}); input.value=state.q;
    let timer;
    const change=()=>{clearTimeout(timer);timer=setTimeout(()=>{state.q=input.value;state.page=1;load();},180);};
    input.oninput=change;input.onchange=change;toolbar.append(input);root.append(toolbar);
  }
  root.append(content,controls);let stamp=0;
  async function load() {
    const current=++stamp;
    try {
      const result=await request(endpoint+(endpoint.includes('?')?'&':'?')+new URLSearchParams(state));
      if(current!==stamp || !root.isConnected) return;
      state.page=result.page;
      sessionStorage.setItem(key,JSON.stringify(state));
      content.replaceChildren(result.rows.length?compactTable(headers,result.rows.map(row=>cells(row,result)),className):hint('暂无匹配记录。'));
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
    headers:release?['交付编号 / 批次','样本数量','状态','操作']:['样本','所属批次','当前进度','交付引用','操作'],
    className:'catalog-table',cells:row=>{
      if(release) return [el('div',{},el('strong',{},row.id.slice(0,8).toUpperCase()),hint(row.title)),row.members,
        stateBadge('COMPLETED','已发布'),link('查看清单',projectUrl(project,'#release/'+row.id))];
      const title=el('div',{class:'record-identity'},el('img',{class:'record-thumb',src:'/api/issues/'+row.id+'/image',alt:'',loading:'lazy'}),
        el('div',{},el('strong',{},row.title),hint(row.id.slice(0,8).toUpperCase()+' · '+(row.observation_kind==='synthetic_demo'?'合成演示':'来源已登记'))));
      return [title,row.batch || '独立记录',row.state?stateBadge(row.blocked?'BLOCKED':row.state):'待分流 / 派工',
        row.delivery_id?el('a',{href:projectUrl(project,'#release/'+row.delivery_id)},row.delivery_id.slice(0,8).toUpperCase()):'尚未交付',
        link('查看样本',projectUrl(project,'#sample/'+row.id))];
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
  view.replaceChildren(link('返回项目数据',projectUrl(project,'#assets')),moduleHeading(sample.evidence.title,'原始资料与已提交的样本版本，按授权查看。'),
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
      onPage:result=>meta.replaceChildren(para(result.title),hint('交付编号：'+result.id),hint('冻结清单 SHA-256：'+result.sha256),
        link('下载冻结数据包','/api/iterations/'+result.batch_id+'/zip'))}));
}

async function standardsView(project) {
  const guidelines=await request('/api/projects/'+project.id+'/guidelines');
  return [moduleHeading('项目规范','查看本任务适用的生产要求与验收条件；当前展示已保存的批次要求。'),
    hint('共通原则：依据原图与已核实事实制作；证据不足或要求冲突时交回负责人确认。'),
    compactTable(['批次','状态','要求'],guidelines.map(row=>[row.title,row.approved_at?'已批准':'草稿',
      el('details',{},el('summary',{},'查看要求'),...['objective','vary','preserve','stop_condition'].map(key=>
        el('p',{},el('strong',{},briefLabels[key]+'：'),row.plan[key] || '未填写')))]),'guidelines-table')];
}

function overview(project,data,status) {
  const isOps=project.roles.includes('operations');
  const key=project.roles.includes('production')?'annotation':project.roles.includes('qa')?'qa-tasks':'evaluation';
  const own=data.filter(task=>key==='annotation'?task.kind==='sample' && task.grants.execute:
    key==='qa-tasks'?task.kind==='sample' && task.grants.review:task.kind==='evaluation' && task.grants.execute);
  const groups=isOps?[['triage','待核材料'],['planning','生产跟进'],['delivery','交付记录']]:SampleCraftShell.workGroups(key);
  const rowsFor=group=>isOps?status.filter(row=>group==='triage'?['import','diagnosis'].includes(row.step):
    group==='planning'?['plan','quality'].includes(row.step):row.step==='delivery'):
    own.filter(task=>SampleCraftShell.taskBucket(task)===group);
  const homeKey=['home-choice',listOwner,project.id,key].join(':');
  const selected=listStates.get(homeKey) || {group:groups.find(([group])=>rowsFor(group).length)?.[0] || groups[0][0]};
  listStates.set(homeKey,selected);
  const choices=el('div',{class:'queue-counts selectable-counts'}),outlet=el('div',{class:'home-tasks'});
  const title=moduleHeading('工作总览','选择待办入口，先处理需要你行动的工作。');
  const root=el('div',{class:'home-workspace'},choices,outlet);
  function draw() {
    choices.replaceChildren(...groups.map(([group,label])=>{
      const button=btn('');button.className='queue-choice';button.dataset.homeQueue=group;
      button.setAttribute('aria-pressed',String(selected.group===group));
      button.append(el('span',{},label),el('strong',{},String(rowsFor(group).length)),el('small',{},'查看并继续处理 →'));
      button.onclick=()=>{selected.group=group;draw();};return button;
    }));
    const group=selected.group,rows=rowsFor(group),label=groups.find(([id])=>id===group)?.[1] || '';
    const target=isOps?group:key;
    const href=isOps?projectUrl(project,'#'+target):projectUrl(project,'&queue='+group+'#'+target);
    const heading=el('div',{class:'home-list-heading'},el('h2',{},label+' · '+rows.length+' 项'),
      el('a',{href,class:'view-all-tasks'},'查看完整列表 →'));
    const list=isOps?recordList(project,'home-'+group,rows.slice(0,5).map(row=>({
      id:row.id,title:row.title,subtitle:row.total+' 条记录',batch:row.pending+' 组待分流',batchId:'all',
      status:row.step,statusLabel:row.label,updated:row.created_at,href:operationsUrl(project)+'#/iteration/'+row.id+'/'+row.step,
      action:'继续处理'})),{first:'批次',second:'待核事项',compact:true,empty:'当前没有此类事项。'}):
      taskCards(project,rows.slice(0,5),'当前没有此类任务。','home-'+group,{compact:true,defaultStatus:''});
    outlet.replaceChildren(heading,list);
    if(rows.length>5) outlet.append(hint('首页展示前 5 项，完整列表保留搜索、分页和历史查询。'));
  }
  draw();
  const attention=own.filter(task=>SampleCraftShell.taskBucket(task)==='attention').length;
  return [title,root,!isOps && attention?el('a',{class:'attention-link',href:projectUrl(project,'&queue=attention#'+key)},
    attention+' 项任务需要协调，查看阻塞或拒绝原因 →'):null].filter(Boolean);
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
  if(current==='assets' || current==='deliveries') {
    view.replaceChildren(moduleHeading(current==='assets'?'项目数据':'交付数据',current==='assets'?
      '管理原图、来源、处理进度和交付引用；打开样本后查看内容与版本。':'只展示获准接收的冻结交付，查看清单和固定版本。'),
      catalogView(project,current));return;
  }
  if(current==='standards') {
    const contents=await standardsView(project);if(stamp===rendering) view.replaceChildren(...contents);return;
  }
  const [data,status] = await Promise.all([request("/api/projects/"+project.id+"/tasks"),request("/api/projects/"+project.id+"/status")]);
  if (stamp !== rendering) return;
  let contents;
  if (["triage","planning","delivery"].includes(current)) contents=await operationsModule(current,project,status);
  else if (current==="overview") contents=overview(project,data,status);
  else contents=await taskModule(current,project,data);
  if (stamp===rendering) view.replaceChildren(...contents);
}

addEventListener("hashchange",()=>{notice.hidden=true;render().catch(failure);});
render().catch(failure);
