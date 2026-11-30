"""Local account, session and project authorization."""

import hashlib
import hmac
import re
import secrets
import time
import uuid

from .core import WorkflowError, canonical, now, require_text

ROLES = ("operations", "production", "qa", "model")
SESSION_SECONDS = 8 * 3600


class AccessError(WorkflowError):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def forbidden(message="无权访问此项目或对象"):
    raise AccessError(403, message)


def _hash(text):
    return hashlib.sha256(text.encode()).hexdigest()


def _secret(password, salt):
    return hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=16384, r=8, p=1).hex()


def add_account(conn, username, password, admin=False):
    username = require_text({"用户名": username}, "用户名").lower()
    if not re.fullmatch(r"[a-z0-9][a-z0-9_.-]{2,39}", username):
        raise WorkflowError("用户名须为 3 至 40 位字母、数字、点或短线")
    if not isinstance(password, str) or not 12 <= len(password) <= 200:
        raise WorkflowError("密码须为 12 至 200 个字符")
    if conn.execute("SELECT 1 FROM account WHERE username=?", (username,)).fetchone():
        raise WorkflowError("用户名已存在")
    salt = secrets.token_hex(16)
    account = uuid.uuid4().hex
    conn.execute("INSERT INTO account(id,username,password,enabled,admin,created_at) VALUES (?,?,?,?,?,?)",
                 (account, username, salt + ":" + _secret(password, salt), 1, int(admin), now()))
    return account


def audit(conn, actor, project, action, obj, detail=None):
    conn.execute("INSERT INTO audit_event(actor_id,project_id,action,object_id,detail,created_at) VALUES (?,?,?,?,?,?)",
                 (actor, project, action, obj, canonical(detail or {}), now()))


def login(workspace, username, password):
    name = username.strip().lower() if isinstance(username, str) else ""
    supplied = password if isinstance(password, str) and len(password) <= 200 else ""
    stamp = time.time()
    scopes = ("all", "user:" + _hash(name[:200]))
    with workspace.write() as conn:
        conn.execute("DELETE FROM login_window WHERE expires_at <= ?", (stamp,))
        conn.execute("DELETE FROM session WHERE expires_at <= ?", (stamp,))
        for scope, limit in zip(scopes, (40, 5)):
            record = conn.execute("SELECT attempts FROM login_window WHERE scope=?", (scope,)).fetchone()
            if record and record[0] >= limit:
                raise AccessError(429, "登录失败过多，请稍后重试")
        user = conn.execute("SELECT * FROM account WHERE username=?", (name,)).fetchone()
        salt, hashed = user["password"].split(":") if user else ("0" * 32, "0" * 64)
        ok = hmac.compare_digest(_secret(supplied, salt), hashed) and user and user["enabled"]
        if ok:
            conn.execute("DELETE FROM login_window WHERE scope=?", (scopes[1],))
            token = secrets.token_urlsafe(32)
            conn.execute("INSERT INTO session VALUES (?,?,?)", (_hash(token), user["id"], stamp + SESSION_SECONDS))
            audit(conn, user["id"], None, "login", user["id"])
            return token
        for scope in scopes:
            conn.execute("""INSERT INTO login_window VALUES (?,1,?)
                ON CONFLICT(scope) DO UPDATE SET attempts=attempts+1""", (scope, stamp + 900))
    raise AccessError(401, "用户名或密码错误")


def session_user(conn, token):
    if not isinstance(token, str) or not re.fullmatch(r"[\w-]{43}", token, re.ASCII):
        raise AccessError(401, "请登录")
    row = conn.execute("""SELECT a.id,a.username,a.admin,a.nickname,(a.avatar IS NOT NULL) AS has_avatar FROM session s JOIN account a ON a.id=s.user_id
        WHERE s.token_hash=? AND s.expires_at>? AND a.enabled=1""", (_hash(token), time.time())).fetchone()
    if not row:
        raise AccessError(401, "会话已失效，请登录")
    return dict(row)


def csrf(token):
    return _hash("samplecraft-csrf:" + token)


def logout(conn, token, actor):
    conn.execute("DELETE FROM session WHERE token_hash=?", (_hash(token),))
    audit(conn, actor, None, "logout", actor)


def roles(conn, user, project):
    return {row[0] for row in conn.execute("""SELECT m.role FROM project_member m JOIN account a ON a.id=m.user_id
        WHERE m.project_id=? AND m.user_id=? AND a.enabled=1""", (project, user))}


def require_role(conn, user, project, *allowed):
    granted = roles(conn, user, project)
    if not granted.intersection(allowed):
        forbidden()
    return granted


def create_project(conn, actor, name):
    title = require_text({"项目名称": name}, "项目名称")
    if len(title) > 100:
        raise WorkflowError("项目名称最多 100 字")
    key = uuid.uuid4().hex
    conn.execute("INSERT INTO project VALUES (?,?,?,?)", (key, title, actor, now()))
    conn.execute("INSERT INTO project_manager VALUES (?,?,?,?)", (key, actor, actor, now()))
    audit(conn, actor, key, "create_project", key)
    return key


def add_member(conn, actor, project, user_id, role):
    require_manager(conn,actor,project)
    if role not in ROLES or not conn.execute("SELECT 1 FROM account WHERE id=? AND enabled=1", (user_id,)).fetchone():
        raise WorkflowError("岗位或有效账号不存在")
    conn.execute("INSERT OR IGNORE INTO project_member VALUES (?,?,?)", (project, user_id, role))
    audit(conn, actor, project, "add_member", user_id, {"role": role})


def is_manager(conn, user, project):
    return bool(conn.execute('SELECT 1 FROM project_manager m JOIN account a ON a.id=m.user_id '
        'WHERE m.project_id=? AND m.user_id=? AND a.enabled=1',(project,user)).fetchone())


def require_manager(conn,user,project):
    from .access import require
    require(conn,user,'project',project,'manage')


def remove_member(conn,actor,project,user,role=None):
    require_manager(conn,actor,project)
    if role is not None and role not in ROLES:
        raise WorkflowError('工作身份无效')
    if role is None and is_manager(conn,user,project):
        if conn.execute('SELECT COUNT(*) FROM project_manager WHERE project_id=?',(project,)).fetchone()[0]<=1:
            raise WorkflowError('项目至少保留一名管理员')
        conn.execute('DELETE FROM project_manager WHERE project_id=? AND user_id=?',(project,user))
    conn.execute('DELETE FROM project_member WHERE project_id=? AND user_id=?'+(' AND role=?' if role else ''),
        (project,user,role) if role else (project,user))
    audit(conn,actor,project,'remove_member',user,{'role':role})
