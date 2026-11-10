"""rank presenter."""
from .common import select, row_payload, payload_base


def present(measure, output, roster=(), rule=None, ops=None):
    selected, effective = select(measure, output, roster, rule, ops)
    rows = [row_payload(row, output) for row in selected]
    for row in rows:
        pass
    payload = payload_base(output, ops, measure)
    members = {row["pid"]: row for row in roster}
    for field, reference, name_field in output.format.get("factReferences", ()):
        fact = payload.get(field, {})
        if fact.get(reference):
            fact[name_field] = members.get(fact[reference], {}).get("name", fact[reference])
    payload["rows"] = rows
    return payload
