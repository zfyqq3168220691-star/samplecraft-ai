"""Additive, versioned migrations for the collaborative workspace."""

from contextlib import closing, contextmanager
from pathlib import Path
import sqlite3
import threading
import uuid

from .core import Workspace, WorkflowError, now

MIGRATIONS = (
    """
    CREATE TABLE account(id TEXT PRIMARY KEY, username TEXT UNIQUE NOT NULL, password TEXT NOT NULL,
        enabled INTEGER NOT NULL, admin INTEGER NOT NULL, created_at TEXT NOT NULL);
    CREATE TABLE session(token_hash TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES account(id),
        expires_at REAL NOT NULL);
    CREATE TABLE login_window(scope TEXT PRIMARY KEY, attempts INTEGER NOT NULL, expires_at REAL NOT NULL);
    CREATE TABLE project(id TEXT PRIMARY KEY, name TEXT NOT NULL, created_by TEXT NOT NULL REFERENCES account(id),
        created_at TEXT NOT NULL);
    CREATE TABLE project_member(project_id TEXT NOT NULL REFERENCES project(id),
        user_id TEXT NOT NULL REFERENCES account(id), role TEXT NOT NULL CHECK(role IN ('operations','production','qa','model')),
        PRIMARY KEY(project_id,user_id,role));
    CREATE TABLE project_iteration(iteration_id TEXT PRIMARY KEY REFERENCES iteration(id),
        project_id TEXT NOT NULL REFERENCES project(id));
    CREATE TABLE project_issue(issue_id TEXT PRIMARY KEY REFERENCES issue(id),
        project_id TEXT NOT NULL REFERENCES project(id));
    CREATE TABLE audit_event(id INTEGER PRIMARY KEY, actor_id TEXT REFERENCES account(id),
        project_id TEXT REFERENCES project(id), action TEXT NOT NULL, object_id TEXT NOT NULL,
        detail TEXT NOT NULL, created_at TEXT NOT NULL);
    """,
    """
    CREATE TABLE collab_task(id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES project(id),
        iteration_id TEXT NOT NULL REFERENCES iteration(id), issue_id TEXT UNIQUE REFERENCES issue(id),
        delivery_id TEXT UNIQUE REFERENCES batch_delivery(id), kind TEXT NOT NULL CHECK(kind IN ('sample','evaluation')),
        created_by TEXT NOT NULL REFERENCES account(id), assignee TEXT NOT NULL REFERENCES account(id),
        role TEXT NOT NULL CHECK(role IN ('production','model')), reviewer TEXT REFERENCES account(id),
        producer TEXT REFERENCES account(id), state TEXT NOT NULL CHECK(state IN (
            'PENDING','ACCEPTED','IN_PROGRESS','SUBMITTED','QA_REVIEW','APPROVED','REWORK','COMPLETED','DECLINED')),
        priority TEXT NOT NULL CHECK(priority IN ('normal','high')), due_at TEXT, notes TEXT NOT NULL,
        blocked TEXT, created_at TEXT NOT NULL, accepted_at TEXT, submitted_at TEXT, completed_at TEXT,
        CHECK((kind='sample' AND issue_id IS NOT NULL AND delivery_id IS NULL) OR
              (kind='evaluation' AND delivery_id IS NOT NULL AND issue_id IS NULL)));
    CREATE INDEX task_assigned ON collab_task(assignee,state);
    CREATE INDEX task_review ON collab_task(reviewer,state);
    CREATE TABLE task_event(id INTEGER PRIMARY KEY, task_id TEXT NOT NULL REFERENCES collab_task(id),
        actor_id TEXT NOT NULL REFERENCES account(id), action TEXT NOT NULL, from_state TEXT, to_state TEXT NOT NULL,
        detail TEXT NOT NULL, created_at TEXT NOT NULL);
    """,
    """
    CREATE TABLE batch_evaluation(id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES project(id),
        iteration_id TEXT NOT NULL REFERENCES iteration(id), delivery_id TEXT NOT NULL REFERENCES batch_delivery(id),
        task_id TEXT NOT NULL REFERENCES collab_task(id), manifest_sha256 TEXT NOT NULL, kind TEXT NOT NULL,
        setup TEXT NOT NULL, report TEXT, report_sha256 TEXT, review TEXT, decision TEXT,
        created_by TEXT NOT NULL REFERENCES account(id), created_at TEXT NOT NULL);
    CREATE INDEX batch_evaluation_task ON batch_evaluation(task_id);
    """,
    """
    CREATE TABLE demo_generation(id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES project(id),
        manifest TEXT NOT NULL, created_at TEXT NOT NULL);
    """,
    """
    CREATE TABLE project_manager(project_id TEXT NOT NULL REFERENCES project(id), user_id TEXT NOT NULL REFERENCES account(id),
        granted_by TEXT NOT NULL REFERENCES account(id), created_at TEXT NOT NULL, PRIMARY KEY(project_id,user_id));
    INSERT INTO project_manager SELECT id,created_by,created_by,created_at FROM project;
    INSERT INTO audit_event(actor_id,project_id,action,object_id,detail,created_at)
        SELECT created_by,id,'migration.project_manager',created_by,'{"strategy":"project_creator_only"}',created_at FROM project;
    ALTER TABLE account ADD COLUMN nickname TEXT NOT NULL DEFAULT '';
    ALTER TABLE account ADD COLUMN avatar BLOB;
    ALTER TABLE account ADD COLUMN avatar_type TEXT;
    CREATE TABLE access_event(id INTEGER PRIMARY KEY, actor_id TEXT, project_id TEXT, resource_type TEXT NOT NULL,
        resource_id TEXT NOT NULL, action TEXT NOT NULL, allowed INTEGER NOT NULL, reason TEXT NOT NULL, created_at TEXT NOT NULL);
    CREATE TABLE private_draft(task_id TEXT NOT NULL REFERENCES collab_task(id), owner TEXT NOT NULL REFERENCES account(id),
        payload TEXT NOT NULL, updated_at TEXT NOT NULL, PRIMARY KEY(task_id,owner));
    CREATE TABLE knowledge_document(id TEXT PRIMARY KEY, owner TEXT NOT NULL REFERENCES account(id), project_id TEXT REFERENCES project(id),
        document_type TEXT NOT NULL, access_scope TEXT NOT NULL, allowed_roles TEXT NOT NULL, classification TEXT NOT NULL,
        version INTEGER NOT NULL, status TEXT NOT NULL, source TEXT NOT NULL, title TEXT NOT NULL, body TEXT NOT NULL,
        task_id TEXT REFERENCES collab_task(id), created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
    CREATE TABLE knowledge_chunk(id TEXT PRIMARY KEY, document_id TEXT NOT NULL REFERENCES knowledge_document(id),
        document_version INTEGER NOT NULL, body TEXT NOT NULL);
    CREATE TABLE ai_conversation(id TEXT PRIMARY KEY, owner TEXT NOT NULL REFERENCES account(id), project_id TEXT REFERENCES project(id),
        title TEXT NOT NULL, access_scope TEXT NOT NULL DEFAULT 'private', messages TEXT NOT NULL DEFAULT '[]',
        archived INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
    CREATE TABLE conversation_attachment(id TEXT PRIMARY KEY, conversation_id TEXT NOT NULL REFERENCES ai_conversation(id),
        owner TEXT NOT NULL REFERENCES account(id), sha256 TEXT NOT NULL, media_type TEXT NOT NULL, content BLOB NOT NULL);
    """,
    """
    CREATE TABLE document_revision(document_id TEXT NOT NULL REFERENCES knowledge_document(id), version INTEGER NOT NULL,
        title TEXT NOT NULL, body TEXT NOT NULL, status TEXT NOT NULL, created_at TEXT NOT NULL,
        PRIMARY KEY(document_id,version));
    INSERT INTO document_revision SELECT id,version,title,body,status,updated_at FROM knowledge_document;
    CREATE TABLE knowledge_passage(document_id TEXT NOT NULL REFERENCES knowledge_document(id), version INTEGER NOT NULL,
        ordinal INTEGER NOT NULL, heading TEXT NOT NULL, body TEXT NOT NULL, PRIMARY KEY(document_id,version,ordinal));
    CREATE TABLE batch_guideline(iteration_id TEXT PRIMARY KEY REFERENCES iteration(id),
        document_id TEXT NOT NULL REFERENCES knowledge_document(id), version INTEGER NOT NULL,
        bound_by TEXT NOT NULL REFERENCES account(id), created_at TEXT NOT NULL);
    CREATE TABLE assistant_request(id TEXT PRIMARY KEY, owner TEXT NOT NULL REFERENCES account(id),
        conversation_id TEXT NOT NULL REFERENCES ai_conversation(id), state TEXT NOT NULL,
        reservation INTEGER NOT NULL, currency TEXT NOT NULL, created_at TEXT NOT NULL);
    ALTER TABLE ai_conversation ADD COLUMN mode TEXT NOT NULL DEFAULT 'assistant';
    """,
    """
    ALTER TABLE collab_task ADD COLUMN review_policy INTEGER NOT NULL DEFAULT 1 CHECK(review_policy IN (1,2));
    CREATE TABLE task_review_stage(task_id TEXT NOT NULL REFERENCES collab_task(id),
        version INTEGER NOT NULL, stage INTEGER NOT NULL CHECK(stage IN (1,2)),
        actor TEXT NOT NULL REFERENCES account(id), decision TEXT NOT NULL CHECK(decision IN ('APPROVE','REWORK')),
        reason TEXT NOT NULL, fields TEXT NOT NULL, created_at TEXT NOT NULL,
        PRIMARY KEY(task_id,version,stage));
    """,
    """
    CREATE TABLE agent_run(id TEXT PRIMARY KEY, owner TEXT NOT NULL REFERENCES account(id),
        project_id TEXT NOT NULL, role TEXT NOT NULL, resource_type TEXT NOT NULL, resource_id TEXT NOT NULL,
        state TEXT NOT NULL, goal TEXT NOT NULL, snapshot TEXT NOT NULL, policy TEXT NOT NULL,
        context TEXT NOT NULL, result TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
    CREATE TABLE agent_event(id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT NOT NULL REFERENCES agent_run(id),
        kind TEXT NOT NULL, detail TEXT NOT NULL, created_at TEXT NOT NULL);
    CREATE TABLE agent_call(id TEXT PRIMARY KEY, run_id TEXT NOT NULL REFERENCES agent_run(id),
        session_id TEXT NOT NULL, state TEXT NOT NULL, reservation INTEGER NOT NULL,
        input_bound INTEGER NOT NULL, output_bound INTEGER NOT NULL, usage TEXT, created_at TEXT NOT NULL);
    CREATE TABLE agent_action(id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT NOT NULL REFERENCES agent_run(id),
        actor TEXT NOT NULL, action TEXT NOT NULL, object_id TEXT NOT NULL, detail TEXT NOT NULL, created_at TEXT NOT NULL);
    """,
    """
    CREATE TABLE agent_batch(id TEXT PRIMARY KEY,owner TEXT NOT NULL REFERENCES account(id),
        project_id TEXT NOT NULL,mode TEXT NOT NULL,state TEXT NOT NULL,created_at TEXT NOT NULL,updated_at TEXT NOT NULL);
    CREATE TABLE agent_batch_item(batch_id TEXT NOT NULL REFERENCES agent_batch(id),ordinal INTEGER NOT NULL,
        resource_type TEXT NOT NULL,resource_id TEXT NOT NULL,title TEXT NOT NULL,state TEXT NOT NULL,
        run_id TEXT REFERENCES agent_run(id),error TEXT,PRIMARY KEY(batch_id,ordinal));
    """,
    """
    CREATE TABLE issue_routing(issue_id TEXT PRIMARY KEY REFERENCES issue(id),original_group TEXT NOT NULL,
        decision TEXT NOT NULL,reason TEXT NOT NULL,run_id TEXT,actor TEXT NOT NULL,evidence_sha256 TEXT NOT NULL,updated_at TEXT NOT NULL);
    CREATE TABLE help_thread(id TEXT PRIMARY KEY,owner TEXT NOT NULL REFERENCES account(id),project_id TEXT NOT NULL,
        resource_type TEXT NOT NULL,resource_id TEXT NOT NULL,resource_version INTEGER,created_at TEXT NOT NULL);
    CREATE TABLE help_message(id TEXT PRIMARY KEY,thread_id TEXT NOT NULL REFERENCES help_thread(id),role TEXT NOT NULL,
        text TEXT NOT NULL,state TEXT NOT NULL,citations TEXT NOT NULL,context_hash TEXT,usage TEXT,created_at TEXT NOT NULL);
    """,
    """
    CREATE TABLE agent_confirmation_draft(run_id TEXT PRIMARY KEY REFERENCES agent_run(id),owner TEXT NOT NULL REFERENCES account(id),
        response TEXT NOT NULL,confirmation_version TEXT NOT NULL,revision INTEGER NOT NULL,updated_at TEXT NOT NULL);
    """,
)


def backup(database, destination):
    source = Path(database).resolve()
    dest = Path(destination).resolve()
    if source == dest or not source.is_file():
        raise WorkflowError("备份要求存在的源库和独立目标")
    dest.parent.mkdir(parents=True, exist_ok=True)
    with dest.open("xb"):
        pass
    try:
        with closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)) as src:
            with closing(sqlite3.connect(dest)) as copy:
                src.backup(copy)
                if copy.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                    raise WorkflowError("备份完整性检查失败")
    except BaseException:
        dest.unlink(missing_ok=True)
        raise
    return dest


class CollaborativeWorkspace(Workspace):
    def __init__(self, database, backup_existing=True):
        path = Path(database).resolve()
        self._local = threading.local()
        self.migration_backup = None
        if path.is_file() and path.stat().st_size:
            with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as conn:
                exists = conn.execute("SELECT 1 FROM sqlite_master WHERE name='schema_migration'").fetchone()
                current = conn.execute("SELECT COALESCE(MAX(version),0) FROM schema_migration").fetchone()[0] if exists else 0
            if current > len(MIGRATIONS):
                raise WorkflowError("数据库迁移版本高于此应用版本")
            if current < len(MIGRATIONS) and backup_existing:
                destination = path.parent / "backups" / f"{path.stem}-{uuid.uuid4().hex}.sqlite3"
                self.migration_backup = backup(path, destination)
        super().__init__(path)
        with closing(self._connect()) as conn:
            if conn.execute("PRAGMA journal_mode=WAL").fetchone()[0] != "wal":
                raise WorkflowError("协作数据库需要支持 SQLite WAL 的本机磁盘")
        with self.write() as conn:
            conn.execute("CREATE TABLE IF NOT EXISTS schema_migration(version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL)")
            current = conn.execute("SELECT COALESCE(MAX(version),0) FROM schema_migration").fetchone()[0]
            for number, migration in enumerate(MIGRATIONS, 1):
                if number > current:
                    for statement in migration.strip().split(";"):
                        if statement.strip():
                            conn.execute(statement)
                    conn.execute("INSERT INTO schema_migration VALUES (?,?)", (number, now()))

    @contextmanager
    def write(self):
        existing = getattr(self._local, "conn", None)
        if existing is not None:
            yield existing
            return
        with super().write() as conn:
            self._local.conn = conn
            try:
                yield conn
            finally:
                self._local.conn = None
