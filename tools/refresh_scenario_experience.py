"""One-off, explicitly confirmed replacement of registered demo business data.

Online backup first; refuses unregistered batches, real observations, private task
drafts, task knowledge or model jobs. Preserves accounts, profiles, sessions,
conversations and uploads. No model calls.
"""
import argparse
import hashlib
import json
import sys
from contextlib import closing
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from samplecraft import scenario_data, store, identity
from samplecraft.core import canonical, now, WorkflowError

PRIVATE_TABLES=('account','session','project_member','project_manager','private_draft',
    'knowledge_document','knowledge_chunk','ai_conversation','conversation_attachment','assistant_request')


def fingerprints(conn):
    return {t:hashlib.sha256(repr([tuple(r) for r in conn.execute('SELECT * FROM '+t+' ORDER BY rowid')]).encode()).hexdigest()
        for t in PRIVATE_TABLES}


def replace_demo(workspace, image_directory, output):
    output=Path(output);output.mkdir(parents=True,exist_ok=True)
    with closing(workspace._connect()) as conn:
        prior=conn.execute('SELECT * FROM demo_generation ORDER BY rowid DESC LIMIT 1').fetchone()
        if not prior:raise WorkflowError('没有登记的旧演示，不可重复清理')
        record=json.loads(prior['manifest']);project=record['project_id'];ids=record['iterations']
        if not ids:raise WorkflowError('旧演示登记为空')
        marks=','.join('?' for _ in ids)
        actual={r[0] for r in conn.execute('SELECT iteration_id FROM project_iteration WHERE project_id=?',(project,))}
        if set(ids)!=actual:raise WorkflowError('项目内存在非登记批次，停止自动替换')
        oldissues=list(conn.execute(f'SELECT issue_id FROM iteration_item WHERE iteration_id IN ({marks})',ids))
        if not oldissues:raise WorkflowError('原演示没有成员，不可视为空集合通过')
        for row in oldissues:
            evidence=json.loads(conn.execute('SELECT evidence FROM issue WHERE id=?',row).fetchone()[0])
            if evidence.get('observation_kind')!='synthetic_demo':raise WorkflowError('旧批次存在非合成记录')
        taskids={r[0] for r in conn.execute(f'SELECT id FROM collab_task WHERE iteration_id IN ({marks})',ids)}
        if taskids!=set(record['tasks']):raise WorkflowError('旧批次存在非登记任务')
        for table in ('private_draft','knowledge_document'):
            if any(conn.execute('SELECT 1 FROM '+table+' WHERE task_id=?',(t,)).fetchone() for t in taskids):
                raise WorkflowError('旧任务关联私人草稿或知识资料，需单独整理')
        if any(conn.execute('SELECT 1 FROM production_job WHERE issue_id=?',i).fetchone() or
            conn.execute('SELECT 1 FROM release WHERE issue_id=?',i).fetchone() for i in oldissues):
            raise WorkflowError('旧演示关联生成任务或独立交付，停止自动清理')
        found={r[0] for r in conn.execute(f'SELECT id FROM batch_evaluation WHERE iteration_id IN ({marks})',ids)}
        if found!=set(record['evaluations']):raise WorkflowError('旧演示关联非登记评价')
        before=fingerprints(conn)
    backup=store.backup(workspace.database,output/'before-replacement.sqlite3')
    (output/'old-demo-manifest.json').write_bytes(canonical(record).encode('utf-8'))
    with workspace.write() as conn:
        # Recheck private preservation under the transaction before any DELETE.
        if fingerprints(conn)!=before:raise WorkflowError('备份后个人数据已变化，请重新审计')
        for table in ('batch_evaluation','task_event','collab_task'):
            if table=='task_event':
                conn.execute(f'DELETE FROM task_event WHERE task_id IN (SELECT id FROM collab_task WHERE iteration_id IN ({marks}))',ids)
            else:conn.execute(f'DELETE FROM {table} WHERE iteration_id IN ({marks})',ids)
        for table in ('batch_delivery','batch_guideline','import_pending','iteration_item','issue_group','project_iteration'):
            conn.execute(f'DELETE FROM {table} WHERE iteration_id IN ({marks})',ids)
        conn.execute(f'DELETE FROM iteration WHERE id IN ({marks})',ids)
        for row in oldissues:
            for table in ('issue_hold','review','sample_version'):conn.execute(f'DELETE FROM {table} WHERE issue_id=?',row)
            conn.execute('DELETE FROM issue WHERE id=?',row)
        # Delete only the former demo's orphaned assets, never attachments or other assets.
        with closing(__import__('sqlite3').connect(backup)) as saved:
            hashes=[r[0] for r in saved.execute(f'SELECT i.asset_hash FROM issue i JOIN iteration_item b ON b.issue_id=i.id WHERE b.iteration_id IN ({marks})',ids)]
        for value in hashes:conn.execute('DELETE FROM asset WHERE hash=? AND NOT EXISTS(SELECT 1 FROM issue WHERE asset_hash=?)',(value,value))
        conn.execute('DELETE FROM demo_generation WHERE id=?',(prior['id'],))
        conn.execute('UPDATE project SET name=? WHERE id=?',('视觉语言数据生产',project))
        if fingerprints(conn)!=before:raise WorkflowError('私人资料保护核验失败')
        scenario=scenario_data.seed(workspace,project,image_directory)
        after=fingerprints(conn)
        if any(after[t]!=before[t] for t in PRIVATE_TABLES if t not in ('knowledge_document',)):
            raise WorkflowError('账号或私人资源发生非预期变化')
        if conn.execute('PRAGMA foreign_key_check').fetchall():raise WorkflowError('外键检查失败')
        result={'created_at':now(),'backup':str(backup),'removed_registered_batches':len(ids),
            'removed_control_records':len(oldissues),'account_and_private_resources_preserved':True,
            'new_batches':len(scenario['iterations']),'new_images':len(scenario['sources']),
            'new_guidelines':len(scenario['guidelines']),'model_calls':0,'cost':0,'scenario':scenario}
    (output/'replacement.json').write_bytes(json.dumps(result,ensure_ascii=False,indent=2).encode('utf-8'))
    return result


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--db',required=True);parser.add_argument('--images',required=True)
    parser.add_argument('--output',required=True);parser.add_argument('--confirm-replace-registered-demo',action='store_true')
    args=parser.parse_args()
    if not args.confirm_replace_registered_demo:parser.error('需要明确确认仅替换已登记演示数据')
    result=replace_demo(store.CollaborativeWorkspace(args.db),args.images,args.output)
    print(json.dumps({k:v for k,v in result.items() if k!='scenario'},ensure_ascii=False,indent=2))
