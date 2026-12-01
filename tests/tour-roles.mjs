import assert from 'node:assert/strict';
import vm from 'node:vm';
import {readFileSync} from 'node:fs';
const ctx={window:{}};vm.runInNewContext(readFileSync('samplecraft/static/release-catalog.js','utf8'),ctx);vm.runInNewContext(readFileSync('samplecraft/static/tour-state.js','utf8'),ctx);const M=ctx.window.SampleCraftTourModel;
let w=M.workspace();assert.equal(w.records.length,24);assert.equal(new Set(w.records.map(r=>r.state.source.sha256)).size,24);
for(const role of Object.keys(M.roles)){assert.equal(M.menus[role][0],'overview');for(const[k]of M.groups[role])assert(M.items(w,role,k).length>0,role+'/'+k+' must have an initial task');}
assert.throws(()=>M.applyRecord(w,'SC-101','qa',{type:'DECIDE',disposition:'PRODUCE',reason:'越权'}));
assert.throws(()=>M.applyRecord(w,'SC-103','operations',{type:'SUBMIT'}));
assert.throws(()=>M.applyRecord(w,'SC-105','qa',{type:'SECOND_PASS'}));
assert.throws(()=>M.applyRecord(w,'SC-103','operations',{type:'DELIVER'}));
const beforeTriage=M.items(w,'operations','triage').length;w=M.applyRecord(w,'SC-101','operations',{type:'DECIDE',disposition:'PRODUCE',reason:'预置图中轮廓与待核描述不一致'});assert.equal(M.items(w,'operations','triage').length,beforeTriage-1);assert(M.items(w,'operations','planning').some(r=>r.id==='SC-101'));
w=M.applyRecord(w,'SC-102','operations',{type:'BATCH'});assert(M.items(w,'production','todo').some(r=>r.id==='SC-102'));
assert.throws(()=>M.applyRecord(w,'SC-104','production',{type:'EDIT',field:'caption',value:'不应改变'}));
w=M.applyRecord(w,'SC-104','production',{type:'REPAIR'});w=M.applyRecord(w,'SC-104','production',{type:'SUBMIT'});assert(M.items(w,'qa','todo').some(r=>r.id==='SC-104'));w=M.applyRecord(w,'SC-104','qa',{type:'FIRST_PASS'});w=M.applyRecord(w,'SC-104','qa',{type:'SECOND_PASS'});w=M.applyRecord(w,'SC-104','operations',{type:'DELIVER'});assert(M.items(w,'model','todo').some(r=>r.id==='SC-104'));w=M.applyRecord(w,'SC-104','model',{type:'CHECK_DELIVERY'});assert(M.items(w,'model','done').some(r=>r.id==='SC-104'));
assert.equal(JSON.stringify(M.restoreWorkspace(JSON.stringify(w))),JSON.stringify(w));assert.equal(M.restoreWorkspace('{broken').records.length,24);assert.equal(M.restoreWorkspace(JSON.stringify(M.initial())).schema,3);
assert(M.workspace().records.every(r=>r.state.history.every(e=>e.preset===true)));assert.equal(M.exportDelivery(w.records.find(r=>r.id==='SC-108').state).real_model_run,'NOT_RUN');
console.log('PASS: 24 distinct licensed photographs, all role queues populated, role guards, handoffs, protected rework, two reviews, freeze, restoration and preset provenance.');
