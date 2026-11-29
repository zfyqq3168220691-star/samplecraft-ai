import assert from "node:assert/strict";
import {createHash} from "node:crypto";
import {mkdir, readFile, writeFile} from "node:fs/promises";
import {spawn, execFileSync} from "node:child_process";
import path from "node:path";

const [url, directory, python, db, edgePath] = process.argv.slice(2);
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
  assert.deepEqual(errors,[]);
  console.log(JSON.stringify({status:"PASS", browser:"Edge", uploaded:1, reworked:1, released:1,
    offlineCompared:2, adopted:1, viewportChecks:[1280,390], batch:{imported:3, missingRetried:1,
      diagnosed:2, corrected:1, reworked:1, blockedEarlyRelease:true,draftResumed:true,
      releasedMembers:2,handoff:"等待复测",viewportChecks:[1280,390],
      recovery:{allGroupsRoutedWithoutProduction:true,changedDispositionReachedPlan:true,
        singleWorkspaceReturn:["home","diagnosis","quality"]}}}));
} finally {
  if (ws) ws.close();
  browser.kill();
}
