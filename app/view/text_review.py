"""Per-report lexical review, separate from immutable measurements."""
import math

from ..declare.analysis import fingerprint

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
    if word in protected or len(word) < 4 or len(word) > 30:
        return None
    possibilities = []

    def visit(start, parts):
        if len(parts) >= 3:
            return
        for end in range(start + 2, len(word) + 1):
            part = word[start:end]
            if part not in vocabulary or part == word:
                continue
            following = parts + [part]
            if end == len(word) and len(following) >= 2:
                possibilities.append(following)
            elif end < len(word):
                visit(end, following)

    visit(0, [])
    if not possibilities:
        return None
    parts = min(possibilities, key=lambda parts: (-min(vocabulary[p][0] for p in parts), len(parts), parts))
    return dict(action='split', word=word, parts=parts, support='heuristic', priority='low',
                reasons=['可完整拆为本报告词表中也出现过的多字成分：%s。' % ' + '.join(parts),
                         '成分词频不能证明原消息中的切分边界；请结合例句核对，群内专有词也可能包含这些成分。'],
                evidence=[_evidence(vocabulary[part][1], 'component_count',
                                    '成分「%s」的分词观察次数' % part, vocabulary[part][0], '次') for part in parts])


def review_token(snapshot):
    return fingerprint({'workflow': REVIEW_WORKFLOW, 'analysis': snapshot['analysisId'], 'results': snapshot['results'], 'measures': snapshot['measures'], 'group':snapshot['group'],
                        'settings': snapshot['provenance']['inputSettings']})


def family_groups(snapshot, *, limit=20):
    """Return bounded, review-only family cards without private member evidence."""
    measure = snapshot.get('measures', {}).get('meme.stats', {}).get('main', {})
    families = measure.get('facts', {}).get('families', ())
    groups = []
    for family in families:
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


def short_expression_groups(rows, *, limit=20):
    """Group overlapping short candidates for review without merging their counts.

    Only common light suffix variants around a short shared core are grouped.
    Other contained phrases are shown separately as fragments. This is a way to
    review one expression neighborhood together, not a claim of shared meaning.
    """
    light_extensions = {'了', '啊', '呀', '呢', '吧', '哦', '耶', '啦', '哈', '哈哈',
                        '了啊', '了呀', '了呢', '了吧', '了哦', '我了', '我啊', '我呀',
                        '我了啊', '我了呀', '我了哈哈', '我笑了', '死了', '死我了',
                        '到我了', '不行了', '真的', '哈哈哈', '哈哈哈哈'}
    candidates_by_text = {}
    for row in rows:
        text = row.get('word')
        if (row.get('domain') != 'meme' or not isinstance(text, str)
                or not 1 <= len(text) <= 12 or not any('\u4e00' <= char <= '\u9fff' for char in text)):
            continue
        candidates_by_text[text] = row
    phrases = sorted((text for text in candidates_by_text if len(text) >= 2),
                     key=lambda text: (-candidates_by_text[text]['count'], -len(text), text))
    single_fragments = {text for text in candidates_by_text if len(text) == 1}
    proposals = []
    for anchor in phrases:
        if len(anchor) > 4:
            continue
        members = {anchor}
        members.update(text for text in phrases if text.startswith(anchor)
                       and text[len(anchor):] in light_extensions)
        if len(members) < 2:
            continue
        fragments = {text for text in set(phrases) | single_fragments
                     if text not in members and any(text in phrase for phrase in members)}
        proposals.append((members, fragments, anchor))
    proposals.sort(key=lambda item: (-len(item[0]),
                                     -sum(candidates_by_text[t]['count'] for t in item[0]),
                                     item[2]))
    groups = []
    covered = set()
    for members, fragments, anchor in proposals:
        remaining = members - covered
        if len(remaining) < 2:
            continue
        related_fragments = {text for text in fragments if text not in covered}
        group_variants = sorted(remaining,
                                key=lambda text: (-candidates_by_text[text]['count'], text))
        group_fragments = sorted(related_fragments,
                                 key=lambda text: (-candidates_by_text[text]['count'], text))
        groups.append({
            'id': 'short-' + str(len(groups) + 1),
            'anchor': anchor,
            'members': [{'text': text, 'count': candidates_by_text[text]['count']}
                        for text in group_variants],
            'fragments': [{'text': text, 'count': candidates_by_text[text]['count']}
                          for text in group_fragments],
            'selectionReasons': ['多个短候选存在连续字面包含关系',
                                 '分别查看原文；短语次数不相加，关系不代表语义相同'],
        })
        covered.update(group_variants)
        covered.update(group_fragments)
        if len(groups) >= max(0, int(limit)):
            break
    return groups


def candidates(snapshot):
    """Unify identical spellings within each independent review domain.

    `count` is a priority/sort hint only. `counts` preserves distinct source
    units; `wordFrequency` is the final non-overlapping cloud/main count when
    present. Never treat a candidate hit as a final token count or subtract
    overlapping observations across sources.
    """
    found = {}

    def add(word, count, source, extra=None):
        if not isinstance(word, str) or not word.strip() or word == '.' or len(word) > 120:
            return
        if not _number(count) or count <= 0:
            return
        extra = extra if isinstance(extra, dict) else {}
        domain = 'meme' if source.startswith('meme.') else 'word'
        row = found.setdefault((domain, word), {'domain': domain, 'word': word, 'count': 0, 'sources': [], 'counts': {},
                                     'classifications': [], 'reasons': [], 'warnings': [],
                                     'evidence': [], 'suggestions': []})
        row['count'] = max(row['count'], count)
        row['counts'][source] = max(row['counts'].get(source, 0), count)
        if source not in row['sources']:
            row['sources'].append(source)
        if domain == 'meme':
            verdict = extra.get('verdict')
            if isinstance(verdict, str) and verdict.strip():
                _append_unique(row['classifications'], verdict.strip())
        if source.startswith('word.cloud::'):
            reason, label = '分词词频候选；请核对是否为完整词、无效词或群内专有写法。', '分词观察次数'
        elif source.startswith('word.pairs::'):
            reason, label = '相邻分词挖掘候选；需要人工判断是否遗漏了合词。', '相邻词组出现次数'
        elif source.startswith('meme.stats::'):
            reason, label = '来自挖梗候选池，包含尚未展示或被子串抑制的候选；不等于已经确认为梗。', '候选消息出现次数'
        elif source.startswith('meme.hot::'):
            reason, label = '热门短语候选；具体类别由固定度、复用人数、时间分布和接龙特征判定。', '热门短语候选出现次数'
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
                    for member in family.get('members', []):
                        word = member.get('text')
                        add(word, member.get('count', 0), family_source, {})
                        row = found.get(('meme', word))
                        if row is not None:
                            _append_unique(row['reasons'], '与其他表达共享句式「%s」；这是待审核的形式关系，不代表已确认为同一个梗。' % family.get('template', ''))
                            _append_unique(row['evidence'], _evidence(
                                family_source, 'family_support', '表达家族命中消息数',
                                family.get('count', 0), '条'))
            if item_id == 'word.cloud':
                for evidence in measure.get('facts', {}).get('discoveryEvidence', []):
                    row = found.get(('word', evidence.get('text')))
                    if row is None:
                        continue
                    for key, label in (('documentFreq', '新词支持消息数'), ('minPMI', '最小切分 PMI'),
                                       ('leftEntropy', '左邻接熵'), ('rightEntropy', '右邻接熵'),
                                       ('appliedCount', '实际分词计数')):
                        if _number(evidence.get(key)):
                            _append_unique(row['evidence'], _evidence(source, key, label, evidence[key]))
    vocabulary = {}
    for (domain, word), row in found.items():
        row['wordFrequency'] = row['counts'].get('word.cloud::main')
        row['deduplicatedWordFrequency'] = row['counts'].get('word.cloud::dedup')
        observations = [(count, source) for source, count in row['counts'].items() if source.startswith('word.cloud::')]
        if domain == 'word' and observations:
            vocabulary[word] = max(observations)
    settings = snapshot.get('provenance', {}).get('inputSettings', {})
    protected = set(settings.get('mergedWords', {}).values()) | set(settings.get('joinedWords', ()))
    explicitly_split = set(settings.get('splitWords', {}))
    for (domain, word), row in found.items():
        if word in explicitly_split or word in protected:
            row['suggestions'] = [suggestion for suggestion in row['suggestions'] if suggestion['action'] != 'join']
        if row['count'] < 5:
            row['warnings'].append('当前可见来源最多仅观察到 %s 次，样本较少，建议保守判断。' % row['count'])
        if len(row['counts']) > 1:
            row['warnings'].append('词频、去复读词频与相邻词组分别计数，不能相加或直接相减。' if domain == 'word'
                                   else '展示候选和各候选池的观察可能重叠，不能累加；梗命中不代表已被识别为完整词。')
        if domain == 'word' and word not in explicitly_split and not any(suggestion['action'] == 'join' for suggestion in row['suggestions']):
            suggestion = _split_suggestion(word, vocabulary, protected)
            if suggestion:
                row['suggestions'].append(suggestion)
    return sorted(found.values(), key=lambda row: (-row['count'], row['word'], row['domain']))
