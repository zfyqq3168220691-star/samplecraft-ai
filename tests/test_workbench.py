import json
import base64
import os
import unittest
import tempfile
from pathlib import Path
from unittest.mock import patch
from urllib.parse import quote
import test_access_control as fixtures
from samplecraft import workbench,identity
from samplecraft import ai
from samplecraft.core import canonical


class WorkbenchTest(unittest.TestCase):
    setUp=fixtures.AccessControlTest.setUp
    call=fixtures.AccessControlTest.call
    task=fixtures.AccessControlTest.task

    def standard(self,body='# 左右规范\n\n## 参照视角\n采用观察者视角判断圆形和方块左右关系。'):
        base='/api/projects/'+self.project+'/standards'
        key=self.call('operations',base,{'title':'图文规则','body':body})['id']
        self.call('operations','/api/documents/'+key+'/standard-publish',{'version':1,'confirm':True})
        return key

    def annotation_batch(self):
        doc=self.standard()
        issue=self.call('production','/api/tasks/'+self.task('IN_PROGRESS'))['issue_id']
        image=self.ws.asset(issue)[1]
        return self.call('operations','/api/projects/'+self.project+'/annotation-batches',{
            'title':'正常标注需求','document_id':doc,'version':1,'annotation_request':'按规范标注左右关系',
            'items':[{'title':'待标注素材','source':'原创受控夹具','license':'仅用于自动测试','origin':'synthetic',
                'family':'fixture:normal-input','image':base64.b64encode(image).decode()}]})['id']

    def test_normal_annotation_entry_is_not_a_model_failure(self):
        batch=self.annotation_batch();data=self.call('operations','/api/iterations/'+batch)
        member=data['items'][0];evidence=member['evidence']
        self.assertEqual(evidence['observation_kind'],'annotation_input')
        self.assertEqual(evidence['observed_output'],'');self.assertEqual(evidence['reference_status'],'unverified')
        self.assertIsNone(member['hold']);self.assertEqual(data['groups'][0]['disposition'],'PRODUCE')
        triage=self.call('operations','/api/projects/'+self.project+'/work-items?module=triage&history=1&size=50')['rows']
        self.assertNotIn(batch,[r['batch_id'] for r in triage])
        self.call('qa','/api/projects/'+self.project+'/annotation-batches',{'title':'越权'},403)
        with self.ws.write() as conn:conn.execute('DELETE FROM batch_guideline WHERE iteration_id=?',(batch,))
        from samplecraft import batches
        from samplecraft.core import WorkflowError
        with self.assertRaises(WorkflowError):batches.save_plan(self.ws,batch,{'objective':'标注','vary':'左右','preserve':'对象',
            'stop_condition':'质检','coverage':{'图文标注':1}})
        with self.assertRaises(WorkflowError):self.ws.approve(member['issue_id'],'bypass')
        # The original badcase evidence gate is unchanged.
        with self.ws.write() as conn:
            values=evidence|{'observation_kind':'synthetic_demo','observed_output':'错误输出','accepted_fact':'','fact_basis':''}
            key=self.ws._insert_issue(conn,(__import__('hashlib').sha256(self.ws.asset(member['issue_id'])[1]).hexdigest(),'png',self.ws.asset(member['issue_id'])[1]),values)
            self.assertIsNotNone(conn.execute('SELECT 1 FROM issue_hold WHERE issue_id=?',(key,)).fetchone())

    def test_home_acceptance_uses_task_completion_not_only_review(self):
        batch=self.annotation_batch()
        self.call('operations','/api/iterations/'+batch+'/plan',{'objective':'标注','vary':'左右','preserve':'原图',
            'stop_condition':'独立质检并完成任务','coverage':{'图文标注':1}})
        self.call('operations','/api/iterations/'+batch+'/approve',{})
        member=self.call('operations','/api/iterations/'+batch)['items'][0]
        task=self.call('operations','/api/iterations/'+batch+'/tasks',{'kind':'sample','issue_id':member['issue_id'],
            'assignee':self.people['production']['id'],'reviewer':self.people['qa']['id'],'notes':'fixture'})['id']
        self.call('production','/api/tasks/'+task+'/accept',{});self.call('production','/api/tasks/'+task+'/start',{})
        self.call('production','/api/tasks/'+task+'/submit',{'payload':{'caption':'圆形在方块左侧','contrast':'圆形在方块右侧',
            'fact':'圆形在方块左侧','evidence':'原图主体横坐标'}})
        self.call('qa','/api/tasks/'+task+'/begin-review',{})
        self.call('qa','/api/tasks/'+task+'/review',{'version':1,'decision':'APPROVE','reason':'fixture independent review','fields':[]})
        status=self.call('operations','/api/iterations/'+batch+'/acceptance-status')
        self.assertFalse(status['can_publish']);self.assertIn('数据质检专员',status['waiting_on'])
        queue='/api/projects/'+self.project+'/work-items?module=delivery&queue=actionable&size=50'
        self.assertNotIn(batch,[r['batch_id'] for r in self.call('operations',queue)['rows']])
        self.call('operations','/api/iterations/'+batch+'/publish',{},400)
        self.call('qa','/api/tasks/'+task+'/complete',{},400)
        self.call('qa','/api/tasks/'+task+'/review',{'version':1,'stage':2,'decision':'APPROVE','reason':'second review','fields':[]})
        self.assertTrue(self.call('operations','/api/iterations/'+batch+'/acceptance-status')['can_publish'])
        self.assertIn(batch,[r['batch_id'] for r in self.call('operations',queue)['rows']])

    def test_distinct_business_objects_and_project_permissions(self):
        base='/api/projects/'+self.project+'/work-items?module='
        problems=self.call('operations',base+'triage&history=1&size=50')['rows']
        orders=self.call('operations',base+'planning&history=1&size=50')['rows']
        deliveries=self.call('operations',base+'delivery&size=50')['rows']
        self.assertGreater(len(problems),0);self.assertGreater(len(orders),0);self.assertGreater(len(deliveries),0)
        self.assertTrue(all(x['kind']=='problem_group' for x in problems))
        self.assertTrue(all(x['kind']=='production_order' for x in orders))
        self.assertTrue(all(x['kind']=='acceptance_batch' for x in deliveries))
        self.assertTrue(all(x['active'] for x in self.call('operations',base+'triage')['rows']))
        self.call('qa',base+'triage',status=403)
        self.call('project_admin',base+'planning',status=403)
        self.call('operations',base+'unknown',status=400)

    def test_guideline_publication_revision_and_pinned_version(self):
        key=self.standard(); task=self.call('production','/api/tasks/'+self.task('IN_PROGRESS'))
        # Existing already-approved work must not have a version silently bound later.
        self.call('operations','/api/iterations/'+task['iteration_id']+'/guideline',{'document_id':key,'version':1},400)
        pending=self.call('operations','/api/iterations?project='+self.project,{'迭代名称':'规范绑定控制'})['id']
        self.call('operations','/api/iterations/'+pending+'/guideline',{'document_id':key,'version':1})
        self.call('operations','/api/documents/'+key+'/revise',{'title':'修订规则','body':'# 左右规范\n\n## 参照视角\n新版本保留观察者约定。'})
        before=self.call('production','/api/documents/'+key+'/revision?version=1')
        self.assertEqual(before['status'],'approved')
        self.call('production','/api/documents/'+key+'/revision?version=2',status=403)
        self.call('operations','/api/documents/'+key+'/standard-publish',{'version':2,'confirm':True})
        bound=self.call('operations','/api/iterations/'+pending+'/guideline')['guideline']
        self.assertEqual(bound['version'],1);self.assertIn('圆形',bound['body'])
        self.assertIn('新版本',self.call('production','/api/documents/'+key+'/revision?version=2')['body'])
        self.call('production','/api/documents/'+key+'/revise',{'title':'篡改','body':'错误'},403)

    def test_retrieval_excludes_private_other_project_and_gold(self):
        key=self.standard()
        self.call('production','/api/documents',{'project_id':self.project,'title':'私有测试SECRET','body':'私有左右证据SECRET'})
        self.call('operations','/api/documents',{'project_id':self.project,'title':'金标准HIDDEN','body':'左右隐藏答案HIDDEN','classification':'holdout_gold'})
        result=self.call('qa','/api/knowledge/retrieve?project='+self.project+'&query='+quote('左右'))
        self.assertTrue(any(r['document_id']==key for r in result['items']))
        self.assertNotIn('SECRET',canonical(result));self.assertNotIn('HIDDEN',canonical(result))
        self.assertEqual(self.call('qa','/api/knowledge/retrieve?project='+self.project+'&query=ZZZ_NEGATIVE_998')['total'],0)
        self.call('qa','/api/knowledge/retrieve?project='+'f'*32+'&query='+quote('左右'),status=403)

    def test_context_is_owner_and_task_scoped_and_no_inference(self):
        key=self.standard(); task=self.task('IN_PROGRESS')
        convo=self.call('production','/api/conversations',{'project_id':self.project,'title':'私有协作','mode':'copilot'})['id']
        payload={'conversation_id':convo,'mode':'copilot','resource_type':'task','resource_id':task,'question':'左右关系如何制作'}
        result=self.call('production','/api/assistant/context',payload)
        self.assertEqual(result['generation'],'NOT_RUN');self.assertEqual(result['context']['id'],task)
        self.call('qa','/api/assistant/context',payload,status=403)
        other=self.call('model','/api/conversations',{'project_id':self.project,'title':'评测','mode':'copilot'})['id']
        self.call('model','/api/assistant/context',payload | {'conversation_id':other},status=403)
        with patch.dict(os.environ,{'SAMPLECRAFT_ENABLE_ASSISTANT':'0','SAMPLECRAFT_ENABLE_LIVE_MODEL':'0'}):
            self.call('production','/api/assistant/answer',payload,status=400)
        with self.ws.write() as conn: self.assertEqual(conn.execute('SELECT COUNT(*) FROM assistant_request').fetchone()[0],0)

    def test_private_conversation_citations_follow_revocation(self):
        doc=self.call('production','/api/documents',{'project_id':self.project,'title':'个人材料','body':'secret-reference'})['id']
        convo=self.call('production','/api/conversations',{'project_id':self.project,'title':'带引用的对话'})['id']
        with self.ws.write() as conn:
            conn.execute('UPDATE ai_conversation SET messages=? WHERE id=?',(canonical([{'role':'assistant','text':'derived-secret','citations':[{'document_id':doc,'version':1}]}]),convo))
        self.call('production','/api/conversations/'+convo+'/share',{'shared':True,'confirm':True})
        visible=self.call('qa','/api/conversations/'+convo)
        self.assertNotIn('derived-secret',canonical(visible));self.assertNotIn(doc,canonical(visible))
        self.assertIn('derived-secret',canonical(self.call('production','/api/conversations/'+convo)))

    def test_delivered_correction_is_rejected(self):
        with self.ws.write() as conn:
            batch=conn.execute('SELECT iteration_id FROM batch_delivery LIMIT 1').fetchone()[0]
        self.call('operations','/api/iterations/'+batch+'/correct',{'issue_id':'a'*32,'corrected_fact':'change','correction_basis':'test'},400)

    def test_guideline_roles_can_suggest_but_only_operations_create_and_publish(self):
        key=self.standard()
        for role in ['production','qa','model','project_admin']:
            self.call(role,'/api/projects/'+self.project+'/standards',{'title':'未授权规范','body':'test'},403)
        suggestion=self.call('qa','/api/documents/'+key+'/suggest-revision',{'title':'补充遮挡边界','body':'建议写明无法确认时的处理方式。','confirm':True})
        self.assertEqual(self.call('operations','/api/projects/'+self.project+'/standards')['suggestions'][0]['id'],suggestion['id'])
        self.assertIn('无法确认',self.call('operations','/api/documents/'+suggestion['id']+'/revision?version=1')['body'])
        self.call('qa','/api/documents/'+key+'/standard-publish',{'version':1,'confirm':True},403)
        self.call('production','/api/documents/'+key+'/suggest-revision',{'title':'越权','body':'test','confirm':True},403)

    def test_text_model_transport_has_no_dummy_image_and_no_network(self):
        provider=ai.Provider('transport-test','http://127.0.0.1:1234/v1','fixture','fixture-v1',mode='mock')
        observed=[]
        def reply(_,payload,headers):
            observed.append(json.loads(payload))
            return canonical({'choices':[{'message':{'content':'{"answer":"fixture"}'}}],'usage':{'prompt_tokens':10,'completion_tokens':8}}).encode()
        with tempfile.TemporaryDirectory() as folder,patch.object(ai.Run,'_send',reply):
            run=ai.Run(provider,Path(folder)/'attempt','text transport fixture','CONFIRM_MOCK')
            result=run.call('text','Return JSON',{'question':'fixture'},None,lambda v:None)
            self.assertEqual(result['answer'],'fixture');self.assertEqual(run.resources()['calls'],1)
        self.assertIsInstance(observed[0]['messages'][1]['content'],str)
        self.assertNotIn('image_url',canonical(observed))


if __name__=='__main__': unittest.main()
