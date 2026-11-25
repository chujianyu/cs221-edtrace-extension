import json
from pathlib import Path

import pytest

from explanations.local_pipeline import install_explanations
from explanations.local_teaching import compile_cards
from explanations.store import fingerprint, read_json, write_json
from explanations.tests.test_local_pipeline import prepared
from explanations.switch_explanations import available_methods, switch


def fixture(root, methods=('full', 'qwen_selected')):
    p=prepared();run=root/'saved/rl'
    identity={'methods':list(methods),'prepared':fingerprint(p),'writer':'fixture-model'}
    write_json(run/'identity.json',identity)
    write_json(run/'run.json',{'status':'complete','methods':list(methods)})
    write_json(run/'inputs/prepared.json',p)
    write_json(root/'alignment/data/rl/trace.json',{'files':{'rl.py':p['source']}})
    evidence={'C:1':{'kind':'code','text':p['source']}}
    contexts={k:{'display':v['code'],'kind':'computation','anchor':v['anchor'],'minimum_notes':1,
                 'allowed_source_ids':['C:1']} for k,v in p['lines'].items()}
    for method in methods:
        units={'units':[{'id':'u','label':'Concept','text':method+' insight.', 'sources':['C:1']}],
               'lines':{k:{'unit_ids':['u']} for k in p['lines']}}
        cards=compile_cards(units,contexts,evidence);out=run/method/'repaired'
        write_json(out/'units.json',units)
        write_json(out/'inputs.json',{'method':method,'prepared_hash':fingerprint(p),
                                   'contexts':contexts,'evidence':evidence})
        write_json(out/'explanations.json',{'lines':cards})
    selected=compile_cards(units,contexts,evidence)
    install_explanations('qwen_selected',p,selected,root/'extension/data',root/'initial',{})
    write_json(root/'extension/manifest.json',{'manifest_version':3})
    (root/'extension/untouched.txt').write_text('Keep this runtime file.')
    release=root/'release';write_json(release/'batch.json',{'runs':{'rl':{'run':str(run)}}})
    return release,run


def test_switches_saved_full_then_selected_without_generation(tmp_path):
    release,run=fixture(tmp_path)
    assert available_methods(release)=={'rl':['full','qwen_selected']}
    result=switch('full',['rl'],root=tmp_path,release=release,out=tmp_path/'full-switch')
    installed=read_json(tmp_path/'extension/data/explanations/rl.json')
    assert installed['generation_method']=='full_transcript'
    assert all(v['what']==['Concept: full insight.'] for v in installed['lines'].values())
    assert Path(result['zip']).is_file()
    assert list((tmp_path/'full-switch/backups').glob('*.json'))
    switch('selected',['rl'],root=tmp_path,release=release,out=tmp_path/'selected-switch')
    assert read_json(tmp_path/'extension/data/explanations/rl.json')['generation_method']=='qwen_selected'
    assert (tmp_path/'extension/untouched.txt').read_text()=='Keep this runtime file.'


def test_missing_method_leaves_extension_untouched(tmp_path):
    release,run=fixture(tmp_path,('qwen_selected',))
    path=tmp_path/'extension/data/explanations/rl.json';before=path.read_bytes()
    with pytest.raises(ValueError,match='not available'):
        switch('full',['rl'],root=tmp_path,release=release,out=tmp_path/'switch')
    assert path.read_bytes()==before


def test_changed_current_source_is_rejected(tmp_path):
    release,run=fixture(tmp_path)
    write_json(tmp_path/'alignment/data/rl/trace.json',{'files':{'rl.py':'different source'}})
    before=(tmp_path/'extension/data/explanations/rl.json').read_bytes()
    with pytest.raises(ValueError,match='source'):
        switch('full',['rl'],root=tmp_path,release=release,out=tmp_path/'switch')
    assert (tmp_path/'extension/data/explanations/rl.json').read_bytes()==before


def test_modified_saved_notes_are_rejected(tmp_path):
    release,run=fixture(tmp_path)
    path=run/'full/repaired/explanations.json';data=read_json(path)
    next(iter(data['lines'].values()))['what']=['Tampered.'];write_json(path,data)
    with pytest.raises(ValueError,match='match'):
        switch('full',['rl'],root=tmp_path,release=release,out=tmp_path/'switch')


def test_explicit_run_is_supported(tmp_path):
    release,run=fixture(tmp_path)
    result=switch('full',['rl'],root=tmp_path,run=run,out=tmp_path/'switch')
    assert result['lectures']['rl']['run']==str(run)


def test_all_lectures_are_checked_before_installation(tmp_path):
    release,run=fixture(tmp_path)
    other=tmp_path/'saved/other'
    write_json(other/'identity.json',{'methods':['qwen_selected']})
    write_json(other/'run.json',{'status':'complete'})
    write_json(release/'batch.json',{'runs':{'rl':{'run':str(run)},'other':{'run':str(other)}}})
    path=tmp_path/'extension/data/explanations/rl.json';before=path.read_bytes()
    with pytest.raises(ValueError,match='not available'):
        switch('full',['rl','other'],root=tmp_path,release=release,out=tmp_path/'switch')
    assert path.read_bytes()==before


def test_packaging_failure_rolls_back_installation(tmp_path,monkeypatch):
    import explanations.switch_explanations as module
    release,run=fixture(tmp_path)
    path=tmp_path/'extension/data/explanations/rl.json';before=path.read_bytes()
    def fail(*args):raise OSError('Disk failure')
    monkeypatch.setattr(module,'package_extension',fail)
    with pytest.raises(OSError,match='Disk failure'):
        switch('full',['rl'],root=tmp_path,release=release,out=tmp_path/'switch')
    assert path.read_bytes()==before
