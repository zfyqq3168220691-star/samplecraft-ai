/* Public product introduction and existing-account login. No business data fetches. */
window.SampleCraftEntrance=(()=>{
 let stopMotion=()=>{};
 const flows=[
  {title:'制定规范',owner:'数据运营负责人',text:'先统一可见事实、描述方式与验收要求，让制作和审核使用同一份依据。',modules:['项目规范','版本管理'],agent:'Agent检索绑定版本的规范，为判断提供出处。'},
  {title:'建立批次',owner:'数据运营负责人',text:'整理原图与资料，明确生产要求和工作范围，再分派到对应岗位。',modules:['生产管理','项目数据'],agent:'已有模型问题可以先调查分流；普通图片也能直接进入标注生产。'},
  {title:'标注制作',owner:'数据标注专员',text:'查看原图与规范，完成正确描述、对照描述和证据说明，保存草稿后确认提交。',modules:['标注任务','项目规范'],agent:'Agent提供预标注或定向返修建议，由标注员确认后保存。'},
  {title:'审核返修',owner:'数据质检专员 / 数据标注专员',text:'逐项核对事实与规范，依次完成一审和二审；驳回后按指定范围返修，再重新审核。',modules:['质检任务','标注任务'],agent:'Agent可以处理获准的一审，证据不明确时交给质检员；二审由人工完成。'},
  {title:'冻结交付',owner:'数据运营负责人',text:'检查制作、审核与参考修订是否齐套，冻结交付版本并导出资料包。',modules:['交付管理','项目数据'],agent:'交付核验可辅助检查齐套情况，最终交付仍由负责人确认。'}
 ];
 const people=[
  {name:'数据运营负责人',short:'运营',line:'组织生产，跟进每一次交付。',modules:['项目规范','问题分流','生产管理','交付管理','项目数据'],detail:'从规范与生产范围开始，协调标注和审核，处理证据缺口，完成批次验收。'},
  {name:'数据标注专员',short:'标注',line:'围绕原图与规范，专注制作。',modules:['标注任务','项目规范','Agent任务'],detail:'接收任务、保存标注草稿、确认提交；根据驳回意见返修，保留不应改变的内容。'},
  {name:'数据质检专员',short:'质检',line:'核对事实，给出清楚的审核意见。',modules:['质检任务','项目规范','Agent任务'],detail:'按规范完成一审和二审，明确指出问题与返修范围，处理Agent提交的疑点。'},
  {name:'模型评测人员',short:'评测',line:'按需参与，用实际对照检验效果。',modules:['评测任务','交付数据','Agent任务'],detail:'核对获派的冻结交付，登记评价资料；真实模型效果需要独立对照与评价依据。'}
 ];
 function node(tag,attrs={},...children){return el(tag,attrs,...children);}
 function action(text,fn,kind=''){const b=node('button',{type:'button',class:kind},text);b.onclick=fn;return b;}
 function goLogin(){location.hash='login';}
 function brand(){return node('a',{href:'#welcome',class:'identity entrance-brand'},node('span',{class:'mark','aria-hidden':'true'},'S'),'SampleCraft ',node('span',{class:'ai'},'AI'));}
 function prepare(kind,session){
  stopMotion();
  SampleCraftTour.dispose();
  document.querySelectorAll('dialog[open]').forEach(dialog=>dialog.close());
  document.body.classList.add('entrance-mode');document.body.dataset.entrance=kind;document.querySelector('main').classList.remove('chat-view');
  account.replaceChildren();nav.replaceChildren();document.querySelector('#project-context')?.remove();document.querySelector('#workspace-context')?.remove();notice.hidden=true;
  const header=document.querySelector('.masthead'),menu=node('nav',{class:'entrance-nav','aria-label':'产品导航'}),controls=node('div',{class:'entrance-controls'},SampleCraftTheme.control());
  header.replaceChildren(brand(),menu,controls,account);
  if(kind==='welcome'){
   for(const [id,title] of [['cover-workflow','工作流程'],['cover-agent','产品特点']])menu.append(action(title,()=>jump(id)));
   controls.append(action('进入工作台',()=>session?enter():goLogin(),'entrance-header-cta'));
  }else controls.append(action('返回产品介绍',()=>{location.hash='welcome';},'entrance-back'));
  return controls;
 }
 function enter(){history.replaceState(null,'',location.pathname+location.search+'#overview');render().catch(failure);}
 function jump(id){const target=document.getElementById(id);if(target){target.scrollIntoView({block:'start',behavior:'auto'});target.focus({preventScroll:true});}}
 function leave(){
  stopMotion();
  SampleCraftTour.dispose();
  document.body.classList.remove('entrance-mode');delete document.body.dataset.entrance;
  const header=document.querySelector('.masthead');header.replaceChildren(brand(),account);header.querySelector('.identity').href='/';notice.hidden=true;
 }
 function footer(){return node('footer',{class:'entrance-footer'},node('span',{},'SampleCraft AI'),node('span',{},'让标注有依据，让交付可追溯。'));}
 function preview(){
  const app=node('div',{id:'cover-tour'});SampleCraftTour.mount(app);
  const show=()=>{
   const d=node('dialog',{class:'product-preview-dialog guide-modal','aria-label':'交互导览'}),close=action('关闭',()=>d.close()),large=node('div');const controller=SampleCraftTour.mount(large,{scope:'hero'});d.append(node('header',{},node('strong',{},'SampleCraft · 交互导览'),close),large);
   d.onclose=()=>{controller.destroy();d.remove();};document.body.append(d);d.showModal();close.focus();
  };
  return node('div',{class:'cover-live-preview'},node('figure',{class:'cover-product cover-reveal'},node('figcaption',{},node('div',{class:'cover-window-mark','aria-hidden':'true'},node('i'),node('i'),node('i')),node('span',{},'可以直接操作'),action('放大体验',show)),app,node('div',{class:'preview-caption'},node('span',{},'规范 · 标注 · 审核 · 交付'),node('span',{},'进度随操作保留'))));
 }
 function welcome(session){
  prepare('welcome',session);const page=node('div',{class:'cover-page'}),primary=()=>session?enter():goLogin();
  const image=preview();
  page.append(node('section',{class:'cover-hero'},node('div',{class:'cover-intro cover-reveal'},node('div',{class:'cover-eyebrow'},node('span',{'aria-hidden':'true'}),'图文数据协作工作台'),
   node('h1',{class:'cover-title'},'让图文数据，',node('span',{},'有序流向交付。')),
   node('p',{class:'cover-lead'},'在同一个工作空间中，衔接规范、标注、审核与返修。Agent协助调查和处理疑点，关键决定由对应岗位确认。'),
   node('div',{class:'cover-actions'},action('进入工作台',primary,'primary'),action('了解工作流程 ↓',()=>jump('cover-workflow'),'cover-secondary')),
   node('p',{class:'cover-audience'},'为数据运营、标注与质检团队而设计')),image));
  const workflow=node('section',{id:'cover-workflow',class:'cover-section cover-reveal',tabindex:-1}),steps=node('div',{class:'cover-flow',role:'group','aria-label':'工作流程环节'}),detail=node('div',{class:'cover-flow-detail'}),flowApp=node('div',{id:'workflow-tour',class:'cover-interactive'}),flowGuide=SampleCraftTour.mount(flowApp,{scope:'workflow',navigation:false,rolePicker:false});
  function flow(index,move=true){[...steps.children].forEach((b,i)=>b.setAttribute('aria-pressed',String(i===index)));const item=flows[index];detail.replaceChildren(node('div',{},node('span',{class:'cover-detail-label'},item.owner),node('h3',{},item.title),node('p',{},item.text)),node('div',{class:'cover-detail-agent'},node('span',{class:'cover-detail-label'},'Agent如何参与'),node('p',{},item.agent),node('div',{class:'module-chips'},...item.modules.map(m=>node('span',{},m)))));if(move)flowGuide.stage(index);}
  flows.forEach((item,i)=>steps.append(action('',()=>flow(i),'flow-step')));[...steps.children].forEach((b,i)=>{b.append(node('span',{class:'flow-number'},String(i+1).padStart(2,'0')),node('strong',{},flows[i].title));});
  workflow.append(sectionHeading('从规范开始，到固定版本交付。','选择工作环节，直接体验对应岗位的处理界面。'),steps,detail,flowApp,node('p',{class:'cover-branch'},'审核驳回后按意见返修，重新进入一审；模型效果复测按需发起。'));flow(0);page.append(workflow);
  page.append(node('section',{id:'cover-agent',class:'cover-section',tabindex:-1},sectionHeading('从岗位协同，到有依据的质量交付。','让工作接得上，让问题查得清，让每次修改有据可循。'),node('div',{class:'cover-agent-cards'},
   feature('01','跨岗位协同','规范、派工、标注、质检与交付在同一工作链路中接续，责任与下一步清晰可见。'),feature('02','多模态Agent调查执行','关联图片、绑定规范与处理记录自主调查，在授权范围内执行，疑难事项交由人工确认。'),feature('03','定向返修与质量闭环','根据问题限定修改范围，保留版本与审核依据，核对齐套后冻结交付。'))));
  page.append(node('section',{class:'cover-end'},node('div',{},node('h2',{},'下一步，进入你的工作空间。'),node('p',{},'查看待办、继续任务，把每次协作落到具体工作。')),action('进入工作台 →',primary,'primary')),footer());view.replaceChildren(page);animate(page);
 }
 function animate(page){
  const media=matchMedia('(prefers-reduced-motion: reduce)'),targets=[...page.querySelectorAll('.cover-reveal')];let observer,timer;
  const reveal=e=>{e.classList.remove('is-pending');e.inert=false;};
  const all=()=>{targets.forEach(reveal);observer?.disconnect();clearTimeout(timer);};
  if(!media.matches){targets.forEach(e=>{e.classList.add('is-pending');e.inert=true;});if('IntersectionObserver' in window){observer=new IntersectionObserver(entries=>{for(const e of entries)if(e.isIntersecting){reveal(e.target);observer.unobserve(e.target);}},{threshold:.06});targets.forEach(e=>observer.observe(e));timer=setTimeout(()=>targets.filter(e=>e.closest('.cover-hero')).forEach(reveal),1500);}else all();}
  const change=()=>{if(media.matches)all();};media.addEventListener('change',change);stopMotion=()=>{all();media.removeEventListener('change',change);};
 }
 function sectionHeading(title,copy){return node('div',{class:'cover-section-heading'},node('h2',{},title),node('p',{},copy));}
 function feature(number,title,copy){return node('article',{class:'cover-feature'},node('span',{class:'feature-number'},number),node('h3',{},title),node('p',{},copy));}
 function eye(){const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');for(const [k,v]of Object.entries({viewBox:'0 0 24 24',width:18,height:18,fill:'none',stroke:'currentColor','stroke-width':'1.6','aria-hidden':'true'}))svg.setAttribute(k,v);const p=document.createElementNS(svg.namespaceURI,'path');p.setAttribute('d','M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12Z M15 12a3 3 0 1 1-6 0a3 3 0 0 1 6 0');svg.append(p);return svg;}
 function login(){
  prepare('login',null);const original=location.hash,target=original&&!['#login','#welcome'].includes(original)?original:'#overview';
  const accountInput=node('input',{id:'login-username',name:'username',type:'text',autocomplete:'username',autocapitalize:'none',spellcheck:'false',placeholder:'请输入账号',required:''});
  const password=node('input',{id:'login-password',name:'password',type:'password',autocomplete:'current-password',placeholder:'请输入密码',required:''});
  const toggle=action('',()=>{const show=password.type==='password';password.type=show?'text':'password';toggle.setAttribute('aria-pressed',String(show));toggle.setAttribute('aria-label',show?'隐藏密码':'显示密码');toggle.title=show?'隐藏密码':'显示密码';});toggle.className='password-toggle';toggle.title='显示密码';toggle.setAttribute('aria-label','显示密码');toggle.setAttribute('aria-pressed','false');toggle.append(eye());
  const feedback=node('p',{id:'login-feedback',class:'login-feedback',role:'alert',hidden:''}),caps=node('p',{class:'login-caps',role:'status',hidden:''},'大写锁定已开启'),submit=node('button',{type:'submit',class:'primary login-submit'},'登录工作台');
  const form=node('form',{id:'login',class:'login-form',autocomplete:'on'},node('label',{for:accountInput.id},'账号'),accountInput,node('label',{for:password.id},'密码'),node('div',{class:'password-field'},password,toggle),caps,feedback,submit);
  let busy=false;password.onkeydown=password.onkeyup=e=>{caps.hidden=!e.getModifierState?.('CapsLock');};
  form.onsubmit=async e=>{e.preventDefault();if(busy||!form.reportValidity())return;busy=true;submit.disabled=true;submit.textContent='正在登录…';form.setAttribute('aria-busy','true');feedback.hidden=true;accountInput.removeAttribute('aria-invalid');password.removeAttribute('aria-invalid');
   try{await request('/api/login',{username:accountInput.value.trim(),password:password.value});password.value='';history.replaceState(null,'',location.pathname+location.search+target);await render();}
   catch(error){const invalid=(error.message||'').includes('用户名或密码错误');feedback.textContent=invalid?'账号或密码不正确，请检查后重试。':/[\u4e00-\u9fff]/.test(error.message||'')?error.message:'暂时无法连接服务，请稍后重试。';feedback.hidden=false;if(invalid){accountInput.setAttribute('aria-invalid','true');password.setAttribute('aria-invalid','true');accountInput.setAttribute('aria-describedby','login-feedback');password.setAttribute('aria-describedby','login-feedback');password.value='';password.focus();}}
   finally{busy=false;submit.disabled=false;submit.textContent='登录工作台';form.removeAttribute('aria-busy');}
  };
  const story=node('section',{class:'login-story'},node('div',{class:'cover-eyebrow'},node('span',{'aria-hidden':'true'}),'SampleCraft AI'),node('h1',{},'每个岗位，',node('span',{},'都有清晰的下一步。')),node('p',{class:'login-story-copy'},'从规范到交付，让图文数据生产有序衔接。'),node('div',{class:'login-story-steps'},
   loginBenefit('01','跨岗位协同','串联运营、标注、质检与评测，明确负责人和下一步。'),loginBenefit('02','多模态Agent调查执行','联查图片、规范与处理记录，授权内执行，疑难事项交由人工确认。'),loginBenefit('03','定向返修与质量闭环','限定修改范围，关联版本、审核与交付，保留每次修改的依据。')),node('div',{class:'login-roles'},...people.map(p=>node('span',{},p.short))));
  const panel=node('section',{class:'login-panel'},node('div',{class:'login-panel-inner'},node('span',{class:'login-welcome'},'欢迎回来'),node('h2',{},'登录工作台'),node('p',{class:'login-intro'},'使用已分配的账号，进入你的工作空间。'),form,node('p',{class:'login-help'},'没有账号或忘记密码？请联系项目管理员。')));
  view.replaceChildren(node('div',{class:'login-page'},node('div',{class:'login-layout'},story,panel),footer()));
 }
 function loginBenefit(n,title,text){return node('div',{class:'login-benefit'},node('span',{},n),node('div',{},node('strong',{},title),node('p',{},text)));}
 return {welcome,login,leave};
})();
