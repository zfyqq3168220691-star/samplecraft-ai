"use strict";
const page = document.querySelector("#content");
const notice = document.querySelector("#notice");
const returnLink = document.querySelector("#return-workspace");
const returnHash = new URLSearchParams(location.search).get("back");
const fromIteration = /^#\/iteration\/[a-f0-9]{32}\/(import|diagnosis|plan|quality|delivery)$/.test(returnHash || "");
const homeTarget = fromIteration ? "/" + returnHash : "/";
const labels = {
  title: "问题标题", observed_output: "模型原答", accepted_fact: "图片里的正确答案", fact_basis: "在图中哪里能看出来",
  family: "图片家族", source: "来源", license: "许可", model: "模型", run_reference: "原运行引用",
  origin: "素材类型", observation_kind: "记录类型", decision: "决定",
  objective: "生产目标", vary: "改变什么", preserve: "保留什么", stop_condition: "验收或停止条件",
  caption: "正确描述", contrast: "反例描述", fact: "标注事实", evidence: "图中证据位置",
  actor: "操作人", reason: "原因", intervention: "本轮改动", baseline_config: "基线配置标识",
  candidate_config: "候选配置标识", suite_sha256: "冻结测试集 SHA-256",
};
const briefKeys = ["objective", "vary", "preserve", "stop_condition"];
const sampleKeys = ["caption", "contrast", "fact", "evidence"];
const stages = {INTAKE: "待规划", DRAFT: "待确认简报", APPROVED: "生产中", DELIVERED: "已交付"};
const sourceKinds = {original: "原创", authorized: "已授权", public: "公开可用",
  synthetic: "合成", synthetic_demo: "合成演示", imported_model_output: "导入模型输出"};
const jobStages = {QUEUED: "待执行", RUNNING: "执行中", DONE: "建议已生成", FAILED: "失败",
  CANCELLED: "已取消", STALE: "建议已失效"};
let localModel = false;
let generation = 0;

function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [k, value] of Object.entries(attrs)) node.setAttribute(k, value);
  node.append(...children.filter((item) => item != null));
  return node;
}
function failure(err) {
  notice.hidden = false;
  notice.textContent = err.message || String(err);
}
function button(text, id, action, primary = false) {
  const control = el("button", {type: "button", id, class: primary ? "primary" : ""}, text);
  control.onclick = async () => {
    notice.hidden = true;
    control.disabled = true;
    try { await action(); } catch (err) { failure(err); }
    finally { control.disabled = false; }
  };
  return control;
}
function section(title, ...contents) {
  return el("section", {}, el("h2", {}, title), ...contents);
}
function field(key, value = "", options = {}) {
  const input = el(options.multiline ? "textarea" : "input", {name: key, id: options.id || key});
  input.value = value;
  input.required = options.required !== false;
  return el("label", {for: input.id}, labels[key] || key, input,
    options.hint ? el("small",{class:"hint"},options.hint) : null);
}
function select(key, values) {
  return el("label", {for: key}, labels[key],
    el("select", {name: key, id: key}, ...values.map(([v, title]) => el("option", {value:v}, title))));
}
function form(id, children, caption, action) {
  const submit = el("button", {type: "submit", class: "primary"}, caption);
  const frm = el("form", {id}, ...children, el("div", {}, submit));
  frm.onsubmit = async (event) => {
    event.preventDefault();
    submit.disabled = true;
    notice.hidden = true;
    try { await action(Object.fromEntries(new FormData(frm)), frm); }
    catch (err) { failure(err); }
    finally { submit.disabled = false; }
  };
  return frm;
}
function details(data, keys) {
  const list = el("dl");
  for (const key of keys) if (data[key]) list.append(el("dt", {}, labels[key] || key),
    el("dd", {}, key === "origin" || key === "observation_kind" ? sourceKinds[data[key]] || data[key] : data[key]));
  return list;
}
async function api(path, data) {
  const response = await fetch(path, data === undefined ? {} : {
    method: "POST", headers: {"Content-Type":"application/json","X-SampleCraft":"1"},
    body: JSON.stringify(data),
  });
  const value = await response.json();
  if (!response.ok) throw Error(value.error || "请求失败");
  return value;
}
function imageEncoded(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result.split(",")[1]);
    reader.onerror = () => reject(Error("无法读取图片"));
    reader.readAsDataURL(file);
  });
}
function newIssue() {
  generation++;
  page.replaceChildren(el("h1", {}, "导入图文问题"),
    section("原始材料", el("p", {class:"hint"}, "支持单帧 PNG、JPEG 或 WebP。还无法确认答案时，可先留空，稍后补证。"),
      form("intake", [
        field("title"), el("label", {for:"image-file"}, "原始图片",
          el("input", {type:"file", id:"image-file", name:"file", accept:"image/png,image/jpeg,image/webp", required:""})),
        el("div", {class:"grid"},
          select("origin", [["original","原创"],["authorized","已授权"],["public","公开可用"],["synthetic","合成"]]),
          select("observation_kind", [["imported_model_output","导入模型输出"],["synthetic_demo","合成演示"]]),
          field("family"), field("source"), field("license"), field("model","",{required:false}),
          field("run_reference","",{required:false})),
        field("observed_output","",{multiline:true}),
        field("accepted_fact","",{multiline:true,required:false,hint:"例如：以看图人的视角，红杯在蓝盒左侧。"}),
        field("fact_basis","",{multiline:true,required:false,hint:"例如：红杯在画面左边，蓝盒在右边，轮廓清楚。"}),
      ], "创建问题", async (data) => {
        if (data.file.size > 16 * 1024 * 1024) throw Error("图片超过 16 MB");
        data.image = await imageEncoded(data.file);
        delete data.file;
        const answer = await api("/api/issues", data);
        location.hash = answer.id;
      })));
}
function proposal(issue, save) {
  const latest = issue.jobs[0];
  const inProgress = latest && ["QUEUED","RUNNING"].includes(latest.state);
  const output = section("生产简报");
  if (issue.brief === null) output.append(el("p",{class:"hint"},"可手写简报，也可先生成建议再修改。"));
  if (!inProgress) {
    output.append(el("div",{class:"row"},
      button("生成模板建议","template-job", () => save("job",{mode:"template"})),
      localModel ? button("调用本机视觉模型","local-job", () => save("job",{mode:"local_model"})) : null));
  }
  if (latest) {
    output.append(el("p",{id:"job-status"},
      (latest.mode === "template" ? "规则模板" : "本机模型") + " · " + jobStages[latest.state] +
      (latest.error ? " · " + latest.error : "")));
    if (inProgress) {
      output.append(el("div",{class:"row"},
        button("刷新任务状态","refresh-job",refresh),
        button("取消任务","cancel-job", () => save("cancel-job",{job_id:latest.id}))));
      return output;
    }
    if (latest.state === "DONE" && latest.result) {
      output.append(button("将建议填入草稿","use-proposal", () => {
        for (const key of briefKeys) document.querySelector("#"+key).value = latest.result.brief[key];
        document.querySelector("#objective").focus();
      }));
    }
  }
  output.append(form("brief-form", briefKeys.map((key) =>
    field(key,issue.brief?.[key] || "",{multiline:true})), "保存简报", (data) => save("draft",data)));
  if (issue.state === "DRAFT") {
    output.append(el("hr"), form("approve-form",[field("actor","",{id:"approve-actor"})],
      "批准当前已保存简报", (data) => save("approve",data)));
  }
  output.append(el("hr"),form("hold-form",[field("reason","",{id:"hold-reason"})],
    "暂停并登记证据缺口",(data) => save("hold",data)));
  return output;
}
function batchDraft(issue, stage, element) {
  if (!issue.iteration_id) return element;
  const key = "samplecraft-batch:draft:" + issue.id + ":" + stage;
  try {
    const saved = JSON.parse(localStorage.getItem(key));
    if (saved) for (const [name, value] of Object.entries(saved)) {
      if (element.elements.namedItem(name)) element.elements.namedItem(name).value = value;
    }
  } catch { /* Draft storage disabled. */ }
  const store = () => {
    try { localStorage.setItem(key, JSON.stringify(Object.fromEntries(new FormData(element)))); }
    catch { /* Draft storage disabled. */ }
  };
  element.addEventListener("input",store);
  element.addEventListener("change",store);
  // Clear only after the draft becomes an immutable submitted version.
  element.addEventListener("samplecraft-saved", () => {
    try { localStorage.removeItem(key); } catch { /* Draft storage disabled. */ }
  });
  return element;
}
function samplePanel(issue, save) {
  const sample = issue.samples.at(-1);
  const review = issue.reviews.find((r) => r.version === sample?.version);
  if (!sample) return section("制作图文对照", batchDraft(issue, "new",
    form("sample-form",sampleKeys.map((key) => field(key,key === "fact" ? issue.evidence.accepted_fact :
      key === "evidence" && issue.iteration_id ? issue.evidence.fact_basis : "",
      {multiline:true})), "提交样本 V1", async (data, frm) => {
      await save("submit",data);
      frm.dispatchEvent(new Event("samplecraft-saved"));
    })));
  const output = section("样本 V" + sample.version, details(sample.payload,sampleKeys));
  if (review?.decision === "REWORK") {
    output.append(el("p",{},"返工原因：" + review.reason),
      batchDraft(issue, "V" + sample.version,
        form("revise-form",review.fields.map((key)=>field(key,sample.payload[key],{multiline:true,id:"revise-"+key})),
          "提交新版本",async (data, frm)=>{
            await save("revise",{version:sample.version,changes:data});
            frm.dispatchEvent(new Event("samplecraft-saved"));
          })));
  } else if (!review) {
    const checkboxes = el("fieldset",{},el("legend",{},"退回时允许修改的字段"),
      ...sampleKeys.map((key)=>el("label",{class:"check"},
        el("input",{type:"checkbox",name:"fields",value:key}),labels[key])));
    const reviewForm = form("review-form", [
      field("actor","",{id:"review-actor"}),field("reason","",{id:"review-reason",multiline:true}),
      select("decision",[["APPROVE","通过"],["REWORK","退回返工"]]), checkboxes,
    ],"提交审核",(data, frm)=>save("review",{...data,version:sample.version,
      fields: data.decision === "REWORK" ? new FormData(frm).getAll("fields") : []}));
    checkboxes.hidden = true;
    reviewForm.elements.decision.onchange = () => { checkboxes.hidden = reviewForm.elements.decision.value !== "REWORK"; };
    output.append(reviewForm);
  } else {
    output.append(el("p",{id:"approved-sample"},"已通过审核 · " + review.actor + " · " + review.reason));
    if (issue.iteration_id) output.append(el("a",{class:"action",id:"back-to-queue",
      href:"/#/iteration/"+issue.iteration_id+"/quality"},"返回质检队列"));
    else if (!issue.releases.length) output.append(button("冻结并发布","publish",()=>save("publish",{}),true));
  }
  if (issue.samples.length > 1) {
    output.append(el("details",{},el("summary",{},"查看历史版本"),
      ...issue.samples.slice(0,-1).map((item)=>el("div",{},el("h3",{},"V"+item.version),
        details(item.payload,sampleKeys)))));
  }
  return output;
}
function evaluationPanel(release, rows) {
  const base = "/api/releases/"+release.id;
  const panel = section("交付与复测", el("p",{},"冻结数据包 · 样本 V"+release.version),
    el("a",{class:"action",id:"download",href:base+"/zip"},"下载数据包 ZIP"),
    el("hr"), el("h3",{},"发起独立复测"),
    el("p",{class:"hint"},"填写改动和冻结配置。离线评分后可在这里刷新结果。"),
    form("evaluate-form",["intervention","baseline_config","candidate_config","suite_sha256"].map((key)=>field(key)),
      "登记复测配置",async (data)=>{await api(base+"/evaluation",data); await refresh();}),
    button("刷新复测结果","refresh-eval",refresh));
  for (const row of rows) {
    const block = el("div",{},el("h3",{},row.setup.intervention));
    if (!row.result) {
      block.append(el("p",{class:"pending-eval"},"等待离线评分"), el("code",{},"运行 ID："+row.id));
    } else {
      const r = row.result;
      block.append(el("p",{class:"eval-result"},
        (r.mode === "synthetic_demo" ? "合成演示" : "外部运行输出") +
        " · 基线 "+r.baseline_correct+"/"+r.total+" · 候选 "+r.candidate_correct+"/"+r.total+
        " · 改善 "+r.improvements+" · 退化 "+r.regressions+" · 缺失 "+r.incomplete));
      if (row.decision) block.append(el("p",{class:"eval-decision"},
        (row.decision.decision==="ADOPT"?"已采纳":"未采纳")+" · "+row.decision.reason));
      else {
        const decisions = r.eligible ? [["ADOPT","采纳"],["DECLINE","不采纳"]] : [["DECLINE","不采纳"]];
        const decisionForm = form("decide-"+row.id,[field("actor","",{id:"actor-"+row.id}),
          field("reason","",{id:"reason-"+row.id}),select("decision",decisions)],
          "记录决定",async (data)=>{await api(base+"/decision",{...data,run_id:row.id});await refresh();});
        decisionForm.elements.decision.removeAttribute("id");
        decisionForm.elements.decision.parentElement.removeAttribute("for");
        block.append(decisionForm);
      }
    }
    panel.append(block);
  }
  return panel;
}
async function refresh() {
  const stamp = ++generation;
  const selected = location.hash.slice(1);
  if (!selected) document.body.classList.remove("batch-scope");
  returnLink.href = homeTarget;
  returnLink.textContent = fromIteration ? "← 返回原迭代" : "← 返回今天的工作";
  const list = await api("/api/issues");
  if (stamp !== generation) return;
  localModel = list.local_model;
  document.querySelector("#issues").replaceChildren(...list.issues.map((item) => {
    const control = button(item.title, "issue-"+item.id, ()=>{location.hash=item.id;});
    if (selected === item.id) control.setAttribute("aria-current","true");
    control.append(el("br"),el("small",{},item.held ? "待补证" : stages[item.state]));
    return control;
  }));
  if (!selected) { newIssue(); return; }
  const issue = await api("/api/issues/"+selected);
  const release = issue.releases.at(-1);
  const rows = release ? await api("/api/releases/"+release.id+"/evaluations") : [];
  if (stamp !== generation) return;
  const save = async (action, data) => {await api("/api/issues/"+selected+"/"+action,data); await refresh();};
  document.body.classList.toggle("batch-scope",Boolean(issue.iteration_id));
  const img = el("img",{src:"/api/issues/"+selected+"/image",alt:"待核对的原始图片"});
  const record = details(issue.evidence,["observed_output","accepted_fact","fact_basis","source","license",
    "family","origin","observation_kind","model","run_reference"]);
  const content = [el("h1",{},issue.evidence.title),el("p",{class:"step"},
    issue.hold ? "待补证" : release ? "已交付" : stages[issue.state])];
  if (issue.iteration_id && issue.state === "APPROVED") {
    const queue = "/#/iteration/" + issue.iteration_id + "/quality";
    returnLink.href = queue;
    returnLink.textContent = "← 返回质检队列";
    try {
      localStorage.setItem("samplecraft-batch:last",JSON.stringify(issue.iteration_id));
      localStorage.setItem("samplecraft-batch:step:"+issue.iteration_id,JSON.stringify("quality"));
      localStorage.setItem("samplecraft-batch:sample:"+issue.iteration_id,JSON.stringify(issue.id));
    } catch { /* Browser storage disabled. */ }
    const running = await api("/api/iterations/"+issue.iteration_id);
    if (stamp !== generation) return;
    content.unshift(el("p",{},el("a",{href:queue,id:"resume-queue"},
      "质检队列")," / ",running.title));
    content.push(el("div",{class:"batch-case-grid"},
      section("原始证据",el("a",{href:img.src,target:"_blank",rel:"noopener"},img),record),
      samplePanel(issue,save),section("生产要求",details(issue.brief,briefKeys))));
    page.replaceChildren(...content);
    return;
  }
  content.push(section("原始证据",el("div",{class:"grid"},img,record)));
  if (issue.hold) content.push(section("补充证据",el("p",{},issue.hold),
    form("supply",["accepted_fact","fact_basis"].map((key)=>field(key,issue.evidence[key],{multiline:true})),
      "确认事实并恢复",(data)=>save("supply",data))));
  else if (issue.state !== "APPROVED") content.push(proposal(issue,save));
  else content.push(section("已批准简报", details(issue.brief,briefKeys)), samplePanel(issue,save));
  if (release) content.push(evaluationPanel(release,rows));
  page.replaceChildren(...content);
}
document.querySelector("#new-issue").onclick = () => {
  notice.hidden = true;
  if (location.hash) location.hash = "";
  else newIssue();
};
addEventListener("hashchange",()=>{notice.hidden=true; refresh().catch(failure);});
refresh().catch(failure);
