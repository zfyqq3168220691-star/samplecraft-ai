import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import vm from "node:vm";

const context={window:{}};
vm.runInNewContext(readFileSync("samplecraft/static/workspace-shell.js","utf8"),context);
const shell=context.window.SampleCraftShell;
const keys=roles=>Array.from(shell.entries({id:"test",roles},{admin:false}),row=>row.key);
const common=["overview","assets","standards","versions"];
for (const role of ["operations","production","qa","model"]) {
  const actual=keys([role]);
  assert.equal(new Set(actual).size,actual.length);
  for (const key of common) assert(actual.includes(key));
  for (const [other,entries] of Object.entries(shell.modules)) {
    for (const [key] of entries) assert.equal(actual.includes(key),other===role,`${role}: ${key}`);
  }
  for (const item of shell.entries({roles:[role]},{admin:false})) assert.equal(item.label.length,4,item.label);
}
const combined=keys(["production","qa"]);
assert(combined.includes("annotation") && combined.includes("inspection"));
assert(!combined.includes("triage") && !combined.includes("manage"));
assert.deepEqual(Array.from(shell.entries(null,{admin:true}),x=>x.key),["overview","ai-space","accounts"]);
assert(!keys(['operations']).includes('members'));
assert(Array.from(shell.entries({roles:[],is_manager:true},{admin:false}),x=>x.key).includes('members'));
const classify=(state,grants,blocked=null)=>shell.queueState({state,grants,blocked});
assert.equal(classify("IN_PROGRESS",{execute:true}),"action");
assert.equal(classify("SUBMITTED",{execute:true}),"waiting");
assert.equal(classify("QA_REVIEW",{execute:true}),"waiting");
assert.equal(classify("SUBMITTED",{review:true}),"action");
assert.equal(classify("APPROVED",{review:true}),"action");
assert.equal(classify("REWORK",{execute:true}),"blocked");
assert.equal(classify("REWORK",{review:true}),"waiting");
assert.equal(classify("PENDING",{manage:true}),"waiting");
assert.equal(classify("IN_PROGRESS",{execute:true},"缺证据"),"blocked");
assert.equal(classify("COMPLETED",{execute:true}),"done");
assert.equal(shell.roleNames.production,"数据标注专员");
assert.equal(shell.home({id:"abc"},"assets"),"/?project=abc#assets");
console.log("PASS: 4 role menus, combined roles, 10 queue transitions and navigation URLs");
