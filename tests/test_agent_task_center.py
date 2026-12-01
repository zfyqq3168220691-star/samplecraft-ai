"""Durable confirmation, owner access and safe continuation, no real inference."""
import unittest
from contextlib import closing
from unittest.mock import patch
from samplecraft import agents,agent_budget
from samplecraft.store import CollaborativeWorkspace
from samplecraft.core import WorkflowError
import test_role_agents as fixtures

class AgentTaskCenterTest(unittest.TestCase):
    setUp=fixtures.RoleAgentTest.setUp
    call=fixtures.RoleAgentTest.call
    task=fixtures.RoleAgentTest.task
    standard=fixtures.RoleAgentTest.standard
    annotation_batch=fixtures.RoleAgentTest.annotation_batch
    setup_agent=fixtures.RoleAgentTest.setup_agent

    def waiting(self):
        task,key,user,run,ctx,_=self.setup_agent()
        agents._tool(self.ws,user,run,ctx,'request_human',{'question':'请确认参照方向','options':['观察者','物体自身']})
        state=self.call('production','/api/agents/'+key)
        payload={'response':'以观察者为准，保留遮挡说明','confirmation_version':state['confirmation_version'],'revision':0}
        return task,key,user,payload

    def test_draft_survives_reopen_and_rejects_wrong_owner_or_revision(self):
        task,key,user,payload=self.waiting()
        self.call('production','/api/agents/'+key+'/confirmation-draft',payload)
        reopened=CollaborativeWorkspace(self.ws.database)
        with closing(reopened._connect()) as conn:
            restored=agents.status(conn,user,key)
            self.assertEqual(restored['confirmation_draft'],{'response':payload['response'],'revision':1})
            self.assertEqual(restored['result']['question'],'请确认参照方向')
        self.call('qa','/api/agents/'+key+'/confirmation-draft',payload,403)
        self.call('production','/api/agents/'+key+'/confirmation-draft',payload,400)
        self.call('production','/api/agents/'+key+'/confirmation-draft',payload|{'revision':1,'confirmation_version':'old'},400)
        self.assertEqual(self.call('production','/api/agents/'+key)['confirmation_draft']['response'],payload['response'])

    def test_center_lists_standalone_run_without_replaying(self):
        task,key,user,payload=self.waiting()
        with patch.object(agents,'_launch') as launch:
            for _ in range(2):
                values=self.call('production','/api/agent-tasks?project_id='+self.project+'&bucket=waiting')
                self.assertEqual(values['total'],1);self.assertEqual(values['rows'][0]['run_id'],key)
                self.assertEqual(values['counts']['waiting'],1)
                self.assertIn('参照方向',values['rows'][0]['question'])
            launch.assert_not_called()
        other=self.call('qa','/api/agent-tasks?project_id='+self.project+'&bucket=all')
        self.assertEqual(other['total'],0)
        self.call('production','/api/agent-tasks?project_id='+'f'*32,status=403)
        with self.ws.write() as conn:conn.execute('DELETE FROM project_member WHERE user_id=? AND project_id=?',(user['id'],self.project))
        self.call('production','/api/agents/'+key,status=403)

    def test_resume_keeps_run_and_clears_draft_once_budget_allows(self):
        task,key,user,payload=self.waiting()
        self.call('production','/api/agents/'+key+'/confirmation-draft',payload)
        cfg=agents.settings()
        with patch.object(agent_budget,'totals',return_value=(cfg['max_calls'],0,0,0)),patch.object(agents,'_launch') as launch:
            with self.assertRaises(WorkflowError):agents.command(self.ws,user,key,'resume',{'response':payload['response']})
            launch.assert_not_called()
        self.assertEqual(self.call('production','/api/agents/'+key)['state'],'WAITING_HUMAN')
        with patch.object(agent_budget,'totals',return_value=(0,0,0,0)),patch.object(agents,'_launch') as launch:
            agents.command(self.ws,user,key,'resume',{'response':payload['response']})
            launch.assert_called_once()
            with self.assertRaises(WorkflowError):agents.command(self.ws,user,key,'resume',{'response':payload['response']})
        with closing(self.ws._connect()) as conn:
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM agent_confirmation_draft WHERE run_id=?',(key,)).fetchone()[0],0)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM agent_event WHERE run_id=? AND kind='human_response'",(key,)).fetchone()[0],1)

if __name__=='__main__':unittest.main()
