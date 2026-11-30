"""Read-only catalogs must preserve task/project grants and stable pagination."""
import json
import unittest
import test_access_control as fixtures
from samplecraft.core import canonical


class CatalogTest(unittest.TestCase):
    setUp=fixtures.AccessControlTest.setUp
    call=fixtures.AccessControlTest.call
    task=fixtures.AccessControlTest.task

    def test_assets_pagination_search_and_summary_permissions(self):
        url='/api/projects/'+self.project+'/catalog/assets'
        first=self.call('operations',url)
        second=self.call('operations',url+'?page=2')
        self.assertEqual((first['total'],len(first['rows']),len(second['rows'])),(20,10,10))
        self.assertFalse({r['id'] for r in first['rows']} & {r['id'] for r in second['rows']})
        self.assertNotIn('caption',canonical(first))
        self.assertEqual(self.call('operations',url+'?q=negative-no-such-record')['total'],0)
        self.assertEqual(self.call('operations',url+'?page=999')['page'],2)
        for query in ['?size=999','?page=0','?page=abc']:
            self.call('operations',url+query,status=400)
        for role in ['production','qa','model','project_admin','platform_admin']:
            self.call(role,url,status=403)

    def test_deliveries_scope_and_release_members(self):
        base='/api/projects/'+self.project
        releases=self.call('model',base+'/catalog/deliveries')
        self.assertEqual(releases['total'],3)
        key=releases['rows'][0]['id']
        release=self.call('model',base+'/releases/'+key)
        self.assertGreater(release['total'],0)
        self.assertEqual(len(release['sha256']),64)
        self.assertNotIn('payload',canonical(release))
        for role in ['production','qa','project_admin','platform_admin']:
            self.call(role,base+'/releases/'+key,status=403)
        user=self.call('platform_admin','/api/accounts',{'username':'unassigned-model','password':'catalog-test-password'})
        self.call('project_admin',base+'/members',{'username':'unassigned-model','role':'model'})
        self.people['unassigned']={'username':'unassigned-model','password':'catalog-test-password','id':user['id']}
        self.assertEqual(self.call('unassigned',base+'/catalog/deliveries')['total'],0)
        self.call('unassigned',base+'/releases/'+key,status=403)
        self.call('operations','/api/projects/'+'f'*32+'/releases/'+key,status=403)

    def test_versions_and_diff_are_read_only_and_blind(self):
        task=self.call('production','/api/tasks/'+self.task('RESUBMITTED'))
        base='/api/issues/'+task['issue_id']
        versions=self.call('qa',base+'/versions')
        self.assertEqual(versions['total'],2)
        self.assertEqual(versions['rows'][0]['changed_fields'],['contrast'])
        self.assertNotIn('actor',canonical(versions))
        self.assertNotIn('payload',canonical(versions))
        diff=self.call('production',base+'/version-pair?from=1&to=2')
        self.assertEqual([r['field'] for r in diff['fields'] if r['changed']],['contrast'])
        self.assertEqual(len(diff['fields']),4)
        after=self.call('production','/api/tasks/'+task['id'])
        self.assertEqual((after['state'],after['history']),(task['state'],task['history']))
        self.call('model',base+'/versions',status=403)
        for query in ['?from=1&to=1','?from=0&to=2','?from=1&to=3','?from=bad&to=2']:
            self.call('production',base+'/version-pair'+query,status=400)

    def test_guidelines_are_restricted_to_authorized_work(self):
        endpoint='/api/projects/'+self.project+'/guidelines'
        operations=self.call('operations',endpoint)
        self.assertGreater(len(operations),0)
        for role in ['production','qa','model']:
            rows=self.call(role,endpoint)
            self.assertGreater(len(rows),0)
            self.assertLessEqual(len(rows),len(operations))
            self.assertTrue(all(set(r)=={'id','title','plan','approved_at'} for r in rows))
        for role in ['project_admin','platform_admin']:
            self.call(role,endpoint,status=403)


if __name__=='__main__': unittest.main()
