"""Deterministic contract/provenance probes, not a model accuracy benchmark."""
import copy
import io
import unittest
from PIL import Image
from samplecraft import retrieval,visual_evidence,agents,workbench
from samplecraft.core import WorkflowError,canonical,digest
import test_role_agents as fixtures


class EvidenceToolsTest(unittest.TestCase):
    def picture(self):
        im=Image.new('RGB',(200,100),'white')
        for x in range(30,75):
            for y in range(15,70):im.putpixel((x,y),(20,70,120))
        output=io.BytesIO();im.save(output,format='PNG');return output.getvalue()

    def response(self,index=1):
        return {'views':[{'image_index':index,'facts':[{'id':'F1','text':'左侧蓝色物体','bbox':[.1,.2,.6,.8],'visibility':'visible','kind':'appearance','frame':'none','anchor':'','basis':'蓝色像素区域'}],
            'checks':[{'field':f,'status':'contradicted' if f=='contrast' else 'supported','fact_ids':['F1'],'reason':'受控夹具'} for f in ('caption','contrast','fact','evidence')]}],
            'uncertainties':[],'conflicts':[],'contrast_check':'valid_conflict'}

    def test_complete_parent_rule_exception_and_source_lines(self):
        body='# 规范\n适用当前批次。\n\n## 空间关系\n'+'主体关系必须按观察者视角描述。'*90+'\n\n但被遮挡而无法判断时，必须转人工，不得补写隐藏事实。\n\n## 其他\n与问题无关。'
        docs=[{'document_id':'a'*32,'version':1,'title':'规范','body':body,'source':'fixture','status':'approved'}]
        rows=retrieval.rank(docs,'左右关系被遮住怎么处理',{'document_id':'a'*32,'version':1})
        self.assertTrue(rows);rule=next(r for r in rows if r['heading']=='空间关系')
        self.assertIn('适用当前批次',rule['body']);self.assertIn('必须转人工',rule['body']);self.assertEqual(rule['source_sha256'],digest(body.encode()))
        self.assertTrue(rule['source_lines']);self.assertTrue(rule['citation_id'].startswith('rule:'))
        self.assertEqual(retrieval.rank(docs,'ZZZ_NEGATIVE_998'),[])
        # No child splits a continuous normative paragraph at a character boundary.
        self.assertTrue(any('主体关系必须按观察者视角描述。'*90 in p['excerpt'] for p in retrieval.passages(body)))

    def test_crop_is_reproducible_and_maps_to_original_pixels(self):
        raw=self.picture();images,views=visual_evidence.crop_view(raw,'case-A',[.25,.1,.75,.9])
        self.assertEqual(views[1]['pixel_box'],[50,10,150,90]);self.assertEqual(images[0],raw)
        with Image.open(io.BytesIO(raw)) as original,Image.open(io.BytesIO(images[1])) as crop:
            self.assertEqual(crop.size,(100,80));self.assertEqual(crop.tobytes(),original.crop((50,10,150,90)).tobytes())
        self.assertEqual(visual_evidence.crop_view(raw,'case-A',[.25,.1,.75,.9])[0][1],images[1])
        value=self.response(1);value['views'].append(self.response(2)['views'][0])
        facts=visual_evidence.normalize(value,views)['facts'];self.assertEqual(facts[1]['bbox'],[.3,.26,.55,.74])
        for invalid in ([0,0,2,1],[.5,.5,.5,.8],[False,0,1,1],[0,0,float('nan'),1],[0,0,.01,.01]):
            with self.assertRaises(WorkflowError):visual_evidence.crop_view(raw,'case-A',invalid)

    def test_exif_orientation_and_static_only(self):
        image=Image.new('RGB',(40,80),'red');exif=Image.Exif();exif[274]=6;out=io.BytesIO();image.save(out,format='JPEG',exif=exif)
        fixed,meta=visual_evidence.image_view(out.getvalue(),'case')
        self.assertEqual((meta['width'],meta['height']),(80,40));self.assertEqual(meta['coordinate_space'],'exif_display_normalized')
        self.assertEqual(meta['source_sha256'],digest(out.getvalue()));self.assertNotEqual(digest(fixed),meta['source_sha256'])
        anim=io.BytesIO();image.save(anim,format='GIF',save_all=True,append_images=[Image.new('RGB',(40,80),'blue')])
        with self.assertRaises(WorkflowError):visual_evidence.image_view(anim.getvalue(),'case')

    def test_occlusion_forged_facts_and_crop_absence_cannot_support_approval(self):
        _,view=visual_evidence.image_view(self.picture(),'case');raw=self.response()
        bad=copy.deepcopy(raw);bad['views'][0]['facts'][0]['visibility']='occluded'
        with self.assertRaises(WorkflowError):visual_evidence.normalize(bad,[view])
        bad=copy.deepcopy(raw);bad['views'][0]['checks'][0]['fact_ids']=['invented']
        with self.assertRaises(WorkflowError):visual_evidence.normalize(bad,[view])
        normalized=visual_evidence.cite(visual_evidence.normalize(raw,[view]),10)|{'payload_sha256':'hash'}
        self.assertEqual(visual_evidence.approval_issues(normalized,'case','hash'),[])
        self.assertTrue(visual_evidence.approval_issues(normalized,'case','changed'))
        raw['views'][0]['facts'][0]['kind']='absence'
        absent=visual_evidence.cite(visual_evidence.normalize(raw,[view]),11)|{'payload_sha256':'hash'}
        self.assertTrue(any('不存在' in x for x in visual_evidence.approval_issues(absent,'case','hash')))
        cropped=copy.deepcopy(normalized)
        for check in cropped['field_checks']:check['view_type']='crop'
        self.assertEqual(len(visual_evidence.approval_issues(cropped,'case','hash')),4)


class ScopedEvidenceTest(unittest.TestCase):
    setUp=fixtures.RoleAgentTest.setUp
    call=fixtures.RoleAgentTest.call
    task=fixtures.RoleAgentTest.task
    standard=fixtures.RoleAgentTest.standard
    annotation_batch=fixtures.RoleAgentTest.annotation_batch
    setup_agent=fixtures.RoleAgentTest.setup_agent
    claims=staticmethod(fixtures.RoleAgentTest.claims)

    def test_bound_revision_retrieval_and_unbound_guideline_exclusion(self):
        task,key,user,run,context,citations=self.setup_agent()
        other=self.standard('# 不适用规范\n\n## 参照视角\n左右关系全部改用物体视角。')
        bound=context['guideline']['document_id']
        self.call('operations','/api/documents/'+bound+'/revise',{'title':'新版左右规范','body':'# 新版\n\n## 参照视角\n新版本只按主体视角记录左右。'})
        self.call('operations','/api/documents/'+bound+'/standard-publish',{'version':2,'confirm':True})
        with self.ws.write() as conn:
            found=workbench.retrieve(conn,user['id'],context['project_id'],'左右关系',context['guideline'])
        self.assertTrue(found['items']);self.assertNotIn(other,{r['document_id'] for r in found['items']})
        self.assertTrue(all(r['version']==context['guideline']['version'] for r in found['items']))
        self.assertIn('观察者',canonical(found));self.assertNotIn('新版本只按主体',canonical(found))

    def test_crop_tool_rechecks_scope_and_caches_identical_observation(self):
        task,key,user,run,context,citations=self.setup_agent()
        # The mock transport sees the full image and crop, never just a misleading crop.
        raw=EvidenceToolsTest().response();raw['views'].append(EvidenceToolsTest().response(2)['views'][0])
        import unittest.mock as mock
        with mock.patch.object(agents,'_call',return_value=raw) as infer:
            request={'issue_id':context['issue_id'],'bbox':[.1,.1,.9,.9],'question':'检查关系区域'}
            result=agents._tool(self.ws,user,run,context,'inspect_region',request)
            self.assertEqual(len(infer.call_args.args[-1]),2)
            self.assertEqual(result['contract'],visual_evidence.VERSION)
            self.assertEqual(result['views'][0]['view_type'],'full');self.assertEqual(result['views'][1]['view_type'],'crop')
            with self.ws.write() as conn:agents._event(conn,key,'tool_result',{'tool':'inspect_region',**result})
            cached=agents._tool(self.ws,user,run,context,'inspect_region',request)
            self.assertTrue(cached['cache_hit']);self.assertEqual(infer.call_count,1)
            second=agents._tool(self.ws,user,run,context,'inspect_region',request|{'bbox':[.2,.2,.8,.8]})
            with self.ws.write() as conn:agents._event(conn,key,'tool_result',{'tool':'inspect_region',**second})
            self.assertTrue(agents._tool(self.ws,user,run,context,'inspect_region',request)['cache_hit'])
            with self.assertRaises(WorkflowError):agents._tool(self.ws,user,run,context,'inspect_region',request|{'bbox':[.25,.25,.75,.75]})
            with self.assertRaises(WorkflowError):agents._tool(self.ws,user,run,context,'inspect_region',request|{'issue_id':'f'*32})
            self.assertEqual(infer.call_count,2)

    def test_missing_claims_hands_off_without_writing_or_approving(self):
        task,key,user,run,context,citations=self.setup_agent()
        result=agents._tool(self.ws,user,run,context,'propose_draft',{'patch':{'contrast':'圆形在方块右侧'},'reason':'没有逐字段证据','citations':citations})
        self.assertTrue(result['human_confirmation_required'])
        self.assertEqual(self.call('production','/api/agents/'+key)['state'],'WAITING_HUMAN')
        self.assertIsNone(self.call('production','/api/tasks/'+task).get('private_draft'))
