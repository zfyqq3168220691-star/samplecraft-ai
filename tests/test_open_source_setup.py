"""Clean-checkout showcase setup; no private source database or model required."""
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from contextlib import closing
from tools.setup_showcase import ROOT, setup
from samplecraft.core import WorkflowError


class OpenSourceSetupTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        base = ROOT / '.local/qa'
        base.mkdir(parents=True, exist_ok=True)
        cls.folder = Path(tempfile.mkdtemp(prefix='open-source-', dir=base)) / 'demo'
        cls.pack, cls.roster = setup(cls.folder)

    def test_complete_offline_showcase(self):
        with closing(sqlite3.connect(self.folder / 'workspace.sqlite3')) as conn:
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM account').fetchone()[0], 6)
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM issue').fetchone()[0], 120)
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM asset').fetchone()[0], 24)
            self.assertEqual(conn.execute('PRAGMA foreign_key_check').fetchall(), [])
        self.assertEqual(len(self.pack['batches']), 10)
        self.assertEqual(self.pack['model_calls'], 0)
        self.assertTrue((self.folder / 'snapshot/manifest.json').is_file())

    def test_local_accounts_are_fresh_and_numbered_by_role(self):
        roster = json.loads((self.folder / 'accounts.json').read_bytes())
        self.assertEqual(len(roster), 6)
        self.assertEqual(len({p['password'] for p in roster}), 6)
        self.assertEqual({p['role'] for p in roster}, {'operations', 'production', 'qa', 'model',
                                                     'platform_admin', 'project_admin'})
        self.assertTrue(all(len(p['password']) >= 20 for p in roster))

    def test_existing_work_is_not_overwritten(self):
        original = (self.folder / 'accounts.json').read_bytes()
        with self.assertRaises(WorkflowError):
            setup(self.folder)
        self.assertEqual((self.folder / 'accounts.json').read_bytes(), original)

    def test_private_outputs_cannot_enter_tracked_directory(self):
        with self.assertRaises(WorkflowError):
            setup(ROOT / 'public-demo-must-not-exist')
        self.assertFalse((ROOT / 'public-demo-must-not-exist').exists())
