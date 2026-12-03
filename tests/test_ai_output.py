"""A single bad short comment must not discard other paid-for results."""
import json

import pytest

from app.compose.copy import validate_slots
from app.compose.manifest import LayoutError
from app.deliver.ai import writing_budget
from app.deliver.ai_output import validated_copies


def task(key='one', *, existing='', fresh=False, low=8, high=32, target=26):
    return {'id': key, 'existing': existing, 'fresh': fresh,
            'slot': {'minChars': low, 'maxChars': high, 'targetChars': target, 'allowEmpty': True}}


def response(*rows):
    return json.dumps({'items': list(rows)}, ensure_ascii=False)


def test_29_characters_fit_32_character_layout_without_truncation():
    text = '字'*29
    result = validated_copies([task()], response({'id': 'one', 'text': text}))
    assert result['one'] == text
    assert result.notices[0]['kind'] == 'adjusted' and '完整保留' in result.notices[0]['message']


def test_one_overlong_comment_preserves_others_and_falls_back_without_cutting_sentence():
    good = '你这回复，主打一个少打字。'
    result = validated_copies([task(), task('two')], response(
        {'id': 'one', 'text': good}, {'id': 'two', 'text': '很长但不能截断的完整句子。'*5}))
    assert result == {'one': good, 'two': ''}
    assert len(result.notices) == 1 and result.notices[0]['id'] == 'two'
    assert result.notices[0]['kind'] == 'fallback' and '其他文案正常保留' in result.notices[0]['message']


@pytest.mark.parametrize('fresh', [True, False])
def test_invalid_result_reuses_only_fresh_existing_copy(fresh):
    old = '这几位，谁也没少说。'
    result = validated_copies([task(existing=old, fresh=fresh)], response({'id': 'one', 'text': '短'}))
    assert result['one'] == (old if fresh else '')


@pytest.mark.parametrize('wrapper', ['fence', 'array', 'extra_fields'])
def test_harmless_json_variations_preserve_identity(wrapper):
    text = '你这回复，主打一个少打字。'
    row = {'id': 'one', 'text': text}
    content = response(row)
    if wrapper == 'fence':
        content = '```json\n' + content + '\n```'
    elif wrapper == 'array':
        content = json.dumps([row])
    else:
        row['characterCount'] = len(text)
        content = json.dumps({'items': [row], 'note': 'ignore harmless metadata'})
    assert validated_copies([task()], content) == {'one': text}


def test_wrappers_and_whitespace_are_cleaned_before_length_check():
    text = '这几张图，算是被你用熟了。'
    raw = '**“' + text + '”**'
    result = validated_copies([task(high=len(text), target=len(text))], response({'id': 'one', 'text': raw}))
    assert result['one'] == text and result.notices[0]['kind'] == 'adjusted'


def test_missing_duplicate_and_wrong_type_only_fall_back_affected_slots():
    good = '这几位，谁也没少说。'
    result = validated_copies([task(k) for k in ('one', 'two', 'three', 'four')], response(
        {'id': 'one', 'text': good}, {'id': 'two', 'text': good}, {'id': 'two', 'text': good},
        {'id': 'three', 'text': []}, {'id': 'unknown', 'text': good}))
    assert result == {'one': good, 'two': '', 'three': '', 'four': ''}
    assert {n['id'] for n in result.notices} == {'two', 'three', 'four'}


@pytest.mark.parametrize('content', ['{}', '{"items": []}', '{"items": [', 'not json',
    '{"items":[{"id":"unknown","text":"do not misattribute"}]}',
    '{"items":[{"id":"one","text":"a"},{"id":"one","text":"b"}]}'])
def test_unrecoverable_json_or_ambiguous_ids_remain_explicit_errors(content):
    with pytest.raises(ValueError):
        validated_copies([task()], content)


def test_budget_gives_model_headroom_and_target_is_validated():
    slot = {'label': '短评', 'purpose': '评价聊天表现', 'position': 'after-heading',
            'minChars': 8, 'targetChars': 26, 'maxChars': 32}
    validate_slots({'commentary': slot})
    budget = writing_budget(slot)
    assert budget['suggestedMin'] == 12 and budget['suggestedMax'] == 22
    assert budget['suggestedMax'] < budget['targetChars'] < budget['hardMaxChars']
    for value in (33, 7, True, '26'):
        with pytest.raises(LayoutError):
            validate_slots({'commentary': {**slot, 'targetChars': value}})


def test_standard_prompt_requests_a_reply_grounded_in_this_screen_and_preserves_the_budget():
    from pathlib import Path
    from app.deliver.ai import copy_tasks, request_messages
    from app.compose.expand import expand
    from app.deliver.html import read_manifest
    manifest = read_manifest(Path('templates/standard'))
    data = json.loads(Path('templates/_toolkit/dataset/analysis.json').read_text(encoding='utf8'))
    owner = data['roster'][0]['pid']
    tasks = copy_tasks(data, manifest, expand(manifest, data, scope='person', member=owner), member=owner)
    messages = request_messages(tasks[:2])
    instruction = messages[0]['content']
    assert '你直接接一句' in instruction
    assert '能借原话就接它的字眼或语气' in instruction
    assert '结合这张图怎么被使用来接梗' in instruction
    assert '换掉那句原话、那张图或那项反差' in instruction
    assert '不要照抄句子或搬用事实' in instruction
    assert 'allowEmpty=true 就交空字符串' in instruction
    context = json.loads(messages[1]['content'])
    assert all(t['writingBudget']['suggestedMax'] == 22 for t in context['slots'])
    assert all(t['requirements']['maxChars'] == 32 for t in context['slots'])
    assert '只是复述数据' in json.dumps(context['writingStyle'], ensure_ascii=False)


def test_standard_roast_voice_belongs_to_theme_and_invalidates_previous_copy():
    from copy import deepcopy
    from pathlib import Path
    from app.compose.expand import expand
    from app.deliver.ai import copy_tasks
    from app.deliver.html import read_manifest
    manifest = read_manifest(Path('templates/standard'))
    data = json.loads(Path('templates/_toolkit/dataset/analysis.json').read_text(encoding='utf8'))
    current = copy_tasks(data, manifest, expand(manifest, data))
    tone = manifest['aiStyle']['tone']
    assert '熟人互损' in tone and '一句只留一个包袱' in tone
    assert '同批不重复笑点' in tone and '不能编造事件' in tone
    old = deepcopy(manifest)
    old['aiStyle'] = {'tone': '具体、平常、有一点观察'}
    previous = copy_tasks(data, old, expand(old, data))
    assert [t['id'] for t in current] == [t['id'] for t in previous]
    assert all(a['fingerprint'] != b['fingerprint'] for a, b in zip(current, previous))
