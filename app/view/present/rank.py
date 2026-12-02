"""rank presenter."""
from ...infra.formatting import human_bytes
from ...ingest.models import UNKNOWN_FILE_SIZE
from .common import numeric, select, row_payload, payload_base


def _file_size_measure(measure):
    # A saved analysis has only the maximum for each member. Omit unknown
    # sizes here and recover each affected person's actual maximum on rerun.
    sizes = {key: row['v'] for key, row in measure['rows'].items()
             if numeric(row.get('v')) and row['v'] > 0}
    unknown = {key for key, size in sizes.items() if size >= UNKNOWN_FILE_SIZE}
    facts = dict(measure.get('facts', {}))
    if unknown:
        facts.update(total=len(sizes) - len(unknown), note='旧分析含未知体积的文件，重新分析可恢复完整排名。')
    elif sizes and 'note' in facts:
        facts['note'] = f"每人取自己发过的最大一个文件（全群最大 {human_bytes(max(sizes.values()))}）"
    rows = {key: {field: value for field, value in row.items() if field != 'd' or key not in sizes}
            for key, row in measure['rows'].items() if key not in unknown}
    return {**measure, 'rows': rows, 'facts': facts}


def _resource_space_measure(measure):
    # Resource totals are stored in bytes, but legacy analyses may have an MB
    # display string and may include the file-size sentinel in a member's sum.
    # The valid portion of a contaminated sum cannot be recovered from the total.
    rows = {}
    for key, row in measure['rows'].items():
        size = row.get('v')
        if numeric(size):
            if size >= UNKNOWN_FILE_SIZE:
                continue
            row = {field: value for field, value in row.items() if field != 'd'}
        rows[key] = row
    facts = dict(measure.get('facts', {}))
    if len(rows) != len(measure['rows']):
        facts.update(total=sum(numeric(row.get('v')) and row['v'] > 0 for row in rows.values()),
                     note='旧分析中部分资源体积未知，已隐藏受影响的统计；重新分析可恢复已知体积。')
    return {**measure, 'rows': rows, 'facts': facts}


def present(measure, output, roster=(), rule=None, ops=None):
    if output.schema == 'media.space/main':
        measure = _resource_space_measure(measure)
    elif output.schema == 'media.fileSize/main':
        measure = _file_size_measure(measure)
    selected, _ = select(measure, output, roster, rule, ops)
    rows = [row_payload(row, output) for row in selected]
    payload = payload_base(output, ops, measure)
    members = {row["pid"]: row for row in roster}
    for field, reference, name_field in output.format.get("factReferences", ()):
        fact = payload.get(field, {})
        if fact.get(reference):
            fact[name_field] = members.get(fact[reference], {}).get("name", fact[reference])
    payload["rows"] = rows
    return payload
