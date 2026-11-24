"""Editor transport reuses immutable projections without weakening export or privacy."""
from copy import deepcopy
import json
from pathlib import Path

from fastapi.testclient import TestClient

from app.server import create_app
from app.compose.expand import expand
from app.deliver.html import read_manifest, template_dir
from app.api.analysis import _validated_snapshot
from app.view.reader import reader


def sample():
    return json.loads(Path('templates/_toolkit/dataset/analysis.json').read_text(encoding='utf8'))


def test_cached_paint_matches_fresh_after_drop_source_and_limit_changes():
    snapshot=sample(); before=deepcopy(snapshot)
    manifest=read_manifest(template_dir('standard')); cache={}
    for source,ops in [('msg.count::main',{}),('msg.count::main',{'limit':2}),
                       ('msg.count::main',{'drop':[snapshot['roster'][0]['pid']],'limit':8}),
                       ('msg.avgChars::main',{}),('msg.count::main',{})]:
        # Select an exact declared rank module so accepts validation remains active.
        module=next(key for key,value in manifest['modules'].items()
                    if source in value.get('accepts',[]) and value['tier']=='full' and value.get('scope','group')=='group')
        plan={'theme':'standard','mode':'custom','items':[{'module':module,'source':source,'data':ops}]}
        assert expand(manifest,snapshot,plan,view_cache=cache)==expand(manifest,snapshot,plan)
    assert snapshot==before


def test_editor_input_preview_and_private_reader_are_small_and_separate(tmp_path, monkeypatch):
    snapshot=sample(); analysis_id=snapshot['analysisId']
    from tests._helpers import publish_review_fixture
    app = create_app(str(tmp_path / 'data'))
    snapshot = publish_review_fixture(app.state.paths, snapshot)
    path = app.state.paths.analyses / (analysis_id + '.json')
    prepared=[]
    def raster_assets(*args):
        prepared.append(True)
        return {'test-member': {'mime': 'image/webp', 'base64': 'YXZhdGFy'}}
    monkeypatch.setattr('app.deliver.raster_avatars.prepare', raster_assets)
    with TestClient(app) as client:
        base='/api/analysis/'+analysis_id
        review=client.get(base+'/text-review').json()
        assert client.get(base+'/editor').status_code==409
        assert client.post(base+'/text-review/confirm',json={'token':review['token']}).status_code==200
        info=client.get(base+'/editor').json()
        assert info['roster']==snapshot['roster'] and info['group']==snapshot['group']
        assert not {'measures','reader','blocks','results'}.intersection(info)
        pid=snapshot['roster'][0]['pid']
        view=client.get(base+'/preview-reader/'+pid)
        assert view.status_code==200
        assert view.json()==reader(snapshot,member=pid)
        assert client.get(base+'/preview-reader/not-a-member').status_code==404
        document=client.post(base+'/html',json={'template':'standard','editor':True,
                    'member':pid,'plan':{'theme':'standard','mode':'custom','items':[]}})
        assert document.status_code==200
        assert 'preview-reader/' in document.text
        assert len(document.content)<2_100_000
        assert 'preview-raster-avatars?template=standard' in document.text
        assert not prepared  # Ordinary editor preview never downloads the roster.
        raster=client.get(base+'/preview-raster-avatars?template=standard')
        assert raster.status_code==200
        assert raster.json()['test-member']['base64']=='YXZhdGFy'
        assert len(prepared)==1
        # Paths must be declared in the current manifest; arbitrary files stay private.
        assert client.get('/api/templates/standard/assets/manifest.json').status_code==404
        manifest=read_manifest(template_dir('standard'))
        face=next(r['path'] for r in manifest['assets'] if r['path'].endswith('.png'))
        asset=client.get('/api/templates/standard/assets/'+face)
        assert asset.status_code==200 and asset.headers['content-type']=='image/png'
        assert '/api/templates/standard/assets/' in document.text
        # Normal delivery must keep all personal rows and must not depend on the local API.
        normal=client.post(base+'/html',json={'template':'standard','plan':None})
        assert normal.status_code==200 and 'preview-reader/' not in normal.text
        assert client.get(base).json()==snapshot
        # Re-reading a snapshot validates once; changing/removing the underlying
        # immutable file must invalidate memory and never resurrect old data.
        cached=_validated_snapshot.cache_info().hits
        assert client.get(base+'/editor').status_code==200
        assert _validated_snapshot.cache_info().hits>cached
        changed=deepcopy(snapshot);changed['group']['name']='new snapshot revision'
        path.write_text(json.dumps(changed),encoding='utf8')
        review=client.get(base+'/text-review').json()
        client.post(base+'/text-review/confirm',json={'token':review['token']})
        assert client.get(base+'/editor').json()['group']['name']=='new snapshot revision'
        path.unlink()
        assert client.get(base+'/editor').status_code==404
