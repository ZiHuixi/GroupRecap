"""One packing policy for the cost preview and persistent job queue."""
import json

from .ai import generation_tasks, request_messages, MAX_BATCH_SLOTS


def prepare(groups, body):
    size = body.get('batch_members', 3)
    concurrency = body.get('concurrency', 3)
    if type(size) is not int or not 1 <= size <= 4 or type(concurrency) is not int or not 1 <= concurrency <= 6:
        raise ValueError('每批成员数须为 1–4，并发数须为 1–6')
    completed = body.get('completed', {})
    batches, owners, current = [], [], []
    def budget_exceeded(tasks):
        return len(tasks) > MAX_BATCH_SLOTS or sum(t['slot']['maxChars'] for t in tasks) > 6000
    def append_safe(tasks):
        if not tasks:
            return
        if len(tasks) > 1 and (budget_exceeded(tasks) or len(json.dumps(request_messages(tasks), ensure_ascii=False)) > 100_000):
            # Prefer member boundaries to keep each narrative intact. An unusually
            # large single-owner custom template can also split at slot boundaries.
            boundaries = [i for i in range(1, len(tasks)) if tasks[i]['member'] != tasks[i-1]['member']]
            middle = min(boundaries, key=lambda i: abs(i-len(tasks)/2)) if boundaries else len(tasks)//2
            append_safe(tasks[:middle])
            append_safe(tasks[middle:])
        else:
            batches.append(tasks)
    def flush():
        if current:
            append_safe(current.copy())
            current.clear()
    for owner, tasks in groups:
        chosen = [t for t in tasks if t.get('eligible', True)
                  and completed.get(t['id']) != t['fingerprint']
                  and not (body.get('only_missing', True) and t['fresh'])]
        owners.append({'member': owner, 'slots': len(chosen), 'total': len(tasks)})
        covered = [t['id'] for t in tasks if completed.get(t['id']) == t['fingerprint']]
        resolved = generation_tasks(tasks, [t['id'] for t in chosen], covered)
        if not owner:
            flush()
        if current and (len({t['member'] for t in current} | {owner}) > size or budget_exceeded(current+resolved)):
            flush()
        current.extend(resolved)
        if not owner or len({t['member'] for t in current}) >= size or budget_exceeded(current):
            flush()
    flush()
    counts = {}
    for batch in batches:
        for owner in {t['member'] for t in batch}:
            counts[owner] = counts.get(owner, 0)+1
    for row in owners:
        row['requests'] = counts.get(row['member'], 0)
    return batches, owners
