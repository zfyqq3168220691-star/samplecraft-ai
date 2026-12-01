"""Scope, stage, routing and private explanation contracts; no paid requests."""
import json
import time
import unittest
from contextlib import closing
from unittest.mock import patch
from samplecraft import agents,agent_batches,batches,context_help
from samplecraft.core import WorkflowError,canonical
import test_role_agents as fixtures

class CollaborationTest(unittest.TestCase):
    setUp=fixtures.RoleAgentTest.setUp
    call=fixtures.RoleAgentTest.call
    task=fixtures.RoleAgentTest.task
    standard=fixtures.RoleAgentTest.standard
    annotation_batch=fixtures.RoleAgentTest.annotation_batch
    setup_agent=fixtures.RoleAgentTest.setup_agent

    def test_candidates_match_mode_and_plan_is_unapproved(self):
        task,_,_,_,ctx,_=self.setup_agent()
        repair=self.call('production','/api/agent-batches/candidates?project_id='+self.project+'&mode=repair')['items']
        pre=self.call('production','/api/agent-batches/candidates?project_id='+self.project+'&mode=prelabel')['items']
        self.assertIn(task,[r['id'] for r in repair]);self.assertNotIn(task,[r['id'] for r in pre])
        self.call('qa','/api/agent-batches/candidates?project_id='+self.project+'&mode=repair',status=403)
        plan=self.call('operations','/api/agent-batches/candidates?project_id='+self.project+'&mode=planning')['items']
        self.assertNotIn(ctx['batch_id'],[r['batch_id'] for r in plan])
        pending=self.annotation_batch()
        plan=self.call('operations','/api/agent-batches/candidates?project_id='+self.project+'&mode=planning')['items']
        self.assertIn(pending,[r['batch_id'] for r in plan])
        with closing(self.ws._connect()) as conn:
            with self.assertRaises(WorkflowError):agent_batches._check(conn,{},'issue',ctx['issue_id'],'operations','planning')

    def test_one_item_route_cannot_change_siblings_and_frozen_denied(self):
        source=self.call('operations','/api/iterations/'+self.seed['iterations'][0])
        original=source['items'][0]['issue_id'];raw=self.ws.asset(original)[1];e=self.ws.inspect(original)['evidence']
        batch=batches.create(self.ws,{'迭代名称':'逐条核实夹具','kind':'development'})
        first=batches.import_item(self.ws,batch,raw,e|{'key':'one','group':'同组'})['issue_id']
        second=batches.import_item(self.ws,batch,raw,e|{'key':'two','group':'同组'})['issue_id']
        batches.diagnose_item(self.ws,batch,first,'WAIT','需要补充图片依据','run-fixture','operator')
        data=batches.inspect(self.ws,batch);a=next(x for x in data['items'] if x['issue_id']==first);b=next(x for x in data['items'] if x['issue_id']==second)
        self.assertNotEqual(a['group_name'],b['group_name'])
        self.assertIsNone(next(g for g in data['groups'] if g['name']==b['group_name'])['disposition'])
        self.assertEqual(len(data['routing']),1)
        with self.ws.write() as conn:conn.execute("UPDATE iteration SET approved_at='fixture' WHERE id=?",(batch,))
        with self.assertRaises(WorkflowError):batches.diagnose_item(self.ws,batch,second,'REFER','越过冻结','x','operator')

    def test_glossary_is_private_no_model_and_permissions_rechecked(self):
        batch=self.annotation_batch();doc=self.call('operations','/api/iterations/'+batch+'/guideline')['guideline']
        with patch.object(context_help,'_answer') as model:
            key=self.call('production','/api/context-help/ask',{'project_id':self.project,'resource_type':'document','resource_id':doc['document_id'],'version':1,'quote':'参考事实待核实','question':'这是什么意思？'})['id']
            model.assert_not_called()
        answer=self.call('production','/api/context-help/'+key)
        self.assertEqual(answer['messages'][-1]['state'],'DONE');self.assertIn('不代表尚未调用',answer['messages'][-1]['text'])
        self.assertIn('引用片段',answer['messages'][0]['text'])
        self.call('qa','/api/context-help/'+key,status=403)
        with self.ws.write() as conn:conn.execute('DELETE FROM project_member WHERE project_id=? AND user_id=?',(self.project,self.people['production']['id']))
        self.call('production','/api/context-help/'+key,status=403)

    def test_question_context_keeps_pinned_revision_and_denies_other_run(self):
        task,key,user,run,ctx,_=self.setup_agent()
        with closing(self.ws._connect()) as conn:
            sources=context_help._context(self.ws,conn,user,self.project,'run',key,query='规范')
            self.assertTrue(any(s['id']=='run:'+key for s in sources))
            self.assertTrue(any(s.get('version')==1 for s in sources))
        self.call('qa','/api/context-help/ask',{'project_id':self.project,'resource_type':'run','resource_id':key,'question':'为什么'},403)

    def test_revoked_citation_redacts_old_answer(self):
        doc=self.call('production','/api/documents',{'project_id':self.project,'title':'解释依据夹具','body':'仅供此权限测试的依据'})['id']
        key=self.call('production','/api/context-help/ask',{'project_id':self.project,'question':'待一审'})['id']
        with self.ws.write() as conn:
            conn.execute("UPDATE help_message SET text='曾获准的回答',citations=? WHERE thread_id=? AND role='assistant'",(canonical([{'document_id':doc,'id':'fixture-citation','title':'依据'}]),key))
        before=self.call('production','/api/context-help/'+key)
        self.assertEqual(before['messages'][-1]['text'],'曾获准的回答')
        with self.ws.write() as conn:conn.execute("UPDATE knowledge_document SET classification='holdout_gold' WHERE id=?",(doc,))
        after=self.call('production','/api/context-help/'+key)
        self.assertEqual(after['messages'][-1]['state'],'REDACTED')
        self.assertEqual(after['messages'][-1]['citations'],[])
        self.assertNotIn('曾获准的回答',after['messages'][-1]['text'])

    def test_bad_citations_and_execution_payload_are_rejected(self):
        task,_,user,_,ctx,_=self.setup_agent()
        with patch.object(context_help.threading.Thread,'start'):
            # Call directly: patching Thread.start must not suppress the HTTP server worker.
            created=context_help.ask(self.ws,user,{'project_id':self.project,'resource_type':'task','resource_id':task,'question':'说明本次返修依据'})
        with closing(self.ws._connect()) as conn:
            t=context_help._thread(conn,user,created['id']);mid=conn.execute("SELECT id FROM help_message WHERE thread_id=? AND state='RUNNING'",(t['id'],)).fetchone()[0]
            sources=context_help._context(self.ws,conn,user,self.project,'task',task,query='说明本次返修依据 ')
        def fake_call(self,step,prompt,records,images,parser,**kw):
            with outer.assertRaises(WorkflowError):parser({'answer':'不能执行','citations':[sources[0]['id']],'tool':'approve'})
            parser({'answer':'无依据回答','citations':['other-private-document']})
        outer=self
        with patch('samplecraft.ai.Run.call',side_effect=fake_call,autospec=True) as invoked:
            context_help._answer(self.ws,user,t,mid,'说明本次返修依据','',sources,[])
            invoked.assert_called_once()
        with closing(self.ws._connect()) as conn:self.assertEqual(conn.execute('SELECT state FROM help_message WHERE id=?',(mid,)).fetchone()[0],'FAILED')

    def test_triage_vision_receives_original_claim_before_annotation(self):
        self.setup_agent();batch=self.annotation_batch()
        issue=self.call('operations','/api/iterations/'+batch)['items'][0]['issue_id']
        with self.ws.write() as conn:
            evidence=json.loads(conn.execute('SELECT evidence FROM issue WHERE id=?',(issue,)).fetchone()[0]);evidence.update(record_kind='synthetic_control',observation_kind='synthetic_demo',observed_output='圆形在方块右侧',accepted_fact='圆形在方块左侧',fact_basis='原图相对位置')
            conn.execute('UPDATE issue SET evidence=? WHERE id=?',(canonical(evidence),issue))
            user=dict(conn.execute('SELECT * FROM account WHERE id=?',(self.people['operations']['id'],)).fetchone())
        with patch.object(agents,'_launch'):
            runid=agents.start(self.ws,user,{'role':'operations','resource_type':'issue','resource_id':issue,'goal':'核实当前陈述'})['id']
        with closing(self.ws._connect()) as conn:
            run=agents._load(conn,user['id'],runid);ctx=agents._fresh(self.ws,conn,user,run)
        import test_evidence_tools as evidence_fixture
        raw=evidence_fixture.EvidenceToolsTest().response()
        with patch.object(agents,'_call',return_value=raw) as model:
            result=agents._tool(self.ws,user,run,ctx,'inspect_images',{'issue_ids':[issue],'question':'核实当前原答'})
            records=model.call_args.args[4]
        self.assertEqual(records['task_kind'],'problem_triage_before_production')
        self.assertEqual(records['observed_output'],'圆形在方块右侧')
        self.assertEqual(records['reference_answer'],'圆形在方块左侧')
        self.assertGreater(len(result['facts']),0)
        with self.ws.write() as conn:agents._event(conn,runid,'tool_result',{'tool':'inspect_images',**result})
        rule='rule:'+ctx['guideline']['document_id']+':1:1:0'
        with closing(self.ws._connect()) as conn:
            stored=json.loads(conn.execute("SELECT detail FROM agent_event WHERE run_id=? AND kind='tool_result' AND json_extract(detail,'$.tool')='initial_briefing'",(runid,)).fetchone()[0]);rule=stored['rule_records'][0]['citation_id']
        rejected=agents._tool(self.ws,user,run,ctx,'route_problem',{'decision':'REFER','reason':'四字段均未提供，需模型负责人调查','citations':[rule,result['facts'][0]['citation_id']],'investigation_reason':'字段未提供','investigation_owner':'评测负责人'})
        self.assertFalse(rejected['executed'])
        with closing(self.ws._connect()) as conn:
            self.assertEqual(conn.execute('SELECT state FROM agent_run WHERE id=?',(runid,)).fetchone()[0],'WAITING_HUMAN')
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM issue_routing WHERE issue_id=?',(issue,)).fetchone()[0],0)

    def test_malformed_model_output_after_evidence_hands_back_without_action(self):
        task,key,user,_,_,_=self.setup_agent()
        with patch.object(agents,'_call',side_effect=WorkflowError('模型响应格式或契约无效')):
            agents._worker(self.ws,user,key)
        with closing(self.ws._connect()) as conn:
            run=agents._load(conn,user['id'],key)
            self.assertEqual(run['state'],'WAITING_HUMAN')
            self.assertEqual(run['result']['category'],'STRUCTURED_RESPONSE_FAILED')
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM agent_action WHERE run_id=?',(key,)).fetchone()[0],0)

if __name__=='__main__':unittest.main()
