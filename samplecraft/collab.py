"""Authenticated entry points for the single-process web workspace."""

import hmac
import json
import re
import uuid
from contextlib import closing
from http.cookies import CookieError, SimpleCookie
from urllib.parse import parse_qs, urlsplit

from . import ai, batch_results, batches, identity, tasks, access, resources, catalog, workbench, agents, agent_batches, context_help
from .core import WorkflowError, require_text, verify_image

ID = r"([a-f0-9]{32})"
COOKIE = "samplecraft_session"


def _token(handler):
    try:
        cookie = SimpleCookie(handler.headers.get("Cookie", ""))
        return cookie[COOKIE].value if COOKIE in cookie else None
    except CookieError:
        return None


def _set_cookie(handler, token, expiry):
    handler.extra_headers["Set-Cookie"] = f"{COOKIE}={token}; Path=/; Max-Age={expiry}; HttpOnly; SameSite=Strict"


def _query(handler, key):
    return parse_qs(urlsplit(handler.path).query).get(key, [""])[0]


def _admin(user):
    if not user["admin"]:
        identity.forbidden("需要管理员权限")


def _issue_project(conn, key):
    row = conn.execute("""SELECT project_id FROM project_issue WHERE issue_id=?
        UNION SELECT p.project_id FROM project_iteration p JOIN iteration_item a ON a.iteration_id=p.iteration_id
        WHERE a.issue_id=?""", (key, key)).fetchone()
    if not row:
        identity.forbidden()
    return row[0]


def _iteration_scope(conn, actor, iteration, *roles):
    project = tasks.project_for_iteration(conn, iteration)
    identity.require_role(conn, actor, project, *roles)
    return project


def _member_list(conn, project):
    return [dict(row) for row in conn.execute("""SELECT a.id,a.username,a.enabled,m.role
        FROM project_member m JOIN account a ON a.id=m.user_id WHERE m.project_id=? ORDER BY a.username,m.role""", (project,))]


class CollaborativeAPI:
    def __init__(self, workspace):
        self.workspace = workspace

    def record_access(self,handler,path,status):
        if not path.startswith('/api/'): return
        parts=path.split('/')[2:]
        family=parts[0] if parts else 'api'
        key=parts[1] if len(parts)>1 and re.fullmatch('[a-f0-9]{32}',parts[1]) else 'collection'
        context=getattr(handler,'_access_context',None)
        with self.workspace.write() as conn:
            kinds={'projects':'project','tasks':'task','issues':'issue','iterations':'batch','documents':'document','conversations':'conversation'}
            if context is None and family in kinds and key!='collection' and getattr(handler,'_actor',None):
                context=access.decide(conn,handler._actor,kinds[family],key,'read')
            conn.execute('INSERT INTO access_event(actor_id,project_id,resource_type,resource_id,action,allowed,reason,created_at) VALUES (?,?,?,?,?,?,?,?)',
                (getattr(handler,'_actor',None),context.project_id if context else None,family,key,
                 handler.command.lower(),int(status<400),'allowed' if status<400 else getattr(handler,'_denial_reason','denied') if status in (401,403,404) else 'invalid_request',resources.now()))

    def get(self, handler, path, legacy):
        with closing(self.workspace._connect()) as conn:
            conn.execute("BEGIN")
            token = _token(handler)
            user = identity.session_user(conn, token)
            actor = user["id"]
            handler._actor=actor
            handler._access_context=access.preflight(conn,actor,path,'GET')
            image_match=re.fullmatch(f'/api/delivery-images/{ID}/{ID}',path)
            if image_match:
                task=tasks.lookup(conn,image_match[1])
                identity.require_role(conn,actor,task['project_id'],'model')
                if task['kind']!='evaluation' or not tasks.allowed(conn,task,actor)['execute']:identity.forbidden()
                manifest=json.loads(batch_results.delivery(conn,task['delivery_id'])['manifest'])
                member=next((m for m in manifest['members'] if m['issue_id']==image_match[2]),None)
                if not member:identity.forbidden()
                extension,raw=self.workspace.asset(member['issue_id'])
                if batch_results.digest(raw)!=member['asset_sha256']:raise WorkflowError('图片与冻结交付不一致')
                return handler.send(200,raw,{'png':'image/png','jpg':'image/jpeg','jpeg':'image/jpeg','webp':'image/webp'}[extension])
            help_result=context_help.get(self.workspace,conn,user,path,handler.path)
            if help_result is not None:return handler.json_response(200,help_result)
            batch_result=agent_batches.get(self.workspace,conn,user,path,handler.path)
            if batch_result is not None:return handler.json_response(200,batch_result)
            agent_result=agents.get(self.workspace,conn,user,path,handler.path)
            if agent_result is not None: return handler.json_response(200,agent_result)
            value=workbench.get(self.workspace,conn,user,path,handler.path)
            if value is not None: return handler.json_response(200,value)
            special=resources.get(conn,user,path,handler.path)
            if special is not None:
                payload,media=special
                return handler.json_response(200,payload) if media=='json' else handler.send(200,payload,media)
            if path == "/api/session":
                return handler.json_response(200, {"user": user, "csrf": identity.csrf(token)})
            if path == "/api/model-config":
                try:
                    provider = ai.Provider.load()
                    config = provider.public() if provider.local else None
                except (ValueError, TypeError, OSError):
                    config = None
                return handler.json_response(200, {"configuration": config})
            if path == "/api/projects":
                rows = conn.execute("""SELECT p.id,p.name,m.role FROM project p LEFT JOIN project_member m
                    ON m.project_id=p.id AND m.user_id=? WHERE m.user_id=? OR EXISTS(
                    SELECT 1 FROM project_manager x WHERE x.project_id=p.id AND x.user_id=?) ORDER BY p.name,m.role""", (actor,actor,actor))
                projects = {}
                for row in rows:
                    item=projects.setdefault(row['id'],{'id':row['id'],'name':row['name'],'roles':[],
                        'is_manager':identity.is_manager(conn,actor,row['id']),
                        'demo_active':bool(conn.execute('SELECT 1 FROM demo_generation WHERE project_id=? AND rowid=(SELECT MAX(rowid) FROM demo_generation)',(row['id'],)).fetchone())})
                    if row['role']: item['roles'].append(row['role'])
                return handler.json_response(200, list(projects.values()))
            if path == "/api/accounts":
                _admin(user)
                rows = conn.execute("SELECT id,username,enabled,admin FROM account ORDER BY username")
                return handler.json_response(200, [dict(row) for row in rows])
            match=re.fullmatch(f'/api/projects/{ID}/catalog/(assets|deliveries)',path)
            if match:
                params={key:value[0] for key,value in parse_qs(urlsplit(handler.path).query).items()}
                return handler.json_response(200,catalog.project_page(conn,actor,match[1],match[2],params))
            match=re.fullmatch(f'/api/projects/{ID}/guidelines',path)
            if match:
                return handler.json_response(200,catalog.guidelines(conn,actor,match[1]))
            match=re.fullmatch(f'/api/projects/{ID}/releases/{ID}',path)
            if match:
                params={key:value[0] for key,value in parse_qs(urlsplit(handler.path).query).items()}
                return handler.json_response(200,catalog.release_page(conn,actor,match[1],match[2],params))
            match=re.fullmatch(f'/api/issues/{ID}/(versions|version-pair)',path)
            if match:
                params={key:value[0] for key,value in parse_qs(urlsplit(handler.path).query).items()}
                result=catalog.versions(conn,actor,match[1],params) if match[2]=='versions' else catalog.compare(conn,actor,match[1],params)
                return handler.json_response(200,result)
            match = re.fullmatch(f"/api/projects/{ID}/(members|managers|workers|tasks|audit|status)", path)
            if match:
                project, action = match.groups()
                if action in ('members','managers','audit'): identity.require_manager(conn,actor,project)
                else: identity.require_role(conn, actor, project, *identity.ROLES)
                if action=='managers':
                    return handler.json_response(200,[dict(row) for row in conn.execute('SELECT a.username,a.enabled FROM project_manager m JOIN account a ON a.id=m.user_id WHERE m.project_id=?',(project,))])
                if action=='workers':
                    identity.require_role(conn,actor,project,'operations')
                    return handler.json_response(200,_member_list(conn,project))
                if action == "tasks":
                    return handler.json_response(200, tasks.available(conn, actor, project))
                if action == "status":
                    permitted = tasks.available(conn, actor, project)
                    ops = "operations" in identity.roles(conn, actor, project)
                    ids = {row["iteration_id"] for row in permitted}
                    if ops:
                        ids = {row[0] for row in conn.execute("SELECT iteration_id FROM project_iteration WHERE project_id=?", (project,))}
                    rows = [item for item in batches.overview(self.workspace) if item["id"] in ids]
                    if not ops:
                        rows=[row | {'total':sum(t['kind']=='sample' and t['iteration_id']==row['id'] for t in permitted),
                            'pending':0,'label':'已授权关联任务'} for row in rows]
                    return handler.json_response(200, rows)
                identity.require_manager(conn,actor,project)
                if action == "members":
                    return handler.json_response(200, _member_list(conn, project))
                rows = conn.execute("""SELECT e.*,a.username FROM audit_event e LEFT JOIN account a ON a.id=e.actor_id
                    WHERE project_id=? ORDER BY e.id DESC LIMIT 100""", (project,))
                return handler.json_response(200, [dict(row) for row in rows])
            match = re.fullmatch(f"/api/tasks/{ID}", path)
            if match:
                task = tasks.lookup(conn, match[1])
                grants = tasks.allowed(conn, task, actor)
                if not any(grants.values()):
                    identity.forbidden()
                result = task | {"review_stages":[dict(r) for r in conn.execute('SELECT version,stage,decision,reason,fields,created_at FROM task_review_stage WHERE task_id=? ORDER BY version,stage',(task['id'],))],"grants": grants, "history": [dict(row) for row in conn.execute(
                    """SELECT e.*,u.username FROM task_event e JOIN account u ON u.id=e.actor_id
                    WHERE task_id=? ORDER BY e.id""", (task["id"],))]}
                if grants['execute']:
                    draft=conn.execute('SELECT payload FROM private_draft WHERE task_id=? AND owner=?',(task['id'],actor)).fetchone()
                    result['private_draft']=json.loads(draft[0]) if draft else None
                if task["issue_id"]:
                    issue = self.workspace.inspect(task["issue_id"])
                    rows = conn.execute("""SELECT t.* FROM collab_task t WHERE t.iteration_id=? AND t.kind='sample'""",
                                        (task["iteration_id"],)).fetchall()
                    rows=[row for row in rows if any(tasks.allowed(conn,dict(row),actor).values())]
                    result["sample"] = issue
                    result["batch_progress"] = {"completed": sum(x["state"] == "COMPLETED" for x in rows), "assigned": len(rows)}
                else:
                    delivery = batch_results.delivery(conn, task["delivery_id"])
                    manifest = json.loads(delivery["manifest"])
                    result["delivery"] = {"id": delivery["id"], "created_at": manifest["created_at"],
                        "members": len(manifest["members"]), "sha256": batch_results.digest(delivery["manifest"].encode()),
                        "synthetic": any(x['source'].get('observation_kind')=='synthetic_demo' or x['source'].get('record_kind') in ('synthetic_control','synthetic_demo') for x in manifest['members']),
                        "quality": batch_results.quality_snapshot(conn, task["iteration_id"], manifest)}
                    result["evaluations"] = batch_results.inspect(conn, task["id"])
                    if grants['execute']:
                        result['delivery_members']=[{'issue_id':m['issue_id'],'title':m['source']['title'],'version':m['version'],'sample':m['sample'],
                            'image_url':'/api/delivery-images/'+task['id']+'/'+m['issue_id']} for m in manifest['members']]
                return handler.json_response(200, access.redact_task(result,actor,access.decide(conn,actor,'task',task['id'],'read')))
            if path == "/api/iterations":
                project = _query(handler, "project")
                identity.require_role(conn, actor, project, "operations")
                ids = {row[0] for row in conn.execute("SELECT iteration_id FROM project_iteration WHERE project_id=?", (project,))}
                return handler.json_response(200, [row for row in batches.overview(self.workspace) if row["id"] in ids])
            if path == "/api/issues":
                project = _query(handler, "project")
                identity.require_role(conn, actor, project, "operations")
                ids = {r[0] for r in conn.execute("SELECT issue_id FROM project_issue WHERE project_id=?", (project,))}
                return handler.json_response(200, {"issues": [row for row in self.workspace.list_issues() if row["id"] in ids],
                                                  "local_model": False})
            if path == "/api/iteration-example":
                return legacy(path)
            match = re.fullmatch(f"/api/iterations/{ID}(/zip)?", path)
            if match:
                _iteration_scope(conn, actor, match[1], *("operations", "model") if match[2] else ("operations",))
                if match[2]:
                    delivery=conn.execute('SELECT id FROM batch_delivery WHERE iteration_id=?',(match[1],)).fetchone()
                    access.require(conn,actor,'delivery',delivery[0] if delivery else '', 'export')
                    return legacy(path)
                iteration = batches.inspect(self.workspace, match[1])
                results = conn.execute("""SELECT e.id,e.kind,e.setup,e.decision FROM batch_evaluation e
                    WHERE iteration_id=? ORDER BY created_at DESC,id DESC""", (match[1],))
                iteration["evaluation_history"] = [{"id": row["id"], "kind": row["kind"],
                    "experiment_id": json.loads(row["setup"])["experiment_id"],
                    "decision": json.loads(row["decision"])["decision"] if row["decision"] else None} for row in results]
                return handler.json_response(200, iteration)
            match = re.fullmatch(f"/api/issues/{ID}(/image)?", path)
            if match:
                project = _issue_project(conn, match[1])
                permitted = "operations" in identity.roles(conn, actor, project)
                task = conn.execute("SELECT * FROM collab_task WHERE issue_id=?", (match[1],)).fetchone()
                if not permitted and not (match[2] and task and any(tasks.allowed(conn, dict(task), actor).values())):
                    identity.forbidden()
                return legacy(path)
            match = re.fullmatch(f"/api/releases/{ID}/(zip|evaluations)", path)
            if match:
                self._legacy_release(conn, actor, match[1])
                return legacy(path)
            from .web import UnknownRoute
            raise UnknownRoute

    @staticmethod
    def _legacy_release(conn, actor, key):
        row = conn.execute("SELECT issue_id FROM release WHERE id=?", (key,)).fetchone()
        if not row:
            identity.forbidden()
        identity.require_role(conn, actor, _issue_project(conn, row[0]), "operations")
        access.require(conn,actor,'issue',row[0],'export')

    def _proposal(self, handler, scope, key, data):
        token = _token(handler)
        with closing(self.workspace._connect()) as conn:
            user = identity.session_user(conn, token)
            if not hmac.compare_digest(handler.headers.get("X-CSRF-Token", ""), identity.csrf(token)):
                identity.forbidden("会话操作凭据不符")
            actor = user["id"]
            handler._actor=actor
            handler._access_context=access.preflight(conn,actor,f'/api/{scope}/{key}/ai-proposal','POST')
            if scope == "issues":
                issue_key = key
                project = _issue_project(conn, key)
                identity.require_role(conn, actor, project, "operations")
            else:
                task = tasks.lookup(conn, key)
                if not (task["kind"] == "sample" and task["state"] == "IN_PROGRESS" and
                        not task["blocked"] and tasks.allowed(conn, task, actor)["execute"]):
                    identity.forbidden()
                issue_key, project = task["issue_id"], task["project_id"]
            issue = self.workspace.inspect(issue_key)
            evidence = issue["evidence"]
            correction = conn.execute("SELECT corrected_fact,correction_basis FROM iteration_item WHERE issue_id=?",
                                      (issue_key,)).fetchone()
            corrected = correction and correction["corrected_fact"]
            case = {"case_id": "SC-0001", "question": evidence["title"], "observed_output": evidence["observed_output"],
                    "reference_answer": evidence["accepted_fact"],
                    "reference_status": "verified" if corrected or (data.get("reference_reviewed") is True and
                        evidence["accepted_fact"] and evidence["fact_basis"]) else "unverified",
                    "accepted_fact": corrected or evidence["accepted_fact"],
                    "fact_basis": correction["correction_basis"] if corrected else evidence["fact_basis"],
                    "run_context": {"brief": issue["brief"], "hold": issue["hold"]}}
            current = issue["samples"][-1] if issue["samples"] else None
            review = next((x for x in issue["reviews"] if current and x["version"] == current["version"]), None)
            kind = "diagnose" if scope == "issues" else "rework" if current else "sample"
            if kind == "rework" and (not review or review["decision"] != "REWORK"):
                raise WorkflowError("当前版本没有待处理的质检退回")
            _, image = self.workspace.asset(issue_key)
        try:
            provider = ai.Provider.load()
        except (ValueError, TypeError, OSError) as exc:
            raise WorkflowError("尚未配置可用的本机模型") from exc
        if not provider.local or (provider.mode == "mock" and evidence["observation_kind"] != "synthetic_demo"):
            identity.forbidden("协作工作台只允许本机模型，Mock 限合成样本")
        attempt = uuid.uuid4().hex
        directory = self.workspace.database.parent / "model-traces" / attempt
        run = ai.Run(provider, directory, f"product:{kind}:{issue_key}", data.get("confirmation"))
        try:
            output = ai.product_proposal(run, kind, case, image, current=current["payload"] if current else None,
                                         feedback=review["reason"] if review else None,
                                         allowed_fields=review["fields"] if review else ())
            result = {"status": "PROPOSAL", "id": attempt, "resources": run.resources(), **output}
        except ValueError as exc:
            result = {"status": "FAILED", "id": attempt, "resources": run.resources(), "error": str(exc)}
        ai.save_json(directory / "summary.json", result)
        with self.workspace.write() as conn:
            access.require(conn,actor,'issue' if scope=='issues' else 'task',key,'read')
            identity.audit(conn, actor, project, "ai.proposal", issue_key, {"run_id": attempt, "status": result["status"]})
        return result

    def post(self, handler, path, data, legacy):
        if path == "/api/login":
            prior = _token(handler)
            if prior:
                with closing(self.workspace._connect()) as conn:
                    try:
                        identity.session_user(conn, prior)
                    except identity.AccessError:
                        pass
                    else:
                        raise identity.AccessError(409, "请先退出当前账号")
            token = identity.login(self.workspace, data.get("username"), data.get("password"))
            _set_cookie(handler, token, identity.SESSION_SECONDS)
            return {"ok": True}
        proposal = re.fullmatch(f"/api/(issues|tasks)/{ID}/ai-proposal", path)
        if proposal:
            return self._proposal(handler, *proposal.groups(), data)
        if path=='/api/assistant/answer' or path.startswith('/api/agents/') or path.startswith('/api/agent-batches/') or path=='/api/context-help/ask':
            with closing(self.workspace._connect()) as conn:
                token=_token(handler); user=identity.session_user(conn,token)
                if not hmac.compare_digest(handler.headers.get('X-CSRF-Token',''),identity.csrf(token)): identity.forbidden()
                handler._actor=user['id']
            if path=='/api/context-help/ask':return context_help.ask(self.workspace,user,data)
            if path.startswith('/api/agent-batches/'):return agent_batches.post(self.workspace,user,path,data)
            if path.startswith('/api/agents/'): return agents.post(self.workspace,user,path,data)
            return workbench.answer(self.workspace,user,data)
        with self.workspace.write() as conn:
            token = _token(handler)
            user = identity.session_user(conn, token)
            if not hmac.compare_digest(handler.headers.get("X-CSRF-Token", ""), identity.csrf(token)):
                identity.forbidden("会话操作凭据不符")
            actor = user["id"]
            handler._actor=actor
            handler._access_context=access.preflight(conn,actor,path,'POST')
            value=workbench.post(self.workspace,conn,user,path,data)
            if value is not None: return value
            special=resources.post(conn,user,path,data)
            if special is not None: return special
            if path == "/api/logout":
                identity.logout(conn, token, actor)
                _set_cookie(handler, "", 0)
                return {"ok": True}
            if path == "/api/accounts":
                _admin(user)
                key = identity.add_account(conn, data.get("username"), data.get("password"))
                identity.audit(conn, actor, None, "create_account", key)
                return {"id": key}
            match = re.fullmatch(f"/api/accounts/{ID}/status", path)
            if match:
                _admin(user)
                enabled = data.get("enabled")
                if type(enabled) is not bool or match[1] == actor:
                    raise WorkflowError("请选择其他账号和有效状态")
                if not conn.execute("UPDATE account SET enabled=? WHERE id=?", (int(enabled), match[1])).rowcount:
                    raise WorkflowError("账号不存在")
                if not enabled:
                    conn.execute("DELETE FROM session WHERE user_id=?", (match[1],))
                identity.audit(conn, actor, None, "account_status", match[1], {"enabled": enabled})
                return {"ok": True}
            if path == "/api/projects":
                _admin(user)
                return {"id": identity.create_project(conn, actor, data.get("name"))}
            if path=='/api/demo/restore':
                project=data.get('project_id')
                identity.require_manager(conn,actor,project)
                if not conn.execute('SELECT 1 FROM demo_generation WHERE project_id=? AND rowid=(SELECT MAX(rowid) FROM demo_generation)',(project,)).fetchone():
                    identity.forbidden()
                from .experience import seed
                record,_=seed(self.workspace,reset=True)
                identity.audit(conn,actor,project,'demo.restore',record['generation'])
                return {'project_id':record['project_id'],'preserved_history':True}
            match = re.fullmatch(f"/api/projects/{ID}/members", path)
            if match:
                identity.require_manager(conn,actor,match[1])
                created = conn.execute("SELECT id FROM account WHERE username=?", (data.get("username", ""),)).fetchone()
                if not created:
                    raise WorkflowError("账号不存在")
                if data.get('action')=='remove': identity.remove_member(conn,actor,match[1],created[0],data.get('role'))
                else: identity.add_member(conn, actor, match[1], created[0], data.get("role"))
                return {"ok": True}
            match=re.fullmatch(f'/api/projects/{ID}/managers',path)
            if match:
                identity.require_manager(conn,actor,match[1])
                target=conn.execute('SELECT id FROM account WHERE username=? AND enabled=1',(data.get('username'),)).fetchone()
                if not target: raise WorkflowError('有效账号不存在')
                if data.get('action')=='remove':
                    if conn.execute('SELECT COUNT(*) FROM project_manager WHERE project_id=?',(match[1],)).fetchone()[0]<=1:
                        raise WorkflowError('项目至少保留一名管理员')
                    conn.execute('DELETE FROM project_manager WHERE project_id=? AND user_id=?',(match[1],target[0]))
                else: conn.execute('INSERT OR IGNORE INTO project_manager VALUES (?,?,?,?)',(match[1],target[0],actor,resources.now()))
                identity.audit(conn,actor,match[1],'manager.change',target[0])
                return {'ok':True}
            match=re.fullmatch(f'/api/projects/{ID}/settings',path)
            if match:
                identity.require_manager(conn,actor,match[1])
                title=require_text(data,'name')
                if len(title)>100: raise WorkflowError('项目名称最多100字')
                conn.execute('UPDATE project SET name=? WHERE id=?',(title,match[1]))
                identity.audit(conn,actor,match[1],'project.settings',match[1])
                return {'ok':True}
            match = re.fullmatch(f"/api/iterations/{ID}/tasks", path)
            if match:
                if data.get('kind')=='sample' and data.get('review_policy',2)!=2:
                    raise WorkflowError('新生产任务必须采用两级审核，不能通过派工参数跳过')
                return {"id": tasks.assign(conn, actor, match[1], data)}
            match = re.fullmatch(f"/api/tasks/{ID}/(accept|decline|start|submit|begin-review|review|complete|reassign|block|unblock|report-blocker)", path)
            if match:
                return {"state": tasks.action(self.workspace, conn, user, match[1], match[2], data)}
            match = re.fullmatch(f"/api/tasks/{ID}/evaluation/(create|import|review|decide)", path)
            if match:
                return batch_results.operate(conn, user, match[1], match[2], data)
            trusted = data | {"actor": user["username"]}
            if path in ("/api/iterations", "/api/iteration-demo", "/api/issues"):
                project = _query(handler, "project")
                identity.require_role(conn, actor, project, "operations")
                if path == "/api/iteration-demo":
                    key = batches._create(conn, "商品图文一致性 · 合成协作练习", "demo")
                    for content, record in batches.demo_records():
                        batches._add_item(self.workspace, conn, key, verify_image(content), record)
                    result = {"id": key}
                else:
                    result = legacy(path, trusted)
                if path == "/api/issues":
                    conn.execute("INSERT INTO project_issue VALUES (?,?)", (result["id"], project))
                else:
                    conn.execute("INSERT INTO project_iteration VALUES (?,?)", (result["id"], project))
                identity.audit(conn, actor, project, path, result["id"])
                return result
            match = re.fullmatch(f"/api/iterations/{ID}/([a-z-]+)", path)
            if match:
                key, action = match.groups()
                project = _iteration_scope(conn, actor, key, "operations")
                if action == "publish":
                    tasks.require_publishable(conn, key)
                result = legacy(path, trusted)
                identity.audit(conn, actor, project, "iteration." + action, key)
                return result
            match = re.fullmatch(f"/api/issues/{ID}/([a-z-]+)", path)
            if match:
                key, action = match.groups()
                project = _issue_project(conn, key)
                identity.require_role(conn, actor, project, "operations")
                if conn.execute("SELECT 1 FROM iteration_item WHERE issue_id=?", (key,)).fetchone() and action != "supply":
                    identity.forbidden("请使用分派后的制作与质检任务")
                if action == "job" and data.get("mode") != "template":
                    identity.forbidden("协作服务的旧模型入口已停用")
                result = legacy(path, trusted)
                identity.audit(conn, actor, project, "issue." + action, key)
                return result
            match = re.fullmatch(f"/api/releases/{ID}/(evaluation|decision)", path)
            if match:
                self._legacy_release(conn, actor, match[1])
                return legacy(path, trusted)
            from .web import UnknownRoute
            raise UnknownRoute
