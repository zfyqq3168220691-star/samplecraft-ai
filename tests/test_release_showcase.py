"""Release fixtures, snapshot recovery and read-only replay safety. No inference."""
import json
from pathlib import Path
import shutil
import tempfile
import unittest
import threading
import urllib.request
import urllib.error
from contextlib import closing
from unittest.mock import patch
from samplecraft import admin,release_showcase,agents,batches,tasks
from samplecraft.core import WorkflowError
from samplecraft.store import CollaborativeWorkspace
from tools.restore_release_showcase import restore

ROOT=Path(__file__).resolve().parents[1]

class ReleaseShowcaseTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder=Path(tempfile.mkdtemp(prefix='release-',dir=ROOT/'.local/qa'))
        source=CollaborativeWorkspace(cls.folder/'accounts.sqlite3');_,cls.roster=admin.demo(source)
        manifest=ROOT/'docs/data/showcase-december-v1.json';data=json.loads(manifest.read_bytes())
        images=cls.folder/'images'
        for b in data['batches']:
            for c in b['cases']:
                s=c['source'];target=images/s['relative_directory']/s['filename'];target.parent.mkdir(parents=True,exist_ok=True)
                shutil.copyfile(ROOT/'samplecraft/static/release-images'/s['filename'],target)
                shutil.copyfile(ROOT/'docs/data/release-image-provenance'/s['source_metadata'],target.parent/s['source_metadata'])
        cls.ws,cls.pack=release_showcase.create(cls.folder/'workspace.sqlite3',source.database,manifest,images)
        cls.snapshot=release_showcase.freeze(cls.ws,cls.pack,cls.folder/'frozen')

    def test_counts_sources_and_foreign_keys(self):
        p=self.pack;self.assertEqual(len(p['batches']),10);self.assertTrue(all(b['count']==12 for b in p['batches']))
        with closing(self.ws._connect()) as c:
            self.assertEqual(c.execute('SELECT COUNT(*) FROM issue').fetchone()[0],120)
            self.assertEqual(c.execute('SELECT COUNT(*) FROM asset').fetchone()[0],24)
            self.assertEqual(c.execute('PRAGMA foreign_key_check').fetchall(),[])
            for b in p['batches']:
                self.assertEqual(c.execute('SELECT COUNT(DISTINCT i.asset_hash) FROM issue i JOIN iteration_item x ON i.id=x.issue_id WHERE x.iteration_id=?',(b['id'],)).fetchone()[0],12)
            for row in c.execute('SELECT evidence FROM issue'):
                e=json.loads(row[0]);self.assertEqual(e['record_kind'],'synthetic_control');self.assertEqual(e['reference_status'],'NOT_HUMAN_CONFIRMED')

    def test_stage_coverage_and_variants(self):
        with closing(self.ws._connect()) as c:
            counts=dict(c.execute('SELECT state,COUNT(*) FROM collab_task GROUP BY state').fetchall())
            for state in ('PENDING','IN_PROGRESS','SUBMITTED','QA_REVIEW','REWORK','APPROVED','COMPLETED'):self.assertGreater(counts.get(state,0),1)
            fields={json.loads(row[0])[0] for row in c.execute("SELECT fields FROM task_review_stage WHERE decision='REWORK'")}
            self.assertEqual(fields,{'caption','contrast','evidence'})
            kinds={json.loads(row[0]).get('scenario_kind') for row in c.execute('SELECT evidence FROM issue')}
            self.assertTrue({'reference_conflict','occluded_unknown'}.issubset(kinds))
            self.assertGreater(c.execute("SELECT COUNT(*) FROM task_review_stage WHERE reason LIKE '%多个变量%'").fetchone()[0],0)
            self.assertGreater(c.execute('SELECT COUNT(*) FROM sample_version WHERE version=2').fetchone()[0],5)
            self.assertEqual(c.execute('SELECT COUNT(*) FROM batch_delivery').fetchone()[0],3)
            self.assertEqual(c.execute("SELECT COUNT(*) FROM collab_task WHERE kind='evaluation'").fetchone()[0],3)
            self.assertEqual(c.execute("SELECT COUNT(*) FROM collab_task WHERE kind='evaluation' AND state='COMPLETED'").fetchone()[0],1)

    def test_documents_have_two_versions_and_are_bound(self):
        with closing(self.ws._connect()) as c:
            self.assertEqual(c.execute('SELECT COUNT(*) FROM document_revision').fetchone()[0],4)
            self.assertEqual(c.execute('SELECT COUNT(*) FROM batch_guideline WHERE version=2').fetchone()[0],10)
            for row in c.execute('SELECT body FROM knowledge_document'):self.assertGreater(len(row[0]),4500)

    def test_logins_are_preserved_without_copying_sessions(self):
        with closing(self.ws._connect()) as c:
            self.assertEqual(c.execute('SELECT COUNT(*) FROM session').fetchone()[0],0)
            for account in self.roster:
                token=__import__('samplecraft.identity',fromlist=['login']).login(self.ws,account['username'],account['password'])
                self.assertTrue(token)

    def test_replay_cannot_call_model_or_apply_business_changes(self):
        with patch.object(agents,'_launch') as launch:
            for replay in self.pack['agent_replays']:
                user=next(x for x in self.roster if x['role']==replay['role'])
                with closing(self.ws._connect()) as c:
                    result=agents.status(c,user,replay['id']);self.assertTrue(result['replay_only']);self.assertEqual(result['calls'],0)
                for action in ('resume','adopt','cancel'):
                    with self.assertRaisesRegex(WorkflowError,'只读流程回放'):agents.command(self.ws,user,replay['id'],action,{'confirm':True,'response':'确认'})
                with self.assertRaisesRegex(WorkflowError,'只读流程回放'):agents.save_confirmation(self.ws,user,replay['id'],{})
            launch.assert_not_called()
        with closing(self.ws._connect()) as c:
            self.assertEqual(c.execute('SELECT COUNT(*) FROM agent_call').fetchone()[0],0)

    def test_snapshot_restore_is_new_and_reproducible(self):
        output=self.folder/'restored';path=restore(self.snapshot,output)
        with self.assertRaises(WorkflowError):restore(self.snapshot,output)
        with closing(CollaborativeWorkspace(path)._connect()) as c:
            self.assertEqual(c.execute('SELECT COUNT(*) FROM issue').fetchone()[0],120)
            self.assertEqual(c.execute('SELECT COUNT(*) FROM agent_call').fetchone()[0],0)

    def test_unfinished_batch_cannot_publish(self):
        with closing(self.ws._connect()) as c:
            with self.assertRaises(WorkflowError):tasks.require_publishable(c,self.pack['batches'][3]['id'])

    def test_completed_deliveries_have_full_two_stage_reviews(self):
        with closing(self.ws._connect()) as c:
            for b in self.pack['batches'][7:]:
                tasks.require_publishable(c,b['id'])
                row=c.execute('SELECT manifest FROM batch_delivery WHERE iteration_id=?',(b['id'],)).fetchone()
                payload=json.loads(row[0]);self.assertEqual(len(payload['members']),12)
                self.assertTrue(all(m['source']['record_kind']=='synthetic_control' for m in payload['members']))

    def test_all_24_public_photographs_are_served_with_exact_hashes(self):
        from samplecraft.web import server_for
        from samplecraft.core import digest
        sources=json.loads((ROOT/'docs/data/RELEASE_IMAGE_SOURCES.json').read_bytes())['sources']
        with server_for(self.ws,0,collaboration=True) as app:
            worker=threading.Thread(target=app.serve_forever);worker.start()
            try:
                for s in sources:
                    response=urllib.request.urlopen(f'http://127.0.0.1:{app.server_port}/release-images/'+s['filename'])
                    self.assertEqual(digest(response.read()),s['sha256'])
                with self.assertRaises(urllib.error.HTTPError):urllib.request.urlopen(f'http://127.0.0.1:{app.server_port}/release-images/not-registered.jpg')
            finally:app.shutdown();worker.join()
