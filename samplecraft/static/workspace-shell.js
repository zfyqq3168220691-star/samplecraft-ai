"use strict";
// One navigation contract for the collaboration home and the operations editor.
window.SampleCraftShell = (() => {
  const roleNames = {operations:"数据运营负责人", production:"数据标注专员", qa:"数据质检专员", model:"模型评测人员"};
  const modules = {
    operations:[["triage","问题分流"],["planning","生产管理"],["delivery","交付管理"],["assets","项目数据"]],
    production:[],
    qa:[],
    model:[["deliveries","交付数据"]],
  };
  const shared = [["standards","项目规范"]];
  function entries(project, user) {
    const result = [{key:"overview",label:"工作总览",section:"岗位工作"}];
    for (const role of project?.roles || []) for (const [key,label] of modules[role] || []) {
      if(!result.some(item=>item.key===key)) result.push({key,label,section:roleNames[role]});
    }
    if (project?.roles.length) result.push(...shared.map(([key,label])=>({key,label,section:"共享资料"})));
    if (user.admin) result.push({key:"model-config",label:"模型服务",section:"设置"});
    if (project?.is_manager) result.push({key:"manage",label:"项目设置",section:"设置"},{key:"members",label:"成员权限",section:"设置"});
    if (user.admin) result.push({key:"accounts",label:"平台账号",section:"设置"});
    if(project?.roles.length)result.push({key:"agent-tasks",label:"Agent任务",section:"Agent助手"});
    result.push({key:"ai-space",label:"SampleCraft AI",section:"Agent助手"});
    return result;
  }
  const home = (project, key="overview") => "/"+(project ? "?project="+encodeURIComponent(project.id) : "")+"#"+key;
  function queueState(task) {
    if (task.state === "COMPLETED") return "done";
    if (task.blocked || task.state === "DECLINED" || (task.grants.execute && task.state === "REWORK")) return "blocked";
    if (task.grants.execute && ["PENDING","ACCEPTED","IN_PROGRESS"].includes(task.state) ||
        task.grants.review && ["SUBMITTED","QA_REVIEW","APPROVED"].includes(task.state)) return "action";
    return "waiting";
  }
  function mount(session, projects, project, current) {
    if (project && !new URLSearchParams(location.search).get("project")) {
      const address = new URL(location.href);
      address.searchParams.set("project",project.id);
      history.replaceState(null,"",address.pathname+address.search+address.hash);
    }
    const make = (tag, text, cls) => {
      const item = document.createElement(tag);
      if (text) item.textContent = text;
      if (cls) item.className = cls;
      return item;
    };
    const header = document.querySelector(".masthead");
    let context = document.querySelector("#workspace-context");
    if (!context) { context = make("div","","workspace-context"); context.id="workspace-context"; header.append(context); }
    const selector = make("select");
    selector.id="project-switcher"; selector.setAttribute("aria-label","当前项目");
    for (const row of projects) {
      const option = make("option",projectTitle(row.name)); option.value=row.id; selector.append(option);
    }
    if (project) selector.value=project.id;
    else { selector.append(make("option","暂无项目")); selector.disabled=true; }
    selector.onchange=()=>location.assign(home(projects.find(row=>row.id===selector.value)));
    const identity = make("span",(project?.roles || []).map(role=>roleNames[role]).join(" / ") ||
      (project?.is_manager ? "项目管理员" : session.user.admin ? "平台管理员" : "待分配工作身份"),"identity-role");
    identity.id="current-role";
    context.replaceChildren(SampleCraftTheme.control());
    let account = document.querySelector("#account");
    if (!account) { account=make("div","","actions"); account.id="account"; header.append(account); }
    const logout=make("button","退出"); logout.id="logout"; logout.type="button";
    logout.onclick=async()=>{
      logout.disabled=true;
      try { await SampleCraftSession.send("/api/logout",{}); location.assign("/#login"); }
      catch(error) {
        const notice=document.querySelector("#batch-notice"); notice.hidden=false; notice.textContent=error.message;
        logout.disabled=false;
      }
    };
    const avatar=session.user.has_avatar ? make('img') : make('span',(session.user.nickname || session.user.username).slice(0,1).toUpperCase(),'account-avatar');
    if (session.user.has_avatar) { avatar.src='/api/profile/avatar'; avatar.alt='个人头像'; avatar.className='account-avatar'; }
    const menu=make('details'); menu.id='account-menu';
    const summary=make('summary');
    const names=make('span'); names.append(make('strong',session.user.nickname || session.user.username),identity);
    summary.append(avatar,names);
    const panel=make('div','','account-panel');
    for (const [key,label] of [['profile','个人资料']]) {
      const link=make('a',label); link.href=home(project,key); panel.append(link);
    }
    panel.append(make('small','账号：'+session.user.username),logout);
    menu.append(summary,panel); account.replaceChildren(menu);
    header.append(context);
    const brand=header.querySelector(".identity"); if (brand) brand.href=home(project);
    const nav=document.querySelector("#team-nav, #workspace-nav"); nav.replaceChildren();
    let projectContext=document.querySelector('#project-context');
    if(!projectContext){projectContext=make('div','','project-context');projectContext.id='project-context';nav.before(projectContext);}
    const projectLabel=make('label','当前项目');projectLabel.htmlFor='project-switcher';projectContext.replaceChildren(projectLabel,selector);
    let previous;
    for (const item of entries(project,session.user)) {
      if (previous!==item.section) {
        if(item.section) nav.append(make("div",item.section,"nav-label"+(item.section==="设置" ? " settings-label" : item.section==='Agent助手'?' ai-nav-label':'')));
        previous=item.section;
      }
      const anchor=make("a",item.label); anchor.href=home(project,item.key);
      anchor.dataset.module=item.key;
      if (item.key==="triage") anchor.id="operations";
      if (current===item.key) { anchor.classList.add("selected"); anchor.setAttribute("aria-current","page"); }
      nav.append(anchor);
    }
    document.querySelector('.nav').append(account);
  }
  // Shared list semantics: derived exclusively from the server-authorized rows.
  const taskStatus = task => task.blocked ? 'BLOCKED' : task.state==='APPROVED' && task.review_policy===2?'SECOND_REVIEW':task.state;
  function projectTitle(value='') {
    return value.includes('SampleCraft Demo')?'图文关系理解数据专项 · 演示空间':value;
  }
  function batchTitle(value='') {
    if(!/synthetic_demo|^0[1-5]\s/.test(value))return value;
    const n=/^0?(\d+)/.exec(value)?.[1],titles={'1':'图文关系核实','2':'参照关系补充','3':'空间关系数据交付','4':'描述一致性复测','5':'参照关系效果复核'};
    return titles[n]?titles[n]+' · 第'+n+'批':value.replace(/\s*[·•]\s*synthetic_demo/g,'').replace(/^\d+\s*/, '');
  }
  function recordTitle(value, fact='', key='') {
    if(!/样本\d+|（合成）|synthetic_demo/.test(value || ''))return value || '图文记录';
    const objects=[...new Set((fact || '').match(/(?:橙色|蓝色|绿色|紫色|红色|白色|黄色|黑色)(?:圆形|方块|杯子|盒子|收纳盒)/g) || [])];
    return (objects.length>=2?objects.slice(0,2).join('与')+'的位置关系':'图文关系核实')+(key?' · '+key.slice(0,6).toUpperCase():'');
  }
  const taskTitle = task => {
    const title=task.task_title || task.sample?.evidence.title ||
      (task.kind==='evaluation' ? '批次效果评价' : '图文样本 · '+task.id.slice(0,8));
    const prefix=task.iteration_title?.replace(/ · synthetic_demo$/,'')+' · ';
    return recordTitle(title.startsWith(prefix) ? title.slice(prefix.length) : title,task.display_fact || task.sample?.evidence.accepted_fact || '',task.issue_id || task.id);
  };
  function taskAction(task) {
    if(task.blocked) return '查看阻塞';
    if(task.grants.execute) {
      if(task.state==='PENDING') return task.kind==='sample'?'开始标注':'开始评测';
      if(task.state==='REWORK') return '继续返修';
      if(['ACCEPTED','IN_PROGRESS'].includes(task.state)) return task.kind==='evaluation' ? '继续评价' : '继续标注';
    }
    if(task.grants.review) {
      if(task.state==='SUBMITTED') return '开始审核';
      if(task.state==='QA_REVIEW') return '继续审核';
      if(task.state==='APPROVED') return task.review_policy===2?'进入二审':'完成质检';
    }
    return '查看详情';
  }
  const canonicalModule = key => ({'account-settings':'profile',editor:'annotation',rework:'annotation',inspection:'qa-tasks',
    'revision-review':'qa-tasks',receive:'evaluation',protocols:'evaluation',effects:'evaluation',versions:'deliveries'})[key] || key;
  const workModes=project=>[['production','annotation'],['qa','qa-tasks'],['model','evaluation']].filter(([role])=>project?.roles.includes(role)).map(([,key])=>key);
  const workKey=(project,preferred)=>workModes(project).includes(preferred)?preferred:workModes(project)[0];
  function taskBucket(task) {
    if(task.blocked || task.state==='DECLINED') return 'attention';
    if(task.state==='COMPLETED') return 'done';
    if(task.grants.execute) {
      if(task.state==='REWORK') return 'returned';
      if(['PENDING','ACCEPTED','IN_PROGRESS'].includes(task.state)) return 'todo';
      return 'submitted';
    }
    if(task.grants.review) {
      if(['SUBMITTED','QA_REVIEW'].includes(task.state)) return 'todo';
      if(task.state==='APPROVED') return 'recheck';
    }
    return 'waiting';
  }
  function workGroups(key) {
    if(key==='qa-tasks') return [['todo','待一审'],['recheck','待二审'],['done','已完成']];
    if(key==='evaluation') return [['todo','待评测'],['done','已完成']];
    return [['todo','待处理'],['returned','待返修'],['submitted','已提交']];
  }
  function selectRows(rows, state) {
    const query=(state.search || '').trim().toLocaleLowerCase();
    const filtered=rows.filter(row=>(!state.status || row.status===state.status) &&
      (!state.batch || row.batchId===state.batch) && (!query ||
        [row.id,row.title,row.batch,row.search].join(' ').toLocaleLowerCase().includes(query)));
    filtered.sort((a,b)=>state.sort==='work' ? (a.workRank ?? 9)-(b.workRank ?? 9) || String(b.updated).localeCompare(String(a.updated)) :
      state.sort==='oldest' ? String(a.updated).localeCompare(String(b.updated)) :
      state.sort==='title' ? a.title.localeCompare(b.title,'zh-CN') : String(b.updated).localeCompare(String(a.updated)));
    const size=[10,20,50].includes(Number(state.size)) ? Number(state.size) : 10;
    const pages=Math.max(1,Math.ceil(filtered.length/size));
    const page=Math.min(Math.max(1,Number(state.page)||1),pages);
    return {total:filtered.length,page,pages,size,rows:filtered.slice((page-1)*size,page*size)};
  }
  return {roleNames, modules, entries, home, queueState, mount,taskStatus,taskTitle,taskAction,selectRows,canonicalModule,taskBucket,workGroups,projectTitle,batchTitle,recordTitle,workModes,workKey};
})();
