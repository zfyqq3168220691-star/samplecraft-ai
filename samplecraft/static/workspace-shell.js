"use strict";
// One navigation contract for the collaboration home and the operations editor.
window.SampleCraftShell = (() => {
  const roleNames = {operations:"数据运营负责人", production:"数据标注专员", qa:"数据质检专员", model:"模型评测人员"};
  const modules = {
    operations:[["triage","坏例分流"],["planning","生产管理"],["delivery","交付管理"],["assets","项目数据"]],
    production:[["annotation","标注任务"]],
    qa:[["qa-tasks","质检任务"]],
    model:[["evaluation","评测任务"],["deliveries","交付数据"]],
  };
  const shared = [["standards","项目规范"]];
  function entries(project, user) {
    const result = [{key:"overview",label:"工作总览",section:"岗位工作"}];
    for (const role of project?.roles || []) for (const [key,label] of modules[role] || []) {
      if(!result.some(item=>item.key===key)) result.push({key,label,section:roleNames[role]});
    }
    if (project?.roles.length) result.push(...shared.map(([key,label])=>({key,label,section:"共享资料"})));
    result.push({key:"ai-space",label:"AI空间",section:"SampleCraft AI"});
    if (project?.roles.includes("model")) result.push({key:"model-config",label:"模型配置",section:"设置"});
    if (project?.is_manager) result.push({key:"manage",label:"项目设置",section:"设置"},{key:"members",label:"成员权限",section:"设置"});
    if (user.admin) result.push({key:"accounts",label:"平台账号",section:"设置"});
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
      const option = make("option",row.name); option.value=row.id; selector.append(option);
    }
    if (project) selector.value=project.id;
    else { selector.append(make("option","暂无项目")); selector.disabled=true; }
    selector.onchange=()=>location.assign(home(projects.find(row=>row.id===selector.value)));
    const identity = make("span",(project?.roles || []).map(role=>roleNames[role]).join(" / ") ||
      (project?.is_manager ? "项目管理员" : session.user.admin ? "平台管理员" : "待分配工作身份"),"identity-role");
    identity.id="current-role";
    context.replaceChildren(selector);
    let account = document.querySelector("#account");
    if (!account) { account=make("div","","actions"); account.id="account"; header.append(account); }
    const logout=make("button","退出"); logout.id="logout"; logout.type="button";
    logout.onclick=async()=>{
      logout.disabled=true;
      try { await SampleCraftSession.send("/api/logout",{}); location.assign("/"); }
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
    for (const [key,label] of [['profile','个人资料'],['account-settings','账号设置']]) {
      const link=make('a',label); link.href=home(project,key); panel.append(link);
    }
    panel.append(make('small','账号：'+session.user.username),logout);
    menu.append(summary,panel); account.replaceChildren(menu);
    header.append(context);
    const brand=header.querySelector(".identity"); if (brand) brand.href=home(project);
    const nav=document.querySelector("#team-nav, #workspace-nav"); nav.replaceChildren();
    let previous;
    for (const item of entries(project,session.user)) {
      if (previous!==item.section) {
        nav.append(make("div",item.section,"nav-label"+(item.section==="设置" ? " settings-label" : "")));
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
  const taskStatus = task => task.blocked ? 'BLOCKED' : task.state;
  const taskTitle = task => {
    const title=task.task_title || task.sample?.evidence.title ||
      (task.kind==='evaluation' ? '批次效果评价' : '图文样本 · '+task.id.slice(0,8));
    const prefix=task.iteration_title?.replace(/ · synthetic_demo$/,'')+' · ';
    return title.startsWith(prefix) ? title.slice(prefix.length) : title;
  };
  function taskAction(task) {
    if(task.blocked) return '查看阻塞';
    if(task.grants.execute) {
      if(task.state==='PENDING') return '接收任务';
      if(task.state==='REWORK') return '继续修改';
      if(['ACCEPTED','IN_PROGRESS'].includes(task.state)) return task.kind==='evaluation' ? '继续评价' : '继续标注';
    }
    if(task.grants.review) {
      if(task.state==='SUBMITTED') return '开始审核';
      if(task.state==='QA_REVIEW') return '继续审核';
      if(task.state==='APPROVED') return '完成质检';
    }
    return '查看详情';
  }
  const canonicalModule = key => ({editor:'annotation',rework:'annotation',inspection:'qa-tasks',
    'revision-review':'qa-tasks',receive:'evaluation',protocols:'evaluation',effects:'evaluation',versions:'deliveries'})[key] || key;
  function taskBucket(task) {
    if(task.blocked || task.state==='DECLINED') return 'attention';
    if(task.state==='COMPLETED') return 'done';
    if(task.grants.execute) {
      if(task.state==='REWORK') return 'returned';
      if(['PENDING','ACCEPTED','IN_PROGRESS'].includes(task.state)) return 'todo';
      return 'submitted';
    }
    if(task.grants.review) {
      if(['SUBMITTED','QA_REVIEW'].includes(task.state)) return task.has_rework ? 'recheck' : 'todo';
      if(task.state==='APPROVED') return 'todo';
    }
    return 'waiting';
  }
  function workGroups(key) {
    if(key==='qa-tasks') return [['todo','待审核'],['recheck','待复审'],['done','已处理']];
    if(key==='evaluation') return [['todo','待评测'],['done','已完成']];
    return [['todo','待处理'],['returned','待返工'],['submitted','已提交']];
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
  return {roleNames, modules, entries, home, queueState, mount,taskStatus,taskTitle,taskAction,selectRows,canonicalModule,taskBucket,workGroups};
})();
