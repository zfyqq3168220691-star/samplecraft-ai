"""Focused release acceptance in generated, disposable databases. Zero model calls."""
import json,os,subprocess,sys,threading
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT),str(ROOT/'tests')]
from samplecraft.web import server_for
from test_release_showcase import ReleaseShowcaseTest

def main():
    os.environ.update(SAMPLECRAFT_ENABLE_AGENT='0',SAMPLECRAFT_ENABLE_LIVE_MODEL='0',SAMPLECRAFT_ENABLE_ASSISTANT='0',SAMPLECRAFT_ALLOW_EXTERNAL_MODEL='0',SAMPLECRAFT_AGENT_CONFIG_PATH='')
    edge=Path(os.getenv('SAMPLECRAFT_EDGE_PATH',str(Path(os.getenv('ProgramFiles(x86)','C:/Program Files (x86)'))/'Microsoft/Edge/Application/msedge.exe')))
    if not edge.is_file():raise SystemExit('EDGE_NOT_RUN: missing Edge')
    ReleaseShowcaseTest.setUpClass();ws,pack=ReleaseShowcaseTest.ws,ReleaseShowcaseTest.pack;folder=ReleaseShowcaseTest.folder
    people={p['role']:p for p in ReleaseShowcaseTest.roster}
    (folder/'fixture.json').write_bytes(json.dumps({'project':pack['project_id'],'people':people}).encode())
    (folder/'pack.json').write_bytes(json.dumps(pack).encode())
    with server_for(ws,0,collaboration=True) as app:
        t=threading.Thread(target=app.serve_forever);t.start()
        try:
            for script in (('unified-overview.mjs',) if '--unified-only' in sys.argv else ('release-browser.mjs',) if '--platform-only' in sys.argv else ('tour-browser.mjs','release-browser.mjs')):
                # Distinct browser profiles prevent lock interference and preserve previous evidence.
                out=folder/script.replace('.mjs','');out.mkdir()
                for name in ('fixture.json','pack.json'):(out/name).write_bytes((folder/name).read_bytes())
                p=subprocess.run(['node',str(ROOT/'tests'/script),f'http://127.0.0.1:{app.server_port}/',str(out),sys.executable,str(ws.database),str(edge)],cwd=ROOT,capture_output=True,encoding='utf-8',timeout=180)
                (out/'browser.log').write_bytes((p.stdout+p.stderr).encode());print(p.stdout+p.stderr);p.check_returncode()
            print('Artifacts:',folder)
        finally:app.shutdown();t.join()

if __name__=='__main__':main()
