import tempfile
import unittest
from pathlib import Path
from explanations.store import fingerprint, source_hash, write_json
from explanations.bundle import preview_bundle, bundle
from explanations.install import check_installable, install

class PreviewTests(unittest.TestCase):
    def fixture(self, root):
        run=root/'run';source='x = 1\n'
        plan={'test':True}
        p={'lecture':'example','file':'example.py','source_hash':source_hash(source),
           'transcript_hash':'fixture','captions':{},'lines':{'example.py:1':{'line_number':1,'hidden':False,'step_indices':[],'anchor':None}}}
        p['artifact_id']=fingerprint(p)
        req={'arm':'C','replicate':0,'id':'fixture.C.g.r0','target_ids':['example.py:1'],'group_id':'g','allowed_caption_ids':[],'window_ids':[]}
        m={'prepared_hash':p['artifact_id'],'plan_hash':fingerprint(plan),'requests':{req['id']:req}}
        m['manifest_hash']=fingerprint(m)
        for name,value in [('manifest',m),('prepared',p),('plan',plan)]:write_json(run/f'{name}.json',value)
        write_json(run/'validated'/f"{req['id']}.json",{'request_id':req['id'],'lines':{'example.py:1':{'what':['Assign 1 to x.'],'lecture':[],'support_state':'code_only'}}})
        return run,{'lecture':'example','file':'example.py','source':source}

    def test_preview_requires_opt_in_and_preserves_review_status(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);run,data=self.fixture(root)
            with self.assertRaises(ValueError): preview_bundle(run,'C',root/'out',True)
            with self.assertRaises(ValueError): bundle(run,'C',root/'out',True)
            artifact=preview_bundle(run,'C',root/'out',True,'User approved local preview')
            self.assertNotIn('decision_hash',artifact)
            self.assertEqual(artifact['lines']['1']['review_status'],'unreviewed')
            with self.assertRaises(ValueError): check_installable(artifact)
            self.assertIs(check_installable(artifact,allow_unreviewed_preview=True),artifact)
            tampered=dict(artifact,lines={'1':{**artifact['lines']['1'],'review_status':'reviewed'}})
            with self.assertRaises(ValueError): check_installable(tampered,allow_unreviewed_preview=True)
            with self.assertRaises(ValueError): bundle(run,'C',root/'out',True)

    def test_missing_coverage_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);run,_=self.fixture(root)
            with self.assertRaises(ValueError): preview_bundle(run,'B',root/'out',True,'User approved')

    def test_install_writes_only_the_bundle_and_keeps_source_compatibility(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);run,_=self.fixture(root)
            old=preview_bundle(run,'C',root/'old',True,'User approved')
            old.pop('artifact_id');old['compatible_source_hashes']=['compatible']
            old['artifact_id']=fingerprint(old)
            ext=root/'ext'
            write_json(ext/'explanations/example.json',old)
            write_json(ext/'panopto/example.json',{'format':1})
            before=(ext/'panopto/example.json').read_bytes()
            artifact=install(run,root/'out',ext,'User approved')
            self.assertEqual(artifact['compatible_source_hashes'],['compatible'])
            self.assertEqual(artifact['generation_method'],'full_transcript')
            self.assertEqual((ext/'explanations/example.json').read_text(),(root/'out/example.json').read_text())
            self.assertEqual((ext/'panopto/example.json').read_bytes(),before)
            self.assertEqual(sorted(p.relative_to(ext).as_posix() for p in ext.rglob('*') if p.is_file()),
                             ['explanations/example.json','panopto/example.json'])

    def test_install_rejects_a_tampered_existing_bundle(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);run,_=self.fixture(root)
            old=preview_bundle(run,'C',root/'old',True,'User approved');old['lines']['1']['what']=['edited by hand']
            ext=root/'ext';write_json(ext/'explanations/example.json',old)
            before=(ext/'explanations/example.json').read_bytes()
            with self.assertRaisesRegex(ValueError,'hash mismatch'):
                install(run,root/'out',ext,'User approved')
            self.assertEqual((ext/'explanations/example.json').read_bytes(),before)
