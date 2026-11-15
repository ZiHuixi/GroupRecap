"""Machine-readable authoring catalog, generated from live output declarations."""

from dataclasses import asdict
from copy import deepcopy

from app.declare.registry import ITEMS, DOMAIN_NAMES
from app.declare.schemas import SCHEMAS
from app.declare.sources import effective_keys
from app.declare.params import PARAMS
from app.view.present import present
from app.view.ops import capabilities
from app.declare.metrics import METRICS
from app.declare.recipes import RECIPES
from app.view.reader import reader
from app.view.reader_contract import contract


def catalog(analysis=None):
    rows = []
    reading = reader(analysis)['outputs'] if analysis is not None else {}
    for item in ITEMS:
        outputs = {}
        for name, output in item.outputs.items():
            entry = {
                "ref": item.id + "::" + name,
                "subject": output.subject,
                "prim": output.prim,
                "schema": output.schema,
                "schemaRevision": output.schemaRevision,
                "format": dict(output.format),
                "rule": dict(output.rule),
                "enabledWhen": output.enabledWhen,
                "fields": asdict(SCHEMAS[output.schema]),
            }
            if output.subject == 'person':
                entry['reader'] = contract(entry['ref'])
                if entry['ref'] in reading:
                    spec = reading[entry['ref']]
                    entry['readerExample'] = {'status': spec['status'], 'rows': dict(list(spec['rows'].items())[:3])}
            if analysis is not None:
                measure = analysis.get("measures", {}).get(item.id, {}).get(name)
                entry["example"] = (
                    present(measure, output, analysis["roster"]) if measure is not None else None
                )
                entry["computation"] = deepcopy(analysis.get("results", {}).get(item.id, {}))
            outputs[name] = entry
        rows.append(
            {
                "id": item.id,
                "name": item.name,
                "description": item.desc,
                "recipe": asdict(RECIPES[item.id]),
                "domain": item.domain,
                "domainName": DOMAIN_NAMES[item.domain],
                "outputs": outputs,
                "parameters": [asdict(PARAMS[key]) for key in effective_keys(item)],
            }
        )
    migration = {
        "recipes": len(RECIPES),
        "specialized": len(ITEMS) - len(RECIPES),
        "domains": {
            domain: {
                "recipes": sum(item.id in RECIPES for item in ITEMS if item.domain == domain),
                "items": sum(item.domain == domain for item in ITEMS),
            }
            for domain in dict.fromkeys(item.domain for item in ITEMS)
        },
    }
    return {
        "items": rows,
        "metrics": [asdict(metric) for metric in METRICS.values()],
        "migration": migration,
        "capabilities": capabilities(),
        "counts": {"items": len(rows), "outputs": sum(len(row["outputs"]) for row in rows)},
    }
