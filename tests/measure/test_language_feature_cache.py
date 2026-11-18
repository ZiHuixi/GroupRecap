"""Feature reuse preserves every language field and nested insertion order."""
from collections import Counter
from collections.abc import Mapping,Sequence
from dataclasses import fields
import random
from types import SimpleNamespace

import pytest

from app.measure.datasets import language
from tests.measure._language_oracle import OracleLanguageDataset


def ordered(value):
    if isinstance(value,Mapping):
        return ('mapping',tuple((ordered(key),ordered(row)) for key,row in value.items()))
    if isinstance(value,Sequence) and not isinstance(value,(str,bytes)):
        return tuple(ordered(row) for row in value)
    return value


def fixture_data():
    rng = random.Random(77129)
    vocabulary = ('AI','ai','Ai','OpenAI','开心','难过','！！','。',' ', '', '一','合成词','K','K','𠀀')
    bodies = ('同一正文 😀！。！', '【】；，·，🙂', ' \t ', '……！！',
              'ABC ABC path C:/directory/ABC https://example.com/ABC', '不同正文一二三', '')
    messages,token_rows,lexical_rows = [],[],[]
    for index in range(2400):
        text = bodies[index%len(bodies)]
        messages.append(SimpleNamespace(text=text,sender=('p'+str(index%11)) if index%13 else None,
            timestamp_ms=1793080800000+rng.randrange(-500,500)*86400000))
        if text:
            token_rows.append(tuple(rng.choice(vocabulary) for _ in range(rng.randrange(0,13))))
            # Identical raw bodies intentionally have different lexical inputs
            # and token sequences. Only raw character features may be reused.
            lexical_rows.append(('AI AI API OMIT','DOI www.example.com/API','HTTP URL C:/ABC/DEF')[index%3])
    segmenter = SimpleNamespace(excludes=lambda word:word=='OMIT',excluded_words=('OMIT',),preferred_words=('AI','K'))
    return messages,SimpleNamespace(key_of=lambda sender:sender),SimpleNamespace(
        tokens=token_rows,texts=lexical_rows,segmenter=segmenter)


@pytest.mark.parametrize('with_tokens',[False,True])
@pytest.mark.parametrize('tiny_cache',[False,True])
def test_every_language_field_and_nested_order_matches_original_algorithm(monkeypatch,with_tokens,tiny_cache):
    messages,identity,tokens = fixture_data()
    tokens = tokens if with_tokens else None
    expected = OracleLanguageDataset.build(messages,identity,tokens)
    if tiny_cache:
        original = language._FeatureCache
        monkeypatch.setattr(language,'_FeatureCache',lambda build,budget,charge:
            original(build,min(budget,1100),charge,entries=2))
    actual = language.LanguageDataset.build(messages,identity,tokens)
    for field in fields(expected):
        assert ordered(getattr(actual,field.name)) == ordered(getattr(expected,field.name)),field.name
    from app.measure.metric_language import repeated_words
    for minimum in (1, 2, 4):
        examples = {}
        for pid, _, text, items in expected.rows:
            counts = Counter(language.word_key(word) for word in items if word and not language.is_punct_only(word))
            peak = max(counts.values(), default=0)
            if peak >= minimum and peak > examples.get(pid, (0, ''))[0]:
                examples[pid] = (peak, text[:1200])
        assert repeated_words(actual, minimum=minimum)['examples'] == {
            pid: text for pid, (_, text) in examples.items()}


def test_repeated_features_are_computed_once_per_build(monkeypatch):
    calls = Counter()
    for name in ('_token_features','_body_features','abbrevs','date_label'):
        original = getattr(language,name)
        def observe(*args,_name=name,_original=original):
            calls[_name] += 1
            return _original(*args)
        monkeypatch.setattr(language,name,observe)
    messages = [SimpleNamespace(text='AI 开心😀！',sender='p',timestamp_ms=1793080800000+(index%3)*86400000)
                for index in range(300)]
    tokens = SimpleNamespace(tokens=[('AI','开心','AI')]*300,texts=['AI 开心']*300,
        segmenter=SimpleNamespace(excludes=lambda word:False,excluded_words=(),preferred_words=()))
    identity = SimpleNamespace(key_of=lambda sender:sender)
    first = language.LanguageDataset.build(messages,identity,tokens)
    assert calls == {'_token_features':2,'_body_features':1,'abbrevs':1,'date_label':3}
    second = language.LanguageDataset.build(messages,identity,tokens)
    assert calls == {'_token_features':4,'_body_features':2,'abbrevs':2,'date_label':6}
    assert ordered(first.word_labels) == ordered(second.word_labels)


def test_sealed_language_fields_keep_original_nested_order(tmp_path):
    from app.measure.artifacts import ArtifactStore,CURRENT_BUILD,close_readers
    messages,identity,tokens = fixture_data()
    messages = messages[:300]
    count = sum(bool(message.text) for message in messages)
    tokens = SimpleNamespace(tokens=tokens.tokens[:count],texts=tokens.texts[:count],segmenter=tokens.segmenter)
    results = []
    try:
        for label,implementation in (('before',OracleLanguageDataset),('after',language.LanguageDataset)):
            store = ArtifactStore(tmp_path/label)
            token = CURRENT_BUILD.set((store,'language-oracle'))
            try:
                results.append(implementation.build(messages,identity,tokens))
            finally:
                CURRENT_BUILD.reset(token)
        before,after = results
        for field in fields(before):
            assert ordered(getattr(after,field.name)) == ordered(getattr(before,field.name)),field.name
    finally:
        close_readers()


def test_cache_limits_evict_and_oversized_inputs_are_still_computed():
    calls = Counter()
    def build(key):
        calls[key] += 1
        return key.upper()
    cache = language._FeatureCache(build,30,lambda key,value:10+len(key)+len(value),entries=2)
    assert cache.get('a') == cache.get('a') == 'A'
    assert calls['a'] == 1
    cache.get('b')
    cache.get('a')
    cache.get('c')
    assert tuple(cache.values) == ('a','c')
    cache.get('b')
    assert calls['b'] == 2
    large = 'x'*100
    assert cache.get(large) == cache.get(large) == large.upper()
    assert calls[large] == 2
    assert large not in cache.values
    assert cache.bytes <= cache.budget and len(cache.values)<=cache.limit
