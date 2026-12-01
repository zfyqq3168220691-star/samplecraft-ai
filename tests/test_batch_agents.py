"""Selected-job/state/security tests with controlled fixtures; no live inference."""
import copy
import json
import unittest
from contextlib import closing
from unittest.mock import patch
from samplecraft import agent_batches,agents,visual_evidence,ai
from samplecraft.core import WorkflowError
import test_role_agents as fixtures

class BatchAgentTest(unittest.TestCase):
    setUp=fixtures.RoleAgentTest.setUp
    call=fixtures.RoleAgentTest.call
    task=fixtures.RoleAgentTest.task
    standard=fixtures.RoleAgentTest.standard
    annotation_batch=fixtures.RoleAgentTest.annotation_batch
    setup_agent=fixtures.RoleAgentTest.setup_agent

    def test_durable_selection_permissions_duplicates_and_no_replay(self):
        task,_,user,_,ctx,_=self.setup_agent()
        payload={'project_id':ctx['project_id'],'mode':'repair','resource_ids':[task],'confirm':True}
        self.call('qa','/api/agent-batches/start',payload,403)
        self.call('production','/api/agent-batches/start',payload|{'resource_ids':[task,task]},400)
        self.call('production','/api/agent-batches/start',payload|{'confirm':False},400)
        with patch.object(agent_batches,'_launch'):
            created=self.call('production','/api/agent-batches/start',payload)
        self.addCleanup(agent_batches.ACTIVE.discard,created['id'])
        self.call('production','/api/agent-batches/start',payload,400)
        self.call('qa','/api/agent-batches/'+created['id'],status=403)
        agent_batches.ACTIVE.discard(created['id'])
        job=self.call('production','/api/agent-batches/'+created['id'])
        self.assertEqual(job['state'],'INTERRUPTED_UNKNOWN');self.assertEqual(len(job['items']),1)
        self.assertEqual(job['items'][0]['state'],'INTERRUPTED_UNKNOWN')
        self.assertIsNone(job['items'][0]['run_id'])
        self.call('production','/api/agent-batches/'+created['id']+'/cancel',{})
        cancelled=self.call('production','/api/agent-batches/'+created['id'])
        self.assertEqual(cancelled['state'],'CANCELLED');self.assertEqual(cancelled['items'][0]['state'],'CANCELLED')

    def test_worker_persists_run_and_stops_after_failure(self):
        task,_,user,_,ctx,_=self.setup_agent()
        payload={'project_id':ctx['project_id'],'mode':'repair','resource_ids':[task],'confirm':True}
        with patch.object(agent_batches,'_launch'):
            key=agent_batches.start(self.ws,user,payload)['id']
        with patch.object(agents,'start',side_effect=WorkflowError('预算停止，未发出请求')) as request:
            agent_batches._worker(self.ws,user,key)
        self.assertEqual(request.call_count,1)
        job=self.call('production','/api/agent-batches/'+key)
        self.assertEqual(job['state'],'FINISHED');self.assertEqual(job['items'][0]['state'],'FAILED_OR_UNKNOWN')
        self.assertIn('预算停止',job['items'][0]['error'])

    def test_rework_draft_protected_fields_and_direct_resubmit(self):
        task,_,_,_,ctx,_=self.setup_agent()
        last=ctx['versions'][-1]['payload']
        self.call('production','/api/tasks/'+task+'/draft',{'payload':last|{'fact':'擅自修改'}},400)
        self.call('production','/api/tasks/'+task+'/draft',{'payload':last|{'contrast':'圆形在方块右侧'}})
        self.assertEqual(self.call('production','/api/tasks/'+task)['state'],'REWORK')
        self.call('production','/api/tasks/'+task+'/submit',{'payload':{'contrast':'圆形在方块右侧'},'base_version':1})
        self.assertEqual(self.call('production','/api/tasks/'+task)['state'],'SUBMITTED')

    def test_native_coordinates_convert_once_and_reject_unknown(self):
        view={'issue_id':'x','source_box':[0.,0.,1.,1.],'view_type':'full','source_sha256':'a'*64}
        value={'coordinate_space':'normalized_1000','views':[{'image_index':1,'facts':[{'id':'F1','text':'可见物体','bbox':[100,200,800,900],'visibility':'visible','kind':'appearance','frame':'none','basis':'外轮廓'}],'checks':[]}],'uncertainties':[],'conflicts':[],'contrast_check':'not_provided'}
        result=visual_evidence.normalize(value,[view])
        self.assertEqual(result['facts'][0]['bbox'],[.1,.2,.8,.9])
        wrong=copy.deepcopy(value);wrong['views'][0]['facts'][0]['bbox'][2]=1200
        with self.assertRaises(WorkflowError):visual_evidence.normalize(wrong,[view])
        wrong['coordinate_space']='pixels'
        with self.assertRaises(WorkflowError):visual_evidence.normalize(wrong,[view])

    def test_delivery_checks_do_not_create_model_effect_results(self):
        self.setup_agent()
        with closing(self.ws._connect()) as conn:
            task=conn.execute("SELECT id FROM collab_task WHERE kind='evaluation' LIMIT 1").fetchone()[0]
            user=dict(conn.execute('SELECT * FROM account WHERE id=?',(self.people['model']['id'],)).fetchone())
            before=conn.execute('SELECT COUNT(*) FROM batch_evaluation').fetchone()[0]
        with patch.object(agents,'_launch'):
            key=agents.start(self.ws,user,{'role':'model','resource_type':'task','resource_id':task,'goal':'核验交付'})['id']
        with closing(self.ws._connect()) as conn:
            run=agents._load(conn,user['id'],key);ctx=agents._fresh(self.ws,conn,user,run)
        result=agents._tool(self.ws,user,run,ctx,'evaluate_delivery',{})
        self.assertGreater(result['member_count'],0);self.assertEqual(result['target_effect'],'NOT_RUN')
        self.assertEqual(result['missing_payload'],[])
        listed=agents._tool(self.ws,user,run,ctx,'list_images',{})['images']
        self.assertNotIn('members',agents._briefing(ctx)['delivery'])
        self.assertTrue(all('sample' not in image for image in listed))
        self.assertEqual(len(listed),result['member_count'])
        url='/api/delivery-images/'+task+'/'+listed[0]['issue_id']
        self.assertGreater(len(self.call('model',url)),0)
        self.call('production',url,status=403)
        self.call('model','/api/issues/'+listed[0]['issue_id'],status=403)
        self.call('model','/api/delivery-images/'+task+'/'+'f'*32,status=403)
        with closing(self.ws._connect()) as conn:self.assertEqual(conn.execute('SELECT COUNT(*) FROM batch_evaluation').fetchone()[0],before)

    def test_evaluator_starts_directly_and_reports_blocker(self):
        with self.ws.write() as conn:
            task=conn.execute("SELECT id FROM collab_task WHERE kind='evaluation' LIMIT 1").fetchone()[0]
            conn.execute("UPDATE collab_task SET state='PENDING',blocked=NULL WHERE id=?",(task,))
        self.call('model','/api/tasks/'+task+'/decline',{'reason':'不接'},400)
        self.call('model','/api/tasks/'+task+'/start',{})
        self.call('model','/api/tasks/'+task+'/report-blocker',{'reason':'缺少独立评测资料'})
        self.assertEqual(self.call('model','/api/tasks/'+task)['blocked'],'缺少独立评测资料')

class FinishFormatTest(unittest.TestCase):
    def test_readonly_finish_extra_claims_retained_without_action(self):
        first={'tool':'finish','arguments':{'summary':'已检查，尚有待核项','unresolved':['待人工核实'],'next_actions':['人工复核']},'reason':'收尾'}
        raw=json.dumps(first,ensure_ascii=False)+',"claims":[]}'
        with self.assertRaises(json.JSONDecodeError):ai.parse_model_json(raw)
        parsed=ai.parse_model_json(raw,True)
        self.assertEqual(parsed['arguments'],first['arguments'])
        self.assertFalse(parsed['format_recovery']['business_action_recovered'])
        self.assertEqual(parsed['format_recovery']['original_extra'],{'claims':[]})
        flat={'tool':'finish',**first['arguments']}
        self.assertEqual(ai.parse_model_json(json.dumps(flat),True)['arguments'],first['arguments'])
        self.assertNotIn('arguments',ai.parse_model_json(json.dumps(flat)))

    def test_execution_and_unknown_trailing_data_are_never_repaired(self):
        for tool,suffix in [('first_review',',"claims":[]}'),('route_problem',',"claims":[]}'),('finish',',"tool":"first_review"}')]:
            raw=json.dumps({'tool':tool,'arguments':{'summary':'s','unresolved':[],'next_actions':[]}})+suffix
            with self.assertRaises((ValueError,WorkflowError)):ai.parse_model_json(raw,True)

if __name__=='__main__':unittest.main()
