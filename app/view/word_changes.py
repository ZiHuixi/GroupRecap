"""Compare two published audit projections without inferring unseen token counts."""
from ..core.word_keys import word_key


def _rules(settings):
    for field, label in (('joinedWords', '合词'), ('excludedWords', '排除')):
        for word in settings.get(field, []):
            yield label, word, ()
    for word, target in settings.get('mergedWords', {}).items():
        yield '合并', word, (target,)
    for word, parts in settings.get('splitWords', {}).items():
        yield '拆分', word, tuple(parts)


def _scope(before, after):
    previous, current = [report['provenance']['inputSettings'] for report in (before, after)]
    changes = []
    if before['provenance'].get('dataset') != after['provenance'].get('dataset'):
        changes.append('消息数据集')
    if any(previous.get(key) != current.get(key) for key in ('startMs', 'endMs')):
        changes.append('统计时间')
    old, new = previous.get('filters', {}), current.get('filters', {})
    members = {'exclude_uins', 'exclude_interaction_uins', 'only_uins'}
    if any(set(old.get(key, [])) != set(new.get(key, [])) for key in members):
        changes.append('成员范围')
    if any(old.get(key) != new.get(key) for key in (old.keys() | new.keys()) - members):
        changes.append('消息筛选')
    if before['params'].get('word.cloud') != after['params'].get('word.cloud'):
        changes.append('词频参数')
    return changes


def word_changes(before, after, old, new):
    previous, current = [set(_rules(report['provenance']['inputSettings'])) for report in (before, after)]
    rules, related = [], {}
    for action, changed in [('新增', current - previous), ('撤销', previous - current)]:
        for kind, word, parts in sorted(changed):
            for key in {word_key(text) for text in (word, *parts)}:
                related.setdefault(key, []).append(len(rules))
            rules.append(f'{action}{kind}：{word}' + (' → ' + ' / '.join(parts) if parts else ''))

    rows = []
    for key in old.keys() | new.keys():
        spelling, first = old.get(key, (None, None))
        word, last = new.get(key, (spelling, None))
        if first != last:
            delta = last - first if first is not None and last is not None else None
            rows.append(dict(word=word, before=first, after=last, delta=delta, rules=related.get(key, [])))
    rows.sort(key=lambda row: (not row['rules'], -abs(row['delta'] or row['after'] or row['before']), row['word']))
    return dict(scope=_scope(before, after), rules=rules, rows=rows)
