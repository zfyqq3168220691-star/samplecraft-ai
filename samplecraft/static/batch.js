"use strict";

const view = document.querySelector("#batch-view");
const notice = document.querySelector("#batch-notice");
const nav = document.querySelector("#workspace-nav");
const disposition = {PRODUCE:"补生产", CORRECT:"修参考答案", WAIT:"待补证", REFER:"转交模型或应用负责人"};
const steps = {
  import:"导入记录", diagnosis:"坏例诊断", plan:"生产计划", quality:"制作与质检", delivery:"版本交付",
};
const brief = {
  objective:"本批次要解决的问题", vary:"需要覆盖的变化", preserve:"必须保留的事实", stop_condition:"验收或停止条件",
};
const storagePrefix = "samplecraft-batch:";
const teamProject = location.pathname === "/operations" ? new URLSearchParams(location.search).get("project") : null;
let navigation = 0;
let shellContext;

function node(tag, attrs = {}, ...children) {
  const element = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) element.setAttribute(key, value);
  element.append(...children.filter((child) => child != null));
  return element;
}

function load(key) {
  try { return JSON.parse(localStorage.getItem(storagePrefix + key)); } catch { return null; }
}

function remember(key, value) {
  try { localStorage.setItem(storagePrefix + key, JSON.stringify(value)); } catch { /* Browser storage disabled. */ }
}

function report(error) {
  notice.hidden = false;
  notice.textContent = error.message;
}

async function request(path, value) {
  return SampleCraftSession.send(path,value);
}

const url = (id, step) => "#/iteration/" + id + (step ? "/" + step : "");
const endpoint = (id, action) => "/api/iterations/" + id + (action ? "/" + action : "");
function link(label, href, primary = false, id) {
  return node("a", {href, class:primary ? "button primary" : "button", ...(id ? {id} : {})}, label);
}

function action(label, id, execute, primary = false) {
  const control = node("button", {type:"button", id, class:primary ? "primary" : ""}, label);
  control.onclick = async () => {
    notice.hidden = true;
    control.disabled = true;
    try { await execute(); } catch (error) { report(error); }
    finally { control.disabled = false; }
  };
  return control;
}

function input(key, label, {value="", multiline=false, type="text", hint="", attrs={}} = {}) {
  const field = node(multiline ? "textarea" : "input", {name:key,
    ...(multiline ? {} : {type}), required:"", ...attrs});
  if (type !== "file") field.value = value;
  return node("label", {}, node("span", {}, label), field, hint ? node("small", {}, hint) : null);
}

function form(id, fields, caption, execute) {
  const submit = node("button", {type:"submit", class:"primary"}, caption);
  const element = node("form", {id}, ...fields, node("div", {class:"actions"}, submit));
  element.onsubmit = async (event) => {
    event.preventDefault();
    notice.hidden = true;
    submit.disabled = true;
    try { await execute(new FormData(element)); } catch (error) { report(error); }
    finally { submit.disabled = false; }
  };
  return element;
}

const card = (title, ...children) => node("section", {class:"card"}, node("h2", {}, title), ...children);
const tag = (text, muted = false) => node("span", {class:muted ? "tag muted" : "tag"}, text);
const hint = (text) => node("p", {class:"hint"}, text);

function renderNav(batch, current) {
  if (teamProject && shellContext) {
    document.querySelector("#open-single-workspace").hidden=true;
    SampleCraftShell.mount(shellContext.session,shellContext.projects,shellContext.project,
      ["plan","quality"].includes(current) ? "planning" : current==="delivery" ? "delivery" : "triage");
    return;
  }
  document.querySelector("#open-single-workspace").href = batch ?
    "/single?back=" + encodeURIComponent(url(batch.id, current)) : "/single";
  nav.replaceChildren(node("a", {href:"#home", class:!current ? "selected" : ""}, "今天的工作"));
  if (teamProject) {
    document.querySelector("#open-single-workspace").href = "/single?project=" + encodeURIComponent(teamProject);
    nav.append(node("a",{href:"/?project="+encodeURIComponent(teamProject)},"岗位工作台"));
  }
  if (!batch) return;
  nav.append(node("div", {class:"nav-label"}, "当前迭代"));
  for (const [key, label] of Object.entries(steps)) {
    const allowed = key === "import" || key === "diagnosis" && batch.items.length ||
      key === "plan" && batch.groups.some((g) => g.disposition === "PRODUCE") ||
      key === "quality" && batch.approved_at || key === "delivery" && batch.approved_at;
    if (allowed) nav.append(node("a", {href:url(batch.id, key),
      ...(current === key ? {class:"selected", "aria-current":"page"} : {})}, label));
    else nav.append(node("span", {class:"locked"}, label));
  }
}

function stepNavigation(batch,current) {
  if (!teamProject) return null;
  return node("nav",{class:"actions batch-steps","aria-label":"当前批次步骤"},
    ...Object.entries(steps).map(([key,label])=>{
      const allowed=key==="import" || key==="diagnosis" && batch.items.length ||
        key==="plan" && batch.groups.some(g=>g.disposition==="PRODUCE") ||
        ["quality","delivery"].includes(key) && batch.approved_at;
      return allowed ? node("a",{href:url(batch.id,key),class:current===key?"button primary":"button",
        ...(current===key?{"aria-current":"step"}:{})},label) : node("span",{class:"tag muted"},label);
    }));
}

function home(rows) {
  const selected = rows.find((row) => row.id === load("last")) ||
    rows.find((row) => row.step !== "delivery") || rows[0];
  const resume = selected && (load("step:" + selected.id) || selected.step);
  const active = rows.filter((row) => row.step !== "delivery");
  const delivered = rows.filter((row) => row.step === "delivery");
  const list = (items) => node("ul", {class:"iteration-list"}, ...items.map((row) =>
    node("li", {}, node("div", {},
      node("a", {href:url(row.id, row.step), class:"row-title"}, row.title),
      hint(row.total + " 条记录" + (row.pending ? " · " + row.pending + " 组待分流" : ""))),
    tag(row.label, row.step === "delivery"))));
  const create = form("new-iteration", [input("迭代名称", "迭代名称",
    {attrs:{maxlength:"100", placeholder:"例如：商品图文一致性 · 第 2 轮"}})], "创建并导入", async (data) => {
    const result = await request("/api/iterations", Object.fromEntries(data));
    location.hash = url(result.id, "import");
  });
  view.replaceChildren(
    node("div", {class:"heading"}, node("h1", {}, "今天的工作"), hint("按批次管理坏例、数据生产和交付。")),
    node("section", {class:"hero"},
      node("div", {}, node("h2", {}, selected ? "继续上次工作" : "开始第一轮迭代"),
        node("p", {}, selected ? selected.title + " · " + selected.label :
          "导入一批图片与评测输出，或用内置练习走完整流程。")),
      selected ? link("继续工作", url(selected.id, resume), true, "resume-iteration") :
        action("体验示例", "demo", startDemo, true)),
    node("div", {class:"two-columns"},
      card("待处理迭代", active.length ? list(active) : hint("暂无待处理迭代。"),
        delivered.length ? node("details", {}, node("summary", {}, "已交付（" + delivered.length + "）"),
          list(delivered)) : null),
      card("新建迭代", create, selected ? action("体验示例", "demo", startDemo) : null)));
}

async function startDemo() {
  const result = await request("/api/iteration-demo", {});
  location.hash = url(result.id);
}

function importPanel(batch) {
  const last = load("receipt:" + batch.id);
  const receipt = node("div", {id:"import-receipt", "aria-live":"polite"});
  function show(result) {
    const counts = Object.fromEntries(["导入成功","已存在","缺图","失败"].map((label) =>
      [label, result.filter((item) => item.status === label).length]));
    receipt.replaceChildren(node("p", {class:"receipt-summary"}, ...Object.entries(counts).map(
      ([label, count]) => tag(label + " " + count, count === 0))),
    node("ul", {}, ...result.filter((item) => ["缺图","失败"].includes(item.status)).map(
      (item) => node("li", {}, item.key + " · " + item.message))), link("进入坏例诊断", url(batch.id, "diagnosis"), true));
  }
  if (last) show(last);
  const upload = form("batch-import", [
    input("records", "评测记录 JSON", {type:"file", attrs:{accept:".json,application/json"}}),
    input("images", "关联图片", {type:"file", attrs:{accept:"image/png,image/jpeg,image/webp", multiple:""},
      hint:"图片文件名需与记录中的 image_file 一致。重试时可以只选择失败记录的图片。"}),
  ], "导入并核对", async (data) => {
    if (data.get("records").size > 512 * 1024) throw Error("记录 JSON 最大 512 KB");
    let records;
    try { records = JSON.parse(await data.get("records").text()); } catch { throw Error("记录文件必须是合法 JSON"); }
    if (!Array.isArray(records) || !records.length || records.length > 60) throw Error("每个文件须包含 1 至 60 条记录");
    const images = new Map();
    for (const file of data.getAll("images")) {
      if (images.has(file.name)) throw Error("上传图片中存在同名文件，请先重命名");
      images.set(file.name, file);
    }
    await request(endpoint(batch.id, "declare-import"), {keys:records.map((row) => row?.key)});
    const prior = await request(endpoint(batch.id));
    const existing = new Set(prior.items.map((item) => item.source_key));
    const result = [];
    receipt.textContent = "正在核对并导入。保留窗口，可随时返回继续查看。";
    for (const [i, row] of records.entries()) {
      const key = row?.key || "第 " + (i + 1) + " 行";
      const current = {key};
      const image = images.get(row?.image_file);
      try {
        if (!row || typeof row !== "object" || typeof row.key !== "string" ||
            typeof row.image_file !== "string") {
          throw Error("缺少记录 ID 或图片文件名");
        }
        if (!image) {
          current.status = existing.has(row.key.trim()) ? "已存在" : "缺图";
          current.message = "未选中 " + row.image_file;
        } else {
          if (image.size > 16 * 1024 * 1024) throw Error("单张图片最多 16 MB");
          const encoded = await new Promise((resolve, reject) => {
            const reader = new FileReader();
            reader.onload = () => resolve(reader.result.split(",")[1]);
            reader.onerror = () => reject(Error("无法读取图片"));
            reader.readAsDataURL(image);
          });
          const response = await request(endpoint(batch.id, "import-item"), {...row, image:encoded});
          current.status = response.status === "accepted" ? "导入成功" : "已存在";
          existing.add(row.key.trim());
        }
      } catch (error) {
        current.status = "失败";
        current.message = error.message;
      }
      result.push(current);
      remember("receipt:" + batch.id, result);
    }
    await render();
  });
  upload.elements.images.required = false;
  return card("导入评测记录",
    hint("先解压模板，再分别选择 records.json 和关联图片。文件可包含已有候选分组，由运营在下一步确认去向。"),
    link("下载导入模板和示例图片", "/api/iteration-example"), batch.approved_at ?
      hint("生产范围已冻结。新增记录请另建一轮。") : upload, receipt,
    batch.pending_imports.length ? hint("待补齐记录 " + batch.pending_imports.join("、")) : null,
    batch.items.length ? link("查看已导入记录（" + batch.items.length + " 条）", url(batch.id, "diagnosis")) : null);
}

function itemEvidence(batch, item, group) {
  const e = item.evidence;
  const pairs = node("dl", {}, ...[["模型原答",e.observed_output],
    ["导入的参考答案",e.accepted_fact || "待补证"], ["在图中哪里能看出来",e.fact_basis || "待补证"],
    ["来源",e.source]].flatMap(([label,text]) => [node("dt", {}, label), node("dd", {}, text)]));
  const title = e.title + " · " + item.source_key;
  const parts = [node("div", {class:"evidence"},
    node("img", {src:"/api/issues/" + item.issue_id + "/image", alt:e.title, loading:"lazy"}), pairs)];
  if (teamProject) parts.push(SampleCraftSession.proposal("/api/issues/" + item.issue_id + "/ai-proposal", true));
  if (item.corrected_fact) {
    parts.push(node("p", {}, "更正后 ", node("strong", {}, item.corrected_fact)), hint(item.correction_basis));
  } else if (group.disposition === "CORRECT") {
    parts.push(form("correct-" + item.issue_id, [
      input("corrected_fact", "图片里的正确答案", {multiline:true}),
      input("correction_basis", "在图中哪里能看出来", {multiline:true}),
    ], "提交参考答案更正", async (data) => {
      await request(endpoint(batch.id,"correct"), {issue_id:item.issue_id, ...Object.fromEntries(data)});
      await render();
    }));
  } else if (item.hold && !batch.approved_at) {
    parts.push(form("supply-" + item.issue_id, [
      input("accepted_fact", "图片里的正确答案", {value:e.accepted_fact, multiline:true}),
      input("fact_basis", "在图中哪里能看出来", {value:e.fact_basis, multiline:true}),
    ], "保存补证", async (data) => {
      await request("/api/issues/" + item.issue_id + "/supply", Object.fromEntries(data));
      await render();
    }));
  }
  return node("details", {class:"case-evidence", ...(group.disposition === "CORRECT" ? {open:""} : {})},
    node("summary", {}, title), ...parts);
}

function diagnosePanel(batch) {
  const pending = batch.groups.filter((group) => !group.disposition).length;
  const produce = batch.groups.filter((group) => group.disposition === "PRODUCE").length;
  const corrections = batch.items.filter((item) => batch.groups.some((group) =>
    group.name === item.group_name && group.disposition === "CORRECT") && !item.corrected_fact).length;
  const groups = batch.groups.map((group, index) => {
    const items = batch.items.filter((item) => item.group_name === group.name);
    const select = node("select", {name:"decision", required:""},
      node("option", {value:""},"选择去向"), ...Object.entries(disposition).map(([key, text]) =>
        node("option", {value:key}, text)));
    const applied = group.disposition ? tag(disposition[group.disposition]) : tag("待判断", true);
    let control = null;
    if (!batch.approved_at && !items.some((item) => item.corrected_fact)) {
      const decisions = group.disposition ? [["REOPEN", "重新打开"], ...Object.entries(disposition)] :
        Object.entries(disposition);
      select.replaceChildren(node("option", {value:""}, "选择去向"),
        ...decisions.map(([key, text]) => node("option", {value:key}, text)));
      select.value = group.disposition || "";
      control = form("diagnose-" + index, [node("label", {}, "处理去向", select),
        input("reason", "判断理由", {value:group.reason || "", attrs:{placeholder:"写清楚为何补生产、改标或暂缓"}})],
      group.disposition ? "保存分流调整" : "确认去向", async (data) => {
        await request(endpoint(batch.id, "diagnose"), {group:group.name, ...Object.fromEntries(data)});
        await render();
      });
    }
    const section = card(group.name, node("div", {class:"actions"}, applied, hint(items.length + " 条记录")),
      batch.approved_at && group.reason ? hint(group.reason) : null,
      ...items.map((item) => itemEvidence(batch, item, group)), control);
    section.id = "diagnosis-group-" + index;
    return section;
  });
  const guidance = card("分流后的下一步", node("div", {class:"actions"},
    tag(pending + " 组待分流", pending === 0), tag(produce + " 组补生产", produce === 0),
    tag(corrections + " 条待改标", corrections === 0)));
  const jump = (label, id, selector) => action(label,id,() => {
    const target = document.querySelector(selector);
    target?.focus();
    target?.scrollIntoView({block:"center"});
  });
  const pendingIndex = batch.groups.findIndex((group) => !group.disposition);
  const correctionIndex = batch.groups.findIndex((group) => group.disposition === "CORRECT" &&
    batch.items.some((item) => item.group_name === group.name && !item.corrected_fact));
  if (batch.approved_at) {
    guidance.append(hint("生产范围已冻结。参考答案更正可以在本页单独完成。"),
      link("回到制作与质检", url(batch.id,"quality"),true));
  } else if (!batch.items.length || batch.pending_imports.length) {
    guidance.append(hint(batch.pending_imports.length ? "还有记录尚未导入。补齐后才能确认生产计划。" :
      "导入第一批评测记录后，可以分流。"), link("回到导入记录", url(batch.id,"import"),true));
  } else if (pending) {
    guidance.append(hint("先核对原图、模型原答和参考答案。各组保存去向后，才能确认生产计划。"),
      jump("处理下一组", "next-diagnosis", "#diagnose-"+pendingIndex+" select"));
  } else if (produce) {
    guidance.append(hint("已具备制定生产计划的条件。改标可以在本页独立完成。"),
      link("继续到生产计划", url(batch.id,"plan"),true,"continue-to-plan"));
  } else {
    guidance.append(node("p",{id:"no-production-explained"},
      "本轮已完成分流，当前没有进入「补生产」的组，所以不会生成生产计划。"));
    const demoIndex = batch.kind === "demo" ?
      batch.groups.findIndex((group,index) => group.name === "参照物选错" && groups[index].querySelector("select")) : -1;
    if (demoIndex >= 0) {
      guidance.append(hint("如需体验后续制作与交付，把练习中的「参照物选错」调整为「补生产」并保存。"),
        jump("调整参照物分流","adjust-demo-route","#diagnose-"+demoIndex+" select"));
    } else {
      const adjustable = groups.findIndex((group) => group.querySelector("select"));
      if (adjustable >= 0) guidance.append(jump("调整已保存的分流", "adjust-route", "#diagnose-"+adjustable+" select"));
    }
    guidance.append(link("返回今天的工作", "#home"));
  }
  if (correctionIndex >= 0) guidance.append(jump("处理待改标样本","next-correction",
    "#diagnosis-group-"+correctionIndex+" textarea"));
  return node("div", {class:"stack"}, guidance, ...groups);
}

function planPanel(batch) {
  if (batch.pending_imports.length) return card("先补齐导入",
    hint("仍需导入 " + batch.pending_imports.join("、")),
    link("返回导入", url(batch.id,"import"),true));
  const groups = batch.groups.filter((group) => group.disposition === "PRODUCE");
  if (!groups.length || batch.groups.some((group) => !group.disposition)) return card("生产计划",
    hint("先完成坏例分流，并至少确认一组需要补生产的问题。"),
    link("返回坏例诊断", url(batch.id,"diagnosis")));
  if (batch.approved_at) return card("生产范围已确认", hint("批准人 " + batch.approved_by),
    planSummary(batch.plan), link("进入制作与质检", url(batch.id,"quality"), true));
  const existing = batch.plan || {};
  const defaults = {
    objective:batch.kind === "demo" ? "修复图文判断中的参照物选错" : "",
    vary:batch.kind === "demo" ? "覆盖参照物左右位置变化，反例交换位置关系" : "",
    preserve:batch.kind === "demo" ? "保持图片、参照物身份和观看者视角" : "",
    stop_condition:batch.kind === "demo" ? "每个样本审核通过，且同图正反描述只改变目标关系" : "",
  };
  const draft = form("save-plan", [
    ...Object.entries(brief).map(([key,label]) => input(key,label,
      {value:existing[key] || defaults[key], multiline:true})),
    ...groups.map((group, i) => {
      const count = batch.items.filter((item) => item.group_name === group.name).length;
      return input("coverage-" + i, group.name + " · 最低覆盖图片数", {type:"number",
        attrs:{min:1,max:count},value:existing.coverage?.[group.name] || 1,
        hint:"候选 " + count + " 条。本版将它们全部列入生产与审核队列。"});
    }),
  ], "保存生产计划", async (data) => {
    const plan = Object.fromEntries(Object.keys(brief).map((key) => [key, data.get(key)]));
    plan.coverage = Object.fromEntries(groups.map((group,i) => [group.name, Number(data.get("coverage-"+i))]));
    await request(endpoint(batch.id,"plan"),plan);
    await render();
  });
  const approveForm = batch.plan ? form("approve-plan", teamProject ? [hint("审核人由当前登录账号记录。")]: [
    input("actor", "批准人", {value:load("operator") || ""}),
  ], "批准已保存的计划并开始制作", async (data) => {
    await request(endpoint(batch.id,"approve"), Object.fromEntries(data));
    if (!teamProject) remember("operator", data.get("actor"));
    location.hash = url(batch.id,"quality");
  }) : null;
  if (approveForm) draft.addEventListener("input", () => {
    approveForm.querySelector("button").disabled = true;
  });
  return node("div",{class:"stack"},card("制定生产计划", hint(batch.kind === "demo" ?
    "以下为练习预填的人工模板。可先调整范围和验收条件，再批准。" :
    "依据已确认的坏例分组填写生产要求。每组需要具体的覆盖目标。"), draft),
    approveForm ? card("确认生产范围", hint("批准后，当前成员和生产要求会冻结。"), approveForm) : null);
}

function planSummary(plan) {
  return node("dl", {}, ...Object.entries(brief).flatMap(([key,label]) =>
    [node("dt", {}, label), node("dd", {}, plan[key])]));
}

function qualityPanel(batch) {
  if (!batch.approved_at) return card("制作与质检", hint("请先批准生产计划。"));
  const r = batch.readiness;
  const rows = batch.items.filter((item) => Object.hasOwn(batch.plan.coverage,item.group_name));
  const last = load("sample:" + batch.id);
  if (teamProject) {
    const cards = rows.map((item) => {
      const task = batch.tasks.find((entry) => entry.issue_id === item.issue_id);
      return card(item.evidence.title, task ? link("查看 " + task.state, "/?project=" + teamProject + "#task/" + task.id)
        : assignment(batch, "sample", item.issue_id));
    });
    return node("div",{class:"stack"},card("制作与质检", hint(r.approved + " / " + r.total + " 样本已通过"),
      link("检查版本并交付",url(batch.id,"delivery"),true)), ...cards);
  }
  const next = rows.find((item) => item.issue_id === last && item.review_decision !== "APPROVE") ||
    rows.find((item) => item.review_decision !== "APPROVE");
  const editor = (item) => "/single#" + item.issue_id;
  return card("制作与质检", node("div",{class:"queue-summary"},
    node("p",{},node("strong",{},r.approved + " / " + r.total)," 样本已通过"),
    next ? link(last === next.issue_id ? "继续上次样本" : "打开下一条待办",editor(next),true,"continue-sample") :
      link("检查版本并交付",url(batch.id,"delivery"),true)),
    node("ul",{class:"iteration-list"}, ...rows.map((item) =>
      node("li",{},node("div",{},node("strong",{},item.evidence.title),hint(item.group_name)),
        tag(r.blockers.find((blocker) => blocker.issue_id === item.issue_id)?.label || "已通过"),
        link("打开样本",editor(item),false,"sample-"+item.issue_id)))),
    r.ready ? null : link("查看发布条件", url(batch.id,"delivery")));
}

function assignment(batch, kind, issueId) {
  const available = (role, key) => node("label", {}, role === "qa" ? "质检人" : "接收人",
    node("select",{name:key,required:""},node("option",{value:""},"选择账号"),
      ...batch.members.filter((m) => m.role === role && m.enabled).map(
        (m) => node("option",{value:m.id},m.username))));
  return form("assign-" + (issueId || "evaluation"), [
    available(kind === "sample" ? "production" : "model", "assignee"),
    kind === "sample" ? available("qa", "reviewer") : null,
    input("notes","交接说明"),
  ],kind === "sample" ? "分派制作" : "移交模型评测",async (data)=>{
    await request(endpoint(batch.id,"tasks"),{...Object.fromEntries(data),kind,issue_id:issueId || null});
    await render();
  });
}

function deliveryPanel(batch) {
  if (!batch.approved_at) return card("版本交付", hint("完成生产批准后可以查看验收进度。"));
  const r = batch.readiness;
  const sampleLink = (item) => {
    const text = item.evidence.title;
    if (!teamProject) return node("a",{href:"/single#"+item.issue_id},text);
    const task = batch.tasks.find((entry)=>entry.issue_id===item.issue_id);
    return node("a",{href:task ? "/?project="+teamProject+"#task/"+task.id : url(batch.id,"quality")},text);
  };
  const content = [
    node("ul",{class:"coverage"},...r.coverage.map((row) =>
      node("li",{},node("strong",{},row.group),tag(row.approved + " / " + row.minimum + " 张独立图片",
        row.approved < row.minimum)))),
    r.corrections_pending ? node("p", {class:"hint"}, r.corrections_pending + " 条参考答案仍待更正。 ",
      node("a", {href:url(batch.id,"diagnosis")}, "查看改标队列")) : null,
  ];
  const approved = batch.items.filter((item) => Object.hasOwn(batch.plan.coverage,item.group_name) &&
    item.review_decision === "APPROVE");
  if (approved.length) content.push(node("details", {class:"version-members"},
    node("summary", {}, (batch.delivery ? "交付成员" : "待发布成员预览") + "（" + approved.length + "）"),
    node("ul", {class:"iteration-list"}, ...approved.map((item) =>
      node("li", {}, node("div", {}, sampleLink(item),
        hint(item.source_key + " · " + item.evidence.source)), tag("V" + item.version))))));
  if (batch.delivery) {
    content.push(hint("交付编号 " + batch.delivery.id.slice(0,8) + " · " + r.total + " 条审核通过样本"),
      link("下载批次 ZIP", endpoint(batch.id,"zip"), true,"download-batch"));
    if (teamProject) {
      const task = batch.tasks.find((entry) => entry.kind === "evaluation");
      if (task) content.push(link("查看效果评价","/?project="+teamProject+"#task/"+task.id,true),
        ...batch.evaluation_history.map((run)=>hint(run.experiment_id + " · " + (run.decision || "等待确认"))));
      else content.push(assignment(batch,"evaluation"));
    } else if (batch.handoff) content.push(node("p",{id:"handoff-note"},batch.handoff));
    else content.push(form("handoff", [input("note", "后续安排", {multiline:true,
      attrs:{placeholder:"例如：等待模型负责人确认候选配置后安排独立复测"}})],
      "登记为等待复测", async (data) => {
        await request(endpoint(batch.id,"handoff"),Object.fromEntries(data)); await render();
      }));
  } else if (!r.ready) {
    content.push(node("p",{id:"release-blocked"},"暂不可发布。请完成指定样本并满足覆盖要求。"),
      node("ul",{},...r.blockers.map((item) => node("li",{},sampleLink(
        batch.items.find((sample) => sample.issue_id === item.issue_id))," · " + item.label))));
  } else if (teamProject && r.corrections_pending) {
    content.push(node("p",{id:"release-blocked"},"完成参考答案更正后才能发布。"));
  } else if (teamProject && batch.items.some((item) =>
      Object.hasOwn(batch.plan.coverage,item.group_name) && !batch.tasks.some((task)=>task.issue_id===item.issue_id && task.state==="COMPLETED"))) {
    content.push(node("p",{id:"release-blocked"},"请等待所有计划样本完成独立质检任务。"),
      link("查看制作与质检",url(batch.id,"quality")));
  } else {
    content.push(hint("发布将冻结当前成员、样本版本与素材清单。"),
      action("冻结并发布批次", "publish-batch", async () => {
        await request(endpoint(batch.id,"publish"),{}); await render();
      },true));
  }
  return card("验收与交付", ...content);
}

async function render() {
  const serial = ++navigation;
  if (teamProject) {
    const session=await SampleCraftSession.session();
    if (!session) { location.replace("/"); return; }
    const projects=await request("/api/projects");
    const project=projects.find(row=>row.id===teamProject && row.roles.includes("operations"));
    if (!project) throw Error("当前账号没有此项目的数据运营权限，请返回工作总览。");
    if (serial!==navigation) return;
    shellContext={session,projects,project};
  }
  const hash = location.hash;
  if (/^#[a-f0-9]{32}$/.test(hash)) {
    location.replace("/single" + hash);
    return;
  }
  const match = /^#\/iteration\/([a-f0-9]{32})(?:\/(import|diagnosis|plan|quality|delivery))?$/.exec(hash);
  if (!match) {
    const rows = await request("/api/iterations");
    if (serial !== navigation) return;
    renderNav(null,null);
    home(rows);
    return;
  }
  const batch = await request(endpoint(match[1]));
  if (teamProject) {
    const base = "/api/projects/" + teamProject;
    [batch.members,batch.tasks] = await Promise.all([request(base+"/workers"),request(base+"/tasks")]);
    batch.tasks = batch.tasks.filter((task) => task.iteration_id === batch.id);
  }
  if (serial !== navigation) return;
  const current = match[2] || batch.step;
  if (!match[2]) history.replaceState(null, "", url(batch.id,current));
  remember("last", batch.id);
  remember("step:" + batch.id, current);
  renderNav(batch,current);
  const panels = {import:importPanel, diagnosis:diagnosePanel, plan:planPanel,
    quality:qualityPanel, delivery:deliveryPanel};
  view.replaceChildren(node("div",{class:"heading"},
    node("div",{class:"heading-meta"},node("a",{href:teamProject ? SampleCraftShell.home(shellContext.project,
      ["plan","quality"].includes(current)?"planning":current==="delivery"?"delivery":"triage") : "#home"},
      teamProject ? "返回模块列表" : "今天的工作")," / ",steps[current]),
    node("h1",{},batch.title),
    node("div",{class:"actions"},tag(batch.label),batch.kind === "demo" ? tag("合成练习",true) : null)),
  stepNavigation(batch,current),panels[current](batch));
}

addEventListener("hashchange", () => { notice.hidden = true; render().catch(report); });
render().catch(report);
