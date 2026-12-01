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




  const checks={},modelEndpoints=[];
  await send('Network.enable');ws.addEventListener('message',({data})=>{const m=JSON.parse(data);if(m.method==='Network.requestWillBeSent'&&/\/api\/(agents\/start|agent-batches\/start|assistant\/)/.test(m.params.request.url))modelEndpoints.push(m.params.request.url);});
  const groups={production:['todo','returned','submitted'],qa:['todo','recheck','done'],model:['todo','done']};
  const modes={production:'annotation',qa:'qa-tasks',model:'evaluation'};
  const go=async(hash,extra='')=>{await send('Page.navigate',{url:url+'?project='+fixture.project+extra+'#'+hash});if(hash.startsWith('task/')){await has('.heading a[href*=overview]');return;}await has('.unified-role-home');await until(()=>evaluate(`document.querySelector('.unified-role-home')?.dataset.workMode===${JSON.stringify(modes[currentRole])}`),'role workspace');};
  let currentRole;
  const active=()=>evaluate("document.querySelector('.unified-task-cards [aria-pressed=true]')?.dataset.status");
  const count=()=>evaluate("Number(document.querySelector('.list-total').textContent.match(/[0-9]+/)[0])");
  for(const role of ['production','qa','model']){
    currentRole=role;await login(role);await has('.unified-role-home');
    const nav=await evaluate("Array.from(document.querySelectorAll('#team-nav a'),a=>a.dataset.module)");
    assert(!nav.some(k=>['annotation','qa-tasks','evaluation'].includes(k)));assert(nav.includes('overview')&&nav.includes('standards')&&nav.includes('agent-tasks'));if(role==='model')assert(nav.includes('deliveries'));
    assert.deepEqual(await evaluate("Array.from(document.querySelectorAll('.unified-task-cards button'),b=>b.dataset.status)"),groups[role]);
    assert.equal(await evaluate("document.querySelectorAll('.status-tabs').length"),0);
    await has('#task-list-search');await has('#task-list-batch');await has('.list-pagination');
    assert((await evaluate("Array.from(document.querySelectorAll('.unified-task-cards strong'),s=>Number(s.textContent))")).every(n=>n>0));
    if(role==='production'){await shows('.module-top-actions','导入标注结果');await shows('.module-top-actions','导出');}
    if(role==='qa')await shows('.module-top-actions','导出');
    for(const bucket of groups[role]){
      await click('.unified-task-cards [data-status='+bucket+']');
      assert.equal(await active(),bucket);
      const buttons=await evaluate("document.querySelector('.unified-agent-actions').textContent");
      assert.equal(buttons.includes('Agent任务'),false);
      const wanted=role==='production'?(bucket==='todo'?'Agent辅助标注':bucket==='returned'?'生成返修建议':''):role==='qa'?(bucket==='todo'?'Agent批量一审':''):(bucket==='todo'?'Agent交付核验':'');
      assert.equal(buttons,wanted);assert(await count()>0);
    }
    await click('.unified-task-cards [data-status=todo]');
    const batchValue=await evaluate("document.querySelector('.data-table tbody tr').querySelector('[data-task-id]').getAttribute('href')");
    const taskId=batchValue.split('#task/')[1];
    await click('.data-table [data-task-id]');await until(()=>evaluate("!!document.querySelector('.heading a[href*=overview]')"),'detail back');
    assert.equal(await evaluate("new URLSearchParams(location.search).get('from')"),'overview');
    await click('.heading a[href*=overview]');await has('.unified-role-home');assert.equal(await active(),'todo');
    await go(modes[role]);assert.equal(await evaluate('location.hash'),'#overview');
    assert.equal(await evaluate("new URLSearchParams(location.search).get('work')"),modes[role]);
    const oldQueue=role==='production'?'returned':role==='qa'?'recheck':'done';
    await go(modes[role],'&queue='+oldQueue);assert.equal(await active(),oldQueue);
    await go('task/'+taskId,'&from='+modes[role]);assert.equal(await evaluate("new URLSearchParams(location.search).get('from')"),'overview');
    await click('.heading a[href*=overview]');await has('.unified-role-home');assert.equal(await active(),oldQueue);
    checks[role+'UnifiedNavigationContextualActionsAndLegacyLinks']=true;
    if(role==='production'){
      await click('.unified-task-cards [data-status=returned]');
      const chosen=await evaluate("document.querySelector('#task-list-batch').options[1].value");
      // Pick a batch that actually contains returned work, using a visible row's task record.
      const returnedId=await evaluate("document.querySelector('.data-table [data-task-id]').dataset.taskId");
      const item=await api('/api/tasks/'+returnedId);await fill('#task-list-batch',item.iteration_id);assert(await count()>0);
      await fill('#task-list-search',returnedId.slice(0,8));assert.equal(await count(),1);
      await click('.unified-agent-actions button');await has('.agent-picker .picker-filters select');await until(()=>evaluate("!!document.querySelector('.agent-picker .compact-table')"),'eligible picker rows');
      assert.equal(await evaluate("document.querySelector('.agent-picker [aria-label=\"选择所属批次\"]').value"),item.iteration_id);
      assert.equal(await evaluate("document.querySelector('.agent-picker [type=search]').value"),returnedId.slice(0,8));
      assert.equal(await evaluate("document.querySelectorAll('.agent-picker tbody tr').length"),1);
      await clickText('关闭','.agent-picker');checks.agentPickerInheritsScopeWithoutStarting=true;
      await click('.data-table [data-task-id]');await has('#submit-sample');await click('.heading a[href*=overview]');await has('.unified-role-home');
      assert.equal(await evaluate("document.querySelector('#task-list-search').value"),returnedId.slice(0,8));assert.equal(await evaluate("document.querySelector('#task-list-batch').value"),item.iteration_id);assert.equal(await active(),'returned');
      await fill('#task-list-search','');await fill('#task-list-batch','');await click('.unified-task-cards [data-status=todo]');
      const todoTotal=await count();await click('.task-scope-menu summary');await click('.task-scope-options [data-scope=""]');const total=await count();assert(total>10);await clickText('下一页','.list-pagination');
      const pageIds=await evaluate("Array.from(document.querySelectorAll('.data-table [data-task-id]'),a=>a.dataset.taskId)");
      await click('.data-table [data-task-id]');await has('.task-layout');await click('.heading a[href*=overview]');await has('.unified-role-home');
      assert.deepEqual(await evaluate("Array.from(document.querySelectorAll('.data-table [data-task-id]'),a=>a.dataset.taskId)"),pageIds);
      await fill('.list-pagination select','20');assert.equal(await evaluate("document.querySelectorAll('.data-table tbody tr[data-row-id]').length"),Math.min(20,total));
      await fill('#task-list-sort','title');await click('.record-title');await has('.task-preview:not([hidden])');await click('[aria-label="关闭任务预览"]');assert.equal(await evaluate("document.querySelector('#task-list-sort').value"),'title');
      await send('Page.reload');await has('.unified-role-home');assert.equal(await evaluate("document.querySelector('.list-pagination select').value"),'20');assert.equal(await evaluate("document.querySelector('#task-list-sort').value"),'title');
      await click('.task-scope-menu summary');await click('.task-scope-options [data-scope=""]');assert.equal(await evaluate("document.querySelectorAll('.unified-task-cards [aria-pressed=true]').length"),0);assert(await count()>todoTotal);
      checks.fullSearchBatchSortPaginationAndReturnPersistence=true;
      for(const style of ['default','linear']){
        await fill('#style-switcher',style);await screenshot('unified-production-'+style+'.png');
        await send('Emulation.setDeviceMetricsOverride',{width:390,height:844,deviceScaleFactor:1,mobile:true});
        assert(await evaluate('document.documentElement.scrollWidth<=innerWidth+1'));await screenshot('unified-mobile-'+style+'.png');
        await send('Emulation.setDeviceMetricsOverride',{width:1280,height:1050,deviceScaleFactor:1,mobile:false});
      }checks.bothThemesAnd390px=true;
      await send('Page.navigate',{url:url+'?project='+fixture.project+'#qa-tasks'});await shows('#team-view','无法访问');assert.equal(await evaluate('location.hash'),'#qa-tasks');checks.unauthorizedLegacyRouteStillDenied=true;
    }
    await api('/api/logout',{});
  }
  await login('operations');await has('.queue-choice');for(const module of ['triage','planning','delivery','assets'])assert(await evaluate(`!!document.querySelector('#team-nav [data-module=${module}]')`));assert.equal(await evaluate("document.querySelector('.unified-role-home')!==null"),false);checks.operationsModulesRetained=true;
  await api('/api/logout',{});await send('Page.navigate',{url:url+'#welcome'});await has('.cover-product .tour-app');
  const tour='.cover-product .tour-app';
  for(const role of ['production','qa','model']){
    await fill(tour+' [aria-label="岗位视角"]',role);await has(tour+' .tour-metric');
    const labels=await evaluate(`Array.from(document.querySelectorAll('${tour} .tour-nav button'),b=>b.textContent)`);assert(labels.includes('工作总览'));assert(!labels.some(s=>['标注任务','质检任务','评测任务'].includes(s)));
    await click(tour+' .tour-table tbody button');await has(tour+' .tour-back');await click(tour+' .tour-back');await has(tour+' .tour-metric');assert.equal(await evaluate(`document.querySelector('${tour}').dataset.mode`),'overview');
  }checks.publicTourUsesUnifiedRoleHome=true;
  assert.deepEqual(errors,[]);assert.deepEqual(modelEndpoints,[]);
  const result={status:'PASS',checks,checkCount:Object.keys(checks).length,realModelRequests:0,mockRequests:0};await writeFile(path.join(directory,'unified-overview-report.json'),JSON.stringify(result,null,2));console.log(JSON.stringify(result));
}finally{if(ws)ws.close();browser.kill();}
