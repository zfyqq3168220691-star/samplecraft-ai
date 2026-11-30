"use strict";
const token = location.hash.slice(1);
const get = (selector) => document.querySelector(selector);
const status = get("#status");
const form = get("#review");
const image = get("#photo");
let queue, index=0, modified=false, busy=false, imageUrl;
const checks = new Set(["approve_input","original_run_checked","image_rights_checked","transforms_checked","near_duplicates_checked","human_confirmed_failure"]);
const before = {question:"中性问题",pre_reference:"运行前参考答案",pre_reference_source:"参考答案来源",label_kind:"参考标签类别",approve_input:"我已看过原图与来源，批准此问题运行"};
const after = {accepted_fact:"认可事实",fact_basis:"图中证据或无法判断的理由",reference_status:"参考答案核实状态",disposition:"分流",
  root_cause:"人工判断的根因或未知",reason:"分流理由",action:"必要后续动作",criteria:"生产验收条件，每行一条",severity:"风险程度",
  family:"人工确认的图片家族 ID",family_finding:"家族判断依据",original_run_checked:"已核对原请求、真实原始响应和版本",image_rights_checked:"已核查具体图片许可",
  transforms_checked:"已核对裁剪、镜像及其他变换",near_duplicates_checked:"已人工核查近重复",human_confirmed_failure:"我确认这是一条可归档的真实模型失败"};
const options = {label_kind:{human_pending:"待人工判断",verified_categorical:"已有可信离散标签"},reference_status:{unverified:"未核实",verified:"已核实"},
  disposition:{"":"请选择",PRODUCE:"补生产",CORRECT:"修参考答案",WAIT:"待补证",REFER:"转交"},severity:{"":"请评定",low:"低",moderate:"中",high:"高"}};

function fields(labels, target) {
  for (const [key, caption] of Object.entries(labels)) {
    const label=document.createElement("label");
    const input=document.createElement(options[key] ? "select" : checks.has(key) ? "input" : "textarea");
    input.name=key;
    if (checks.has(key)) input.type="checkbox";
    if (options[key]) for (const [value,title] of Object.entries(options[key])) input.add(new Option(title,value));
    else if (!checks.has(key)) input.rows=2;
    label.append(checks.has(key) ? input : caption, checks.has(key) ? caption : input);
    get(target).append(label);
  }
}
fields(before,"#pre");fields(after,"#post");

async function call(path, body) {
  const response=await fetch(path,{method:body===undefined?"GET":"POST",headers:{"X-Review-Token":token,"Content-Type":"application/json"},
    body:body===undefined?undefined:JSON.stringify(body)});
  if (!response.ok) throw Error((await response.json()).error);
  return response;
}
function show(value) { status.textContent=value; }
async function load() {
  const key=queue.ids[index];
  const [response,photo]=await Promise.all([call("/case/"+key),call("/image/"+key)]);
  const {candidate,draft,frozen,outcome}=await response.json();
  if (imageUrl) URL.revokeObjectURL(imageUrl);
  imageUrl=URL.createObjectURL(await photo.blob());
  image.src=imageUrl;
  const items={"候选草稿":candidate.question_draft,"任务范围":candidate.scope,"来源":candidate.source_url,"原始文件与署名":candidate.attribution,
    "许可及依据":candidate.license+" · "+candidate.license_evidence,"外部传输":candidate.external_permission||"未获本项目外传授权",
    "图片 SHA-256":candidate.image_sha256,"近重复提醒":candidate.near_duplicate_hints.join(", ")||"暂无自动提示，仍需人工核查",
    "原始模型回答":outcome?.answer||"尚无回答","原始运行引用":outcome?.run_reference||"尚未运行","候选筛选":outcome?.screening||outcome?.status||"待人工"};
  get("#details").replaceChildren(...Object.entries(items).flatMap(([key,value])=>{
    const dt=document.createElement("dt"),dd=document.createElement("dd");dt.textContent=key;dd.textContent=value;return [dt,dd];
  }));
  get("#missing").textContent=[!draft.question&&"缺人工确认的问题",!draft.pre_reference_source&&"缺可核验的标签来源，可保留待核实",
    outcome?.record_kind!=="ACTUAL"&&"缺真实 Target Model 回答",!draft.fact_basis&&"缺人工图像事实依据"].filter(Boolean).join("；");
  get("#read-run").hidden=!outcome?.run_reference;
  get("#run-detail").hidden=true;
  get("#run-detail").textContent="";
  for (const name of ["reviewer",...Object.keys(before),...Object.keys(after)]) {
    const input=form.elements.namedItem(name);
    if (checks.has(name)) input.checked=draft[name]===true;
    else input.value=draft[name] ?? Object.keys(options[name]||{})[0] ?? "";
    input.disabled=Object.hasOwn(before,name) && frozen;
  }
  modified=false;
  get("#position").textContent=`${queue.split} · ${index+1}/${queue.ids.length} · ${key}`;
  get("#previous").disabled=index===0;
  get("#next").disabled=index===queue.ids.length-1;
  get("#workspace").hidden=false;
}
async function save() {
  const data=Object.fromEntries(["reviewer",...Object.keys(before),...Object.keys(after)].map((key)=>{
    const input=form.elements.namedItem(key);return [key,checks.has(key)?input.checked:input.value];
  }));
  await call("/case/"+queue.ids[index],data);
  modified=false;
  show(data.human_confirmed_failure?"已保存人工确认":"已保存待审核草稿");
}
async function perform(action) {
  if(busy)return;
  busy=true;
  try {await action();} catch(error) {show(error.message);} finally {busy=false;}
}
form.addEventListener("input",()=>{ modified=true; });
form.addEventListener("submit",(event)=>{event.preventDefault();perform(save);});
get("#previous").onclick=()=>perform(async()=>{if(modified)await save();index--;await load();});
get("#next").onclick=()=>perform(async()=>{if(modified)await save();index++;await load();});
get("#read-run").onclick=()=>perform(async()=>{
  get("#run-detail").textContent=JSON.stringify(await (await call("/run/"+queue.ids[index])).json(),null,2);
  get("#run-detail").hidden=false;
});
perform(async()=>{queue=await (await call("/queue")).json();if(queue.ids.length) await load();else show("当前集合没有候选。请先划分图片。");});
