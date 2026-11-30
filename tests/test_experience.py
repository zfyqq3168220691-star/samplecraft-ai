import json
import tempfile
import unittest
from pathlib import Path
from samplecraft import experience, tasks, batches
from samplecraft.store import CollaborativeWorkspace


class ExperienceTest(unittest.TestCase):
    def test_idempotent_complete_business_states_and_synthetic_sources(self):
        with tempfile.TemporaryDirectory() as root:
            ws=CollaborativeWorkspace(Path(root)/'demo.sqlite3')
            record,_=experience.seed(ws)
            again,people=experience.seed(ws)
            self.assertEqual(record,again); self.assertEqual(people,[])
            with ws.write() as conn:
                self.assertEqual(conn.execute('SELECT COUNT(*) FROM demo_generation').fetchone()[0],1)
                states={r[0] for r in conn.execute('SELECT state FROM collab_task')}
                self.assertTrue({'PENDING','IN_PROGRESS','SUBMITTED','QA_REVIEW','APPROVED','REWORK','COMPLETED'}<=states)
                self.assertGreater(conn.execute('SELECT COUNT(*) FROM task_event').fetchone()[0],30)
                self.assertEqual(conn.execute('SELECT COUNT(*) FROM batch_delivery').fetchone()[0],3)
                for row in conn.execute('SELECT evidence FROM issue'):
                    self.assertEqual(json.loads(row[0])['observation_kind'],'synthetic_demo')
                for role in ['production','qa','model']:
                    actor=conn.execute('SELECT id FROM account WHERE username=?',('demo-'+role,)).fetchone()[0]
                    visible=tasks.available(conn,actor,record['project_id'])
                    self.assertTrue(any(t['state']!='COMPLETED' for t in visible),role)

    def test_reset_preserves_old_generations_and_user_added_data(self):
        with tempfile.TemporaryDirectory() as root:
            ws=CollaborativeWorkspace(Path(root)/'demo.sqlite3')
            old,_=experience.seed(ws)
            raw,info=next(batches.demo_records())
            user_issue=ws.intake_bytes(raw,info | {'title':'User-owned upload'})
            new,_=experience.seed(ws,reset=True)
            self.assertNotEqual(old['project_id'],new['project_id'])
            self.assertEqual(ws.inspect(user_issue)['evidence']['title'],'User-owned upload')
            self.assertEqual(batches.inspect(ws,old['iterations'][0])['id'],old['iterations'][0])
