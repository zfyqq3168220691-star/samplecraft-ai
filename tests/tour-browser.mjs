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




  const checks={},publicApi=[];await send('Network.enable');ws.addEventListener('message',({data})=>{const m=JSON.parse(data);if(m.method==='Network.requestWillBeSent'&&m.params.request.url.includes('/api/'))publicApi.push(new URL(m.params.request.url).pathname);});
  const T='#cover-tour',W='#workflow-tour';
  const navText=t=>clickText(t,T+' .tour-nav');
  const pickRole=async r=>fill(T+' [aria-label="岗位视角"]',r);
  const openRecord=async(id,scope=T)=>click(scope+' .tour-record-name[data-record="'+id+'"]');
  async function noOverflow(){const x=await evaluate('({width:innerWidth,page:document.documentElement.scrollWidth})');assert(x.page<=x.width+1,JSON.stringify(x));}
  await send('Page.navigate',{url});await has(T+' .tour-table');await delay(850);
  assert.equal(await evaluate("document.querySelectorAll('#cover-roles,#role-tour').length"),0);assert.equal(await evaluate("document.querySelector('.entrance-nav').textContent.includes('岗位分工')"),false);checks.duplicateRoleSectionRemoved=true;
  assert.equal(await evaluate(`document.querySelector('${T} h4').textContent`),'工作总览');assert.equal(await evaluate(`document.querySelector('${T}').textContent.includes('今天的工作')`),false);
  assert.deepEqual(await evaluate(`Array.from(document.querySelectorAll('${T} .tour-metric>span'),e=>e.textContent)`),['待核问题','生产跟进','交付验收']);checks.operationsMatchesRealOverview=true;
  await click(T+' [data-bucket=planning]');assert.equal(await evaluate(`document.querySelector('${T}').dataset.mode`),'overview');assert.equal(await evaluate(`document.querySelector('${T}').dataset.role`),'operations');await has(T+' tr[data-record="SC-102"]');checks.cardsFilterOwnQueueOnly=true;
  await openRecord('SC-102');await shows(T,'确认计划并派发');await clickText('确认计划并派发',T);await shows(T,'已派发标注任务');assert.equal(await evaluate(`document.querySelector('${T}').dataset.role`),'operations');checks.planningWithoutRoleSwitch=true;
  const roleCards={production:['待处理','待返修','已提交'],qa:['待一审','待二审','已完成'],model:['待评测','已完成']};
  for(const[role,labels]of Object.entries(roleCards)){await pickRole(role);assert.equal(await evaluate(`document.querySelector('${T}').dataset.mode`),'overview');await shows(T,'工作总览');assert.deepEqual(await evaluate(`Array.from(document.querySelectorAll('${T} .tour-metric>span'),e=>e.textContent)`),labels);const counts=await evaluate(`Array.from(document.querySelectorAll('${T} .tour-metric strong'),e=>Number(e.textContent))`);assert(counts.every(n=>n>0));assert.equal(await evaluate(`Array.from(document.querySelectorAll('${T} .tour-nav button')).some(b=>b.textContent==='工作总览')`),true);}
  checks.allRolesHaveOwnHomeAndPopulatedQueues=true;
  await pickRole('production');await navText('工作总览');await click(T+' [data-bucket=returned]');await openRecord('SC-104');assert.equal(await evaluate(`document.querySelector('${T} [aria-label="正确描述"]').readOnly`),true);assert.equal(await evaluate(`document.querySelector('${T} [aria-label="对照描述"]').readOnly`),false);
  await click(T+' .tour-back');await clickText('生成返修建议',T);await click('.tour-action-dialog [data-case="SC-104"]');await clickText('生成建议','.tour-action-dialog');await clickText('保存建议为草稿','.tour-action-dialog');await shows('.tour-action-dialog','已保存草稿');await clickText('关闭','.tour-action-dialog');await openRecord('SC-104');await clickText('提交标注',T);await clickText('确认提交，进入待一审',T);await shows(T,'当前版本已提交');assert.equal(await evaluate(`document.querySelector('${T}').dataset.role`),'production');checks.annotatorReworkAndSubmitStayInRole=true;
  await pickRole('qa');await navText('工作总览');await has(T+' tr[data-record="SC-104"]');await openRecord('SC-104');await clickText('通过一审',T);await shows(T,'二审复核');await clickText('确认二审完成',T);await shows(T,'审核记录');checks.crossRoleStateHandoffAndTwoReviews=true;
  await navText('工作总览');await clickText('Agent批量一审',T);await click('.tour-action-dialog [data-case="SC-105"]');await clickText('调查并处理一审','.tour-action-dialog');await shows('.tour-action-dialog','已驳回返修');await clickText('关闭','.tour-action-dialog');checks.qaPresetBatchReview=true;
  await pickRole('operations');await navText('工作总览');await click(T+' [data-bucket=delivery]');await openRecord('SC-107');await clickText('确认验收并冻结',T);await shows(T,'下载交付清单');
  await send('Browser.setDownloadBehavior',{behavior:'allow',downloadPath:directory});await clickText('下载交付清单',T);const delivery=await until(async()=>JSON.parse(await readFile(path.join(directory,'samplecraft-guide-SC-107.json'),'utf8')),'guide delivery');assert.equal(delivery.kind,'guided_example');assert.equal(delivery.real_model_run,'NOT_RUN');assert.equal(delivery.case_id,'SC-107');checks.readyDeliveryAndHonestDownload=true;
  await pickRole('model');await navText('工作总览');await openRecord('SC-108');await clickText('确认资料齐套并登记',T);await shows(T,'资料齐套，已登记');assert.equal(await evaluate(`document.querySelector('${T}').textContent.includes('通过一审')`),false);checks.evaluatorUsesFrozenMaterialsOnly=true;
  await pickRole('production');await navText('工作总览');await click(T+' [data-bucket=returned]');await has(T+' tr[data-record="SC-105"]');checks.qaRejectionAppearsForAnnotator=true;
  const oldOrigin=await evaluate('performance.timeOrigin');await send('Page.reload');await until(()=>evaluate('performance.timeOrigin>'+oldOrigin),'new document loaded');await has(T);assert.equal(await evaluate(`document.querySelector('${T}').dataset.role`),'production');await has(T+' tr[data-record="SC-105"]');checks.refreshKeepsRoleAndQueue=true;
  for(let n=1;n<=5;n++){await click('.cover-flow button:nth-child('+n+')');const text=await evaluate(`document.querySelector('${W} .tour-body').textContent`);assert(!/暂无|尚未建立|等待冻结|前往生产管理/.test(text),text);assert(text.length>60);if(n===2)await shows(W,'生产跟进');if(n===3)await has(W+' textarea');if(n===4)await shows(W,'审核记录');if(n===5)await shows(W,'下载交付清单');}checks.fiveStagesNeverRequireEarlierDemoSteps=true;
  await clickText('放大体验','.cover-product figcaption');await has('.guide-modal .tour-table');await shows('.guide-modal','待返修');await clickText('关闭','.guide-modal');checks.enlargedViewKeepsCurrentRole=true;
  await pickRole('operations');await navText('工作总览');await click(T+' [data-bucket=planning]');await until(()=>evaluate("getComputedStyle(document.querySelector('.cover-intro')).opacity==='1' && getComputedStyle(document.querySelector('.cover-product')).opacity==='1'"),'visible desktop cover');await screenshot('role-cover-default.png');
  await fill('#style-switcher','linear');await delay(180);await screenshot('role-cover-linear.png');await noOverflow();
  await send('Emulation.setDeviceMetricsOverride',{width:375,height:812,deviceScaleFactor:1,mobile:true});await noOverflow();await screenshot('role-mobile-linear.png');await fill('#style-switcher','default');await noOverflow();await screenshot('role-mobile-default.png');checks.bothThemesAndMobileLayout=true;
  await send('Emulation.setEmulatedMedia',{features:[{name:'prefers-reduced-motion',value:'reduce'}]});assert.equal(await evaluate("getComputedStyle(document.querySelector('.cover-live-preview')).animationName"),'none');checks.motionPreferencePreserved=true;
  assert.deepEqual([...new Set(publicApi)],['/api/session']);checks.publicHasNoBusinessOrModelCalls=true;
  await clickText('重新体验',T);await clickText('确认重置',T);assert.equal(await evaluate("JSON.parse(sessionStorage.getItem('samplecraft-guide-v3')).records.length"),24);checks.resetRestoresPopulatedExamples=true;
  await send('Emulation.setDeviceMetricsOverride',{width:1280,height:1050,deviceScaleFactor:1,mobile:false});await clickText('进入工作台','.entrance-controls');await has('#login');await fill('#login [name=username]',fixture.people.production.username);await fill('#login [name=password]',fixture.people.production.password);await submit('login');await has('#team-nav [data-module=overview]');await has('.unified-role-home');checks.realLoginUnaffected=true;
  assert.deepEqual(errors,[]);const result={status:'PASS',checks,checkCount:Object.keys(checks).length,realModelRequests:0,mockRequests:0};await writeFile(path.join(directory,'smoke-report.json'),JSON.stringify(result,null,2));console.log(JSON.stringify(result));
}finally{if(ws)ws.close();browser.kill();}
