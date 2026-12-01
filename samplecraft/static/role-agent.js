/* Task-bound agents: no browser credentials, no fake model responses. */
window.SampleCraftAgent=(()=>{
  const names={read_context:'核对任务与驳回记录',read_guideline:'查阅绑定规范',search_guidelines:'检索规范依据',list_images:'查找关联图片',inspect_images:'比较图片与文本',inspect_region:'放大核查原图区域',propose_draft:'准备返修建议',first_review:'执行一审',route_problem:'核实问题去向',request_human:'等待人工判断',finish:'完成调查'};
  const states={RUNNING:'调查中',WAITING_HUMAN:'需要你决定',AWAITING_ADOPTION:'返修建议待确认',DONE:'已完成调查',ADOPTED:'已保存本人草稿',FAILED_OR_UNKNOWN:'调查未完成',CANCELLED:'已取消',INTERRUPTED_UNKNOWN:'执行已中断'};
  function panel(project,resource,changed){
    const root=document.createElement('section');root.className='role-agent-panel';
    const node=(tag,text,cls)=>{const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n;};
    const title=node('div',undefined,'agent-panel-title');title.append(node('strong','岗位 Agent'),node('span','调查资料 · 提出行动 · 遇到疑点交给你'));
    const input=node('textarea');input.rows=2;input.placeholder=resource.role==='production'?'结合驳回意见、规范与关联图片调查，只提出必要的返修建议。':resource.role==='qa'?'按规范检查图文事实与对照，证据清楚时完成一审，有疑点交给我。':resource.role==='operations'?'调查图片、参考答案与规范，确认问题去向；事实不明时交给我。':'调查本次交付和已有评价记录，给出有依据的复核建议。';input.value=input.placeholder;input.setAttribute('aria-label','Agent 工作目标');
    input.value='';
    const controls=node('div',undefined,'agent-controls'),output=node('div',undefined,'agent-output');
    const delegate=node('input');delegate.type='checkbox';delegate.checked=false;
    const label=node('label',undefined,'agent-delegation');label.append(delegate,document.createTextNode(resource.role==='qa'?'本次允许 Agent 执行一审（不含二审）':'本次允许 Agent 执行证据门禁内的分流'));
    if(!['qa','operations'].includes(resource.role))label.hidden=true;
    const start=node('button','开始调查','primary');start.type='button';start.disabled=true;
    const connection=node('span','正在检查连接…','agent-connection');controls.append(start,connection);
    root.append(title,input,label,controls,output);
    if(resource.role==='operations' && resource.resource_type==='issue'){
      const confirmReference=document.createElement('button');confirmReference.type='button';confirmReference.className='agent-reference-confirm';confirmReference.textContent='确认已核实参考事实';
      confirmReference.onclick=async()=>{if(!confirm('请先核对原图、参考事实及依据。确认已由你本人核实？这不会生成实验金标准。'))return;
        try{await SampleCraftSession.send('/api/agents/confirm-reference',{issue_id:resource.resource_id,confirm:true});confirmReference.textContent='参考事实已由你核实';confirmReference.disabled=true;}catch(e){output.textContent=e.message;}};
      root.insertBefore(confirmReference,controls);
    }
    let runId=null,timer=null;
    const request=(path,data)=>SampleCraftSession.send(path,data);
    const key=['role-agent',project.id,resource.role,resource.resource_id].join(':');
    const fail=e=>{output.replaceChildren(node('p',e.message,'agent-error'));start.disabled=false;};
    function button(text,action,primary=false){const b=node('button',text,primary?'primary':'');b.type='button';b.onclick=async()=>{b.disabled=true;try{await action();}catch(e){fail(e);b.disabled=false;}};return b;}
    async function poll(){
      if(!root.isConnected)return;
      const run=await request('/api/agents/'+runId);output.replaceChildren(node('strong',states[run.state]||run.state));
      if(run.replay_only){output.replaceChildren(node('strong','流程回放'),node('p','预置轨迹，未调用模型。请在关联业务记录中继续处理。'),...run.events.filter(e=>e.kind==='showcase_replay').map(e=>node('p',e.detail.text)));return;}
      const steps=run.events.filter(e=>['decision','tool_result','human_response','failed'].includes(e.kind));
      const details=node('details');details.append(node('summary','调查记录 · '+run.calls+' 次模型请求'));
      for(const e of steps){const d=e.detail;details.append(node('p',e.kind==='decision'?(names[d.tool]||d.tool)+'：'+(d.reason||''):e.kind==='human_response'?'你的补充：'+d.response:d.error?'未执行：'+d.error:d.tool==='inspect_images'?(d.observations||[]).join('；'):d.executed?'已执行 · '+(d.decision||''):d.human_confirmation_required?'已转人工确认':d.tool==='read_guideline'?'已读取适用规范':d.tool==='read_context'?'已读取任务记录':d.done?d.summary:'已取得调查资料'));}output.append(details);
      const result=run.result||{};
      if(result.summary)output.append(node('p',result.summary));
      for(const item of result.unresolved||[])output.append(node('p','未解决：'+item));
      for(const item of result.next_actions||[])output.append(node('p','下一步：'+item));
      if(result.error)output.append(node('p',result.error,'agent-error'));
      if(result.evidence_summary?.length){const evidence=node('details');evidence.append(node('summary','查看逐条图像依据'));
        for(const fact of result.evidence_summary){const item=node('p',fact.text+' · '+fact.basis);const a=node('a',' 查看原图');a.href='/api/issues/'+fact.issue_id+'/image';a.target='_blank';a.rel='noopener';item.append(a);evidence.append(item);}output.append(evidence);}
      for(const item of result.limitations||[])output.append(node('p','证据限制：'+item));
      if(run.state==='AWAITING_ADOPTION'){
        output.append(node('p',result.reason));
        for(const item of result.diff||[]){const diff=node('div',undefined,'agent-diff');diff.append(node('strong',({caption:'正向描述',contrast:'对照描述',fact:'认可事实',evidence:'事实依据'})[item.field]||item.field),node('del',item.before||'空'),node('ins',item.after));output.append(diff);}
        output.append(button('确认并保存为本人草稿',async()=>{await request('/api/agents/'+runId+'/adopt',{confirm:true});await poll();changed?.();},true));
      }
      if(run.state==='WAITING_HUMAN'){
        output.append(node('p',result.question));
        if(result.proposal)output.append(node('p','建议：'+(result.proposal.decision||'')+' · '+(result.proposal.reason||'')));
        const answer=node('textarea');answer.rows=2;answer.placeholder='填写你的判断或补充信息';answer.setAttribute('aria-label','人工补充意见');output.append(answer,
          button('补充后继续调查',async()=>{await request('/api/agents/'+runId+'/resume',{response:answer.value,delegate:delegate.checked});await poll();},true));
      }
      if(['RUNNING','WAITING_HUMAN','AWAITING_ADOPTION','INTERRUPTED_UNKNOWN'].includes(run.state))output.append(button('结束本次调查',async()=>{await request('/api/agents/'+runId+'/cancel',{});await poll();}));
      start.disabled=run.state==='RUNNING';
      clearTimeout(timer);if(run.state==='RUNNING')timer=setTimeout(()=>poll().catch(fail),1200);
    }
    start.onclick=async()=>{start.disabled=true;try{const result=await request('/api/agents/start',{...resource,goal:input.value,delegate:delegate.checked});runId=result.id;sessionStorage.setItem(key,runId);await poll();}catch(e){fail(e);}};
    request('/api/agents/status').then(s=>{start.disabled=!s.enabled;connection.textContent=s.enabled?'已连接 · 本轮剩余 '+(s.max_calls-s.calls)+' 次请求':s.message||'本轮调用额度已用完';
      runId=sessionStorage.getItem(key);if(runId)poll().catch(fail);}).catch(fail);
    return root;
  }
  return {panel};
})();
