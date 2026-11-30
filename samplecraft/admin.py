"""Local administrator initialization and team demo management."""

import argparse
import getpass
import secrets
import sqlite3
from contextlib import closing
from pathlib import Path

from . import identity
from .core import WorkflowError, canonical
from .store import CollaborativeWorkspace, backup


def demo(workspace):
    roster = []
    with workspace.write() as conn:
        if conn.execute("SELECT 1 FROM account").fetchone():
            raise WorkflowError("测试账号初始化要求独立的空库")
        for role in (*identity.ROLES,'project_admin','platform_admin'):
            name = "demo-" + role
            password = secrets.token_urlsafe(18)
            key = identity.add_account(conn, name, password, admin=role=='platform_admin')
            roster.append({"id": key, "username": name, "role": role, "password": password})
        manager=next(row for row in roster if row['role']=='project_admin')['id']
        project = identity.create_project(conn, manager, "合成演示项目 · 测试专用")
        for member in roster:
            if member['role'] in identity.ROLES:
                identity.add_member(conn, manager, project, member["id"], member["role"])
    return project, roster


def legacy_allowed(database):
    if not database.is_file():
        return True
    with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as conn:
        return not conn.execute("SELECT 1 FROM sqlite_master WHERE name='schema_migration'").fetchone()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, required=True)
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("init").add_argument("--username", required=True)
    commands.add_parser("demo").add_argument("--confirm", required=True)
    commands.add_parser("backup").add_argument("--out", type=Path, required=True)
    commands.add_parser("migrate")
    experience_parser=commands.add_parser('experience')
    experience_parser.add_argument('--confirm',required=True)
    experience_parser.add_argument('--reset',action='store_true')
    claim = commands.add_parser("claim-legacy")
    claim.add_argument("--project", required=True)
    claim.add_argument("--by", required=True)
    claim.add_argument("--confirm", required=True)
    args = parser.parse_args()
    try:
        if args.action == "backup":
            print(backup(args.db, args.out))
            return
        if args.action == "demo" and (args.confirm != "SYNTHETIC_DEMO" or args.db.exists()):
            raise WorkflowError("测试账号初始化需要 SYNTHETIC_DEMO 和一个新库")
        workspace = CollaborativeWorkspace(args.db)
        if workspace.migration_backup:
            print(f"迁移前备份 {workspace.migration_backup}")
        if args.action=='experience':
            if args.confirm!='SYNTHETIC_DEMO': raise WorkflowError('请确认 SYNTHETIC_DEMO')
            from .experience import seed
            record,roster=seed(workspace,reset=args.reset)
            print(canonical(record))
            for member in roster:
                print(f"测试账号 {member['username']}  临时密码 {member['password']}")
        elif args.action == "init":
            password = getpass.getpass("管理员密码（不回显）: ")
            if password != getpass.getpass("再次输入密码: "):
                raise WorkflowError("两次输入不同")
            with workspace.write() as conn:
                if conn.execute("SELECT 1 FROM account").fetchone():
                    raise WorkflowError("已有账号，请在已登录的管理页创建其他账号")
                key = identity.add_account(conn, args.username, password, admin=True)
                identity.audit(conn, key, None, "bootstrap", key)
            print("管理员已创建")
        elif args.action == "demo":
            _, roster = demo(workspace)
            for member in roster:
                print(f"测试账号 {member['username']}  临时密码 {member['password']}")
        elif args.action == "claim-legacy":
            if args.confirm != "CLAIM_ALL_UNASSIGNED":
                raise WorkflowError("请确认 CLAIM_ALL_UNASSIGNED")
            with workspace.write() as conn:
                actor = conn.execute("SELECT id FROM account WHERE username=? AND admin=1 AND enabled=1",
                                     (args.by,)).fetchone()
                if not actor or not conn.execute("SELECT 1 FROM project WHERE id=?", (args.project,)).fetchone():
                    raise WorkflowError("项目或管理员不存在")
                identity.require_role(conn, actor[0], args.project, "operations")
                iterations = conn.execute("""INSERT OR IGNORE INTO project_iteration
                    SELECT id,? FROM iteration""", (args.project,)).rowcount
                issues = conn.execute("""INSERT OR IGNORE INTO project_issue SELECT id,? FROM issue
                    WHERE NOT EXISTS(SELECT 1 FROM iteration_item WHERE issue_id=issue.id)""", (args.project,)).rowcount
                identity.audit(conn, actor[0], args.project, "claim_legacy", args.project,
                               {"iterations": iterations, "standalone_issues": issues})
            print(f"已关联 {iterations} 个迭代，{issues} 条单条记录")
    except (ValueError, OSError, sqlite3.Error) as exc:
        parser.exit(2, f"{exc}\n")


if __name__ == "__main__":
    main()
