window.SampleCraftHelp=(()=>{
 const threads=new Map();let active=null;
 function button(project,scope,label='询问'){
  const b=btn(label);b.className='context-ask-button';b.title='询问 SampleCraft';let error;
  b.onclick=async()=>{
   error?.remove();b.disabled=true;b.textContent='正在打开…';
   try{await open(project,scope);if(b.classList.contains('selection-ask')){b.remove();if(selectionButton===b)selectionButton=null;}}
   catch(e){error=el('div',{class:'context-open-error',role:'alert'},'暂时无法打开问答：'+(e.message||'请稍后重试'));if(b.isConnected)b.after(error);else document.body.append(error);}
   finally{b.disabled=false;b.textContent=label;}
  };return b;
 }
 async function open(project,scope={},question=''){
  active?.close();const session=await request('/api/session'),kind=scope.resource_type||'project',resource=scope.resource_id||project.id;
  const key=[session.user.id,project.id,kind,resource,scope.version||''].join(':'),d=el('dialog',{class:'context-help-panel'}),messages=el('div',{class:'context-help-messages'}),input=el('textarea',{rows:2,placeholder:'有什么不明白的？可以继续追问','aria-label':'询问SampleCraft'}),status=el('span',{role:'status'});
  let thread=scope.thread_id||threads.get(key),busy=false,signature='';active=d;
  const close=btn('收起');close.onclick=()=>d.close();const send=btn('发送');send.className='primary';
  const quote=scope.quote||'';
  d.append(el('header',{},el('div',{},el('strong',{},'询问 SampleCraft'),el('small',{},kind==='run'?'围绕这次调查追问':kind==='document'?'查阅这份规范':'结合当前工作解释')),close),...(quote?[el('blockquote',{},quote)]:[]),messages,
   el('div',{class:'context-help-shortcuts'},...['这是什么意思？','为什么这样判断？','依据哪条规范？','我接下来做什么？'].map(text=>{const b=btn(text);b.onclick=()=>{input.value=text;input.focus();};return b;})),
   el('form',{class:'context-help-composer'},input,el('div',{},status,send)));
  const form=d.querySelector('form');send.type='submit';d.onclose=()=>{d.remove();if(active===d)active=null;};document.body.append(d);
  if(document.querySelector('dialog[open]'))d.showModal();else d.show();
  async function refresh(){if(!d.isConnected||!thread)return;try{const data=await request('/api/context-help/'+thread),s=data.messages.map(m=>m.id+m.state).join('|');busy=data.messages.some(m=>m.state==='RUNNING');send.disabled=busy;status.textContent=busy?'正在查阅相关资料…':'';
   if(s!==signature){signature=s;messages.replaceChildren(...data.messages.map(m=>el('article',{class:'help-message '+m.role},el('strong',{},m.role==='user'?'你':'SampleCraft'),para(m.state==='RUNNING'?'正在核对任务记录与规范…':m.text),...(m.citations||[]).map(c=>{
    const b=btn(c.title);b.className='help-source';b.onclick=()=>{if(c.document_id)SampleCraftWorkbench.openDocument(project,c.document_id,c.version);else if(c.id.startsWith('task:'))location.assign(projectUrl(project,'#task/'+c.id.slice(5)));else if(c.id.startsWith('run:'))SampleCraftBatch.result(project,{title:'关联调查记录',run_id:c.id.slice(4)},null,async()=>{});};return b;
   }))));messages.scrollTop=messages.scrollHeight;if(!busy)window.dispatchEvent(new CustomEvent('samplecraft:help-changed',{detail:{project_id:project.id}}));}
   if(busy)setTimeout(refresh,1300);
  }catch(e){status.textContent='暂时无法读取：'+e.message;busy=false;send.disabled=false;}}
  async function submit(){if(busy||!input.value.trim())return;busy=true;send.disabled=true;status.textContent='正在提交问题…';try{const payload={thread_id:thread,project_id:project.id,resource_type:kind,resource_id:resource,version:scope.version,quote,question:input.value.trim()},result=await request('/api/context-help/ask',payload);thread=result.id;threads.set(key,thread);input.value='';await refresh();}catch(e){status.textContent=e.message;busy=false;send.disabled=false;}}
  form.onsubmit=e=>{e.preventDefault();submit();};input.onkeydown=e=>{if(e.key==='Enter'&&!e.shiftKey){e.preventDefault();submit();}};
  if(thread)await refresh();else messages.append(el('div',{class:'help-empty'},el('h3',{},'哪里不明白，直接问'),para('可以解释反馈、追问依据，或查找适用规范。')));
  if(question){input.value=question;await submit();}else input.focus();return d;
 }
 let selectionButton=null;
 document.addEventListener('mouseup',event=>{if(event.target.closest('.selection-ask'))return;selectionButton?.remove();selectionButton=null;if(event.target.closest('.context-help-panel'))return;const selection=window.getSelection(),text=selection?.toString().trim();if(!text||text.length>2400)return;
  const node=selection.anchorNode?.parentElement,anchor=node?.closest('[data-help-kind]');if(!anchor)return;
  const p={id:anchor.dataset.helpProject},scope={resource_type:anchor.dataset.helpKind,resource_id:anchor.dataset.helpId,version:anchor.dataset.helpVersion?Number(anchor.dataset.helpVersion):undefined,quote:text};
  const b=button(p,scope,'问 SampleCraft');b.classList.add('selection-ask');b.onmousedown=e=>e.preventDefault();b.style.left=Math.min(event.clientX,window.innerWidth-170)+'px';b.style.top=Math.min(event.clientY+10,window.innerHeight-60)+'px';const host=anchor.closest('dialog')||document.body;host.append(b);selectionButton=b;
 });
 new MutationObserver(()=>{if(document.querySelector('#login')&&active)active.close();}).observe(document.body,{childList:true,subtree:true});
 return {button,open};
})();
