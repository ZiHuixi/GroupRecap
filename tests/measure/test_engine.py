from copy import deepcopy
from dataclasses import asdict, replace

import pytest

from app.declare.analysis import fingerprint
from app.declare.item import ItemDecl, OutputDecl
from app.declare.metrics import METRICS
from app.declare.recipes import RECIPES
from app.declare.registry import ITEMS_BY_ID
from app.measure.emit import Emit
from app.measure.engine import Engine, ItemSignatures, SourceGraph


def item(key):
    return ItemDecl(key, key, "", "test", "一档", "", {"main": OutputDecl("person", "rank", "test")},
                    sources=("messages",), params=("night.start_hour", "night.end_hour"))


def graph():
    return SourceGraph({"messages": lambda parents, params: [1, 2, 3]})


def test_item_signatures_match_legacy_json_for_every_declared_item():
    roster = [{'pid': 'a', 'name': '群友🏸', 'address': '01', 'aliases': ['换行\n"引号"', '甲'], 'messages': 3}]
    params = {key: {'词典': ['test', '😀'], 'threshold': 0.125} for key in ITEMS_BY_ID}
    caps = frozenset(cap for decl in ITEMS_BY_ID.values() for cap in (*decl.requires, *decl.optional))
    signatures = ItemSignatures(ITEMS_BY_ID, params, 'input', roster, caps)
    for key, decl in ITEMS_BY_ID.items():
        recipe = RECIPES.get(key)
        sources = {name: fingerprint(name) for name in decl.sources}
        legacy = {
            'item': key, 'revision': decl.computeRevision,
            'recipe': asdict(recipe) if recipe else None,
            'metric': asdict(METRICS[recipe.metric]) if recipe else None,
            'outputs': {name: output.schemaRevision for name, output in decl.outputs.items()},
            'input': 'input', 'params': params[key], 'sources': sources, 'roster': roster,
        }
        if decl.requires or decl.optional:
            legacy['capabilities'] = sorted(set(decl.requires) | set(decl.optional))
        assert signatures.get(key, sources) == fingerprint(legacy), key


def test_roster_serialized_once_per_run_and_prebuild_reuses_signatures(monkeypatch):
    from app.measure import engine as module

    catalog = {key: item(key) for key in ('test.a', 'test.b')}
    roster = [{'pid': 'p1', 'name': '原名'}, {'pid': 'p2', 'name': '乙'}]
    encoded = []
    original = module.canonical_json

    def encode(value):
        if value is roster or value in ('test.a', 'test.b'):
            encoded.append('roster' if value is roster else value)
        return original(value)

    def calculate(ctx, out):
        for row in roster:
            out.person('main', row['pid'], v=1)

    def prebuild(wanted, params, base, stop, progress, members, signatures):
        for key in wanted:
            signatures.get(key, sources.signatures(catalog[key].sources, params[key], base))

    monkeypatch.setattr(module, 'canonical_json', encode)
    sources = graph()
    sources.prebuild = prebuild
    engine = Engine(sources, dict.fromkeys(catalog, calculate), catalog=catalog)
    args = dict(input_fingerprint='same', roster=roster)
    first = engine.run(**args)
    assert encoded == ['roster', 'test.a', 'test.b']
    assert engine.run(**args, previous=first)['reused'] == list(catalog)
    roster[0]['name'] = '新名字'
    renamed = engine.run(**args, previous=first)
    assert not renamed['reused']
    roster.reverse()
    assert not engine.run(**args, previous=renamed)['reused']
    assert encoded.count('roster') == 4


def test_source_stage_details_are_optional_and_context_is_reset():
    from app.measure.progress import report, DETAIL
    calls = []
    def builder(parents, params):
        report('test phase')
        return []
    def progress(key, index, total):
        pass
    progress.detail = lambda key, index, total, message, eta: calls.append((key, index, total, message, eta))
    def calculate(ctx, out):
        out.person('main', 'p1', v=1)
    engine = Engine(SourceGraph({'messages': builder}), {'test.a': calculate}, catalog={'test.a': item('test.a')})
    result = engine.run(input_fingerprint='detail', roster=['p1'], progress=progress)
    assert result['results']['test.a']['status'] == 'ok'
    assert calls == [('test.a', 0, 1, 'test phase', None)]
    assert DETAIL.get() is None


def test_changing_one_item_does_not_change_another_or_previous_snapshot():
    calls = []
    def calculate(ctx, out):
        calls.append(ctx.item_id)
        out.person("main", "p1", v=ctx.param("night.start_hour"))
    catalog = {key: item(key) for key in ("test.a", "test.b")}
    engine = Engine(graph(), {key: calculate for key in catalog}, catalog=catalog)
    args = {"input_fingerprint": "one", "roster": [{"pid": "p1"}]}
    first = engine.run(**args)
    original = deepcopy(first)
    calls.clear()
    second = engine.run(**args, previous=first, changes={"test.a": {"night.start_hour": 2}})
    assert calls == ["test.a"]
    assert second["reused"] == ["test.b"]
    assert second["params"]["test.b"] == first["params"]["test.b"]
    assert second["measures"]["test.b"] == first["measures"]["test.b"]
    assert second["measures"]["test.a"]["main"]["rows"]["p1"]["v"] == 2
    assert first == original
    cold = Engine(graph(), {key: calculate for key in catalog}, catalog=catalog).run(**args, changes={"test.a": {"night.start_hour": 2}})
    assert cold["measures"] == second["measures"]


def test_parallel_plan_excludes_previous_complete_items_after_cache_eviction():
    catalog = {key: item(key) for key in ('test.a', 'test.b')}
    def calculate(ctx, out):
        out.person('main', 'p1', v=ctx.param('night.start_hour'))
    args = {'input_fingerprint': 'same', 'roster': ['p1']}
    first = Engine(graph(), {key: calculate for key in catalog}, catalog=catalog).run(**args)
    planned = []
    sources = graph()
    sources.prebuild = lambda wanted, *rest: planned.append(wanted)
    engine = Engine(sources, {key: calculate for key in catalog}, catalog=catalog)
    result = engine.run(**args, previous=first)
    assert planned == [()]
    assert result['reused'] == ['test.a', 'test.b']
    assert not sources.cache
    planned.clear()
    result = engine.run(**args, previous=first, changes={'test.a': {'night.start_hour': 2}})
    assert planned == [('test.a',)]
    assert result['reused'] == ['test.b']


def test_parallel_prescreen_rechecks_signature_when_resource_changes_during_prebuild():
    resource = {'digest':'before','value':1}
    catalog = {'test.a':item('test.a')}
    calls = []
    def source_graph():
        sources = SourceGraph({'messages':lambda parents,params:resource['value']})
        sources.resource_resolver = lambda params:{'digest':resource['digest']}
        return sources
    def calculate(ctx,out):
        calls.append(ctx.source('messages'))
        out.person('main','p1',v=ctx.source('messages'))
    args = {'input_fingerprint':'same','roster':['p1']}
    previous = Engine(source_graph(),{'test.a':calculate},catalog=catalog).run(**args)
    original = deepcopy(previous)
    sources = source_graph()
    planned = []
    def prebuild(wanted,*rest):
        planned.append(wanted)
        # A user dictionary can change after the initial previous-item check.
        resource.update(digest='after',value=2)
    sources.prebuild = prebuild
    actual = Engine(sources,{'test.a':calculate},catalog=catalog).run(**args,previous=previous)
    assert planned == [()]
    assert actual['reused'] == []
    assert actual['results']['test.a']['status'] == 'ok'
    assert actual['results']['test.a']['signature'] != previous['results']['test.a']['signature']
    assert actual['measures']['test.a']['main']['rows']['p1']['v'] == 2
    assert calls == [1,2]
    assert previous == original


def test_partial_item_failure_publishes_no_rows_or_old_values():
    def broken(ctx, out):
        out.person("main", "p1", v=10)
        raise RuntimeError("sensitive C:/private/file")
    result = Engine(graph(), {"test.a": broken}, catalog={"test.a": item("test.a")}).run(input_fingerprint="one", roster=["p1"])
    assert result["measures"] == {}
    assert result["results"]["test.a"]["status"] == "failed"
    assert "sensitive" not in str(result)


def test_cold_reanalysis_does_not_build_sources_for_reused_items():
    catalog = {"test.a": item("test.a"), "test.b": replace(item("test.b"), sources=("texts",))}
    def calculate(ctx, out):
        out.person("main", "p1", v=ctx.param("night.start_hour"))
    def build_graph(*, forbid_messages=False, forbid_texts=False):
        def source(name, forbidden):
            def build(parents, values):
                if forbidden:
                    raise AssertionError("Unchanged source was rebuilt: " + name)
                return [name]
            return build
        return SourceGraph({"messages": source("messages", forbid_messages),
                            "clean_corpus": source("clean_corpus", forbid_texts),
                            "texts": source("texts", forbid_texts)})
    args = {"input_fingerprint": "same", "roster": [{"pid": "p1"}]}
    computations = {key: calculate for key in catalog}
    first = Engine(build_graph(), computations, catalog=catalog).run(**args)
    unchanged = Engine(build_graph(forbid_messages=True, forbid_texts=True), computations, catalog=catalog).run(**args, previous=first)
    assert unchanged["reused"] == ["test.a", "test.b"]
    assert unchanged["measures"] == first["measures"]
    changed = Engine(build_graph(forbid_texts=True), computations, catalog=catalog).run(
        **args, previous=first, changes={"test.a": {"night.start_hour": 2}})
    assert changed["reused"] == ["test.b"]
    assert changed["results"]["test.a"]["status"] == "ok"


def test_revision_changes_and_incomplete_results_cannot_reuse():
    count = []
    def calculate(ctx, out):
        count.append(1)
        out.person("main", "p1", v=7)
    original = item("test.a")
    engine = Engine(graph(), {original.id: calculate}, catalog={original.id: original})
    args = {"input_fingerprint": "one", "roster": ["p1"]}
    first = engine.run(**args)
    engine.catalog = {original.id: replace(original, computeRevision=2)}
    second = engine.run(**args, previous=first)
    assert not second["reused"] and len(count) == 2
    second["measures"][original.id] = {}
    assert not engine.run(**args, previous=second)["reused"]


def test_emit_does_not_accept_unknown_people_or_dangling_edges():
    out = Emit(item("test.a"), ["p1"])
    with pytest.raises(ValueError):
        out.person("main", "typo", v=1)
    graph_item = replace(item("test.a"), outputs={"main": OutputDecl("group", "graph", "graph")})
    out = Emit(graph_item, ["p1"])
    out.group("main", "p1", v=1)
    out.edge("main", "e", "p1", "p2", v=2)
    with pytest.raises(ValueError):
        out.commit()


def test_engine_can_take_ownership_of_detached_facts():
    out = Emit(item("test.a"), ["p1"])
    extra = {"values": [1]}
    out.person("main", "p1", v=1, x=extra)
    extra["values"].append(2)
    copy, _ = out.commit()
    copy["main"]["rows"]["p1"]["x"]["values"].append(3)
    outputs, _ = out.commit(detach=True)
    assert outputs["main"]["rows"]["p1"]["x"] == {"values": [1]}
    with pytest.raises(ValueError):
        out.person("main", "p1", v=2)


def test_emit_duplicate_indexes_are_scoped_to_each_output():
    graph_item = replace(item('test.a'),outputs={
        name:OutputDecl('group','graph','graph') for name in ('main','second')})
    out = Emit(graph_item,['p1'])
    for name in ('main','second'):
        out.group(name,'p1',v=1)
        for n in range(1000):
            out.edge(name,str(n),'p1','p1',v=n)
            out.detail(name,str(n),v=n)
        with pytest.raises(ValueError,match='Duplicate edge'):
            out.edge(name,'999','p1','p1',v=2)
        with pytest.raises(ValueError,match='Duplicate detail'):
            out.detail(name,'999',v=2)
    measures,_ = out.commit()
    assert all(len(row['edges'])==1000 and len(row['detail'])==1000 for row in measures.values())


def test_indirect_token_parameter_invalidates_only_its_item():
    token_calls = []
    def tokens(parents, params):
        token_calls.append(parents["known_words"])
        return parents["known_words"]
    sources = SourceGraph({"messages": lambda p, v: [], "texts": lambda p, v: [],
                           "clean_corpus": lambda p, v: [],
                           "baseline_segmenter": lambda p, v: v["segment.max_token_length"],
                           "baseline_tokens": lambda p, v: [],
                           "known_words": lambda p, v: v["segment.max_token_length"], "tokens": tokens})
    catalog = {key: replace(item(key), sources=("tokens",), params=()) for key in ("test.a", "test.b")}
    def calculate(ctx, out):
        out.person("main", "p1", v=ctx.source("tokens"))
    engine = Engine(sources, {key: calculate for key in catalog}, catalog=catalog)
    args = {"input_fingerprint": "same", "roster": ["p1"]}
    first = engine.run(**args)
    second = engine.run(**args, previous=first, changes={"test.a": {"segment.max_token_length": 10}})
    assert token_calls == [20, 10]
    assert second["reused"] == ["test.b"]
    assert second["measures"]["test.a"]["main"]["rows"]["p1"]["v"] == 10
    assert second["measures"]["test.b"] == first["measures"]["test.b"]


def test_dictionary_content_change_invalidates_a_matching_path():
    sources = graph()
    item_decl = item("test.a")
    resource = {"digest": "before"}
    sources.resource_resolver = lambda values: resource.copy()
    calls = []
    def calculate(ctx, out):
        calls.append(1)
        out.person("main", "p1", v=1)
    engine = Engine(sources, {item_decl.id: calculate}, catalog={item_decl.id: item_decl})
    args = {"input_fingerprint": "same", "roster": ["p1"]}
    first = engine.run(**args)
    resource["digest"] = "after"
    assert not engine.run(**args, previous=first)["reused"]
    assert len(calls) == 2
