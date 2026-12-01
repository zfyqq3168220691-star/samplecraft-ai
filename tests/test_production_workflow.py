import base64,csv,io,json,unittest
import test_access_control as fixtures
import test_workbench as base
from samplecraft import production_io


class ProductionWorkflowTest(unittest.TestCase):
    setUp=fixtures.AccessControlTest.setUp
    call=fixtures.AccessControlTest.call
    task=fixtures.AccessControlTest.task
    standard=base.WorkbenchTest.standard
    annotation_batch=base.WorkbenchTest.annotation_batch

    def new_task(self):
        batch=self.annotation_batch()
        self.call('operations','/api/iterations/'+batch+'/plan',{'objective':'标注','vary':'左右','preserve':'原图',
            'stop_condition':'两级审核','coverage':{'图文标注':1}})
        self.call('operations','/api/iterations/'+batch+'/approve',{})
        member=self.call('operations','/api/iterations/'+batch)['items'][0]
        rejected=self.call('operations','/api/iterations/'+batch+'/tasks',{'kind':'sample','review_policy':1,'issue_id':member['issue_id'],
            'assignee':self.people['production']['id'],'reviewer':self.people['qa']['id'],'notes':'尝试跳过二审'},400)
        self.assertIn('两级审核',rejected['error'])
        task=self.call('operations','/api/iterations/'+batch+'/tasks',{'kind':'sample','issue_id':member['issue_id'],
            'assignee':self.people['production']['id'],'reviewer':self.people['qa']['id'],'notes':'受控自动测试'})['id']
        self.batch=batch
        return task

    def payload(self):return dict(caption='圆形在方块左侧',contrast='圆形在方块右侧',fact='圆形在左侧',evidence='图中两物体横坐标')

    def submit(self,task,version=None,payload=None):
        self.call('production','/api/tasks/'+task+'/start',{})
        self.call('production','/api/tasks/'+task+'/submit',{'payload':payload or self.payload(),'base_version':version})
        self.call('qa','/api/tasks/'+task+'/begin-review',{})

    def review(self,task,stage,decision='APPROVE',version=1):
        return self.call('qa','/api/tasks/'+task+'/review',{'version':version,'stage':stage,'decision':decision,'reason':'逐项核对',
            'fields':['contrast'] if decision=='REWORK' else []})

    def test_same_account_two_reviews_and_no_complete_bypass(self):
        task=self.new_task();self.submit(task);self.review(task,1)
        self.assertEqual(self.call('qa','/api/tasks/'+task)['state'],'APPROVED')
        self.call('qa','/api/tasks/'+task+'/complete',{},400)
        self.call('operations','/api/iterations/'+self.batch+'/publish',{},400)
        self.call('qa','/api/tasks/'+task+'/review',{'version':1,'stage':1,'decision':'APPROVE','reason':'重复','fields':[]},400)
        self.call('production','/api/tasks/'+task+'/review',{'version':1,'stage':2,'decision':'APPROVE','reason':'越权','fields':[]},403)
        self.review(task,2)
        data=self.call('qa','/api/tasks/'+task);self.assertEqual(data['state'],'COMPLETED')
        self.assertEqual([x['stage'] for x in data['review_stages']],[1,2])
        with self.ws.write() as conn:
            self.assertEqual(conn.execute('SELECT COUNT(DISTINCT actor) FROM task_review_stage WHERE task_id=?',(task,)).fetchone()[0],1)
        self.call('operations','/api/iterations/'+self.batch+'/publish',{})

    def test_second_rejection_resets_both_stages_and_locks_unchanged_fields(self):
        task=self.new_task();self.submit(task);self.review(task,1);self.review(task,2,'REWORK')
        self.call('production','/api/tasks/'+task+'/start',{})
        self.call('production','/api/tasks/'+task+'/submit',{'base_version':1,'payload':{'caption':'擅改'}},400)
        self.call('production','/api/tasks/'+task+'/submit',{'base_version':1,'payload':{'contrast':'圆形在方块的右方'} })
        self.call('qa','/api/tasks/'+task+'/begin-review',{})
        self.call('qa','/api/tasks/'+task+'/review',{'version':2,'stage':2,'decision':'APPROVE','reason':'绕过一审','fields':[]},400)
        self.review(task,1,version=2);self.review(task,2,version=2)
        stages=self.call('qa','/api/tasks/'+task)['review_stages']
        self.assertEqual([(r['version'],r['stage'],r['decision']) for r in stages],[(1,1,'APPROVE'),(1,2,'REWORK'),(2,1,'APPROVE'),(2,2,'APPROVE')])

    def file(self,task,version=0,**changes):
        out=io.StringIO(newline='');w=csv.writer(out);w.writerow(production_io.HEADERS)
        w.writerow([task,version]+[(self.payload()|changes)[k] for k in production_io.FIELDS])
        return {'format':'csv','file_base64':base64.b64encode(out.getvalue().encode('utf-8-sig')).decode()}

    def test_import_preview_private_draft_stale_and_scope(self):
        task=self.new_task();path='/api/projects/'+self.project+'/production-import/'
        data=self.file(task);preview=self.call('production',path+'preview',data)
        self.assertEqual(preview['valid_count'],1);self.assertEqual(preview['errors'],[])
        self.assertIsNone(self.call('production','/api/tasks/'+task)['private_draft'])
        apply=data|{k:preview[k] for k in ('input_sha256','snapshot_sha256')}|{'confirm':True}
        self.assertEqual(self.call('production',path+'apply',apply)['submitted'],0)
        self.assertEqual(self.call('production','/api/tasks/'+task)['state'],'IN_PROGRESS')
        self.assertNotIn('private_draft',self.call('operations','/api/tasks/'+task))
        self.call('production',path+'apply',apply,400)
        self.call('qa',path+'preview',data,403)
        wrong=self.file(self.task('COMPLETED'));self.assertTrue(self.call('production',path+'preview',wrong)['errors'])
        bad=self.file('f'*32);self.assertTrue(self.call('production',path+'preview',bad)['errors'])

    def test_xlsx_export_roundtrip_and_rework_scope(self):
        task=self.new_task();self.submit(task);self.review(task,1,'REWORK')
        path='/api/projects/'+self.project+'/production-import/'
        self.assertTrue(self.call('production',path+'preview',self.file(task,1,caption='改坏锁定字段'))['errors'])
        self.assertFalse(self.call('production',path+'preview',self.file(task,1,contrast='仅改对照'))['errors'])
        exported=self.call('production','/api/projects/'+self.project+'/production-files?kind=template&format=xlsx&batch='+self.batch)
        self.assertTrue(exported['filename'].endswith('.xlsx'))
        preview=self.call('production',path+'preview',{'format':'xlsx','file_base64':exported['content_base64']})
        self.assertEqual(preview['valid_count'],1)
        self.call('qa','/api/projects/'+self.project+'/production-files?kind=template',status=403)
        progress=self.call('operations','/api/projects/'+self.project+'/production-files?kind=progress&format=csv')
        self.assertIn('待返修',base64.b64decode(progress['content_base64']).decode('utf-8-sig'))

    def test_import_all_or_nothing_and_duplicate_rows(self):
        task=self.new_task();data=self.file(task);raw=base64.b64decode(data['file_base64']).decode('utf-8-sig')
        data['file_base64']=base64.b64encode((raw+raw.splitlines(True)[1]).encode('utf-8-sig')).decode()
        path='/api/projects/'+self.project+'/production-import/'
        result=self.call('production',path+'preview',data)
        self.assertEqual(result['valid_count'],1);self.assertEqual(len(result['errors']),1)
        self.call('production',path+'apply',data|result|{'confirm':True},400)
        self.assertIsNone(self.call('production','/api/tasks/'+task)['private_draft'])
        self.assertEqual(self.call('production','/api/tasks/'+task)['state'],'PENDING')

    def test_export_frozen_results_and_review_evidence(self):
        task=self.new_task();self.submit(task);self.review(task,1);self.review(task,2)
        delivery=self.call('operations','/api/iterations/'+self.batch+'/publish',{})['id']
        url='/api/projects/'+self.project+'/production-files?kind=delivery&delivery='+delivery
        result=self.call('operations',url+'&format=jsonl')
        member=json.loads(base64.b64decode(result['content_base64']).decode())
        self.assertEqual(len(member['review_stages']),2);self.assertEqual(member['sample'],self.payload())
        self.call('production',url+'&format=jsonl',status=403)


if __name__=='__main__':unittest.main()
