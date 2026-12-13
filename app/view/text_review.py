"""Per-report lexical review, separate from immutable measurements."""
import math

from ..declare.analysis import fingerprint
from ..measure.toolkit.segment import load_stopwords
from ..measure.toolkit.wordpair import FUNC_MULTI
from ..measure.toolkit.word_keys import word_key, word_labels

SOURCES = {'word.cloud', 'word.abbrev', 'word.kaomoji', 'meme.hot', 'meme.numeric', 'word.pairs'}
REVIEW_WORKFLOW = 'separate-word-and-meme-review-v2'


def _number(value):
    return type(value) in (int, float) and math.isfinite(value)


def _evidence(source, kind, label, value, unit=None, **details):
    result = dict(source=source, kind=kind, label=label, value=value)
    result.update(details)
    if unit:
        result['unit'] = unit
    return result


def _append_unique(values, value):
    if value not in values:
        values.append(value)


def _join_suggestion(word, count, extra, source):
    parts = [extra.get('a'), extra.get('b')]
    if any(not isinstance(part, str) or not part.strip() for part in parts) or ''.join(parts) != word:
        return None
    evidence = [_evidence(source, 'adjacent_count', '相邻词组实际出现次数', count, '次')]
    for key, label in (('pmi', '相邻词关联强度 PMI'), ('h_left', '左邻接熵'),
                       ('h_right', '右邻接熵'), ('score', '合词审核倾向分')):
        if _number(extra.get(key)):
            evidence.append(_evidence(source, 'heuristic_score' if key == 'score' else key, label, extra[key]))
    for key, kind, label in (
        ('left_positions', 'right_given_left', '「%s」后接「%s」的观察比例（仅有后继的位置）' % tuple(parts)),
        ('right_positions', 'left_given_right', '「%s」前为「%s」的观察比例（仅有前驱的位置）' % (parts[1], parts[0])),
    ):
        denominator = extra.get(key)
        if type(denominator) is int and denominator >= count:
            evidence.append(_evidence(source, kind, label, round(count / denominator * 100, 2), '%',
                                      numerator=count, denominator=denominator))
    reasons = ['分词边界中实际观察到「%s」与「%s」相邻，可核对是否应作为整词。' % tuple(parts)]
    if count < 5:
        reasons.append('相邻观察仅 %s 次，样本较少；即使连用比例高也应保守判断。' % count)
    if _number(extra.get('pmi')):
        reasons.append('PMI 衡量相邻关联，不代表合词正确率。')
    if not all(_number(extra.get(key)) for key in ('h_left', 'h_right')):
        reasons.append('当前结果未保存完整左右邻接熵，不能据此断言词边界稳定。')
    if any(entry['kind'] in ('right_given_left', 'left_given_right') for entry in evidence):
        reasons.append('连用率只描述此次语料中有相邻位置的实际比例，不是成词准确率，也不含句首句尾缺少相邻词的位置。')
    risky = extra.get('func_risk') is True
    if risky:
        reasons.append('含功能词，可能只是语法搭配；降低审核优先级，不建议仅凭高连用率合词。')
    strong = count >= 20 and all(_number(extra.get(key)) and extra[key] >= threshold
        for key, threshold in (('pmi', 3), ('score', 4.5), ('h_left', .8), ('h_right', .8)))
    return dict(action='join', word=word, parts=parts, support='heuristic',
                priority='low' if risky or count < 5 else 'high' if strong else 'medium',
                reasons=reasons, evidence=evidence)


def _split_suggestion(word, vocabulary, protected):
    """Offer only a complete decomposition into observed multi-character tokens.

    Independently observed component frequencies cannot establish an original
    token boundary or a conditional probability. Never divide them by the
    compound frequency: the mining and token populations may differ.
    """
    if word_key(word) in protected or len(word) < 4 or len(word) > 30:
        return None
    possibilities = []

    def visit(start, parts):
        if len(parts) >= 3:
            return
        for end in range(start + 2, len(word) + 1):
            part = word[start:end]
            if word_key(part) not in vocabulary or part == word:
                continue
            following = parts + [part]
            if end == len(word) and len(following) >= 2:
                possibilities.append(following)
            elif end < len(word):
                visit(end, following)

    visit(0, [])
    if not possibilities:
        return None
    parts = min(possibilities, key=lambda parts: (-min(vocabulary[word_key(p)][0] for p in parts), len(parts), parts))
    return dict(action='split', word=word, parts=parts, support='heuristic', priority='low',
                reasons=['可完整拆为本报告词表中也出现过的多字成分：%s。' % ' + '.join(parts),
                         '成分词频不能证明原消息中的切分边界；请结合例句核对，群内专有词也可能包含这些成分。'],
                evidence=[_evidence(vocabulary[word_key(part)][1], 'component_count',
                                    '成分「%s」的分词观察次数' % vocabulary[word_key(part)][2],
                                    vocabulary[word_key(part)][0], '次',
                                    observedText=vocabulary[word_key(part)][2]) for part in parts])


def review_token(snapshot):
    return fingerprint({'workflow': REVIEW_WORKFLOW, 'analysis': snapshot['analysisId'], 'results': snapshot['results'], 'measures': snapshot['measures'], 'group':snapshot['group'],
                        'settings': snapshot['provenance']['inputSettings']})


def family_groups(snapshot, *, limit=20):
    """Return bounded, review-only family cards without private member evidence."""
    measure = snapshot.get('measures', {}).get('meme.stats', {}).get('main', {})
    families = measure.get('facts', {}).get('families', ())
    grouped_owners = {row.get('text') for row in measure.get('facts', {}).get('allCandidates', ())
                      if row.get('supportScope') == 'validated_bodies'}
    groups = []
    for family in families:
        # Its complete spellings are already expandable on the unified owner.
        if family.get('groupId') and family.get('candidateText') in grouped_owners:
            continue
        members = family.get('members', ())
        if len(members) < 2:
            continue
        group = {key: family[key] for key in
                 ('id', 'template', 'count', 'senders', 'days', 'bursts', 'reviewStatus', 'evidence')
                 if key in family}
        group['members'] = [{'text': member['text'], 'count': member.get('count', 0)}
                            for member in members if isinstance(member.get('text'), str)]
        if len(group['members']) >= 2:
            groups.append(group)
    groups.sort(key=lambda row: (-row.get('count', 0), -row.get('senders', 0), row.get('id', '')))
    return groups[:max(0, int(limit))]


def candidates(snapshot):
    """Unify ASCII case variants for words; keep expressions exactly spelled.

    `count` is a priority/sort hint only. `counts` preserves distinct source
    units; `wordFrequency` is the final non-overlapping cloud/main count when
    present, including discovered words beyond the cloud cutoff. Never treat a
    candidate hit as a final token count or subtract
    overlapping observations across sources.
    """
    from ..measure.datasets.culture import expression_variants

    found, source_spellings = {}, {}
    settings = snapshot.get('provenance', {}).get('inputSettings', {})
    main_forms = {}
    main = snapshot.get('measures', {}).get('word.cloud', {}).get('main', {})
    if main.get('subject') == 'group':
        for key, cell in main.get('rows', {}).items():
            extra = cell.get('x', {}) or {}
            word = extra.get('word') or extra.get('text') or key
            count = cell.get('v', 0)
            if isinstance(word, str) and _number(count) and count > 0:
                forms = main_forms.setdefault(word_key(word), {})
                forms[word] = max(forms.get(word, 0), count)
    # The final cloud owns display spelling even if another source appears
    # earlier in the snapshot. Explicit report merge targets override casing.
    labels = word_labels(main_forms, settings.get('mergedWords', {}).values())

    def add(word, count, source, extra=None):
        domain = 'meme' if source.startswith('meme.') else 'word'
        if not isinstance(word, str) or not word.strip() or word == '.' or len(word) > (1000 if domain == 'meme' else 120):
            return
        if not _number(count) or count <= 0:
            return
        extra = extra if isinstance(extra, dict) else {}
        identity = word_key(word) if domain == 'word' else word
        display = labels.get(identity, word) if domain == 'word' else word
        row = found.setdefault((domain, identity), {'domain': domain, 'word': display, 'count': 0, 'sources': [], 'counts': {},
                                     'classifications': [], 'reasons': [], 'warnings': [],
                                     'evidence': [], 'suggestions': [], 'variants': []})
        if domain == 'word':
            # Exact observed spellings can have disjoint token counts. Repeated
            # observations of the same spelling keep only the largest count.
            spellings = source_spellings.setdefault((identity, source), {})
            spellings[word] = max(spellings.get(word, 0), count)
            row['counts'][source] = sum(spellings.values())
        else:
            row['counts'][source] = max(row['counts'].get(source, 0), count)
        row['count'] = max(row['counts'].values())
        if source not in row['sources']:
            row['sources'].append(source)
        if domain == 'meme':
            if extra.get('supportScope') in {'validated_bodies', 'review_positions'}:
                row['supportScope'] = extra['supportScope']
            if _number(extra.get('embeddedMessages')) and _number(extra.get('totalMessages')):
                overlap = count + extra['embeddedMessages'] - extra['totalMessages']
                reason = (f"共命中 {extra['totalMessages']} 条，其中 {extra['embeddedMessages']} 条嵌入长表达，"
                          f"按独立使用的 {count} 条排名。")
                if overlap > 0:
                    reason += f'其中 {overlap} 条同时有两种用法。'
                _append_unique(row['reasons'], reason)
            days, episodes, people, share = (extra.get(key) for key in
                                             ('days', 'reuse_episodes', 'senders', 'top_share'))
            if episodes == 1 and _number(people) and people > 1:
                _append_unique(row['reasons'], '多人使用集中在同一轮，可能是临时接话或集中回复。')
            elif (all(_number(value) for value in (days, episodes, people, share))
                  and min(days, episodes, people) >= 3 and share <= 0.5):
                _append_unique(row['reasons'], '多人跨日反复使用。可对照原文，区分日常应答和群内约定的说法。')
            if extra.get('source') == 'short_template':
                template = extra['template']
                _append_unique(row['reasons'], f'按「{template}」归并。同一位置只计较完整的写法，组内每条消息计一次，以命中消息最多的写法为代表。')
            completion = extra.get('boundary_completion', extra.get('boundaryCompletion'))
            if isinstance(completion, dict) and _number(completion.get('share')):
                _append_unique(row['reasons'], '原片段几乎总伴随固定延伸，按连续上下文补全；仍需结合原文核对。')
                _append_unique(row['evidence'], _evidence(source, 'boundary_completion',
                    '固定延伸的命中比例', round(completion['share'] * 100, 2), '%',
                    sourceText=completion.get('source', ''), left=completion.get('left', ''),
                    right=completion.get('right', '')))
            for key, label, unit in (('senders', '使用人数', '人'),
                                     ('days', '出现日期数', '天'),
                                     ('reuse_episodes', '复用时段数', '个')):
                if _number(extra.get(key)) and extra[key] >= 0:
                    _append_unique(row['evidence'], _evidence(source, key, label, extra[key], unit))
            if _number(extra.get('top_share')) and 0 <= extra['top_share'] <= 1:
                _append_unique(row['evidence'], _evidence(source, 'top_share',
                    '最高使用者的消息占比', round(extra['top_share'] * 100, 2), '%'))
            for variant in expression_variants(extra, text=word):
                _append_unique(row['variants'], variant)
        if source.startswith('word.cloud::'):
            reason, label = '分词词频候选；请核对是否为完整词、无效词或群内专有写法。', '分词观察次数'
        elif source.startswith('word.pairs::'):
            reason, label = '相邻分词挖掘候选；需要人工判断是否遗漏了合词。', '相邻词组出现次数'
        elif source.startswith('meme.stats::'):
            reason, label = '按连续原文或完整变体发现的表达候选；使用次数和复用关系不代表已被确认为梗。', '候选命中消息数'
        elif source.startswith('meme.hot::'):
            reason, label = '通过支持条件的表达候选；结合使用人数、时间和原文选择适合报告的内容。', '表达候选命中消息数'
        elif source.startswith('meme.'):
            reason, label = '文本挖掘候选；高频与算法判定不能代替群内语义审核。', '候选消息出现次数'
        elif source.startswith('word.abbrev::'):
            reason, label = '缩写形式候选；请核对是否为有效缩写或残留代码片段。', '缩写出现次数'
        else:
            reason, label = '颜文字形式候选；请核对是否为完整表达。', '颜文字出现次数'
        _append_unique(row['reasons'], reason)
        # Keep a single current observation per source, matching counts[].
        row['evidence'] = [entry for entry in row['evidence'] if not
                           (entry['kind'] == 'frequency' and entry['source'] == source)]
        row['evidence'].append(_evidence(source, 'frequency', label, row['counts'][source], '次'))
        if source.startswith('word.pairs::'):
            suggestion = _join_suggestion(word, count, extra, source)
            if suggestion:
                _append_unique(row['suggestions'], suggestion)
                for entry in suggestion['evidence'][1:]:
                    _append_unique(row['evidence'], entry)

    for item_id, outputs in snapshot.get('measures', {}).items():
        for output_id, measure in outputs.items():
            source = item_id + '::' + output_id
            if item_id in SOURCES and measure.get('subject') == 'group':
                for key, cell in measure.get('rows', {}).items():
                    extra = cell.get('x', {}) or {}
                    word = extra.get('ab') if item_id == 'word.pairs' else extra.get('word') or extra.get('text') or key
                    add(word, cell.get('v', 0), source, extra)
            if item_id == 'meme.stats':
                for pool in ('allCandidates', 'suppressedCandidates'):
                    for candidate in measure.get('facts', {}).get(pool, []):
                        add(candidate.get('text'), candidate.get('count', 0), source + '::' + pool, candidate)
                for family in measure.get('facts', {}).get('families', []):
                    family_source = source + '::family::' + family.get('id', '')
                    owner = family.get('candidateText')
                    metadata = {key: family[key] for key in
                                ('id', 'template', 'count', 'senders', 'days', 'bursts') if key in family}
                    metadata['members'] = [{'text': m['text'], 'count': m.get('count', 0)}
                                           for m in family.get('members', ()) if isinstance(m.get('text'), str)]
                    if owner:
                        metadata['scope'] = 'subset' if family.get('groupId') else 'group'
                    if owner:
                        # This family already owns one actual candidate with
                        # union support; members are spellings, not extra items.
                        add(owner, family.get('count', 0), family_source,
                            {'variants': family.get('members', []), 'senders': family.get('senders'),
                             'days': family.get('days'), 'reuse_episodes': family.get('bursts')})
                        row = found.get(('meme', owner))
                        if row is not None:
                            _append_unique(row.setdefault('expressionFamilies', []), metadata)
                            if family.get('groupId'):
                                reason = '本组内有 %s 条消息符合子句式「%s」；已包含在统一表达的消息并集中，不另加计。' % (family.get('count', 0), family.get('template', ''))
                            else:
                                reason = '完整表达共享有序固定句式「%s」，按命中消息并集归为一个待审核模板。' % family.get('template', '')
                            _append_unique(row['reasons'], reason)
                            _append_unique(row['evidence'], _evidence(family_source, 'family_support',
                                '组内子句式命中消息数' if family.get('groupId') else '完整表达家族命中消息数', family.get('count', 0), '条',
                                template=family.get('template', ''), relation=family.get('evidence', {}).get('relation', '')))
                        continue
                    for member in family.get('members', []):
                        word = member.get('text')
                        add(word, member.get('count', 0), family_source, {})
                        row = found.get(('meme', word))
                        if row is not None:
                            _append_unique(row.setdefault('expressionFamilies', []), metadata)
                            _append_unique(row['reasons'], '与其他表达共享句式「%s」；这是待审核的形式关系，不代表已确认为同一个梗。' % family.get('template', ''))
                            _append_unique(row['evidence'], _evidence(
                                family_source, 'family_support', '表达家族命中消息数',
                                family.get('count', 0), '条'))
            if item_id == 'word.cloud':
                word_evidence = measure.get('facts', {}).get('discoveryEvidence', ())
                for evidence in word_evidence:
                    display = evidence.get('displayText')
                    if isinstance(display, str):
                        row = found.get(('word', word_key(display)))
                        if row is None or source not in row['counts']:
                            add(display, evidence.get('finalFrequency'), source)
                for evidence in word_evidence:
                    text = evidence.get('text')
                    row = found.get(('word', word_key(text))) if isinstance(text, str) else None
                    if row is None:
                        continue
                    for key, label in (('documentFreq', '新词支持消息数'), ('minPMI', '最小切分 PMI'),
                                       ('leftEntropy', '左邻接熵'), ('rightEntropy', '右邻接熵'),
                                       ('appliedCount', '实际分词计数')):
                        if _number(evidence.get(key)):
                            _append_unique(row['evidence'], _evidence(source, key, label, evidence[key], observedText=text))
    vocabulary = {}
    for (domain, identity), row in found.items():
        row['wordFrequency'] = row['counts'].get('word.cloud::main')
        row['deduplicatedWordFrequency'] = row['counts'].get('word.cloud::dedup')
        observations = [(count, source) for source, count in row['counts'].items() if source.startswith('word.cloud::')]
        if domain == 'word' and observations:
            vocabulary[identity] = (*max(observations), row['word'])
    protected = {word_key(word) for word in (*settings.get('mergedWords', {}).values(), *settings.get('joinedWords', ()))}
    explicitly_split = {word_key(word) for word in settings.get('splitWords', {})}
    review_stopwords = load_stopwords() | FUNC_MULTI
    for (domain, identity), row in found.items():
        word = row['word']
        if domain == 'meme' and word in review_stopwords:
            row['evidence'].append(_evidence(row['sources'][0], 'review_stopword',
                '完整文本收录于项目默认停用词或功能词表（仅降低回顾展示顺序）', 1))
        if domain == 'word' and (identity in explicitly_split or identity in protected):
            row['suggestions'] = [suggestion for suggestion in row['suggestions'] if suggestion['action'] != 'join']
        if row['count'] < 5:
            row['warnings'].append('当前可见来源最多仅观察到 %s 次，样本较少，建议保守判断。' % row['count'])
        if len(row['counts']) > 1:
            row['warnings'].append('词频、去复读词频与相邻词组分别计数，不能相加或直接相减。' if domain == 'word'
                                   else '展示候选和各候选池的观察可能重叠，不能累加；梗命中不代表已被识别为完整词。')
        if domain == 'word' and identity not in explicitly_split and not any(suggestion['action'] == 'join' for suggestion in row['suggestions']):
            suggestion = _split_suggestion(word, vocabulary, protected)
            if suggestion:
                row['suggestions'].append(suggestion)
    return sorted(found.values(), key=lambda row: (-row['count'], row['word'], row['domain']))
