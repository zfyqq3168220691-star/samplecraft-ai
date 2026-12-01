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
    if (!pending.has(msg.id)) return;
    const cb=pending.get(msg.id); pending.delete(msg.id);
    if(msg.error) cb.reject(Error(msg.error.message)); else cb.resolve(msg.result);
  });
  const send = (method,params={}) => new Promise((resolve,reject)=>{
    const seq=++id; pending.set(seq,{resolve,reject}); ws.send(JSON.stringify({id:seq,method,params})); setTimeout(()=>{if(pending.has(seq)){pending.delete(seq);reject(Error("CDP timeout "+method));}},5000);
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


  const fixture=JSON.parse(await readFile(path.join(directory,'fixture.json'),'utf8'));
  const api=(p,d)=>evaluate(`SampleCraftSession.send(${JSON.stringify(p)},${JSON.stringify(d)})`);
  const clickText=async(text,scope='#team-view')=>until(()=>evaluate(`(()=>{const b=[...document.querySelector(${JSON.stringify(scope)}).querySelectorAll('button')].find(b=>b.textContent.trim()===${JSON.stringify(text)});if(!b)return false;b.click();return true;})()`),'button '+text);
  async function login(role,hash='overview'){
    const nonce=String(Date.now());await send('Page.navigate',{url:url+'?project='+fixture.project+'&qa='+nonce+'#'+hash});
    await until(()=>evaluate(`document.readyState==='complete' && new URLSearchParams(location.search).get('qa')===${JSON.stringify(nonce)} && !!document.querySelector('#login')`),'ready login form');
    await evaluate(`(()=>{const form=document.querySelector('#login');form.querySelector('[name=username]').value=${JSON.stringify(fixture.people[role].username)};form.querySelector('[name=password]').value=${JSON.stringify(fixture.people[role].password)};form.requestSubmit();})()`);await has('#team-nav a');
  }




  const checks={},visited=[],modelEndpoints=[];await send('Network.enable');ws.addEventListener('message',({data})=>{const m=JSON.parse(data);if(m.method==='Network.requestWillBeSent'&&/\/api\/(agents\/start|agent-batches\/start|assistant\/)/.test(m.params.request.url))modelEndpoints.push(m.params.request.url);});
  const pack=JSON.parse(await readFile(path.join(directory,'pack.json'),'utf8'));
  const menuSets={operations:['overview','triage','planning','delivery','assets','standards','agent-tasks'],production:['overview','standards','agent-tasks'],qa:['overview','standards','agent-tasks'],model:['overview','deliveries','standards','agent-tasks']};
  const headings={overview:'工作总览',triage:'问题分流',planning:'生产管理',delivery:'交付管理',assets:'项目数据',standards:'项目规范','agent-tasks':'Agent任务',annotation:'标注任务','qa-tasks':'质检任务',evaluation:'评测任务',deliveries:'交付数据'};
  for(const[role,modules]of Object.entries(menuSets)){
   await login(role);await has('.queue-choice');const counts=await evaluate("Array.from(document.querySelectorAll('.queue-choice strong'),e=>Number(e.textContent))");assert(counts.length>=2&&counts.every(n=>n>0),role+JSON.stringify(counts));
   await screenshot('release-'+role+'-overview.png');
   for(const m of modules){await evaluate('location.hash='+JSON.stringify(m));await until(()=>evaluate(`document.querySelector('#team-view h1')?.textContent===${JSON.stringify(headings[m])}`),'module '+role+'/'+m);await delay(130);assert.equal(await evaluate("document.querySelector('#team-view').textContent.includes('读取失败')"),false);visited.push(role+'/'+m);
    if(m==='agent-tasks'){await until(()=>evaluate("[...document.querySelectorAll('#team-view button')].some(b=>b.textContent==='查看回放')"),'replay rows');await clickText('查看回放');await shows('.agent-result-dialog','流程回放');assert.equal(await evaluate("[...document.querySelectorAll('.agent-result-dialog button')].some(b=>/补充后继续|确认并保存/.test(b.textContent))"),false);await screenshot('release-'+role+'-replay.png');await clickText('关闭','.agent-result-dialog');}
   }
   if(role==='production'){
    const task=pack.batches[3].items[0].task_id;await evaluate('location.hash='+JSON.stringify('task/'+task));await has('#submit-sample [name=contrast]');assert.equal(await evaluate("document.querySelectorAll('#submit-sample textarea').length"),1);await screenshot('release-rework-detail.png');checks.reworkOnlyAllowedFieldEditable=true;
   }
   if(role==='qa'){
    const task=pack.batches[5].items[0].task_id;await evaluate('location.hash='+JSON.stringify('task/'+task));await has('.task-layout');await shows('#team-view','二审');await screenshot('release-second-review.png');checks.twoStageReviewVisible=true;
   }
   if(role==='model'){
    const task=pack.batches[7].evaluation_task;await evaluate('location.hash='+JSON.stringify('task/'+task));await has('.delivery-summary');await shows('#team-view','12');await screenshot('release-frozen-delivery.png');checks.frozenDeliveryAndMetricsVisible=true;
   }
   await api('/api/logout',{});
  }
  checks.fourRoleQueuesPopulated=true;checks.allRoleModuleVisits=visited.length===17;checks.replaysAreReadOnlyForAllRoles=true;
  await send('Page.navigate',{url:url+'#login'});await has('#login');await shows('.login-story','跨岗位协同');await shows('.login-story','多模态Agent调查执行');await shows('.login-story','定向返修与质量闭环');await screenshot('release-login-default.png');await fill('#style-switcher','linear');await screenshot('release-login-linear.png');checks.threePillarsOnLogin=true;
  await send('Emulation.setDeviceMetricsOverride',{width:375,height:812,deviceScaleFactor:1,mobile:true});const mobile=await evaluate('({width:innerWidth,page:document.documentElement.scrollWidth})');assert(mobile.page<=mobile.width+1);checks.mobileLoginNoOverflow=true;
  assert.deepEqual(errors,[]);assert.deepEqual(modelEndpoints,[]);const result={status:'PASS',checks,visited,moduleVisits:visited.length,realModelRequests:0,mockRequests:0};await writeFile(path.join(directory,'release-browser-report.json'),JSON.stringify(result,null,2));console.log(JSON.stringify(result));
}finally{if(ws)ws.close();browser.kill();}
