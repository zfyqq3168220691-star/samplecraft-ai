"""Append only the approved 2x12 showcase pack. Backup and preserve existing rows."""
import argparse,json,sys
from pathlib import Path
from contextlib import closing
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from samplecraft import showcase_data,store
from samplecraft.core import WorkflowError

PRESERVE=('account','iteration','iteration_item','collab_task','sample_version','review','task_review_stage',
    'private_draft','knowledge_document','document_revision','ai_conversation','conversation_attachment')


def run(database,project,manifest,images,output):
    out=Path(output);out.mkdir(parents=True,exist_ok=True);ws=store.CollaborativeWorkspace(database)
    with closing(ws._connect()) as conn:
        original={t:{repr(tuple(r)) for r in conn.execute('SELECT * FROM '+t)} for t in PRESERVE}
    backup=store.backup(ws.database,out/'before-append.sqlite3')
    with ws.write() as conn:
        result=showcase_data.append(ws,project,manifest,images)
        for t,rows in original.items():
            after={repr(tuple(r)) for r in conn.execute('SELECT * FROM '+t)}
            if not rows.issubset(after) or t=='account' and rows!=after:raise WorkflowError('原记录保护核验失败：'+t)
        if conn.execute('PRAGMA foreign_key_check').fetchall():raise WorkflowError('外键检查失败')
        result.update(backup=str(backup),old_rows_unchanged=True,existing_accounts_preserved=True)
    (out/'append-result.json').write_bytes(json.dumps(result,ensure_ascii=False,indent=2).encode('utf-8'))
    print(json.dumps({'new_batches':len(result['batches']),'new_records':sum(b['count'] for b in result['batches']),
        'old_rows_unchanged':True,'backup':str(backup),'model_calls':0},ensure_ascii=False))
    return result


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--db',required=True);p.add_argument('--project',required=True)
    p.add_argument('--manifest',required=True);p.add_argument('--images',required=True);p.add_argument('--output',required=True)
    p.add_argument('--confirm-append-showcase',action='store_true');a=p.parse_args()
    if not a.confirm_append_showcase:p.error('需要明确确认仅追加受控展示资料')
    run(a.db,a.project,a.manifest,a.images,a.output)
