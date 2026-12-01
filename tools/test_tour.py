"""Focused, no-inference entrance test using an isolated disposable workspace."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from samplecraft import experience
from samplecraft.store import CollaborativeWorkspace
from samplecraft.web import server_for


def main():
    edge = Path(os.getenv('SAMPLECRAFT_EDGE_PATH', str(Path(os.getenv(
        'ProgramFiles(x86)', 'C:/Program Files (x86)')) / 'Microsoft/Edge/Application/msedge.exe')))
    if not edge.is_file():
        raise SystemExit('EDGE_NOT_RUN: 未找到Edge，请设置SAMPLECRAFT_EDGE_PATH')
    os.environ.update(SAMPLECRAFT_ENABLE_AGENT='0', SAMPLECRAFT_ENABLE_LIVE_MODEL='0',
                      SAMPLECRAFT_ENABLE_ASSISTANT='0', SAMPLECRAFT_ALLOW_EXTERNAL_MODEL='0',
                      SAMPLECRAFT_AGENT_CONFIG_PATH='', SAMPLECRAFT_LOCAL_MODEL='')
    qa = ROOT / '.local/qa'
    qa.mkdir(parents=True, exist_ok=True)
    folder = Path(tempfile.mkdtemp(prefix='tour-', dir=qa))
    workspace = CollaborativeWorkspace(folder / 'workspace.sqlite3')
    seed, people = experience.seed(workspace)
    (folder / 'fixture.json').write_bytes(json.dumps({
        'project': seed['project_id'], 'people': {p['role']: p for p in people}
    }).encode())
    subprocess.run(['node', str(ROOT / 'tests/tour-state.mjs')], cwd=ROOT, check=True)
    subprocess.run(['node', str(ROOT / 'tests/tour-roles.mjs')], cwd=ROOT, check=True)
    subprocess.run(['node', str(ROOT / 'tests/tour-tools.mjs')], cwd=ROOT, check=True)
    with server_for(workspace, 0, collaboration=True) as app:
        worker = threading.Thread(target=app.serve_forever)
        worker.start()
        try:
            script='tour-actions-browser.mjs' if '--actions-only' in sys.argv else 'tour-browser.mjs'
            result = subprocess.run(['node', str(ROOT / 'tests'/script),
                f'http://127.0.0.1:{app.server_port}/', str(folder), sys.executable,
                str(workspace.database), str(edge)], cwd=ROOT, capture_output=True,
                encoding='utf-8', timeout=150)
            (folder / 'browser.log').write_bytes((result.stdout + result.stderr).encode())
            print('Artifacts:', folder)
            print(result.stdout + result.stderr)
            result.check_returncode()
        finally:
            app.shutdown()
            worker.join()


if __name__ == '__main__':
    main()
