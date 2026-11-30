import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from samplecraft import experience,tasks
from samplecraft.store import CollaborativeWorkspace

ROOT=Path(__file__).resolve().parents[1]


class TaskListTest(unittest.TestCase):
    def test_filters_pagination_and_role_actions(self):
        result=subprocess.run(['node','tests/workspace-lists.mjs'],cwd=ROOT,capture_output=True,encoding='utf8',timeout=15)
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)
        self.assertIn('24 rows',result.stdout)

    def test_summaries_have_real_titles_versions_dates_without_blind_identity_or_drafts(self):
        with tempfile.TemporaryDirectory() as root:
            ws=CollaborativeWorkspace(Path(root)/'lists.sqlite3')
            seed,people=experience.seed(ws)
            actors={p['role']:p['id'] for p in people}
            with ws.write() as conn:
                rows=tasks.available(conn,actors['qa'],seed['project_id'])
                self.assertEqual(len(rows),15)
                self.assertGreater(len({r['task_title'] for r in rows}),5)
                self.assertTrue(any(r['version']==2 for r in rows))
                for row in rows:
                    self.assertTrue(row['updated_at'])
                    self.assertNotIn('_source_evidence',row)
                    self.assertNotIn('private_draft',row)
                    self.assertIsNone(row['assignee'])
                    self.assertEqual(row['assignee_name'],'盲审已隐藏')
                    expected=json.loads(conn.execute('SELECT evidence FROM issue WHERE id=?',(row['issue_id'],)).fetchone()[0])
                    self.assertEqual(row['task_title'],expected['title'])
                self.assertGreater(len(tasks.available(conn,actors['operations'],seed['project_id'])),len(rows))
