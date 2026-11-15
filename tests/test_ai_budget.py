"""Budget calibration, incomplete accounting and immutable job snapshots."""
from copy import deepcopy
from types import SimpleNamespace

import pytest

from app.deliver import ai_cost as cost, ai_budget
from tests.test_api import api as api
from tests.test_ai_batch import context as context
from tests.test_ai_jobs import options, until


def prices():
    return cost.options({'rates': {'input': .01, 'output': .05, 'cacheRead': .0005, 'cacheWrite': .00125}})


def basis(**changes):
    return {'slots': 18, 'rawInputTokens': 10000, 'outputMaxChars': 600, 'outputTargetChars': 480,
            'outputOverhead': 100, 'method': 'test', 'encoding': 'o200k_base',
            'profile': {'kind': 'multi', 'owners': 3, 'content': True, 'images': False}, **changes}


def history(count=10):
    return [{'status': 'success', 'scope': 'batch', 'slots': 18, 'rawInputTokens': 10000, 'outputMaxChars': 600,
             'calibration': basis(), 'estimate': {'method': 'test', 'encoding': 'o200k_base'},
             'usage': {'reported': True, 'input': 10000, 'output': 1000, 'reasoning': 600,
                       'cacheRead': 8000, 'cacheWrite': 0}} for _ in range(count)]


def test_inconsistent_tokenizer_ratios_do_not_shrink_all_inputs():
    rows = history()
    for i, row in enumerate(rows):
        row['usage']['input'] = 5800 if i%2 else 13000
        row['usage']['cacheRead'] = 0
    result = cost.estimate_bases([basis()], prices(), 'mock', rows)
    assert result['tokens']['input'] == 10000
    assert result['lowerTokens']['input'] <= 5800
    assert result['conservativeTokens']['input'] >= 13000
    assert not result['batches'][0]['calibrationStable']


def test_single_slot_reasoning_does_not_contaminate_multi_member_requests():
    rows = history()
    unrelated = deepcopy(rows[0])
    unrelated.update(slots=1, scope='person', outputMaxChars=32)
    unrelated['calibration'] = basis(slots=1, profile={'kind':'person','owners':1,'content':True,'images':False})
    unrelated['usage'].update(output=90000, reasoning=89000)
    result = cost.estimate_bases([basis()], prices(), 'mock', [unrelated]*30+rows)
    assert result['historySamples'] == 10
    assert result['tokens']['output'] == 1000
    # Reasoning is per similar request, not multiplied by text length.
    doubled = cost.estimate_bases([basis(outputMaxChars=1200)], prices(), 'mock', rows)
    assert doubled['tokens']['output'] == 1300


def test_sparse_cache_reporting_reduces_predicted_benefit_without_claiming_misses():
    rows = history(20)
    for row in rows[5:]:
        row['usage'].update(cacheRead=None, cacheWrite=None)
    result = cost.estimate_bases([basis()], prices(), 'mock', rows)
    assert result['cacheCoverage'] == .25
    assert result['cacheReadRatio'] == pytest.approx(.2)
    assert result['conservativeTokens']['cacheRead'] == 0
    assert result['range']['low'] <= result['cost'] <= result['range']['high']


def test_ranges_respect_zero_and_unknown_prices_and_images_are_not_free():
    unknown = cost.estimate_bases([basis()], cost.options(), 'mock')
    assert unknown['range'] == {'low':None,'high':None}
    zero = cost.estimate_bases([basis()], cost.options({'rates':dict.fromkeys(cost.RATE_KEYS,0)}), 'mock')
    assert zero['range'] == {'low':0,'high':0}
    prediction = cost.estimate_bases([basis()], prices(), 'mock')
    combined = ai_budget.with_images(prediction, 20, prices(), [])
    assert combined['range']['high'] is None and combined['textRange']['high']>0
    assert combined['imageRange']['samples']==0
    images = [{'scope':'image','usage':{'reported':True,'input':200,'output':100}}]*10
    combined = ai_budget.with_images(prediction, 20, prices(), images)
    assert combined['range']['high'] == pytest.approx(prediction['range']['high']+.00014)


def test_custom_expensive_cache_rates_cannot_invert_interval():
    cfg = prices();cfg['rates']['cacheRead']=10
    result = cost.estimate_bases([basis()], cfg, 'mock', history())
    assert result['range']['low'] <= result['cost'] <= result['range']['high']


def test_live_budget_survives_failure_resume_and_price_change(api, context, monkeypatch):
    snapshot, ctx = context
    calls = []
    def generate(tasks, **kwargs):
        calls.append([t['id'] for t in tasks])
        if len(calls)==2:
            raise ValueError('模拟 HTTP 520')
        kwargs['usage_callback'](SimpleNamespace(usage={'prompt_tokens':10000,'completion_tokens':1000,
            'prompt_tokens_details':{'cached_tokens':8000,'cache_write_tokens':0},
            'completion_tokens_details':{'reasoning_tokens':600}}))
        return {t['id']:'这聊天阵仗，键盘先申请工伤。' for t in tasks}
    monkeypatch.setattr('app.deliver.ai.compose_module_copies', generate)
    body = {**options(ctx,snapshot,6),'concurrency':1,'cost_options':prices()}
    created=api.client.post('/api/ai/jobs',json=body,headers={'X-API-Key':'MOCK'}).json()
    paused=until(api.client,created['id'],'paused')
    original=deepcopy(paused['initialBudget'])
    assert original['range']['low']>0 and original['pricing']['rates']['output']==.05
    assert paused['budget']['spent']['reference'] == pytest.approx(.000074)
    assert paused['budget']['spent']['unknownUsage']==1
    assert paused['budget']['remaining']['range']['high']>0
    # The estimate is frozen even across read/restore and resumed pricing changes.
    assert api.client.get('/api/ai/jobs/latest',params={'report_id':ctx['report_id'],'template':'standard'}).json()['job']['initialBudget']==original
    changed=prices();changed['rates']['output']=.1
    resumed=api.client.post('/api/ai/jobs/'+created['id']+'/resume',json={'cost_options':changed},headers={'X-API-Key':'MOCK'})
    assert resumed.status_code==200,resumed.text
    done=until(api.client,created['id'])
    assert done['initialBudget']==original
    assert done['budget']['remaining']['range']=={'low':0,'high':0}
    assert done['budget']['spent']['reference']==pytest.approx(.000074+.000124*2)
    assert done['budget']['retries']==1 and done['budget']['spent']['retry']==pytest.approx(.000124)
    assert done['budget']['spent']['unknownUsage']==1
    records=api.client.app.state.db.list_ai_job_requests(created['id'])
    assert len(records)==4 and len(calls)==4
    assert records[0]['pricing']['rates']['output']==.05 and records[-1]['pricing']['rates']['output']==.1
    assert done['budget']['comparison'] is None  # An unknown paid request is not silently zero.


def test_forecast_keeps_inflight_retry_even_if_previous_attempt_has_usage():
    cfg=prices()
    old={'id':'old','jobId':'job','unitId':0,'pricing':cfg,'scope':'batch','status':'invalid_output',
         'usage':{'reported':True,'input':10000,'output':1000},
         'cost':{'baseline':.00015,'complete':False}}
    pending={**old,'id':'new','status':'pending','usage':None,'cost':None}
    db=SimpleNamespace(list_ai_job_requests=lambda _: [old,pending],list_ai_requests=lambda **_: [])
    job={'id':'job','status':'running','config':{'model':'mock','cost_options':cfg},
         'initialBudget':{'currency':'USD','range':{'low':.0001,'high':.001}}}
    ai_budget.update(db,job,[{'id':0,'kind':'copy','status':'running','budgetBasis':basis()}])
    assert job['budget']['remaining']['requests']==1
    assert job['budget']['spent']['reference']==.00015
    assert job['budget']['retries']==1


def test_restart_preserves_unknown_charge_after_interrupted_request_is_requeued(api):
    from app.deliver.ai_jobs import Jobs
    db=api.client.app.state.db
    cfg=prices()
    original={'currency':'USD','range':{'low':.0001,'high':.001}}
    job={'id':'budget-restart','report_id':'r','template':'standard','status':'running',
         'config':{'model':'mock','cost_options':cfg},'initialBudget':original}
    unit={'id':0,'kind':'copy','status':'running','tasks':[],'budgetBasis':basis()}
    db.create_ai_job(job,[unit])
    db.save_ai_request({'id':'interrupted-request','analysisId':'r','jobId':job['id'],'unitId':0,
                        'model':'mock','status':'pending','pricing':cfg,'scope':'batch'})
    restarted=Jobs(db,api.client.app.state.paths)
    paused=db.get_ai_job(job['id'])
    assert paused['status']=='paused' and paused['initialBudget']==original
    assert paused['budget']['spent']['unknownUsage']==1
    assert db.list_ai_job_requests(job['id'])[0]['status']=='interrupted'
    unit.update(status='queued')
    ai_budget.update(db,paused,[unit])
    assert paused['budget']['spent']['unknownUsage']==1
    restarted.close()


def test_different_currencies_are_never_added_and_missing_prices_are_unknown():
    cfg=prices()
    priced={'unitId':0,'pricing':{**cfg,'currency':'CNY'},'scope':'batch','status':'success',
            'usage':{'reported':True},'cost':{'baseline':2,'complete':True}}
    unpriced={'unitId':1,'pricing':cfg,'scope':'batch','status':'success',
              'usage':{'reported':True},'cost':{'baseline':None,'complete':False}}
    db=SimpleNamespace(list_ai_job_requests=lambda _: [priced,unpriced],list_ai_requests=lambda **_: [])
    job={'id':'job','status':'completed','config':{'model':'mock','cost_options':cfg},
         'initialBudget':{'currency':'USD','range':{'low':1,'high':3}}}
    ai_budget.update(db,job,[])
    assert job['budget']['otherCurrencies']['CNY']['reference']==2
    assert job['budget']['spent']['reference']==0
    assert job['budget']['spent']['pricedRequests']==0
    assert job['budget']['spent']['unknownUsage']==1
    assert job['budget']['comparison'] is None


def test_image_phase_recounts_caption_input_and_links_image_fees(api, context, monkeypatch):
    import io
    from PIL import Image
    from app.infra import asset_store
    snapshot, ctx = context
    paths, db = api.client.app.state.paths, api.client.app.state.db
    tasks=api.client.post('/api/ai/slots',json={**ctx,'content_mode':True}).json()['tasks'][:1]
    tasks[0]['_imageKeys']=['a'*32]
    buf=io.BytesIO();Image.new('RGB',(32,32),'red').save(buf,'WEBP')
    input_id=snapshot['provenance'].get('uploadId',snapshot['analysisId'])
    rid=asset_store.publish(paths.assets,input_id,buf.getvalue())
    resource={'key':'a'*32,'cacheId':'b'*64,'resourceId':rid,'inputId':input_id}
    def vision(**kwargs):
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content='{"description":"一只捂脸的小猫，旁边写着累了。"}'))],
            usage={'prompt_tokens':100,'completion_tokens':50,'prompt_tokens_details':{'cached_tokens':0,'cache_write_tokens':0}})
    monkeypatch.setattr('openai.OpenAI',lambda **kwargs:SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=vision))))
    def generate(chosen, **kwargs):
        assert chosen[0]['contentEvidence'][-1]['images'][0]['description']
        kwargs['usage_callback'](SimpleNamespace(usage={'prompt_tokens':2000,'completion_tokens':100,
            'prompt_tokens_details':{'cached_tokens':200,'cache_write_tokens':0}}))
        return {t['id']:'这聊天阵仗，键盘先申请工伤。' for t in chosen}
    monkeypatch.setattr('app.deliver.ai.compose_module_copies',generate)
    body={**options(ctx,snapshot,0),'include_group':True,'concurrency':1,'cost_options':prices(),'analyze_images':True}
    before=cost.estimate_basis(tasks,'mock',prices())['rawInputTokens']
    job_id=api.client.app.state.ai_copy_jobs.create(body,[tasks],[],[resource],{'new':1},snapshot['roster'],'MOCK')
    done=until(api.client,job_id)
    copy_unit=next(u for u in db.ai_units(job_id) if u['kind']=='copy')
    assert copy_unit['budgetBasis']['rawInputTokens']>before
    assert done['initialBudget']['range']['high'] is None
    assert done['budget']['spent']['image']==pytest.approx(.0000035)
    assert done['budget']['spent']['copy']==pytest.approx(.0000231)
    assert done['budget']['remaining']['range']=={'low':0,'high':0}
    assert done['budget']['comparison']['scope']=='text'
    assert len(db.list_ai_job_requests(job_id))==2
