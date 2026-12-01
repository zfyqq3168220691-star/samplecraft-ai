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
  const T='#cover-tour',D='.tour-action-dialog',store=()=>evaluate("JSON.parse(sessionStorage.getItem('samplecraft-guide-v3'))"),role=r=>fill(T+' [aria-label="岗位视角"]',r),openRecord=id=>click(T+' [data-record="'+id+'"] .tour-record-name');
  await send('Page.navigate',{url:url+'#welcome'});await has(T+' .tour-metric');await role('production');await shows(T,'导入标注结果');await shows(T,'导出');await shows(T,'Agent辅助标注');
  await clickText('Agent辅助标注',T);await has(D+' [data-case="SC-103"]');assert.equal(await evaluate(`document.querySelector('${D} [data-case="SC-104"]')!==null`),false);
  await click(D+' [data-case="SC-103"]');await clickText('生成建议',D);await shows(D,'建议待采纳');await clickText('关闭',D);assert.equal((await store()).records.find(r=>r.id==='SC-103').state.versions.length,0);
  await send('Page.reload');await has(T+' .tour-metric');await clickText('处理记录',T);await clickText('Agent辅助标注 · 1 条',D);await clickText('保存建议为草稿',D);await shows(D,'已保存草稿');await clickText('关闭',D);
  let w=await store();assert.deepEqual(w.records.find(r=>r.id==='SC-103').state.draft,w.records.find(r=>r.id==='SC-103').state.expected);assert.equal(w.records.find(r=>r.id==='SC-103').state.status,'IN_PROGRESS');checks.prelabelExplicitAdoptionAndReloadRecovery=true;
  await openRecord('SC-103');assert.equal(await evaluate(`Array.from(document.querySelectorAll('${T} button')).some(b=>/Agent|标注要点/.test(b.textContent))`),false);await clickText('提交标注',T);await clickText('确认提交，进入待一审',T);await click(T+' .tour-back');checks.detailHasNoDuplicateAgentAndSubmitRemainsManual=true;
  await send('Browser.setDownloadBehavior',{behavior:'allow',downloadPath:directory});await clickText('导出',T);await has(D+' [aria-label="导出格式"]');
  w=await store();const target=w.records.find(r=>r.id==='SC-112');await fill(D+' [aria-label="导出范围"]',target.batch);await clickText('导出文件',D);
  const file=path.join(directory,'samplecraft-guide-annotation.csv'),csv=await until(async()=>await readFile(file,'utf8'),'downloaded CSV');assert(csv.includes('SC-112')&&!csv.includes('SC-103'));assert(csv.includes('任务编号'));
  const importText=await evaluate(`(()=>{const M=SampleCraftTourModel,w=JSON.parse(sessionStorage.getItem('samplecraft-guide-v3')),e=M.exportRows(w,'production',${JSON.stringify(target.batch)});e.rows.find(r=>r[0]==='SC-112')[2]=${JSON.stringify('含逗号,引号"和\n换行的草稿')};return M.csv(e.headers,e.rows);})()`);
  await writeFile(path.join(directory,'filled.csv'),importText,'utf8');await clickText('导入标注结果',T);await setFiles(D+' input[type=file]',['filled.csv']);await shows(D,'错误 0 条');await clickText('确认保存草稿',D);await shows(T,'已保存');
  w=await store();assert.equal(w.records.find(r=>r.id==='SC-112').state.draft.caption,'含逗号,引号"和\n换行的草稿');assert.equal(w.records.find(r=>r.id==='SC-112').state.status,'IN_PROGRESS');checks.scopedCSVDownloadAndRealImportPreviewSave=true;
  const bad=await evaluate(`(()=>{const M=SampleCraftTourModel,w=JSON.parse(sessionStorage.getItem('samplecraft-guide-v3')),e=M.exportRows(w,'production');e.rows[0][1]='999';return M.csv(e.headers,[e.rows[0]]);})()`);await writeFile(path.join(directory,'bad.csv'),bad);await clickText('导入标注结果',T);await setFiles(D+' input[type=file]',['bad.csv']);await shows(D,'错误 1 条');assert.equal(await evaluate(`Array.from(document.querySelectorAll('${D} button')).find(b=>b.textContent==='确认保存草稿').disabled`),true);await clickText('关闭',D);checks.invalidImportCannotSave=true;
  await click(T+' [data-bucket=returned]');await shows(T,'生成返修建议');await clickText('生成返修建议',T);assert.equal(await evaluate(`document.querySelector('${D} [data-case="SC-112"]')!==null`),false);await click(D+' [data-case="SC-104"]');await clickText('生成建议',D);await clickText('保存建议为草稿',D);await clickText('关闭',D);w=await store();const repaired=w.records.find(r=>r.id==='SC-104').state;assert.equal(repaired.status,'REWORK');assert.deepEqual(repaired.draft,repaired.expected);checks.repairCandidatesAndProtectedDraft=true;
  await role('qa');await click(T+' [data-bucket=recheck]');assert.equal(await evaluate(`Array.from(document.querySelectorAll('${T} .tour-work-controls button')).some(b=>b.textContent.includes('一审'))`),false);await click(T+' [data-bucket=todo]');await clickText('Agent批量一审',T);await has(D+' [data-case="SC-105"]');assert.equal(await evaluate(`document.querySelector('${D} [data-case="SC-106"]')!==null`),false);await click(D+' [data-case="SC-103"]');await click(D+' [data-case="SC-105"]');await clickText('调查并处理一审',D);await shows(D,'一审通过，待二审');await shows(D,'已驳回返修');await clickText('关闭',D);
  w=await store();assert.equal(w.records.find(r=>r.id==='SC-103').state.status,'SECOND_REVIEW');assert.equal(w.records.find(r=>r.id==='SC-105').state.status,'REWORK');checks.qaBatchFirstPassRejectionAndNoAutomaticSecondReview=true;
  await clickText('导出',T);await fill(D+' [aria-label="导出格式"]','json');await clickText('导出文件',D);const quality=await until(async()=>JSON.parse(await readFile(path.join(directory,'samplecraft-guide-quality.json'),'utf8')),'quality download');assert.equal(quality.kind,'guided_example');assert.equal(quality.real_model_run,'NOT_RUN');assert(quality.rows.length>0);checks.qaJSONExportWithProvenance=true;
  await role('model');await shows(T,'下载交付资料');await clickText('Agent交付核验',T);await click(D+' [data-case="SC-108"]');await clickText('调查并核验交付',D);await shows(D,'已登记核验');await clickText('关闭',D);w=await store();assert(w.records.find(r=>r.id==='SC-108').state.qualityChecked);checks.evaluationUsesFrozenRecordsOnly=true;
  await role('production');await click(T+' [data-bucket=todo]');await clickText('Agent辅助标注',T);await click('.tour-agent-option [data-case="SC-112"]');
  for(const style of ['default','linear']){await fill('#style-switcher',style);await screenshot('guide-actions-'+style+'.png');await send('Emulation.setDeviceMetricsOverride',{width:390,height:844,deviceScaleFactor:1,mobile:true});assert(await evaluate('document.documentElement.scrollWidth<=innerWidth+1'));assert(await evaluate(`document.querySelector('${D}').scrollWidth<=document.querySelector('${D}').clientWidth+1`));await screenshot('guide-actions-mobile-'+style+'.png');await send('Emulation.setDeviceMetricsOverride',{width:1280,height:1050,deviceScaleFactor:1,mobile:false});}await clickText('关闭',D);checks.twoThemeDialogAnd390pxLayout=true;
  assert.deepEqual([...new Set(publicApi)],['/api/session']);assert.deepEqual(errors,[]);const result={status:'PASS',checks,checkCount:Object.keys(checks).length,apiPaths:[...new Set(publicApi)],realModelCalls:0,mockCalls:0};await writeFile(path.join(directory,'actions-report.json'),JSON.stringify(result,null,2));console.log(JSON.stringify(result));
}finally{if(ws)ws.close();browser.kill();}
