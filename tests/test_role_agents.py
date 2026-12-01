"""Controlled engineering checks; no live model, no AI effectiveness claims."""
import json
import os
import time
import unittest
from contextlib import closing
from unittest.mock import patch
from pathlib import Path
from samplecraft import agents, ai, batches, tasks, identity, agent_budget, visual_evidence
from samplecraft.core import WorkflowError,canonical
import test_workbench as workbench_fixtures


class RoleAgentTest(unittest.TestCase):
    setUp=workbench_fixtures.WorkbenchTest.setUp
    call=workbench_fixtures.WorkbenchTest.call
    task=workbench_fixtures.WorkbenchTest.task
    standard=workbench_fixtures.WorkbenchTest.standard
    annotation_batch=workbench_fixtures.WorkbenchTest.annotation_batch
    def setup_agent(self,state='REWORK',role='production'):
        batch=self.annotation_batch()
        self.call('operations','/api/iterations/'+batch+'/plan',{'objective':'测试','vary':'关系','preserve':'对象','stop_condition':'完成两审','coverage':{'图文标注':1}})
        self.call('operations','/api/iterations/'+batch+'/approve',{})
        item=self.call('operations','/api/iterations/'+batch)['items'][0]
        task=self.call('operations','/api/iterations/'+batch+'/tasks',{'kind':'sample','issue_id':item['issue_id'],'assignee':self.people['production']['id'],'reviewer':self.people['qa']['id']})['id']
        with self.ws.write() as conn:
            e=json.loads(conn.execute('SELECT evidence FROM issue WHERE id=?',(item['issue_id'],)).fetchone()[0]);e['record_kind']='synthetic_control';conn.execute('UPDATE issue SET evidence=? WHERE id=?',(canonical(e),item['issue_id']))
        payload={'caption':'圆形在方块左侧','contrast':'圆形在方块左侧（同义）','fact':'圆形在方块左侧','evidence':'原图水平位置'}
        if state!='REWORK':payload['contrast']='圆形在方块右侧'
        self.call('production','/api/tasks/'+task+'/start',{})
        self.call('production','/api/tasks/'+task+'/submit',{'payload':payload})
        if state!='SUBMITTED':
            self.call('qa','/api/tasks/'+task+'/begin-review',{})
            self.call('qa','/api/tasks/'+task+'/review',{'stage':1,'version':1,'decision':'REWORK' if state=='REWORK' else 'APPROVE','reason':'只改对照','fields':['contrast'] if state=='REWORK' else []})
        cfg={'session_id':'mock-test','max_calls':4,'max_cost_micros':100000,'planner':{'name':'mock','base_url':'http://127.0.0.1:9/v1','model':'mock','version':'test','mode':'mock'},'vision':{'name':'mock','base_url':'http://127.0.0.1:9/v1','model':'mock','version':'test','mode':'mock'}}
        path=self.root/'agent.json';path.write_bytes(canonical(cfg).encode())
        self.env=patch.dict(os.environ,{'SAMPLECRAFT_ENABLE_AGENT':'1','SAMPLECRAFT_AGENT_CONFIG_PATH':str(path)})
        self.env.start();self.addCleanup(self.env.stop)
        with patch.object(agents,'_launch'):
            key=self.call(role,'/api/agents/start',{'role':role,'resource_type':'task','resource_id':task,'goal':'调查测试','delegate':True})['id']
        with closing(self.ws._connect()) as conn:
            user=dict(conn.execute('SELECT * FROM account WHERE id=?',(self.people[role]['id'],)).fetchone())
            run=agents._load(conn,user['id'],key);context=agents._fresh(self.ws,conn,user,run)
        doc=context['guideline'];norm='guideline:'+doc['document_id']+':'+str(doc['version'])
        with self.ws.write() as conn:
            agents._event(conn,key,'tool_result',{'tool':'read_guideline','citations':[norm]})
            _,view=visual_evidence.image_view(self.ws.asset(item['issue_id'])[1],item['issue_id'])
            raw={'views':[{'image_index':1,'facts':[{'id':'F1','text':'圆形在方块左侧','bbox':[.1,.2,.9,.8],'visibility':'visible','kind':'spatial','frame':'observer','anchor':'方块','basis':'原图水平位置'}],
                'checks':[{'field':f,'status':'contradicted' if f=='contrast' else 'supported','fact_ids':['F1'],'reason':'受控工程夹具'} for f in ('caption','contrast','fact','evidence')]}],
                'uncertainties':[],'conflicts':[],'contrast_check':'valid_conflict'}
            observed=visual_evidence.normalize(raw,[view])|{'payload_sha256':agents.digest(canonical(agents._payload(context)).encode())}
            n=agents._event(conn,key,'visual_evidence',{'fixture_only':True,'result':observed})
            result=visual_evidence.cite(observed,n)
            agents._event(conn,key,'tool_result',{'tool':'inspect_images','issue_ids':[item['issue_id']],**result})
        rule=agents._rules(doc)[-1]['citation_id']
        return task,key,user,run,context,[norm,rule,result['facts'][0]['citation_id']]

    @staticmethod
    def claims(context,citations,patch=None):
        values=patch if patch is not None else agents._payload(context)
        return [{'field':k,'text':v,'fact_ids':[citations[-1]],'rule_ids':[citations[-2]]} for k,v in values.items()]

    def test_repair_permission_confirmation_staleness_and_private_run(self):
        task,key,user,run,context,citations=self.setup_agent()
        with self.assertRaises(WorkflowError):agents._tool(self.ws,user,run,context,'propose_draft',{'patch':{'fact':'偷改事实'},'reason':'test','citations':citations})
        result=agents._tool(self.ws,user,run,context,'propose_draft',{'patch':{'contrast':'圆形在方块右侧'},'reason':'修正同义对照','citations':citations,'claims':self.claims(context,citations,{'contrast':'圆形在方块右侧'})})
        self.assertTrue(result['human_confirmation_required'])
        with closing(self.ws._connect()) as conn:self.assertIsNone(conn.execute('SELECT * FROM private_draft WHERE task_id=?',(task,)).fetchone())
        self.call('qa','/api/agents/'+key,status=403)
        self.call('qa','/api/agents/confirm-reference',{'issue_id':context['issue_id'],'confirm':True},403)
        self.call('operations','/api/agents/confirm-reference',{'issue_id':context['issue_id'],'confirm':True},400)
        candidates=self.call('operations','/api/iterations/'+self.seed['iterations'][0])['items']
        original=next(x['issue_id'] for x in candidates if x['evidence'].get('accepted_fact') and x['evidence'].get('fact_basis') and not x['hold'])
        verified=self.call('operations','/api/agents/confirm-reference',{'issue_id':original,'confirm':True})
        self.assertFalse(verified['experimental_gold_promoted'])
        self.call('production','/api/agents/'+key+'/adopt',{'confirm':True})
        data=self.call('production','/api/tasks/'+task)
        self.assertEqual(data['private_draft']['caption'],context['versions'][-1]['payload']['caption'])
        self.assertEqual(data['private_draft']['contrast'],'圆形在方块右侧')
        self.assertEqual(data['state'],'REWORK')

    def test_first_review_has_agent_attribution_and_second_review_is_denied(self):
        task,key,user,run,context,citations=self.setup_agent('SUBMITTED','qa')
        result=agents._tool(self.ws,user,run,context,'first_review',{'decision':'APPROVE','reason':'已查图与规范','fields':[],'citations':citations,'claims':self.claims(context,citations)})
        self.assertTrue(result['executed']);self.assertEqual(self.call('qa','/api/tasks/'+task)['state'],'APPROVED')
        with closing(self.ws._connect()) as conn:
            current=agents._load(conn,user['id'],key);new=agents._fresh(self.ws,conn,user,current)
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM agent_action WHERE run_id=?',(key,)).fetchone()[0],1)
        with self.assertRaises(WorkflowError):agents._tool(self.ws,user,current,new,'first_review',{'decision':'APPROVE','reason':'越过二审','fields':[],'citations':citations})
        self.call('qa','/api/tasks/'+task+'/review',{'stage':2,'version':1,'decision':'APPROVE','reason':'人工二审测试','fields':[]})
        self.assertEqual(self.call('qa','/api/tasks/'+task)['state'],'COMPLETED')

    def test_human_resume_same_run_and_stale_draft_guard(self):
        task,key,user,run,context,citations=self.setup_agent()
        agents._tool(self.ws,user,run,context,'request_human',{'question':'需要补充说明','options':['确认','保留']})
        with patch.object(agents,'_launch'):
            result=self.call('production','/api/agents/'+key+'/resume',{'response':'只修对照'})
        self.assertEqual(result['id'],key)
        self.call('production','/api/tasks/'+task+'/draft',{'payload':{'contrast':'人工先改'}})
        with self.assertRaises(WorkflowError):agents._tool(self.ws,user,run,context,'propose_draft',{'patch':{'contrast':'模型覆盖'},'reason':'test','citations':citations})
        self.call('production','/api/agents/'+key+'/cancel',{})

    def test_uncertainty_and_budget_block_network(self):
        task,key,user,run,context,citations=self.setup_agent('SUBMITTED','qa')
        with self.ws.write() as conn:
            prior=json.loads(conn.execute("SELECT detail FROM agent_event WHERE run_id=? AND kind='tool_result' AND json_extract(detail,'$.tool')='inspect_images'",(key,)).fetchone()[0])
            agents._event(conn,key,'tool_result',prior|{'uncertainties':['遮挡']})
        result=agents._tool(self.ws,user,run,context,'first_review',{'decision':'APPROVE','reason':'猜测','fields':[],'citations':citations,'claims':self.claims(context,citations)})
        self.assertTrue(result['human_confirmation_required']);self.assertEqual(self.call('qa','/api/tasks/'+task)['state'],'SUBMITTED')
        with patch.object(ai.Run,'_send') as network:
            with self.assertRaises(WorkflowError):agents._call(self.ws,user,key,'test',{})
            network.assert_not_called()

    def test_batch_filter_before_pagination_and_multi_image_transport(self):
        task,key,user,run,context,citations=self.setup_agent()
        page=self.call('operations','/api/projects/'+self.project+'/catalog/assets?batch='+context['batch_id']+'&size=10')
        self.assertEqual(page['total'],1);self.assertTrue(page['batches']);self.assertEqual({r['batch_id'] for r in page['rows']},{context['batch_id']})
        self.call('operations','/api/projects/'+self.project+'/catalog/assets?batch='+'f'*32,status=400)
        image=self.ws.asset(context['issue_id'])[1];sent=[]
        p=ai.Provider('mock','http://127.0.0.1:9/v1','mock','test',mode='mock')
        def send(body,headers):sent.append(json.loads(body));return canonical({'choices':[{'message':{'content':'{"ok":true}'}}]}).encode()
        with patch.object(ai.Run,'_send',side_effect=send):
            r=ai.Run(p,self.root/'multi','fixture','CONFIRM_MOCK');r.call('compare','test',{},[image,image],lambda x:None)
        self.assertEqual(len(sent[0]['messages'][1]['content']),3)
        self.assertEqual(r.resources()['calls'],1)

    def test_shared_budget_survives_new_connection_and_blocks_fifth_request(self):
        self.setup_agent()
        cfg=agents.settings()
        for i in range(4):agent_budget.reserve(cfg,'fixture-attempt-'+str(i),100,200,20)
        self.assertEqual(agent_budget.totals(cfg),(4,400,800,80))
        with self.assertRaises(WorkflowError):agent_budget.reserve(cfg,'fixture-fifth',100,200,20)
        self.assertEqual(agent_budget.totals(cfg)[0],4)
