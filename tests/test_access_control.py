import base64
import io
import json
import sqlite3
import tempfile
import threading
import unittest
from contextlib import closing
from http.client import HTTPConnection
from pathlib import Path
from PIL import Image
from samplecraft import access,experience,identity,resources,copilot,batches
from samplecraft.core import canonical,WorkflowError,Workspace
from samplecraft.store import CollaborativeWorkspace,MIGRATIONS
from samplecraft.web import server_for


class AccessControlTest(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name); self.ws=CollaborativeWorkspace(self.root/'access.sqlite3')
        self.seed,self.people=experience.seed(self.ws)
        self.people={r['role']:r for r in self.people}; self.project=self.seed['project_id']
        self.sessions={}; self.server=server_for(self.ws,0,collaboration=True)
        thread=threading.Thread(target=self.server.serve_forever); thread.start()
        self.addCleanup(self.server.server_close); self.addCleanup(thread.join); self.addCleanup(self.server.shutdown)

    def call(self,role,path,data=None,status=200):
        if role not in self.sessions:
            user=self.people[role]
            token=identity.login(self.ws,user['username'],user['password'])
            self.sessions[role]=token
        token=self.sessions[role]
        headers={'Cookie':'samplecraft_session='+token,'X-SampleCraft':'1','Content-Type':'application/json','X-CSRF-Token':identity.csrf(token)}
        with closing(HTTPConnection('127.0.0.1',self.server.server_port,timeout=10)) as connection:
            connection.request('POST' if data is not None else 'GET',path,canonical(data).encode() if data is not None else None,headers)
            response=connection.getresponse(); raw=response.read()
            self.assertEqual(response.status,status,(role,path,raw[:200]))
            return json.loads(raw) if response.getheader('Content-Type','').startswith('application/json') else raw

    def task(self,state):
        return next(key for key,value in self.seed['tasks'].items() if value==state)

    def test_separate_managers_and_business_roles_direct_api(self):
        member='/api/projects/'+self.project+'/members'
        self.call('operations',member,status=403)
        self.call('operations',member,{'username':'demo-qa','role':'operations'},403)
        self.assertGreater(len(self.call('project_admin',member)),0)
        issue=self.call('production','/api/tasks/'+self.task('IN_PROGRESS'))['issue_id']
        for role in ['project_admin','platform_admin']:
            self.call(role,'/api/projects/'+self.project+'/tasks',status=403)
            self.call(role,'/api/issues/'+issue,status=403)
            self.call(role,'/api/iterations?project='+self.project,status=403)
        self.call('operations','/api/accounts',status=403)
        self.assertGreater(len(self.call('platform_admin','/api/accounts')),0)
        self.call('project_admin',member,{'username':'demo-project_admin','role':'operations'})
        self.call('project_admin','/api/issues/'+issue)
        self.call('project_admin',member,{'username':'demo-project_admin','role':'operations','action':'remove'})
        self.call('project_admin','/api/issues/'+issue,status=403)

    def test_private_drafts_formal_submission_and_blind_review(self):
        key=self.task('IN_PROGRESS'); endpoint='/api/tasks/'+key
        self.call('production',endpoint+'/draft',{'payload':{'caption':'SECRET_DRAFT_782'}})
        self.assertEqual(self.call('production',endpoint+'/draft')['draft']['caption'],'SECRET_DRAFT_782')
        for role in ['operations','qa','project_admin','platform_admin']:
            self.call(role,endpoint+'/draft',status=403)
            if role in ('operations','qa'):
                self.assertNotIn('SECRET_DRAFT_782',canonical(self.call(role,endpoint)))
        review=self.call('qa','/api/tasks/'+self.task('QA_REVIEW'))
        raw=canonical(review)
        self.assertNotIn(self.people['production']['id'],raw)
        self.assertNotIn(self.people['production']['username'],raw)
        self.assertEqual(review['grants']['review'],True)
        self.assertGreater(len(self.call('operations','/api/tasks/'+self.task('SUBMITTED'))['sample']['samples']),0)
        # An unrelated annotator gets neither private drafts nor the source object.
        user=self.call('platform_admin','/api/accounts',{'username':'other-producer','password':'private-test-password'})
        self.call('project_admin','/api/projects/'+self.project+'/members',{'username':'other-producer','role':'production'})
        self.people['other']={'username':'other-producer','password':'private-test-password','id':user['id']}
        self.call('other',endpoint,status=403); self.call('other',endpoint+'/draft',status=403)

    def test_private_conversation_sharing_promotion_and_no_asset_injection(self):
        key=self.call('production','/api/conversations',{'project_id':self.project,'title':'Private title 91'})['id']
        endpoint='/api/conversations/'+key
        self.call('production',endpoint+'/message',{'text':'SECRET_MESSAGE_921'})
        for role in ['operations','project_admin','platform_admin','qa']:
            self.call(role,endpoint,status=403)
            self.assertEqual(self.call(role,'/api/conversations')['total'],0)
        self.call('production',endpoint+'/share',{'shared':True},400)
        self.call('production',endpoint+'/share',{'shared':True,'confirm':True})
        self.assertEqual(self.call('qa',endpoint)['messages'][0]['text'],'SECRET_MESSAGE_921')
        self.call('production',endpoint+'/share',{'shared':False,'confirm':True})
        self.call('qa',endpoint,status=403)
        self.assertEqual(self.call('production','/api/documents')['total'],0)
        promoted=self.call('production',endpoint+'/promote',{'confirm':True,'message_indices':[0],'title':'Selected conclusion'})
        self.call('operations','/api/documents/'+promoted['id'],status=403)
        image=io.BytesIO(); Image.new('RGB',(12,12),'red').save(image,'PNG')
        with self.ws.write() as conn: before=conn.execute('SELECT COUNT(*) FROM asset').fetchone()[0]
        attached=self.call('production',endpoint+'/attachments',{'image_base64':base64.b64encode(image.getvalue()).decode()})
        self.assertFalse(attached['saved_as_asset'])
        with self.ws.write() as conn: self.assertEqual(conn.execute('SELECT COUNT(*) FROM asset').fetchone()[0],before)
        self.call('qa',endpoint+'/attachments/'+attached['id'],status=403)
        with self.ws.write() as conn:
            logs=' '.join(r[0] for r in conn.execute('SELECT detail FROM audit_event'))
            self.assertNotIn('SECRET_MESSAGE_921',logs)

    def test_knowledge_acl_search_chunks_and_context_no_leak(self):
        key=self.call('production','/api/documents',{'project_id':self.project,'title':'secret-names-42','body':'secret-evidence-42'})['id']
        endpoint='/api/documents/'+key
        for role in ['operations','model','project_admin','platform_admin']:
            self.call(role,endpoint,status=403)
            self.assertEqual(self.call(role,'/api/knowledge/search?query=secret')['total'],0)
        self.call('production',endpoint+'/submit',{'access_scope':'roles','allowed_roles':['qa'],'confirm':True})
        self.call('operations',endpoint)
        self.call('operations',endpoint+'/publish',{})
        self.call('qa',endpoint); self.call('model',endpoint,status=403)
        with self.ws.write() as conn:
            conn.execute('INSERT INTO knowledge_chunk VALUES (?,?,?,?)',('c'*32,key,1,'secret-evidence-42'))
            self.assertEqual(resources.knowledge_context(conn,self.people['qa']['id'],[key])[0]['body'],'secret-evidence-42')
            with self.assertRaises(identity.AccessError): resources.knowledge_context(conn,self.people['model']['id'],[key])
        self.call('qa','/api/chunks/'+'c'*32)
        self.call('model','/api/chunks/'+'c'*32,status=403)
        gold=self.call('model','/api/documents',{'project_id':self.project,'title':'restricted','body':'DO_NOT_SEND_TO_MODEL','classification':'holdout_gold'})['id']
        self.call('model','/api/documents/'+gold,status=403)
        platform=self.call('platform_admin','/api/documents',{'title':'Product guide','body':'Public workflow',
            'access_scope':'platform','confirm':True})['id']
        self.call('qa','/api/documents/'+platform)

    def test_role_revocation_applies_to_existing_sessions_and_citations(self):
        key=self.task('IN_PROGRESS'); self.call('production','/api/tasks/'+key)
        doc=self.call('production','/api/documents',{'project_id':self.project,'title':'private','body':'retained'})['id']
        self.call('project_admin','/api/projects/'+self.project+'/members',{'username':'demo-production','role':'production','action':'remove'})
        self.call('production','/api/tasks/'+key,status=403)
        self.call('production','/api/documents/'+doc,status=403)
        self.assertEqual(self.call('production','/api/documents')['total'],0)
        self.call('production','/api/profile')
        unknown=self.call('production','/api/tasks/'+'f'*32,status=403)
        known=self.call('production','/api/tasks/'+key,status=403)
        self.assertEqual(unknown,known)

    def test_avatar_profile_persistence_and_input_validation(self):
        image=io.BytesIO(); Image.new('RGB',(30,30),'blue').save(image,'PNG')
        self.call('production','/api/profile',{'nickname':'新的昵称','avatar_base64':base64.b64encode(image.getvalue()).decode(),
            'user_id':self.people['operations']['id']})
        self.assertEqual(self.call('operations','/api/profile')['nickname'],'')
        self.assertEqual(self.call('production','/api/profile')['nickname'],'新的昵称')
        self.assertTrue(self.call('production','/api/profile/avatar').startswith(b'\x89PNG'))
        self.call('production','/api/profile',{'nickname':'abc','avatar_base64':base64.b64encode(b'<svg/>').decode()},400)
        self.call('production','/api/profile',{'nickname':'abc','avatar_base64':'a'*350001},400)
        self.call('production','/api/logout',{})
        self.sessions.pop('production')
        self.assertEqual(self.call('production','/api/profile')['nickname'],'新的昵称')

    def test_tool_contract_and_denial_auditing(self):
        key=self.task('IN_PROGRESS')
        with self.ws.write() as conn:
            value=copilot.authorize_tool(conn,self.people['production']['id'],'read_task',{'resource_id':key})
            self.assertEqual(value['actor'],self.people['production']['id'])
            with self.assertRaises(WorkflowError): copilot.authorize_tool(conn,self.people['production']['id'],'publish_batch',{'resource_id':key})
            with self.assertRaises(WorkflowError): copilot.authorize_tool(conn,self.people['production']['id'],'read_task',{'resource_id':key,'actor':'admin'})
        self.call('project_admin','/api/tasks/'+key,status=403)
        with self.ws.write() as conn:
            rows=conn.execute('SELECT * FROM access_event WHERE allowed=0').fetchall()
            self.assertGreater(len(rows),0)
            self.assertEqual(rows[-1]['project_id'],self.project)
            self.assertEqual(rows[-1]['actor_id'],self.people['project_admin']['id'])

    def test_restore_api_and_unassigned_review_denial(self):
        raw,info=next(batches.demo_records())
        user_issue=self.ws.intake_bytes(raw,info | {'title':'User-owned retained object'})
        self.call('operations','/api/demo/restore',{'project_id':self.project},403)
        new=self.call('project_admin','/api/demo/restore',{'project_id':self.project})
        self.assertTrue(new['preserved_history'])
        self.assertEqual(self.ws.inspect(user_issue)['evidence']['title'],'User-owned retained object')
        self.call('project_admin','/api/demo/restore',{'project_id':self.project},403)
        self.call('platform_admin','/api/accounts',{'username':'other-reviewer','password':'review-test-password'})
        self.call('project_admin','/api/projects/'+self.project+'/members',{'username':'other-reviewer','role':'qa'})
        self.people['other-qa']={'username':'other-reviewer','password':'review-test-password'}
        known=self.call('other-qa','/api/tasks/'+self.task('SUBMITTED'),status=403)
        unknown=self.call('other-qa','/api/tasks/'+'f'*32,status=403)
        self.assertEqual(known,unknown)


class PermissionMigrationTest(unittest.TestCase):
    def test_v3_migration_creator_only_backup_and_repeat(self):
        with tempfile.TemporaryDirectory() as root:
            path=Path(root)/'legacy.sqlite3'; original=Workspace(path)
            with original.write() as conn:
                for sql in MIGRATIONS[:3]:
                    for statement in sql.strip().split(';'):
                        if statement.strip(): conn.execute(statement)
                conn.execute('CREATE TABLE schema_migration(version INTEGER PRIMARY KEY,applied_at TEXT)')
                conn.executemany('INSERT INTO schema_migration VALUES (?,?)',[(1,'old'),(2,'old'),(3,'old')])
                creator=identity.add_account(conn,'old-creator','a-long-password',True)
                ops=identity.add_account(conn,'old-operator','a-long-password')
                conn.execute('INSERT INTO project VALUES (?,?,?,?)',('a'*32,'legacy',creator,'old'))
                conn.execute('INSERT INTO project_member VALUES (?,?,?)',('a'*32,ops,'operations'))
            new=CollaborativeWorkspace(path)
            self.assertTrue(new.migration_backup.is_file())
            with new.write() as conn:
                self.assertTrue(identity.is_manager(conn,creator,'a'*32))
                self.assertFalse(identity.is_manager(conn,ops,'a'*32))
                self.assertEqual(identity.roles(conn,ops,'a'*32),{'operations'})
                self.assertFalse(access.decide(conn,creator,'batch','f'*32,'read').allowed)
                self.assertEqual(conn.execute('SELECT COUNT(*) FROM account').fetchone()[0],2)
            self.assertIsNone(CollaborativeWorkspace(path).migration_backup)
