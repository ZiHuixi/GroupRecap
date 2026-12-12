"""The offline reader must preserve facts and rank beyond the displayed top list."""
from copy import deepcopy
import json
from pathlib import Path

import pytest

from app.declare.analysis import validate_analysis
from app.declare.registry import ITEMS_BY_ID, PERSON_OUTPUTS
from app.declare.privacy import schema_for
from app.infra.report_versions import analysis_versions, snapshot_status
from app.ingest.analysis_privacy import apply_analysis_privacy
from app.ingest.privacy import PrivacyPolicy
from app.view.blocks import blocks
from app.view.reader import reader
from app.view.personal import personal


def sample():
    return json.loads((Path(__file__).resolve().parents[2] / 'templates/_toolkit/dataset/analysis.json').read_text(encoding='utf8'))


def test_sparse_hour_details_match_revision_three_in_all_views():
    current = sample()
    old = deepcopy(current)
    old['results']['time.hour']['outputRevisions']['personal'] = 3
    with pytest.raises(ValueError):
        validate_analysis(old)
    empty = dict(images=0, expressions=0, people=0, members=[], types=[])
    rows = old['measures']['time.hour']['personal']['rows']
    for row in rows.values():
        if 'x' not in row:
            continue
        extra = row['x']
        active = extra.pop('hoursByIndex')
        assert set(active) == {str(i) for i, count in enumerate(extra['bins']) if count}
        extra['hours'] = [active.get(str(i), deepcopy(empty)) for i in range(24)]
    validate_analysis(old)
    assert snapshot_status(analysis_versions(old)) == 'compatible'
    projected = reader(current)['outputs']['time.hour::personal']['rows']
    assert projected == reader(old)['outputs']['time.hour::personal']['rows']
    assert blocks(current, items=['time.hour'], output='personal') == blocks(old, items=['time.hour'], output='personal')
    pid = next(pid for pid, row in projected.items() if row.get('hours', []).count(empty) >= 2)
    hours = projected[pid]['hours']
    assert personal(current, pid)['cells']['time.hour']['personal']['x']['hours'] == hours
    missing = [hour for hour in hours if hour == empty]
    missing[0]['members'].append(pid)
    assert missing[1] == empty
    rows[pid]['x']['hours'].pop()
    with pytest.raises(ValueError):
        validate_analysis(old)


def test_reader_matches_personal_values_and_full_population_ranks_without_mutation():
    analysis = sample()
    before = deepcopy(analysis)
    outputs = reader(analysis)['outputs']
    assert len(outputs) == len(PERSON_OUTPUTS)
    for member in analysis['roster']:
        view = personal(analysis, member['pid'])
        for source, spec in outputs.items():
            if spec['status'] != 'ok':
                continue
            row = spec['rows'][member['pid']]
            raw = view['cells'][spec['itemId']][spec['outputId']]
            assert row.get('value') == raw.get('v', raw.get('x', {}).get('value'))
            assert row.get('state') == raw.get('state')
            ranking = view['rankings'].get(spec['itemId'], {}).get(spec['outputId'], {})
            assert row.get('rank') == ranking.get('rank')
    assert analysis == before


def test_reader_includes_unlisted_members_ties_zero_and_explicit_states():
    analysis = {'roster': [{'pid': str(i), 'name': str(i)} for i in range(75)],
                'results': {'msg.count': {'status': 'ok'}},
                'measures': {'msg.count': {'main': {'rows': {str(i): {'v': 100-i} for i in range(75)}}}}}
    rows = analysis['measures']['msg.count']['main']['rows']
    rows['1'] = {'v': 100}
    rows['73'] = {'v': 0}
    rows['74'] = {'state': 'insufficient', 'n': 1, 'minN': 2}
    result = reader(analysis)['outputs']
    projected = result['msg.count::main']['rows']
    assert projected['0']['rank'] == projected['1']['rank'] == 1
    assert projected['2']['rank'] == 3
    assert projected['72']['rank'] == 73
    assert projected['73']['value'] == 0 and projected['73']['rank'] == 74
    assert projected['73']['of'] == 74
    assert projected['74']['state'] == 'insufficient' and 'rank' not in projected['74']
    assert result['msg.chars::main']['status'] == 'not_computed'
    analysis['results']['msg.count']['outputStates'] = {'main': {'status': 'not_applicable'}}
    assert reader(analysis)['outputs']['msg.count::main']['rows'] == {}


def test_reader_uses_only_published_identities_and_extras():
    analysis = sample()
    schemas = {(item.id, key): schema_for(item.id, output)
               for item in ITEMS_BY_ID.values() for key, output in item.outputs.items()}
    published = apply_analysis_privacy(analysis, PrivacyPolicy.from_mode('public'), schemas)
    result = reader(published)
    pids = {row['pid'] for row in published['roster']}
    assert all(set(spec['rows']) <= pids for spec in result['outputs'].values())
    blob = json.dumps(result, ensure_ascii=False)
    assert all(member['pid'] not in blob for member in analysis['roster'])


def test_preview_reader_only_projects_requested_member_but_keeps_population_ranks():
    analysis=sample()
    pid=analysis['roster'][-1]['pid']
    complete=reader(analysis)['outputs']
    preview=reader(analysis,member=pid)['outputs']
    for source,spec in preview.items():
        assert spec['rows']==({pid:complete[source]['rows'][pid]} if pid in complete[source]['rows'] else {})
    assert all(not spec['rows'] for spec in reader(analysis,member='')['outputs'].values())
