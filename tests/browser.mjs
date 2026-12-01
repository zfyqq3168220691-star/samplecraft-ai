import assert from "node:assert/strict";
import {createHash} from "node:crypto";
import {mkdir, readFile, writeFile} from "node:fs/promises";
import {spawn, execFileSync} from "node:child_process";
import path from "node:path";

const [url, directory, python, db, edgePath, teamUrl, teamDb, reviewUrl, experienceUrl] = process.argv.slice(2);
const profile = path.join(directory, "edge-profile");
await mkdir(profile, {recursive:true});
const browser = spawn(edgePath, ["--headless=new", "--disable-gpu", "--no-first-run",
  "--disable-background-networking", "--disable-extensions", "--no-default-browser-check",
  "--remote-debugging-port=0", "--user-data-dir="+profile, "about:blank"], {
    stdio: "ignore", windowsHide: true,
  });
const delay = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
async function until(check, label) {
  const end = Date.now() + 12000;
  let last;
  while (Date.now() < end) {
    try { const value = await check(); if (value) return value; } catch (e) { last = e; }
    await delay(100);
  }
  throw Error("Timed out: "+label+(last ? " / "+last.message : ""));
}
let ws;
try {
  const port = (await until(async()=>await readFile(path.join(profile,"DevToolsActivePort"),"utf8"),"Edge debug port")).split(/\r?\n/)[0];
  const tab = await until(async()=>{
    const frames = await (await fetch("http://127.0.0.1:"+port+"/json/list")).json();
    return frames.find((item)=>item.type==="page");
  },"Edge tab");
  ws = new WebSocket(tab.webSocketDebuggerUrl);
  await new Promise((resolve,reject)=>{
    ws.addEventListener("open",resolve,{once:true});
    ws.addEventListener("error",reject,{once:true});
  });
  const errors = [];
  const pending = new Map();
  let id = 0;
  ws.addEventListener("message",({data})=>{
    const msg=JSON.parse(data);
    if (msg.method==="Runtime.exceptionThrown") errors.push(msg.params.exceptionDetails.text);
    if (msg.method==="Page.javascriptDialogOpening") send('Page.handleJavaScriptDialog',{accept:true}).catch(e=>errors.push(e.message));
    if (!pending.has(msg.id)) return;
    const cb=pending.get(msg.id); pending.delete(msg.id);
    if(msg.error) cb.reject(Error(msg.error.message)); else cb.resolve(msg.result);
  });
  const send = (method,params={}) => new Promise((resolve,reject)=>{
    const seq=++id; pending.set(seq,{resolve,reject}); ws.send(JSON.stringify({id:seq,method,params}));
  });
  const evaluate=async(expression)=>{
    const ret=await send("Runtime.evaluate",{expression,returnByValue:true,awaitPromise:true});
    if (ret.exceptionDetails) throw Error(ret.exceptionDetails.exception?.description || ret.exceptionDetails.text);
    return ret.result.value;
  };
  const has=(sel)=>until(()=>evaluate("!!document.querySelector("+JSON.stringify(sel)+")"),sel);
  const click=async(sel)=>{await has(sel);await evaluate("document.querySelector("+JSON.stringify(sel)+").click()");};
  const fill=async(sel,value)=>{await has(sel);await evaluate(
    "(()=>{const x=document.querySelector("+JSON.stringify(sel)+");x.value="+JSON.stringify(value)+
    ";x.dispatchEvent(new Event('change',{bubbles:true}));})()");};
  const submit=async(id)=>click("#"+id+" button[type=submit]");
  const allTaskRecords=async()=>{await click('.task-scope-menu summary');await click('.task-scope-options [data-scope=""]');};
  const setFiles=async(selector, names)=>{
    await has(selector);
    const doc=await send("DOM.getDocument");
    const input=await send("DOM.querySelector",{nodeId:doc.root.nodeId,selector});
    await send("DOM.setFileInputFiles",{nodeId:input.nodeId,files:names.map((name)=>path.join(directory,name))});
  };
  const screenshot=async(name)=>{
    const image=await send("Page.captureScreenshot",{format:"png"});
    await writeFile(path.join(directory,name),Buffer.from(image.data,"base64"));
  };
  const shows=(selector, text)=>until(()=>evaluate("document.querySelector("+JSON.stringify(selector)
    +")?.textContent.includes("+JSON.stringify(text)+")"),selector+" / "+text);
  await send("Runtime.enable");
  await send("Page.enable");
  await send("Emulation.setDeviceMetricsOverride",{width:1280,height:1050,deviceScaleFactor:1,mobile:false});
  await send("Page.navigate",{url:url+"single"});
  await has("#image-file");
  for (const [key,value] of Object.entries({title:"浏览器图文测试",origin:"synthetic",
    observation_kind:"synthetic_demo",family:"browser-production-A",source:"自制演示图",
    license:"本项目原创合成示例",observed_output:"杯子在盒子右边"})) await fill("#"+key,value);
  await setFiles("#image-file",["source.png"]);
  await submit("intake");
  await has("#supply");
  assert.equal(await evaluate("!!document.querySelector('#brief-form')"),false);
  await fill("#accepted_fact","杯子在盒子左侧");
  await fill("#fact_basis","杯身横坐标小于盒子横坐标");
  await submit("supply");
  await click("#template-job");
  await until(async()=>{
    const selector=await evaluate("!!document.querySelector('#refresh-job')");
    if(selector) await click("#refresh-job");
    return await evaluate("!!document.querySelector('#use-proposal')");
  },"后台建议");
  await click("#use-proposal");
  assert.match(await evaluate("document.querySelector('#objective').value"),/浏览器图文测试/);
  await submit("brief-form");
  await fill("#approve-actor","浏览器操作员");
  await submit("approve-form");
  for(const [key,v] of Object.entries({caption:"红杯在蓝盒左侧",contrast:"红杯在蓝盒旁边",
    evidence:"杯身在画面左侧，盒子在右侧"}))await fill("#"+key,v);
  await submit("sample-form");
  await has("#review-form");
  assert.equal(await evaluate("!!document.querySelector('#publish')"),false);
  await fill("#review-actor","浏览器操作员");
  await fill("#review-reason","反例需要表达相反方向");
  await fill("#decision","REWORK");
  await click("input[value=contrast]");
  await submit("review-form");
  await has("#revise-contrast");
  assert.equal(await evaluate("!!document.querySelector('#revise-caption')"),false);
  await fill("#revise-contrast","红杯在蓝盒右侧");
  await submit("revise-form");
  await fill("#review-actor","浏览器操作员");
  await fill("#review-reason","已确认事实和对照");
  await submit("review-form");
  await click("#publish");
  await has("#download");
  assert.equal(await evaluate("document.querySelector('#issues [aria-current] small').textContent"),"已交付");
  const urlPath=await evaluate("document.querySelector('#download').getAttribute('href')");
  const zip=await fetch(url+urlPath.slice(1));
  assert.equal(zip.status,200);
  assert.match(zip.headers.get("content-disposition"),/attachment/);
  await writeFile(path.join(directory,"browser-delivery.zip"),Buffer.from(await zip.arrayBuffer()));
  const sha=createHash("sha256").update(await readFile(path.join(directory,"suite.json"))).digest("hex");
  for(const [key,value] of Object.entries({intervention:"合成提示词复测",baseline_config:"base",
    candidate_config:"candidate",suite_sha256:sha}))await fill("#"+key,value);
  await submit("evaluate-form");
  await has(".pending-eval");
  const run=await evaluate("[...document.querySelectorAll('code')].map(x=>x.textContent).find(x=>x.startsWith('运行 ID：')).split('：')[1]");
  const offline=execFileSync(python,["-X","utf8","-m","samplecraft.evaluation","--db",db,run,
    path.join(directory,"suite.json"),path.join(directory,"predictions.json")],{encoding:"utf8"});
  assert.equal(JSON.parse(offline).candidate_correct,2);
  await click("#refresh-eval");
  await has(".eval-result");
  assert.match(await evaluate("document.querySelector('.eval-result').textContent"),/基线 1\/2 · 候选 2\/2/);
  await fill("#actor-"+run,"浏览器操作员");
  await fill("#reason-"+run,"合成用例达标");
  await submit("decide-"+run);
  await has(".eval-decision");
  assert.match(await evaluate("document.querySelector('.eval-decision').textContent"),/已采纳/);
  await screenshot("browser-final.png");
  await send("Emulation.setDeviceMetricsOverride",{width:390,height:844,deviceScaleFactor:1,mobile:true});
  await delay(250);
  assert.equal(await evaluate("document.documentElement.scrollWidth <= window.innerWidth"),true);

  await send("Emulation.setDeviceMetricsOverride",{width:1280,height:1050,deviceScaleFactor:1,mobile:false});
  await send("Page.navigate",{url});
  await click("#open-single-workspace");
  await has("#image-file");
  await click("#return-workspace");
  await has("#new-iteration");
  await fill("#new-iteration input","商品图文一致性 · 批次验证");
  await submit("new-iteration");
  const upload = async (files) => {
    await setFiles("input[name=records]",["batch-records.json"]);
    await setFiles("input[name=images]",files);
    await submit("batch-import");
  };
  await upload(["evidence-1.png","evidence-2.png"]);
  await shows("#import-receipt","缺图 1");
  assert.match(await evaluate("document.querySelector('#import-receipt').textContent"),/导入成功 2/);
  const batchId=await evaluate("location.hash.split('/')[2]");
  const inspect=()=>fetch(url+"api/iterations/"+batchId).then((response)=>response.json());
  assert.deepEqual((await inspect()).pending_imports,["demo-3"]);
  await upload(["evidence-3.png"]);
  await shows("#import-receipt","已存在 2");
  const state=await inspect();
  assert.equal(state.items.length,3);
  assert.deepEqual(state.pending_imports,[]);
  await click("#import-receipt a");
  await has(".case-evidence");
  const diagnosisLocation=await evaluate("location.href");
  await click("#open-single-workspace");
  await has("#image-file");
  await click("#return-workspace");
  await has(".case-evidence");
  assert.equal(await evaluate("location.href"),diagnosisLocation);
  await click(".case-evidence summary");
  await until(()=>evaluate("document.querySelector('.case-evidence img')?.naturalWidth > 0"),"原始静态图");
  await fill("#diagnose-0 select","PRODUCE");
  await fill("#diagnose-0 input","确认模型参照物选错，两条都需要对照");
  await submit("diagnose-0");
  await shows(".card:nth-of-type(2)","补生产");
  await fill("#diagnose-1 select","CORRECT");
  await fill("#diagnose-1 input","模型给出的方向与图片一致，参考答案填反");
  await submit("diagnose-1");
  const correctId=state.items.find((item)=>item.source_key==="demo-3").issue_id;
  await fill("#correct-"+correctId+" [name=corrected_fact]","紫色圆形在蓝色方块左侧。");
  await fill("#correct-"+correctId+" [name=correction_basis]","紫色圆形中心位于蓝色方块中心左侧。");
  await submit("correct-"+correctId);
  await shows(".case-evidence[open]","更正后");
  await screenshot("batch-diagnosis.png");
  await click("a[href$='/plan']");
  for(const [key,value] of Object.entries({objective:"纠正参照物",vary:"交换图形位置",preserve:"保留观看者视角",
    stop_condition:"正反文本只改变空间关系", "coverage-0":"2"})) await fill("#save-plan [name="+key+"]",value);
  await submit("save-plan");
  await fill("#approve-plan input","批次运营");
  await submit("approve-plan");
  await has("#continue-sample");
  await click("a[href$='/delivery']");
  await has("#release-blocked");
  assert.equal(await evaluate("!!document.querySelector('#publish-batch')"),false);
  const blocked=await fetch(url+"api/iterations/"+batchId+"/publish",{
    method:"POST", headers:{"X-SampleCraft":"1","Content-Type":"application/json"},body:"{}",
  });
  assert.equal(blocked.status,400);
  await click("a[href$='/quality']");
  await click("#continue-sample");
  await fill("#caption","蓝色方块在橙色圆形右侧。");
  const sampleLocation=await evaluate("location.href");
  await shows("#return-workspace","返回质检队列");
  await click("#return-workspace");
  await shows("#continue-sample","继续上次样本");
  await send("Page.navigate",{url});
  await click("#resume-iteration");
  await shows("#continue-sample","继续上次样本");
  await click("#continue-sample");
  await has("#sample-form");
  assert.equal(await evaluate("location.href"),sampleLocation);
  assert.equal(await evaluate("document.querySelector('#caption').value"),"蓝色方块在橙色圆形右侧。");
  await fill("#contrast","蓝色方块在橙色圆形旁边。");
  await submit("sample-form");
  await fill("#review-actor","批次运营");
  await fill("#review-reason","只修反例，明确左右方向");
  await fill("#decision","REWORK");
  await click("input[value=contrast]");
  await submit("review-form");
  await fill("#revise-contrast","蓝色方块在橙色圆形左侧。");
  assert.equal(await evaluate("!!document.querySelector('#revise-caption')"),false);
  await submit("revise-form");
  await fill("#review-actor","批次运营");
  await fill("#review-reason","正反关系和图中证据均已确认");
  await submit("review-form");
  await click("#back-to-queue");
  await click("#continue-sample");
  await fill("#caption","蓝色方块在绿色圆形左侧。");
  await fill("#contrast","蓝色方块在绿色圆形右侧。");
  await submit("sample-form");
  await fill("#review-actor","批次运营");
  await fill("#review-reason","已确认对照关系");
  await submit("review-form");
  await click("#back-to-queue");
  await shows(".queue-summary","2 / 2");
  await click("a[href$='/delivery']");
  await shows(".version-members summary","待发布成员预览（2）");
  await click("#publish-batch");
  const batchZip=await evaluate("document.querySelector('#download-batch')?.getAttribute('href')") ||
    await until(()=>evaluate("document.querySelector('#download-batch')?.getAttribute('href')"),"批次下载");
  const artifact=await fetch(url+batchZip.slice(1));
  assert.equal(artifact.status,200);
  await writeFile(path.join(directory,"browser-batch.zip"),Buffer.from(await artifact.arrayBuffer()));
  await fill("#handoff textarea","请模型负责人确认候选配置后安排复测");
  await submit("handoff");
  await shows("#handoff-note","模型负责人");
  assert.equal((await inspect()).label,"等待复测");
  await screenshot("batch-delivered.png");
  await send("Emulation.setDeviceMetricsOverride",{width:390,height:844,deviceScaleFactor:1,mobile:true});
  await delay(250);
  assert.equal(await evaluate("document.documentElement.scrollWidth <= window.innerWidth"),true);

  await send("Emulation.setDeviceMetricsOverride",{width:1280,height:1050,deviceScaleFactor:1,mobile:false});
  await send("Page.navigate",{url});
  await click("#demo");
  await fill("#diagnose-0 select","REFER");
  await fill("#diagnose-0 input","先转给模型负责人");
  await submit("diagnose-0");
  await shows(".card:nth-of-type(2)","转交模型或应用负责人");
  await fill("#diagnose-1 select","CORRECT");
  await fill("#diagnose-1 input","对照原图，需修参考答案");
  await submit("diagnose-1");
  await has("#no-production-explained");
  assert.equal(await evaluate("!!document.querySelector('#continue-to-plan')"),false);
  await click("#adjust-demo-route");
  assert.equal(await evaluate("document.activeElement === document.querySelector('#diagnose-0 select')"),true);
  await fill("#diagnose-0 select","PRODUCE");
  await fill("#diagnose-0 input","经确认，改为生产空间关系对照样本");
  await submit("diagnose-0");
  await click("#continue-to-plan");
  await has("#save-plan");
  await screenshot("demo-recovered-plan.png");
  const team = JSON.parse(process.env.SAMPLECRAFT_TEST_TEAM);
  delete process.env.SAMPLECRAFT_TEST_TEAM;
  const roster = Object.fromEntries(team.roster.map((item)=>[item.role,item]));
  const home = teamUrl+"?project="+team.project;
  const checkedNavigation=new Set();
  let moduleVisits=0;
  const navigationCheck=async(role)=>{
    if (checkedNavigation.has(role)) return;
    const expected={operations:["工作总览","问题分流","生产管理","交付管理","项目数据","项目规范","Agent任务","SampleCraft AI"],
      production:["工作总览","项目规范","Agent任务","SampleCraft AI"],qa:["工作总览","项目规范","Agent任务","SampleCraft AI"],
      model:["工作总览","交付数据","项目规范","Agent任务","SampleCraft AI"]};
    const identity={operations:"数据运营负责人",production:"数据标注专员",qa:"数据质检专员",model:"模型评测人员"};
    await shows("#current-role",identity[role]);
    const links=await evaluate("Array.from(document.querySelectorAll('#team-nav a'),a=>({key:a.dataset.module,label:a.textContent}))");
    assert.deepEqual(links.map(x=>x.label),expected[role]);
    assert(links.every(x=>['ai-space','agent-tasks'].includes(x.key) || x.label.length===4));
    assert(!links.some(x=>x.label.includes("合成演示") || x.label==="项目与管理"));
    assert.equal(await evaluate("document.querySelector('#project-switcher').value"),team.project);
    for (const item of links) {
      await click(`#team-nav [data-module='${item.key}']`);
      await shows("h1",item.key==='ai-space'?'SampleCraft AI':item.label);
      assert.equal(await evaluate("document.querySelector('#team-nav [aria-current=page]').dataset.module"),item.key);
      assert.equal(await evaluate("!!document.querySelector('#batch-notice:not([hidden])')"),false);
      moduleVisits++;
    }
    if (role!=="operations") {
      await evaluate("location.hash='#triage'");
      await shows("h1","无法访问");
    }
    await click("#team-nav [data-module=overview]");
    await shows("h1","工作总览");
    await screenshot("navigation-"+role+".png");
    checkedNavigation.add(role);
  };
  const login = async(role) => {
    if(!await evaluate("!!document.querySelector('#login')"))await evaluate("location.hash='login'");
    await fill("#login [name=username]",roster[role].username);
    await fill("#login [name=password]",roster[role].password);
    await submit("login");
    await shows("#account",roster[role].username);
    await shows("h1","工作总览");
    await navigationCheck(role);
  };
  const logout = async()=>{
    await click("#logout");
    await has("#login [name=username]");
  };
  const teamFetch = (api,data)=>evaluate(`SampleCraftSession.send(${JSON.stringify(api)},${JSON.stringify(data)})`);
  const openTask = async(task)=>{
    const detail=await teamFetch('/api/tasks/'+task.id);
    await click('#team-nav [data-module=overview]');
    await has('.task-scope-menu');await allTaskRecords();
    return until(async()=>{
    const expected = `[data-task-id="${task.id}"]`;
    if (!await evaluate(`!!document.querySelector(${JSON.stringify(expected)})`)) return false;
    await click(expected);
    return true;
    },"open task "+task.id);
  };
  await send("Page.navigate",{url:home});
  await login("operations");
  const standard=await teamFetch('/api/projects/'+team.project+'/standards',{title:'图文空间关系规范',body:'# 图文空间关系规范\n\n## 保持不变\n原图、对象和未被驳回字段。\n\n## 审核\n每个版本完成一审和二审。',source:'本测试原创规范'});
  await teamFetch('/api/documents/'+standard.id+'/standard-publish',{version:1,confirm:true});
  await click("#operations");
  const synthetic=await teamFetch('/api/iteration-demo?project='+team.project,{});
  await send('Page.navigate',{url:teamUrl+'operations?project='+team.project+'#/iteration/'+synthetic.id+'/diagnosis'});
  await has("#diagnose-0");
  const teamBatchId=await evaluate("location.hash.split('/')[2]");
  const teamBatchApi="/api/iterations/"+teamBatchId;
  let teamBatch=await teamFetch(teamBatchApi);
  for (const [index,group] of teamBatch.groups.entries()) {
    const go=group.name===teamBatch.items[0].group_name ? "PRODUCE" : "REFER";
    await fill(`#diagnose-${index} select`,go);
    await fill(`#diagnose-${index} input`,"按原图证据分流");
    const formStatus = await evaluate(`(()=>{const f=document.querySelector('#diagnose-${index}');return [f.checkValidity(),Array.from(new FormData(f))]})()`);
    assert.deepEqual(formStatus,[true,[["decision",go],["reason","按原图证据分流"]]]);
    await submit("diagnose-"+index);
    await until(async()=> {
      const msg=await evaluate("document.querySelector('#batch-notice:not([hidden])')?.textContent");
      if(msg) throw Error(msg);
      return (await teamFetch(teamBatchApi)).groups[index].disposition===go;
    },"队列已分流 / "+index);
  }
  await click("a[href$='/plan']");
  await fill("#save-plan [name=coverage-0]","2");
  await submit("save-plan");
  await has("#approve-plan");
  await submit("approve-plan");
  const issueIds=teamBatch.items.filter((item)=>item.group_name===teamBatch.items[0].group_name).map((item)=>item.issue_id);
  const tasksApi="/api/projects/"+team.project+"/tasks";
  for (const issue of issueIds) {
    const form="assign-"+issue;
    await fill(`#${form} [name=assignee]`,roster.production.id);
    await fill(`#${form} [name=reviewer]`,roster.qa.id);
    await fill(`#${form} [name=notes]`,"核对左右关系及原始图文");
    await submit(form);
    await until(async()=> (await teamFetch(tasksApi)).some(task=>task.issue_id===issue),"派工已保存");
  }
  const sampleTasks=await teamFetch(tasksApi);
  await send("Page.navigate",{url:home});
  await shows("h1","工作总览");
  await click("#team-nav [data-module=assets]");
  await shows("h1","项目数据");
  await until(()=>evaluate("document.querySelectorAll('.catalog-table tbody tr').length===3"),'项目数据3条');
  await click("#team-nav [data-module=standards]");
  await shows("h1","项目规范");
  await shows("#team-view","图文空间关系规范");
  await evaluate("Array.from(document.querySelectorAll('#team-view button')).find(b=>b.textContent==='查阅 V1').click()");
  await shows('.markdown-document','保持不变');
  await evaluate("document.querySelector('dialog[open]').close()");
  await click("#team-nav [data-module=overview]");
  await shows("h1","工作总览");
  const otherProject={id:team.other_project};
  await send("Page.navigate",{url:home});
  await shows("h1","工作总览");
  await until(()=>evaluate("document.querySelector('#project-switcher')?.options.length===2"),"新项目已加载");
  await fill("#project-switcher",otherProject.id);
  await shows("h1","工作总览");
  await until(()=>evaluate("document.querySelector('#project-switcher')?.value==="+JSON.stringify(otherProject.id)),"切换到新项目");
  assert.equal(await evaluate("document.querySelectorAll('.team-queue [data-task-id]').length"),0);
  await click("#team-nav [data-module=assets]");
  await shows("h1","项目数据");
  await shows('.summary-page','暂无匹配');
  await fill("#project-switcher",team.project);
  await shows("h1","工作总览");
  await until(()=>evaluate("document.querySelector('#project-switcher')?.value==="+JSON.stringify(team.project)),"切回原项目");
  await screenshot("team-operations.png");
  await logout();
  await login("production");
  assert.equal(await evaluate("!!document.querySelector('#team-nav [data-module=assets]')"),false);
  assert.equal((await teamFetch(tasksApi)).length,2);
  assert.equal(await evaluate(`fetch('/api/projects/${team.project}/catalog/assets').then(r=>r.status)`),403);
  await click("#team-nav [data-module=overview]");
  await shows("h1","工作总览");
  await openTask(sampleTasks[0]);
  await click(".heading a");
  await shows("h1","工作总览");
  await click("#team-nav [data-module=overview]");
  await shows("h1","工作总览");
  assert.equal(await evaluate(`fetch('${teamBatchApi}').then(r=>r.status)`),403);
  for(const [index, task] of sampleTasks.entries()) {
    await openTask(task);
    await has("#submit-sample");
    await fill("#submit-sample [name=caption]",index===0 ? "方块在圆形的右侧" : "方块在圆形的左侧");
    await fill("#submit-sample [name=contrast]","方块在圆形旁边");
    await submit("submit-sample");
    await shows(".heading","待一审");
    await send("Page.navigate",{url:home});
    await shows("h1","工作总览");
  }
  await logout();
  await login("qa");
  await openTask(sampleTasks[0]);
  await click("#begin-review");
  await fill("#rework-sample [name=scope]","contrast");
  await fill("#rework-sample [name=reason]","反例需改变明确的左右关系");
  await submit("rework-sample");
  await shows(".heading","待返修");
  await logout();
  await send("Emulation.setDeviceMetricsOverride",{width:390,height:844,deviceScaleFactor:1,mobile:true});
  await login("production");
  await openTask(sampleTasks[0]);
  await has("#submit-sample [name=contrast]");
  assert.equal(await evaluate("!!document.querySelector('#submit-sample [name=caption]')"),false);
  assert.equal(await evaluate("document.documentElement.scrollWidth <= window.innerWidth"),true);
  assert.equal(await evaluate("document.querySelector('#team-view').getBoundingClientRect().top < window.innerHeight * .65"),true);
  await screenshot("team-rework-mobile.png");
  await fill("#submit-sample [name=contrast]","方块在圆形左侧");
  await submit("submit-sample");
  await shows(".heading","待一审");
  await logout();
  await send("Emulation.setDeviceMetricsOverride",{width:1280,height:1050,deviceScaleFactor:1,mobile:false});
  await login("qa");
  for (const task of sampleTasks) {
    await openTask(task);
    await click("#begin-review");
    await fill("#approve-sample [name=reason]","已人工对照原图与对照说明");
    await submit("approve-sample");
    await shows(".heading","待二审");
    await fill("#approve-sample [name=reason]","人工二审确认当前版本与一审依据一致");
    await submit("approve-sample");
    await shows(".heading","已完成");
    await send("Page.navigate",{url:home});
    await shows("h1","工作总览");
  }
  await logout();
  await login("operations");
  await send("Page.navigate",{url:teamUrl+"operations?project="+team.project+"#/iteration/"+teamBatchId+"/delivery"});
  await click("#publish-batch");
  await has("#download-batch");
  await fill("#assign-evaluation [name=assignee]",roster.model.id);
  await fill("#assign-evaluation [name=notes]","请用独立合成测试集验证接收流程");
  await submit("assign-evaluation");
  const handoff=await until(async()=> (await teamFetch(tasksApi)).find(task=>task.kind==="evaluation"),"评测任务");
  await send("Page.navigate",{url:home});
  await shows("h1","工作总览");
  await logout();
  await login("model");
  await openTask(handoff);
  await click("#start");
  const exampleSuite=await readFile(path.join(directory,"suite.json"));
  const evaluationSetup={dataset_sha256:createHash("sha256").update(exampleSuite).digest("hex"),experiment_id:"Edge 合成复测",
    intervention:"合成对照",baseline_config:"base",candidate_config:"candidate",model:"test-fixture",
    model_version:"test-v1",prompt_version:"test-prompt-v1"};
  for (const [name, value] of Object.entries(evaluationSetup)) await fill(`#create-evaluation [name=${name}]`,value);
  await submit("create-evaluation");
  const reviewRun=await until(async()=> (await teamFetch("/api/tasks/"+handoff.id)).evaluations[0],"已登记评价");
  execFileSync(python,["-B","-X","utf8","-m","samplecraft.batch_results","--db",teamDb,
    "--id",reviewRun.id,"--suite",path.join(directory,"suite.json"),"--predictions",path.join(directory,"batch-predictions.json"),
    "--reference","Edge isolated fixture","--out",path.join(directory,"team-report.json")],{windowsHide:true});
  await setFiles(`#import-${reviewRun.id} input[type=file]`,["team-report.json"]);
  await submit("import-"+reviewRun.id);
  await fill(`#review-${reviewRun.id} [name=notes]`,"复核两条合成输入及冻结版本");
  await submit("review-"+reviewRun.id);
  await fill(`#decide-${reviewRun.id} [name=reason]`,"合成结果仅用于测试");
  await submit("decide-"+reviewRun.id);
  await shows("#team-view","决定 DECLINE");
  await shows(".heading","已完成");
  await screenshot("team-evaluation.png");
  await send("Page.navigate",{url:reviewUrl});
  await shows("#position","1/2");
  await until(()=>evaluate("document.querySelector('#photo').naturalWidth===64"),"实际加载候选图片");
  await fill("[name=reviewer]","Edge 测试审核员");
  await fill("[name=question]","图中的对象位置是否清楚？");
  await evaluate("document.querySelector('[name=question]').dispatchEvent(new Event('input',{bubbles:true}))");
  await click("#next");
  await shows("#position","2/2");
  await click("#previous");
  await shows("#position","1/2");
  assert.equal(await evaluate("document.querySelector('[name=question]').value"),"图中的对象位置是否清楚？");
  assert.equal(await evaluate("document.querySelector('[name=approve_input]').checked"),false);
  await click("[name=human_confirmed_failure]");
  await click("#save");
  await shows("#status","仅实际采集");
  const custodyStatus=await evaluate("fetch('/case/SC-9203',{headers:{'X-Review-Token':location.hash.slice(1)}}).then(r=>r.status)");
  assert.equal(custodyStatus,404);
  await screenshot("candidate-review.png");
  const experience=JSON.parse(process.env.SAMPLECRAFT_TEST_EXPERIENCE);
  delete process.env.SAMPLECRAFT_TEST_EXPERIENCE;
  const experiencePeople=Object.fromEntries(experience.roster.map(row=>[row.role,row]));
  const experienceHome=experienceUrl+'?project='+experience.record.project_id;
  const experienceLogin=async(role)=>{
    await send('Page.navigate',{url:experienceHome});
    await until(()=>evaluate("!!document.querySelector('.cover-page') || !!document.querySelector('#login')"),'体验入口');
    if(!await evaluate("!!document.querySelector('#login')"))await evaluate("location.hash='login'");
    await fill('#login [name=username]',experiencePeople[role].username);
    await fill('#login [name=password]',experiencePeople[role].password);
    await submit('login'); await shows('h1','工作总览');
  };
  await experienceLogin('operations');
  assert.equal(await evaluate("!!document.querySelector('#team-nav [data-module=members]')"),false);
  assert.equal(await evaluate("!!document.querySelector('#team-nav [data-module=manage]')"),false);
  await click('#team-nav [data-module=assets]'); await shows('h1','项目数据');
  await until(()=>evaluate("document.querySelectorAll('.catalog-table tbody tr').length===10"),'项目数据第一页10条');
  const experienceAssets=(await teamFetch('/api/projects/'+experience.record.project_id+'/catalog/assets')).total;
  assert.equal(experienceAssets,20);
  const firstAsset=await evaluate("document.querySelector('.catalog-table tbody tr').textContent");
  await click('.summary-page .list-pagination button:last-child');
  await until(()=>evaluate("document.querySelector('.summary-page .list-pagination').textContent.includes('2 / 2')"),'项目数据第二页');
  assert.notEqual(await evaluate("document.querySelector('.catalog-table tbody tr').textContent"),firstAsset);
  await click('.catalog-table tbody td:last-child a');
  await shows('#team-view','版本历史');await has('.version-compare-controls');
  await screenshot('sample-version-history.png');
  await click('#team-nav [data-module=delivery]');await shows('h1','交付管理');
  await until(()=>evaluate("document.querySelectorAll('.catalog-table tbody tr').length===3"),'3个发布交付');
  await click('.catalog-table tbody a');await shows('h1','交付清单');
  await has('.release-members tbody tr');await shows('.release-meta','交付编号');
  await screenshot('release-members.png');
  await click('#team-nav [data-module=assets]');await shows('h1','项目数据');
  await screenshot('experience-operations.png'); await logout();
  await experienceLogin('production');
  await has('.queue-choice[data-home-queue=returned]');
  await click('.queue-choice[data-home-queue=returned]');
  assert.equal(await evaluate("document.querySelector('.queue-choice[aria-pressed=true]').dataset.homeQueue"),'returned');
  assert.equal(await evaluate("document.querySelectorAll('.unified-role-home .list-toolbar[hidden]').length"),0);
  assert.equal(await evaluate("document.querySelectorAll('.unified-role-home .list-toolbar:not([hidden])').length"),1);
  await screenshot('home-action-cards.png');
  assert.equal(await evaluate("!!document.querySelector('#team-nav [data-module=annotation]')"),false);await shows('h1','工作总览');
  assert.equal(await evaluate("document.querySelector('.unified-task-cards [aria-pressed=true]').dataset.status"),'returned');
  await has('.data-table tbody [data-task-id]');
  assert.equal(await evaluate("document.querySelectorAll('.unified-task-cards button').length"),3);
  await allTaskRecords();
  assert.equal(await evaluate("document.querySelectorAll('.data-table tbody tr[data-row-id]').length"),10);
  await click('.unified-task-cards [data-status=todo]');
  assert.equal(await evaluate("document.querySelector('.unified-task-cards [aria-pressed=true]').dataset.status"),'todo');
  await allTaskRecords();
  await fill('#task-list-search','IMPOSSIBLE_TASK_NEGATIVE_CONTROL');
  await shows('.list-empty','没有匹配');
  assert.equal(await evaluate("document.querySelectorAll('.data-table tbody [data-task-id]').length"),0);
  await fill('#task-list-search','');
  const reworkTask=Object.entries(experience.record.tasks).find(([key,state])=>state==='REWORK')[0];
  await click('.unified-task-cards [data-status=returned]');
  await fill('#task-list-search',reworkTask);
  assert.equal(await evaluate("document.querySelectorAll('.data-table tbody [data-task-id]').length"),1);
  const beforePreview=await teamFetch('/api/tasks/'+reworkTask);
  await click(`[data-preview-id='${reworkTask}']`);
  await shows('.preview-content','本次返工要求');
  await until(()=>evaluate("document.querySelector('.preview-image')?.naturalWidth>0"),'preview image loads');
  assert.equal(await evaluate("document.querySelectorAll('.task-preview form, .task-preview textarea').length"),0);
  const afterPreview=await teamFetch('/api/tasks/'+reworkTask);
  assert.equal(afterPreview.state,beforePreview.state);assert.equal(afterPreview.history.length,beforePreview.history.length);
  await screenshot('task-list-preview.png');
  await click(`[data-task-id='${reworkTask}']`);await has('#submit-sample');
  assert.equal(await evaluate('location.hash'),'#task/'+reworkTask);
  await click('.heading a'); await shows('h1','工作总览');
  assert.equal(await evaluate("document.querySelector('#task-list-search').value"),reworkTask);
  assert.equal(await evaluate("document.querySelector('.unified-task-cards [aria-pressed=true]').dataset.status"),'returned');
  await has('.preview-close'); await click('.preview-close');
  assert.equal(await evaluate("document.querySelector('.task-preview').hidden"),true);
  await fill('#task-list-search','');await allTaskRecords();
  await click('.list-pagination button:last-child');
  assert.equal(await evaluate("document.querySelectorAll('.data-table tbody tr[data-row-id]').length"),5);
  await fill('.list-pagination select','20');
  assert.equal(await evaluate("document.querySelectorAll('.data-table tbody tr[data-row-id]').length"),15);
  await send('Emulation.setDeviceMetricsOverride',{width:390,height:844,deviceScaleFactor:1,mobile:true});
  assert.equal(await evaluate("document.documentElement.scrollWidth <= window.innerWidth"),true);
  await screenshot('task-list-mobile.png');
  await send('Emulation.setDeviceMetricsOverride',{width:1600,height:1050,deviceScaleFactor:1,mobile:false});
  await click('.unified-task-cards [data-status=returned]');
  await click(`[data-preview-id='${reworkTask}']`);await shows('.preview-content','本次返工要求');
  assert.equal(await evaluate("document.querySelector('.task-preview').getBoundingClientRect().left >= document.querySelector('.data-panel').getBoundingClientRect().right"),true);
  assert.equal(await evaluate("document.querySelector('.preview-footer').getBoundingClientRect().bottom <= window.innerHeight"),true);
  await screenshot('task-list-wide.png');await click('.preview-close');
  await allTaskRecords();
  await send('Emulation.setDeviceMetricsOverride',{width:1280,height:1050,deviceScaleFactor:1,mobile:false});
  const revisedTask=Object.entries(experience.record.tasks).find(([key,state])=>state==='RESUBMITTED')[0];
  await click(`[data-task-id='${revisedTask}']`);await has('.version-table tbody tr');
  assert.equal(await evaluate("document.querySelectorAll('.version-table tbody tr').length"),2);
  await click('#compare-selected-versions');await shows('.version-diff','保持不变');
  assert.equal(await evaluate("document.querySelectorAll('.diff-table tbody tr').length"),4);
  await evaluate("document.querySelector('.version-compare-controls').scrollIntoView({block:'center'})");
  await screenshot('sample-version-diff.png');
  await click('.heading a');await shows('h1','工作总览');
  const editableTask=Object.entries(experience.record.tasks).find(([key,state])=>state==='IN_PROGRESS')[0];
  await click(`[data-task-id='${editableTask}']`); await has('#submit-sample');
  await fill('#submit-sample [name=caption]','PRIVATE_EDGE_DRAFT'); await click('#save-private-draft');
  await shows('#batch-notice','私人草稿已保存');
  await click('#account-menu summary'); await click("#account a[href$='#profile']"); await shows('h1','个人资料');
  await fill('#personal-profile [name=nickname]','测试标注昵称');
  await setFiles('#personal-profile [name=avatar]',['source.png']); await submit('personal-profile');
  await shows('#account','测试标注昵称');
  await until(()=>evaluate("document.querySelector('#account img')?.naturalWidth>0"),'头像实际加载');
  await logout(); await experienceLogin('production'); await shows('#account','测试标注昵称');
  await screenshot('account-profile.png'); await logout();
  await experienceLogin('qa');
  await click('#team-nav [data-module=overview]'); await shows('h1','工作总览');
  assert((await evaluate("document.querySelectorAll('[data-task-id]').length"))>0);
  await click('.unified-task-cards [data-status=recheck]');
  assert.equal(await evaluate(`!!document.querySelector('[data-task-id="${revisedTask}"]')`),false);
  await click('.unified-task-cards [data-status=todo]');
  assert.equal(await evaluate(`!!document.querySelector('[data-task-id="${revisedTask}"]')`),true);
  await screenshot('experience-qa.png'); await logout();
  await experienceLogin('model');
  await click('#team-nav [data-module=overview]'); await shows('h1','工作总览');
  await click('.unified-task-cards [data-status=done]');
  assert.equal(await evaluate("document.querySelectorAll('.data-table tbody tr[data-row-id]').length"),1);
  await screenshot('experience-model.png'); await logout();
  await experienceLogin('project_admin');
  assert.equal(await evaluate("!!document.querySelector('#team-nav [data-module=accounts]')"),false);
  await click('#team-nav [data-module=members]'); await shows('h1','成员权限');
  assert.equal(await evaluate("document.querySelector('#team-nav [data-module=members]').getBoundingClientRect().bottom < window.innerHeight"),true);
  assert.equal(await evaluate("document.querySelector('#account').getBoundingClientRect().bottom <= window.innerHeight"),true);
  assert.equal(await evaluate(`fetch('/api/projects/${experience.record.project_id}/tasks').then(r=>r.status)`),403);
  await screenshot('project-admin.png'); await logout();
  await experienceLogin('platform_admin');
  assert.equal(await evaluate("!!document.querySelector('#team-nav [data-module=members]')"),false);
  await click('#team-nav [data-module=accounts]'); await shows('h1','平台账号');
  await screenshot('platform-admin.png'); await logout();
  assert.deepEqual(errors,[]);
  console.log(JSON.stringify({status:"PASS", browser:"Edge", uploaded:1, reworked:1, released:1,
    offlineCompared:2, adopted:1, viewportChecks:[1280,390], batch:{imported:3, missingRetried:1,
      diagnosed:2, corrected:1, reworked:1, blockedEarlyRelease:true,draftResumed:true,
      releasedMembers:2,handoff:"等待复测",viewportChecks:[1280,390],
      recovery:{allGroupsRoutedWithoutProduction:true,changedDispositionReachedPlan:true,
        singleWorkspaceReturn:["home","diagnosis","quality"]}},
    navigation:{roleIdentities:checkedNavigation.size,moduleVisits,scopedAssets:2,operationsAssets:3,
      projectSwitchIsolated:true,taskReturn:true,forbiddenModulesDenied:3},
    collaboration:{roleAccounts:4,assignedSamples:2,scopedRework:1,directPermissionDenied:true,
      evaluatedCases:2,decision:"DECLINE",viewportChecks:[1280,390]},
    candidateReview:{devVisible:2,holdoutDenied:1,draftPersisted:true,noAutoConfirm:true,unrunConfirmationDenied:true},
    experience:{accounts:6,assets:experienceAssets,nonEmptyWorkflowStates:true,modelReportVisible:true,projectManagerDataDenied:true},
    accountCenter:{nicknamePersisted:true,avatarLoaded:true,privateDraftSaved:true,platformAdminSeparated:true},
    taskLists:{authorizedTasks:15,firstPage:10,secondPage:5,filtered:1,emptyNegativeControl:true,
      previewReadOnly:true,previewImageLoaded:true,returnPreservesFilters:true,wideSplitView:true,mobileNoPageOverflow:true},
    roleWorkflow:{clickableHome:true,unifiedFullTaskHome:true,productionTabs:3,qaRecheckSeparated:true,
      assetPagination:[10,10],releaseRecords:3,versionRows:2,comparedFields:4,removedDuplicateMenus:true}}));
} finally {
  if (ws) ws.close();
  browser.kill();
}
