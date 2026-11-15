"""Per-report lexical workflow and independent export privacy controls."""
from copy import deepcopy
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from app.server import create_app
from app.declare.input_settings import input_settings
from app.declare.analysis import validate_analysis
from app.declare.privacy import schemas_for_analysis
from app.ingest.privacy import PrivacyPolicy
from app.ingest.analysis_privacy import apply_analysis_privacy
from app.infra import analysis_store
from app.deliver.analysis import render_analysis
from app.deliver.html import read_manifest, template_dir
from app.compose.expand import expand


def fixture():
    return json.loads(Path('templates/_toolkit/dataset/analysis.json').read_text(encoding='utf8'))


@pytest.mark.parametrize('value', [{'a':'b','b':'a'},{'a':'b','b':'c'},{'a':'a'},{'':'b'},{'a':1}])
def test_merge_rules_reject_ambiguous_or_invalid_mapping(value):
    with pytest.raises(ValueError):
        input_settings({'mergedWords':value})


def test_review_confirmation_is_bound_to_report_and_not_inherited(tmp_path):
    app=create_app(str(tmp_path))
    snapshot=fixture()
    analysis_store.publish(app.state.paths.analyses,snapshot)
    with TestClient(app) as client:
        base='/api/analysis/'+snapshot['analysisId']
        review=client.get(base+'/text-review').json()
        assert not review['confirmed'] and review['candidates']
        assert client.post(base+'/text-review/confirm',json={'token':'stale'}).status_code==409
        assert client.post(base+'/text-review/confirm',json={'token':review['token']}).status_code==200
        assert client.get(base+'/text-review').json()['confirmed']
        other=deepcopy(snapshot);other['analysisId']='another-report'
        analysis_store.publish(app.state.paths.analyses,other)
        assert not client.get('/api/analysis/another-report/text-review').json()['confirmed']
        assert client.get(base+'/export-privacy').json()=={'mode':'share','hide':[]}
        value={'mode':'share','hide':['uin','excerpts']}
        assert client.put(base+'/export-privacy',json=value).status_code==200
        assert client.get(base+'/export-privacy').json()=={'mode':'share','hide':['excerpts','uin']}


def test_numbers_and_nicknames_are_separate_and_quotations_removed():
    snapshot=fixture()
    schema=schemas_for_analysis(snapshot)
    result=apply_analysis_privacy(snapshot,PrivacyPolicy.custom(['uin','excerpts']),schema)
    validate_analysis(result)
    assert [r['name'] for r in result['roster']]==[r['name'] for r in snapshot['roster']]
    assert all(r['address']==r['pid'] and r['pid'].startswith('群友') for r in result['roster'])
    assert all(not r.get('avatarUrl') for r in result['roster'])
    for item,outputs in result['measures'].items():
        for output in outputs.values():
            for row in output.get('rows',{}).values():
                assert not {'sample','samples','examples','excerpts'}.intersection(row.get('x',{}))
    hidden=apply_analysis_privacy(snapshot,PrivacyPolicy.custom(['nickname']),schema)
    validate_analysis(hidden)
    assert all(r['name'].startswith('群友') and not r['aliases'] for r in hidden['roster'])
    assert [r['address'] for r in hidden['roster']]==[r['address'] for r in snapshot['roster']]


def test_disabling_personal_reports_removes_embedded_reader_and_layout(monkeypatch):
    snapshot=fixture()
    snapshot=apply_analysis_privacy(snapshot,PrivacyPolicy.custom(['personal_entry']),schemas_for_analysis(snapshot))
    manifest=read_manifest(template_dir('standard'))
    layout=expand(manifest,snapshot,None)
    monkeypatch.setattr('app.deliver.raster_avatars.prepare',lambda *args:{})
    captured={}
    def capture(theme,data,layout,**kwargs):
        captured.update(data)
        return 'document'
    monkeypatch.setattr('app.deliver.analysis.render',capture)
    assert render_analysis(snapshot,layout)=='document'
    assert not {'reader','readerUrl','personalLayout','personalSceneIds'}.intersection(captured)
    assert not captured['media']['personal']

def test_private_plan_text_is_redacted_and_editor_plan_not_published(monkeypatch):
    from app.compose.privacy import redact_plan
    snapshot=fixture()
    member=snapshot['roster'][0]
    policy=PrivacyPolicy.custom(['nickname','uin','group_name','group_id'])
    hidden=apply_analysis_privacy(snapshot,policy,schemas_for_analysis(snapshot))
    plan={'theme':'standard','mode':'custom','items':[{'module':'cover','data':{'drop':[member['pid']]},'options':{'title':member['name']+' '+member['address']+' '+snapshot['group']['name']}}]}
    redacted=redact_plan(plan,snapshot,hidden)
    title=redacted['items'][0]['options']['title']
    assert member['name'] not in title and member['address'] not in title
    assert plan['items'][0]['options']['title']!=title
    plan['items'][0]['options']['story']=member['name']+' '+member['address']
    story=redact_plan(plan,snapshot,hidden)['items'][0]['options']['story']
    assert member['name'] not in story and member['address'] not in story
    manifest=read_manifest(template_dir('standard'))
    layout=expand(manifest,hidden,redacted)
    captured={}
    def capture(theme,data,layout,**kwargs):
        captured['layout']=layout
        captured['data']=data
        return 'document'
    monkeypatch.setattr('app.deliver.analysis.render',capture)
    monkeypatch.setattr('app.deliver.raster_avatars.prepare',lambda *args:{})
    render_analysis(hidden,layout)
    assert 'plan' not in captured['layout']
    assert 'plan' not in captured['data']['personalLayout']
