"use strict";
window.SampleCraftAssistant=(()=>{
  const selected=new Map();
  async function screen(project,user){
    const W=SampleCraftWorkbench,S=SampleCraftShell,status=await request('/api/assistant/status');
    const root=el('section',{class:'chat-app'}),tabs=el('div',{class:'chat-mode-label'},'独立助手'),sidebar=el('aside',{class:'chat-sidebar'});
    const title=el('span',{class:'chat-thread-title'},'新对话'),threadMenu=el('details',{class:'chat-thread-menu'}),menuItems=el('div',{class:'chat-menu-items'});
    const messages=el('div',{class:'chat-messages','aria-live':'polite'}),empty=el('div',{class:'chat-empty'},el('div',{class:'chat-emblem'},'S'),el('h2',{},'今天想完成什么？'));
    const composer=el('textarea',{rows:'1','aria-label':'输入消息',placeholder:'向 SampleCraft AI 提问'}),fileInput=el('input',{type:'file',accept:'image/png,image/jpeg,image/webp',hidden:'','aria-label':'上传静态图片'});
    const attachments=el('div',{class:'chat-pending-files'});
    const citations=el('details',{class:'chat-citations',hidden:''}),sourceList=el('div',{class:'chat-source-list'}),sourceSummary=el('summary',{},'参考资料');citations.append(sourceSummary,sourceList);
    const notice=el('p',{class:'chat-notice',role:'status',hidden:''});
    const mode='assistant';let conversation=null,pendingFile=null,selectedAttachment=null,previewURL=null,busy=false,opening=0;
    const cacheKey=()=>user.id+':'+(project?.id || 'personal')+':'+mode;
    const iconButton=(name,label,callback)=>{const b=W.control('',callback);b.className='icon-button';b.title=label;b.setAttribute('aria-label',label);b.append(W.icon(name));return b;};
    const historyToggle=iconButton('menu','切换对话列表',()=>{root.classList.toggle('history-collapsed');});
    const attach=iconButton('plus','添加图片',()=>fileInput.click()),send=iconButton('send','发送消息',()=>submit(true));send.classList.add('chat-send');
    const options=el('details',{class:'chat-input-options'});options.append(el('summary',{'aria-label':'更多操作',title:'更多操作'},'⋯'),
      el('div',{class:'chat-menu-items'},W.control('查找规范条款',()=>{options.open=false;return submit(false);})));
    const model=el('span',{class:'chat-model-label'},'SampleCraft AI');model.title=status.enabled?'模型已连接':'模型连接待配置';
    const composerBox=el('div',{class:'chat-composer'},attachments,composer,
      el('div',{class:'chat-composer-bottom'},el('div',{class:'chat-composer-tools'},attach,options),el('div',{class:'chat-send-tools'},model,send)),fileInput);
    const panel=el('section',{class:'chat-panel'},el('div',{class:'chat-scroll'},empty,messages),citations,el('div',{class:'chat-input-wrap'},composerBox,notice));
    threadMenu.append(el('summary',{'aria-label':'对话操作',title:'对话操作'},W.icon('menu')),menuItems);threadMenu.hidden=true;
    root.append(el('header',{class:'chat-header'},el('div',{class:'chat-brand'},historyToggle,el('h1',{},'SampleCraft AI')),tabs,el('div',{class:'chat-heading-actions'},title,threadMenu)),
      el('div',{class:'chat-layout'},sidebar,panel));
    function inform(text){notice.hidden=!text;notice.textContent=text;}
    function resize(){composer.style.height='auto';composer.style.height=Math.max(44,Math.min(composer.scrollHeight,180))+'px';composer.style.overflowY=composer.scrollHeight>180?'auto':'hidden';send.disabled=busy || !composer.value.trim();}
    function showPending(){
      attachments.replaceChildren();if(previewURL){URL.revokeObjectURL(previewURL);previewURL=null;}
      if(pendingFile){previewURL=URL.createObjectURL(pendingFile);attachments.append(el('div',{class:'attachment-chip'},el('img',{src:previewURL,alt:''}),
        el('span',{},pendingFile.name || '粘贴图片'),iconButton('close','移除图片',()=>{pendingFile=null;fileInput.value='';showPending();})));}
      else if(selectedAttachment)attachments.append(el('div',{class:'attachment-chip'},W.icon('file'),el('span',{},'已选图片'),iconButton('close','移除图片',()=>{selectedAttachment=null;showPending();})));
    }
    function pick(file){
      if(!file)return;if(!['image/png','image/jpeg','image/webp'].includes(file.type)){inform('请选择PNG、JPEG或WebP静态图片。');return;}
      if(file.size>4*1024*1024){inform('图片大小不能超过4MB。');return;}
      pendingFile=file;selectedAttachment=null;inform('');showPending();composer.focus();
    }
    fileInput.onchange=()=>pick(fileInput.files[0]);composer.oninput=resize;
    composer.onkeydown=event=>{if(event.key==='Enter' && !event.shiftKey && !event.isComposing){event.preventDefault();if(!send.disabled)send.click();}};
    composer.onpaste=event=>{const image=Array.from(event.clipboardData?.items || []).find(item=>item.type.startsWith('image/'));if(image){event.preventDefault();pick(image.getAsFile());}};
    composerBox.ondragover=event=>{event.preventDefault();composerBox.classList.add('drag-over');};
    composerBox.ondragleave=()=>composerBox.classList.remove('drag-over');composerBox.ondrop=event=>{event.preventDefault();composerBox.classList.remove('drag-over');pick(event.dataTransfer.files[0]);};
    async function refreshList(){
      const result=await request('/api/conversations'+(project?'?project='+project.id:''));
      sidebar.replaceChildren(W.control('＋ 新对话',()=>open(null)),el('span',{class:'chat-history-label'},'最近对话'),
        ...result.items.filter(c=>c.owner===user.id && !c.archived && c.mode===mode).map(c=>{const b=W.control(c.title,()=>open(c.id));b.className='chat-history-item';b.classList.toggle('is-current',c.id===conversation);b.title=c.title;return b;}));
    }
    function showSources(items){
      citations.hidden=!items.length;sourceSummary.textContent='参考资料 · '+items.length;
      sourceList.replaceChildren(...items.map((item,i)=>el('article',{class:'chat-source'},el('strong',{},(i+1)+'. '+item.title),
        hint('V'+item.version+' · '+item.heading),para(item.body || ''),W.textLink('查看原文',()=>W.openDocument(project,item.document_id,item.version)))));
    }
    async function open(key){
      const stamp=++opening;conversation=key;selected.set(cacheKey(),key);selectedAttachment=null;pendingFile=null;fileInput.value='';showPending();inform('');showSources([]);messages.replaceChildren();
      empty.hidden=!!key;threadMenu.hidden=!key;title.textContent='新对话';menuItems.replaceChildren();
      if(!key){await refreshList();return;}
      const data=await request('/api/conversations/'+key);if(stamp!==opening)return;title.textContent=data.title;empty.hidden=!!data.messages.length;
      if(data.attachments?.length)messages.append(el('div',{class:'chat-attachment-history'},...data.attachments.map(a=>el('div',{},
        el('img',{src:'/api/conversations/'+key+'/attachments/'+a.id,alt:'对话图片'}),iconButton('plus','选作本次图片',()=>{selectedAttachment=a.id;pendingFile=null;showPending();})))));
      for(const [index,message] of data.messages.entries()){
        const text=message.role==='assistant'?W.markdown(message.text).querySelector('.document-content'):para(message.text);
        const bubble=el('article',{class:'chat-message '+(message.role==='assistant'?'from-assistant':'from-user')},text),actions=el('div',{class:'message-actions'});
        actions.append(W.textLink('复制',()=>navigator.clipboard.writeText(message.text)));
        const details=el('details',{class:'chat-message-options'},el('summary',{'aria-label':'消息操作'},'⋯'));
        details.append(W.control('保存为个人笔记',async()=>{
          if(!project)throw Error('请先选择项目');if(!confirm('将这条内容保存为本人笔记，确认？'))return;
          await request('/api/conversations/'+key+'/promote',{confirm:true,message_indices:[index],title:data.title+' · 摘录'});details.open=false;inform('已保存个人笔记。');
        }));actions.append(details);
        if(message.citations?.length)actions.append(W.textLink('查看引用',()=>{showSources(message.citations);citations.open=true;}));
        if(message.draft){const edit=el('textarea',{'aria-label':'编辑建议草稿'},message.draft),draft=el('details',{class:'chat-draft'},el('summary',{},'编辑草稿'),edit);
          bubble.append(draft);
        }
        bubble.append(actions);messages.append(bubble);
      }
      menuItems.append(W.control(data.access_scope==='project'?'取消分享':'分享到项目',async()=>{
        if(!project || !confirm(data.access_scope==='project'?'取消项目分享？':'将整段对话及图片分享至当前项目，确认？'))return;
        await request('/api/conversations/'+key+'/share',{confirm:true,shared:data.access_scope!=='project'});threadMenu.open=false;await open(key);
      }),W.control('归档对话',async()=>{await request('/api/conversations/'+key+'/archive',{archived:true});threadMenu.open=false;await open(null);}));
      await refreshList();requestAnimationFrame(()=>{messages.parentElement.scrollTop=messages.parentElement.scrollHeight;});
    }
    async function submit(infer){
      const question=composer.value.trim();if(!question || busy)return;
      if(infer && !status.enabled){inform('模型连接尚未完成。');return;}
      busy=true;send.disabled=true;attach.disabled=true;inform(infer?'正在处理…':'正在查找…');root.setAttribute('aria-busy','true');
      try{
        if(!conversation){conversation=(await request('/api/conversations',{project_id:project?.id,title:question.slice(0,50),mode})).id;selected.set(cacheKey(),conversation);}
        let attachment=selectedAttachment;
        if(pendingFile){const encoded=await new Promise((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>resolve(reader.result.split(',')[1]);reader.onerror=reject;reader.readAsDataURL(pendingFile);});attachment=(await request('/api/conversations/'+conversation+'/attachments',{image_base64:encoded})).id;}
        await request('/api/conversations/'+conversation+'/message',{text:question});
        const payload={conversation_id:conversation,question,mode,attachment_id:attachment};
        const prepared=await request('/api/assistant/context',payload);
        if(infer)await request('/api/assistant/answer',{...payload,confirm:'CONFIRM_LIVE_MODEL'});
        await open(conversation);showSources(prepared.knowledge);if(!infer){citations.open=true;inform(prepared.knowledge.length?'已找到相关条款。':'没有找到匹配条款。');}else inform('');
        composer.value='';resize();
      }catch(error){inform(error.message || '暂时无法完成，请稍后重试。');}
      finally{busy=false;attach.disabled=false;root.removeAttribute('aria-busy');resize();}
    }
    await open(selected.get(cacheKey()));resize();return root;
  }
  return {screen};
})();
