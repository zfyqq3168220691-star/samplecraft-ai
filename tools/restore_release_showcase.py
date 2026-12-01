"""Restore to a NEW local directory. Never replace a live DB or reset model budgets."""
import argparse,json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from samplecraft.core import WorkflowError,digest
from samplecraft.store import backup

def restore(snapshot,output):
    source=Path(snapshot).resolve();target=Path(output).resolve()
    if not source.is_relative_to(ROOT/'.local') or not target.is_relative_to(ROOT/'.local') or target.exists():
        raise WorkflowError('仅允许项目.local内快照恢复到全新目录，禁止覆盖')
    manifest=json.loads((source.parent/'manifest.json').read_bytes())
    if digest(source.read_bytes())!=manifest['snapshot_sha256']:raise WorkflowError('快照哈希与登记不符')
    target.mkdir(parents=True);backup(source,target/'workspace.sqlite3')
    (target/'restore.json').write_bytes(json.dumps({'source':str(source),'new_database':str(target/'workspace.sqlite3'),'model_budget_reset':False},indent=2).encode())
    return target/'workspace.sqlite3'

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--snapshot',required=True);p.add_argument('--output',required=True);a=p.parse_args()
    print(restore(a.snapshot,a.output))
