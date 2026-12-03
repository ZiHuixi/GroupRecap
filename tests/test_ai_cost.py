"""Accounting invariants: cache partitions, failed completions, price snapshots."""
import json
from pathlib import Path
from types import SimpleNamespace
import sys

import pytest

from app.deliver import ai_cost as cost
from app.infra import analysis_store
from tests.test_api import api as api


def config(**kwargs):
    return cost.options({"rates": {"input": 2, "output": 8, "cacheRead": .2, "cacheWrite": 3}, **kwargs})


@pytest.mark.parametrize("usage,expected", [
    ({"prompt_tokens": 1000, "completion_tokens": 300, "prompt_tokens_details": {"cached_tokens": 600, "cache_write_tokens": 100}, "completion_tokens_details": {"reasoning_tokens": 200}},
     {"input": 1000, "output": 300, "cacheRead": 600, "cacheWrite": 100, "reasoning": 200}),
    ({"input_tokens": 300, "output_tokens": 300, "cache_read_input_tokens": 600, "cache_creation_input_tokens": 100},
     {"input": 1000, "output": 300, "cacheRead": 600, "cacheWrite": 100, "reasoning": None}),
    ({"prompt_tokens": 1000, "completion_tokens": 300, "prompt_cache_hit_tokens": 600, "prompt_cache_miss_tokens": 400},
     {"input": 1000, "output": 300, "cacheRead": 600, "cacheWrite": None, "reasoning": None}),
])
def test_normalize_provider_usage(usage, expected):
    normalized = cost.normalize_usage({"usage": usage})
    assert normalized == {**expected, "reported": True}


def test_cache_and_reasoning_are_not_double_charged():
    usage = {"input": 1000, "output": 300, "cacheRead": 600, "cacheWrite": 100, "reasoning": 200}
    bill = cost.charge(usage, config())
    assert bill["total"] == pytest.approx((300*2 + 300*8 + 600*.2 + 100*3)/1000000)
    assert sum(bill["parts"].values()) == pytest.approx(bill["total"])


@pytest.mark.parametrize('name', ['o200k_base', 'cl100k_base'])
def test_bundled_tokenizer_counts_offline_without_optional_blobfile(name, monkeypatch):
    def fail(*a, **k):raise AssertionError('offline tokenizer requested network')
    monkeypatch.setattr('tiktoken.get_encoding', fail)
    encoder = cost._encoding(name)
    assert len(encoder.encode('hello world')) == 2
    value, method, encoding = cost.token_count([{'role':'user','content':'你好，群聊报告。'}], 'unknown-model', name)
    assert value > 3 and '不可用' not in method and encoding == name


def test_unknown_and_zero_prices_are_distinct():
    usage = {"input": 100, "output": 10, "cacheRead": 50, "cacheWrite": 0}
    assert cost.charge(usage, cost.options())["total"] is None
    assert cost.charge(usage, cost.options({"rates": dict.fromkeys(cost.RATE_KEYS, 0)}))["total"] == 0
    usage["cacheRead"] = None
    bill = cost.charge(usage, config())
    assert bill["total"] is None and bill["baseline"] is not None
    assert cost.normalize_usage({})["input"] is None


def test_invalid_provider_cache_counts_do_not_create_negative_cost():
    result = cost.normalize_usage({"usage": {"prompt_tokens": 10, "completion_tokens": 1, "prompt_tokens_details": {"cached_tokens": 20}}})
    assert not result["reported"]
    assert cost.charge(result, config())["total"] is None


@pytest.mark.parametrize("value", [{"rates": {"input": -1}}, {"rates": {"output": float('nan')}},
    {"cacheReadRatio": .8, "cacheWriteRatio": .5}, {"tokenizer": "missing"}, {"currency": "BAD"}])
def test_invalid_prices_rejected(value):
    with pytest.raises(ValueError):cost.options(value)


def test_only_user_rates_are_used_for_new_requests(api):
    db = api.client.app.state.db
    db.set_setting("ai_price_catalog", {"models": [{"id": "m", "rates": {"input": 1}}]})
    cfg = cost.resolved_options(db, {"priceModel": "m", "rates": {"input": 1}})
    assert all(value is None for value in cfg["rates"].values())
    automatic = cost.resolved_options(db, {"source": "legacy-catalog", "rates": {"input": 1}})
    assert all(value is None for value in automatic["rates"].values())
    custom = cost.resolved_options(db, {"rates": {"input": .01}, "currency": "CNY"})
    assert custom["rates"]["input"] == .01 and custom["currency"] == "CNY"
    assert api.client.get('/api/ai/prices').status_code == 404
    assert api.client.post('/api/ai/prices/refresh').status_code == 404


def fixture_context(api):
    data = json.loads((Path(__file__).resolve().parents[1] / 'templates/_toolkit/dataset/analysis.json').read_text(encoding='utf-8'))
    analysis_store.publish(api.client.app.state.paths.analyses, data)
    ctx = {'report_id': data['analysisId'], 'template': 'standard', 'plan': {'theme':'standard'}, 'scope':'group'}
    task = api.client.post('/api/ai/slots', json=ctx).json()['tasks'][0]
    return data, ctx, task


def test_estimate_does_not_call_provider_and_includes_shared_system_prompt(api, monkeypatch):
    data, ctx, task = fixture_context(api)
    def fail(**kw):raise AssertionError('estimate called provider')
    monkeypatch.setitem(sys.modules, 'openai', SimpleNamespace(OpenAI=fail))
    response = api.client.post('/api/ai/estimate', json={**ctx, 'tasks':[task['id']], 'cost_options':config()})
    assert response.status_code == 200, response.text
    result = response.json()
    assert result['requests']==1 and result['tokens']['input'] > 100
    assert result['tokens']['cacheRead'] == 0 and result['cost'] > 0
    assert api.client.get('/api/ai/usage').json()['totalRequests']==0
    person = {**ctx, 'scope':'person', 'all_members': True, 'cost_options':config()}
    response = api.client.post('/api/ai/estimate',json=person)
    assert response.status_code==200,response.text
    assert response.json()['members']==len(data['roster'])
    # The full-roster dry run uses shared layout, but must match each member's
    # actual visible scenes rather than charging nine slots to every member.
    expected = 0
    for member in data['roster']:
        found = api.client.post('/api/ai/slots', json={**ctx, 'scope': 'person', 'member': member['pid']}).json()['tasks']
        expected += sum(t['eligible'] and not t['fresh'] for t in found)
    assert response.json()['slots']==expected
    assert expected<9*len(data['roster'])


@pytest.mark.parametrize('valid', [True, False])
def test_billed_invalid_output_is_recorded_before_validation(api, monkeypatch, valid):
    data, ctx, task = fixture_context(api)
    sent=[]
    def complete(**kw):
        sent.append(kw)
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps({'items':[{'id':task['id'],'text':'这里记录了大家一起度过的日常时光。'}]}) if valid else '{}'))],
            usage={'prompt_tokens':1000,'completion_tokens':100,'prompt_tokens_details':{'cached_tokens':800,'cache_write_tokens':0}})
    monkeypatch.setitem(sys.modules,'openai',SimpleNamespace(OpenAI=lambda **kw:SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=complete)))))
    response=api.client.post('/api/ai/modules',json={**ctx,'tasks':[task['id']],'cost_options':config()},headers={'X-API-Key':'SECRET_KEY'})
    assert response.status_code==(200 if valid else 502),response.text
    history=api.client.get('/api/ai/usage').json()
    row=history['records'][0]
    assert row['status']==('success' if valid else 'invalid_output')
    assert row['usage']['cacheRead']==800 and row['cost']['total']>0
    assert row['pricing']['rates']['input']==2
    assert row['results'][0]['label'] == task['label']
    assert row['results'][0]['status'] == row['status']
    assert bool(row['results'][0].get('text')) is valid
    assert 'SECRET_KEY' not in json.dumps(history) and 'messages' not in row


def test_network_failure_keeps_unknown_usage_in_ledger(api, monkeypatch):
    _,ctx,task=fixture_context(api)
    def fail(**kw):raise RuntimeError('https://secret/?key=SECRET_KEY')
    monkeypatch.setitem(sys.modules,'openai',SimpleNamespace(OpenAI=fail))
    response=api.client.post('/api/ai/modules',json={**ctx,'tasks':[task['id']]},headers={'X-API-Key':'SECRET_KEY'})
    assert response.status_code==502
    history=api.client.get('/api/ai/usage').json()
    assert history['records'][0]['status']=='failed'
    assert history['totals']['USD']['missingUsage']==1
    assert 'SECRET_KEY' not in json.dumps(history)


def test_partial_output_keeps_good_copy_and_records_single_paid_request(api, monkeypatch):
    _, ctx, _ = fixture_context(api)
    found = api.client.post('/api/ai/slots', json=ctx).json()['tasks'][:2]
    calls = []
    def complete(**kwargs):
        calls.append(kwargs)
        content = json.dumps({'items': [
            {'id': found[0]['id'], 'text': '这几位，谁也没少说。'},
            {'id': found[1]['id'], 'text': '长'*(found[1]['slot']['maxChars']+1)}]})
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))],
                               usage={'prompt_tokens': 1000, 'completion_tokens': 100})
    monkeypatch.setitem(sys.modules, 'openai', SimpleNamespace(OpenAI=lambda **kw: SimpleNamespace(
        chat=SimpleNamespace(completions=SimpleNamespace(create=complete)))))
    result = api.client.post('/api/ai/modules', json={**ctx, 'tasks': [t['id'] for t in found]}, headers={'X-API-Key': 'TEST_ONLY'})
    assert result.status_code == 200, result.text
    assert result.json()['copies'][0]['text'] == '这几位，谁也没少说。'
    assert result.json()['copies'][1]['text'] == ''
    assert result.json()['notices'][0]['kind'] == 'fallback'
    assert len(calls) == 1
    history = api.client.get('/api/ai/usage').json()
    assert history['totalRequests'] == 1 and history['records'][0]['status'] == 'partial_output'
    assert history['records'][0]['usage']['output'] == 100
    ledger = {row['id']: row for row in history['records'][0]['results']}
    assert ledger[found[0]['id']]['text'] == '这几位，谁也没少说。'
    assert ledger[found[1]['id']]['status'] == 'fallback'
    assert '长'*(found[1]['slot']['maxChars']+1) not in json.dumps(history, ensure_ascii=False)
