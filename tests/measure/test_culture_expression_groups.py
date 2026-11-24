"""Cross-source grouping requires admitted positions and complete witnesses."""
from collections import Counter, defaultdict
from copy import deepcopy
from types import SimpleNamespace

from app.measure.datasets.culture_groups import reconcile_expression_groups, _project
from app.measure.toolkit.memes import build_documents, build_stage1, MemeOptions
from app.measure.toolkit.shortmeme import ShortMemeOptions, mine_short_memes


def _fixture(independent=False):
    core, short = '527晨练打卡', '晨练打卡'
    first, second, third = ('已完成今日527晨练打卡', '已完成今日份527晨练打卡', '已完成今日888晨练打卡')
    texts = [first] * 3 + [second] * 2 + [third] + [core] * 3 + ['今日' + core] * 3
    if independent:
        texts += [core + '然后' + short]
    image = len(texts)
    texts += [core, '其他' + short, '另一个' + short]
    # A leading nontext message makes filtered-doc and retained-message IDs
    # differ; all authors/timestamps deliberately match.
    texts.insert(0, '')
    image += 1
    rows = tuple(('same', 1_800_000_000_000, len(text), text, int(index == image))
                 for index, text in enumerate(texts))
    source_docs = {local: dict(message=index, body=text, sender='same', ts=rows[index][1])
                   for local, (index, text) in enumerate((index, text) for index, text in enumerate(texts)
                                                       if text and index != image)}
    local_of = {record['message']: local for local, record in source_docs.items()}
    pure = {index: text for index, text in enumerate(texts) if text and index != image}
    core_positions = {index: [(text.index(core), text.index(core) + len(core))]
                      for index, text in pure.items() if core in text}
    seed = dict(text=core, source='shared', count=len(core_positions), senders=1,
                occurrences=len(core_positions), variants=[dict(text=text, count=count) for text, count in
                    Counter(pure[index] for index in core_positions).items()], contains=[])
    members, evidence = [], {}
    for text in (first, second, third):
        indices = [index for index, body in pure.items() if body == text]
        members.append(dict(text=text, count=len(indices)))
        evidence[text] = [dict(message=local_of[index], ts=rows[index][1], sender='same',
                               spans=[(0, len(text))], length=len(text)) for index in indices]
    family = dict(id='family', template='已完成今日【槽位】晨练打卡', candidateText=first,
                  count=6, senders=1, members=members, _memberEvidence=evidence)
    family_row = dict(text=first, source='family', count=6, occurrences=6, senders=1,
                      variants=members, template=family['template'], contains=[])
    fragment = '今日527晨'
    fragment_positions = {index: [(text.index(fragment), text.index(fragment) + len(fragment))]
                          for index, text in pure.items() if fragment in text}
    fragment_row = dict(text=fragment, source='A2', count=len(fragment_positions), senders=1,
                        occurrences=len(fragment_positions), contains=[])
    short_records = {}
    short_docs = {}
    for index, text in enumerate(texts):
        if short not in text:
            continue
        matches, start = [], 0
        while (start := text.find(short, start)) >= 0:
            matches.append(dict(text=short, span=(start, start + len(short)), left='', right=''))
            start += 1
        short_records[index] = matches
        short_docs[index] = dict(message=index, body=text, sender='same', ts=rows[index][1], link=False)
    short_row = dict(text=short, source='short', count=len(short_records), senders=1,
                     occurrences=sum(len(rows) for rows in short_records.values()),
                     variants=[dict(text=short, count=len(short_records))], contains=[])
    candidates = [seed, family_row, fragment_row, short_row]
    usage = {row['text']: {'same': row['count']} for row in candidates}
    mining = SimpleNamespace(_source_documents=source_docs,
        _candidate_evidence={core: core_positions, fragment: fragment_positions},
        _excluded_texts=(), family_options=MemeOptions(min_count=3))
    short_data = SimpleNamespace(_source_documents=short_docs, _candidate_evidence={short: short_records},
        _source_options=ShortMemeOptions(min_occ=3, min_senders=1, min_frame_share=0), _excluded_texts=())
    return candidates, mining, short_data, rows, usage, [family]


def test_shared_family_and_approved_media_use_one_message_union_without_short_drift():
    args = _fixture()
    original = deepcopy(args[0])
    candidates, usage, families, diagnostics = reconcile_expression_groups(*args)
    assert len(candidates) == 1
    group = candidates[0]
    assert group['source'] == 'group'
    assert group['supportScope'] == 'validated_bodies'
    assert group['count'] == group['occurrences'] == 13
    assert usage[group['text']] == {'same': 13}
    assert sum(variant['count'] for variant in group['variants']) == 13
    assert {'晨练打卡', '今日527晨', '已完成今日527晨练打卡'} <= {row['text'] for row in group['contains']}
    assert families[0]['count'] == 6
    assert families[0]['template'] == args[-1][0]['template']
    assert families[0]['candidateText'] == group['text']
    assert diagnostics['expressionGroups'] == 1
    residual = next(row for row in diagnostics['expressionGroupResiduals'] if row['source'] == 'short')
    assert residual['count'] == 2 and not residual['retained']
    assert args[0] == original and 'groupId' not in args[-1][0]


def test_manual_expression_union_and_split_use_admitted_spans():
    from app.measure.datasets.culture_review import apply_expression_rules

    title, alias, form = '大的要来了', '大的来', '大的来了'
    bodies = (title + '，' + form, form, alias, '确实' + form)
    rows = tuple((str(index % 2), 1_800_000_000_000 + index, len(body), body, 0)
                 for index, body in enumerate(bodies))
    candidates = [
        dict(text=title, source='A1', count=1),
        dict(text=alias, source='short', count=3, variants=[dict(text=form,count=2)]),
    ]
    mining = SimpleNamespace(_candidate_evidence={title:{0:((0,5),)}})
    short = SimpleNamespace(_candidate_evidence={alias:{
        0: (dict(text=form,span=(6,10)), dict(text=alias,span=(6,9))),
        1: (dict(text=form,span=(0,4)), dict(text=alias,span=(0,3))),
        2: (dict(text=alias,span=(0,3)),),
    }})
    settings = {'mergedMemes':{alias:title}}
    result, usage, _, evidence = apply_expression_rules(candidates, {}, [], rows, mining, short, settings)
    assert [(row['text'],row['count'],row['occurrences']) for row in result] == [(title,3,4)]
    assert usage[title] == {'0':2,'1':1}
    assert set(evidence[title]) == {0,1,2}
    assert {variant['text'] for variant in result[0]['variants']} == {title,alias,form}

    settings['splitMemes'] = {title:[form]}
    result, _, _, evidence = apply_expression_rules(candidates, {}, [], rows, mining, short, settings)
    assert {row['text']:row['count'] for row in result} == {title:2,form:2}
    assert evidence[title][0] == ((0,5,title),)
    assert set(evidence[form]) == {0,1}


def test_independent_short_position_in_the_same_message_remains_independent():
    args = _fixture(independent=True)
    original = deepcopy(args[0])
    candidates, usage, families, diagnostics = reconcile_expression_groups(*args)
    # The private positions distinguish this second occurrence correctly, but
    # public ordinary-short context cannot express the resulting partition.
    # Decline the entire component rather than publishing incompatible scope.
    assert candidates == original
    assert usage == args[4]
    assert families == args[5]
    assert diagnostics['expressionGroups'] == 0
    assert diagnostics['expressionGroupDeclined'] == 1
    residual = next(row for row in diagnostics['expressionGroupResiduals'] if row['source'] == 'short')
    assert residual['count'] == 3 and residual['retained']
    assert not residual['groupApplied']
    assert residual['reason'] == 'qualified_independent_residual'


def test_qualified_long_residual_declines_component_and_rolls_back_family_and_usage():
    args = list(_fixture())
    fragment = '今日527晨'
    extra = tuple(('same', 1_800_000_000_000, len(fragment), fragment, 0) for _ in range(3))
    start = len(args[3])
    args[3] += extra
    for index in range(start, start + 3):
        local = max(args[1]._source_documents) + 1
        args[1]._source_documents[local] = dict(message=index, body=fragment, sender='same', ts=extra[0][1])
        args[1]._candidate_evidence[fragment][index] = [(0, len(fragment))]
    candidate = next(row for row in args[0] if row['text'] == fragment)
    candidate['count'] += 3
    candidate['occurrences'] += 3
    args[4][fragment]['same'] += 3
    result = reconcile_expression_groups(*args)
    assert result[0] == args[0] and result[1] == args[4] and result[2] == args[5]
    assert result[-1]['expressionGroupDeclined'] == 1
    residual = next(row for row in result[-1]['expressionGroupResiduals'] if row['source'] == 'A2')
    assert residual['count'] == 3 and not residual['groupApplied']


def test_same_body_in_an_unapproved_scope_makes_public_body_projection_fail_closed():
    args = list(_fixture())
    args[3] += (('same', args[3][0][1], 7, '527晨练打卡', 1),)
    candidates, _usage, families, diagnostics = reconcile_expression_groups(*args)
    assert candidates == args[0] and families == args[-1]
    assert diagnostics['expressionGroups'] == 0


def test_family_needs_two_repeated_complete_spellings_and_direct_position_evidence():
    args = list(_fixture())
    args[0][0]['variants'] = args[0][0]['variants'][:-1]
    assert reconcile_expression_groups(*args)[0] == args[0]
    args = list(_fixture())
    # Matching people/timestamps cannot rescue the wrong stable message IDs.
    args[1]._candidate_evidence['527晨练打卡'] = {
        index + 100: spans for index, spans in args[1]._candidate_evidence['527晨练打卡'].items()}
    assert reconcile_expression_groups(*args)[0] == args[0]


def test_excluded_concrete_spelling_cannot_return_from_another_source():
    args = _fixture()
    args[1]._excluded_texts = ('已完成今日888晨练打卡',)
    assert reconcile_expression_groups(*args)[0] == args[0]


def test_unrelated_candidates_do_not_exhaust_the_bounded_group_proposal_pool():
    args = _fixture()
    args[0].extend(dict(text='无关表达%d' % index, count=6, source='A2') for index in range(600))
    result = reconcile_expression_groups(*args)
    assert result[-1]['expressionGroups'] == 1
    assert not result[-1]['expressionGroupTruncated']


def test_work_budget_declines_unverified_merges(monkeypatch):
    from app.measure.datasets import culture_groups
    monkeypatch.setattr(culture_groups, 'MAX_GROUP_CHECKS', 0)
    args = _fixture()
    result = reconcile_expression_groups(*args)
    assert result[0] == args[0]
    assert result[-1]['expressionGroupChecks'] == 0
    assert result[-1]['expressionGroupTruncated']


def test_short_spans_preserve_real_whitespace_offsets_and_normalized_coordinates():
    texts = ['说明  \n晨练打卡！'] * 3
    result = mine_short_memes(texts, [('说明', '', '晨练', '打卡', '！')] * 3,
                              ['same'] * 3, [False] * 3,
                              timestamps_per_text=[10, 10, 10], word_freq={'晨练打卡': 3},
                              options=ShortMemeOptions(min_freq=3, min_occ=3, min_senders=1, min_frame_share=0))
    evidence = result._candidate_evidence['晨练打卡']
    assert all(texts[index][slice(*matches[0]['span'])] == '晨练打卡' for index, matches in evidence.items())
    assert evidence[0][0]['span'][0] == 5
    assert _project('ＡＢ  晨练打卡！', (4, 8), 'ab晨练打卡') == (2, 6)


def test_document_ids_enumerate_retained_input_before_text_and_media_filters():
    messages = [SimpleNamespace(text='', sender='same', timestamp_ms=10),
                SimpleNamespace(text='晨练打卡很好', sender='same', timestamp_ms=10, image_count=1),
                SimpleNamespace(text='晨练打卡很好', sender='same', timestamp_ms=10)]
    assert [doc.source_index for doc in build_documents(messages, key_of=str)] == [2]
    assert [doc.source_index for doc in build_stage1(messages, key_of=str, cut=list).docs] == [2]
