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
from tests.fixture_messages import analyze_fixture
from tests._helpers import msg, publish_review_fixture, text_element, user, write_export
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
    publish_review_fixture(app.state.paths,snapshot)
    with TestClient(app) as client:
        base='/api/analysis/'+snapshot['analysisId']
        review=client.get(base+'/text-review').json()
        assert not review['confirmed'] and review['candidates']
        assert client.post(base+'/text-review/confirm',json={'token':'stale'}).status_code==409
        assert client.post(base+'/text-review/confirm',json={'token':review['token']}).status_code==200
        assert client.get(base+'/text-review').json()['confirmed']
        other=deepcopy(snapshot);other['analysisId']='another-report'
        publish_review_fixture(app.state.paths,other)
        assert not client.get('/api/analysis/another-report/text-review').json()['confirmed']
        assert client.get(base+'/export-privacy').json()=={'mode':'share','hide':[]}
        value={'mode':'share','hide':['uin','excerpts']}
        assert client.put(base+'/export-privacy',json=value).status_code==200
        assert client.get(base+'/export-privacy').json()=={'mode':'share','hide':['excerpts','uin']}


def test_expression_merge_split_and_restore_through_report_reanalysis(tmp_path):
    title, alias = '今日星河正式开放', '晨间猫咪正在巡逻'
    custom = '今日下线 任务完成'
    bodies = [title] * 18 + [alias] * 18 + ['https://example.com/a ' + title + '，' + alias,
        custom+'，'+custom, 'https://example.com/a '+custom, '今日下线https://example.com/a任务完成']
    messages = [
        msg(msg_id=str(i+1), seq=i+1, ts=1793080800000+i*3_600_000,
            sender=user(str(10001+i%5), '群友'+str(i%5)), elements=[text_element(body)])
        for i, body in enumerate(bodies)
    ]
    raw = write_export(tmp_path, messages).read_bytes()
    with TestClient(create_app(str(tmp_path/'data'))) as client:
        response = analyze_fixture(client, raw)
        assert response.status_code == 200, response.text

        def path(report_id):
            return '/api/analysis/'+report_id+'/text-review'

        def read(base):
            response = client.get(base, params={'domain':'meme','admitted':True})
            assert response.status_code == 200, response.text
            review = response.json()
            return review, {row['word']:row for row in review['candidates']}

        def apply(base, settings):
            review, _ = read(base)
            response = client.post(base, json={'token':review['token'], **settings})
            assert response.status_code == 200, response.text
            return path(response.json()['analysisId'])

        original = path(response.json()['analysisId'])
        _, initial = read(original)
        assert title in initial and alias in initial, list(initial)
        assert custom not in initial
        words = client.get(original, params={'domain': 'word', 'order': 'cloud'}).json()['candidates']
        word = next(row for row in words if row.get('wordFrequency'))
        merged = apply(original, {'mergedMemes':{alias:title},'addedMemes':[custom],
                                  'excludedWords': [word['word']]})
        comparison = client.get(merged + '/word-changes').json()
        assert not comparison['scope']
        removed = next(row for row in comparison['rows'] if row['word'] == word['word'])
        assert removed['before'] == word['wordFrequency'] and removed['after'] is None
        assert comparison['rules'] == ['新增排除：' + word['word']]
        settings, result = read(merged)
        assert alias not in result and result[title]['count'] == 37
        assert settings['addedMemes'] == [custom] and result[custom]['count'] == 2
        custom_context = client.get(merged+'/context', params={'domain':'meme','word':custom}).json()
        assert (custom_context['matchedMessages'],custom_context['totalMatches']) == (2,3)
        assert result[title]['supportScope'] == 'review_positions'
        assert {item['text'] for item in result[title]['variants']} == {title,alias}
        context = client.get(merged+'/context', params={'domain':'meme','word':title}).json()
        assert context['matchedMessages'] == 37
        example = next(row for row in context['examples'] if 'example.com' in row['text'])
        assert [example['text'][hit['start']:hit['end']] for hit in example['highlights']] == [title,alias]
        variant = client.get(merged+'/context', params={
            'domain':'meme','word':alias,'variantOnly':True,'owner':title}).json()
        assert variant['matchedMessages'] == 19 and variant['exampleScope'] == 'variant'
        split = apply(merged, {'splitMemes':{title:[alias]}})
        _, separate = read(split)
        assert separate[title]['count'] == separate[alias]['count'] == 19
        assert separate[custom]['count'] == 2
        restored = apply(split, {'mergedMemes':{}, 'splitMemes':{}, 'addedMemes':[], 'excludedWords': []})
        comparison = client.get(restored + '/word-changes').json()
        returned = next(row for row in comparison['rows'] if row['word'] == word['word'])
        assert returned['before'] is None and returned['after'] == word['wordFrequency']
        assert comparison['rules'] == ['撤销排除：' + word['word']]
        _, final = read(restored)
        assert final == initial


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
    def unexpected_reader(*args, **kwargs):
        raise AssertionError("Hidden personal reports must skip reader construction")
    monkeypatch.setattr('app.deliver.analysis.reader', unexpected_reader)
    snapshot=fixture()
    snapshot=apply_analysis_privacy(snapshot,PrivacyPolicy.custom(['personal_entry']),schemas_for_analysis(snapshot))
    manifest=read_manifest(template_dir('standard'))
    layout=expand(manifest,snapshot,None)
    monkeypatch.setattr('app.deliver.raster_avatars.prepare',lambda *args, **kwargs:{})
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
    monkeypatch.setattr('app.deliver.raster_avatars.prepare',lambda *args, **kwargs:{})
    render_analysis(hidden,layout)
    assert 'plan' not in captured['layout']
    assert 'plan' not in captured['data']['personalLayout']


def test_optional_arrival_forms_use_exact_positions_and_keep_neighboring_expressions(tmp_path):
    title, alias, short = '大的要来了', '大的来了', '大的要来'
    question, tonight = '有大的吗', '今晚有大的'
    bodies = [title] * 24 + [alias] * 18 + [short] * 12 + ['大的来啦'] * 12
    bodies += [title + '，' + short, question, tonight] * 12
    messages = [
        msg(msg_id=str(i+1), seq=i+1, ts=1793080800000+i*3_600_000,
            sender=user(str(10001+i%5), '群友'+str(i%5)), elements=[text_element(body)])
        for i, body in enumerate(bodies)
    ]
    raw = write_export(tmp_path, messages).read_bytes()
    with TestClient(create_app(str(tmp_path/'data'))) as client:
        response = analyze_fixture(client, raw)
        assert response.status_code == 200, response.text
        base = '/api/analysis/'+response.json()['analysisId']+'/text-review'
        review = client.get(base, params={'domain':'meme','admitted':True}).json()
        candidates = {row['word']:row for row in review['candidates']}
        assert candidates[title]['supportScope'] == 'review_positions', candidates[title]
        assert {short, alias}.isdisjoint(candidates)
        assert {question, tonight} <= candidates.keys()
        variants = {row['text']:row['count'] for row in candidates[title]['variants']}
        assert variants == {title:36, alias:18, short:24, '大的来啦':12}
        assert candidates[title]['count'] == 78
        response = client.get(base+'/context', params={'domain':'meme','word':title})
        assert response.status_code == 200, response.text
        assert response.json()['matchedMessages'] == 78
        response = client.get(base+'/context', params={
            'domain':'meme','word':short,'variantOnly':True,'owner':title,'limit':20})
        assert response.status_code == 200, response.text
        exact = response.json()
        assert (exact['matchedMessages'], exact['totalMatches']) == (24,24)
        combined = next(row for row in exact['examples'] if row['text'] == title + '，' + short)
        assert combined['highlights'] == [{'start':6,'end':10}]

        response = client.post(base, json={'token':review['token'], 'splitMemes':{title:[short]}})
        assert response.status_code == 200, response.text
        base = '/api/analysis/'+response.json()['analysisId']+'/text-review'
        after = client.get(base, params={'domain':'meme','admitted':True}).json()
        split_counts = {row['word']:row['count'] for row in after['candidates']}
        assert (split_counts[title], split_counts[short]) == (66,24)
