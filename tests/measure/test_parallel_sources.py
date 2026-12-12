"""Spawn DAG heads preserve complete reports and survive worker loss/cancel."""
import multiprocessing
import os

import pytest

from app.api.analysis import _corpus_session
from tests.fixture_messages import fixture_capture
from app.measure.parallel_sources import prebuild
from app.measure.artifacts import close_readers
from tests._helpers import write_export, leaderboard_fixture


def _session(tmp_path):
    tmp_path.mkdir(parents=True, exist_ok=True)
    path = write_export(tmp_path, leaderboard_fixture())
    export = fixture_capture(tmp_path/'napcat', path, 'dag-parity')
    return _corpus_session(tmp_path/'napcat', export.meta.raw['dataset'], {})


def _build(session, monkeypatch, *, should_stop=None, changes=None, wanted=None, progress=None):
    from app.declare.params import effective_values
    from app.declare.sources import effective_keys
    from app.measure import parallel_sources
    monkeypatch.setattr(parallel_sources, 'counting_workers', lambda: 2)
    wanted = wanted or ('rec.sameSecond', 'rec.longest', 'rec.topText', 'topic.cooccur')
    params = {key: effective_values(effective_keys(session.engine.catalog[key]),
        None, (changes or {}).get(key)) for key in wanted}
    prebuild(session.preprocessing, session.engine.catalog, wanted, params,
             session._calculation_input(), session.roster(), should_stop=should_stop, progress=progress)
    return wanted


def test_spawn_sources_and_early_metrics_equal_serial_after_restart(tmp_path, monkeypatch):
    from app.infra import analysis_execution
    from app.measure import parallel_sources

    expected_session = _session(tmp_path/'before')
    actual_session = _session(tmp_path/'after')
    changes = {'topic.cooccur': {'threshold.topic.cooccur_top': 5}}
    wanted = ('rec.sameSecond', 'rec.longest', 'rec.topText', 'topic.cooccur')
    expected = expected_session.run('before', item_ids=wanted, changes=changes)
    # Exercise the real prescreen -> scheduler -> engine handoff with a tiny corpus.
    monkeypatch.setattr(analysis_execution, 'counting_workers', lambda: 2)
    monkeypatch.setattr(parallel_sources, 'counting_workers', lambda: 2)
    actual_session.preprocessing.graph.prebuild = actual_session._prebuild
    def unexpected_rebuild(*args):
        raise AssertionError('Prebuilt item not found under its run signature')
    monkeypatch.setattr(actual_session.engine, 'compute_item', unexpected_rebuild)
    actual = actual_session.run('after', item_ids=wanted, changes=changes)
    assert all(row['status'] == 'ok' for row in actual['results'].values()), actual_session.engine.errors
    assert actual['params'] == expected['params']
    assert actual['measures'] == expected['measures']
    assert not list(actual_session.preprocessing.artifacts.root.glob('*.dag.tmp'))
    reopened = _corpus_session(tmp_path/'after'/'napcat', actual_session.export.meta.raw['dataset'], {})
    again = reopened.run('again', item_ids=wanted, changes=changes)
    assert again['results'] == actual['results']
    assert again['measures'] == expected['measures']
    close_readers()


def test_cancelled_dag_joins_children_and_removes_bootstrap(tmp_path, monkeypatch):
    session = _session(tmp_path)
    before = {child.pid for child in multiprocessing.active_children()}
    with pytest.raises(InterruptedError):
        _build(session, monkeypatch, should_stop=lambda:
               any(child.pid not in before for child in multiprocessing.active_children()))
    assert {child.pid for child in multiprocessing.active_children()} <= before
    assert not list(session.preprocessing.artifacts.root.glob('*.dag.tmp'))
    close_readers()


def test_complete_parallel_item_heads_match_all_serial_outputs(tmp_path, monkeypatch):
    expected_session = _session(tmp_path/'before')
    actual_session = _session(tmp_path/'after')
    changes = {'word.cloud': {'analyze.collapse_repeats': True},
               'topic.cooccur': {'threshold.topic.cooccur_top': 5}}
    expected = expected_session.run('before', changes=changes)
    states = []
    active_steps = set()
    measurements = []
    class Progress:
        def preparing(self, completed, total, steps, measurement):
            states.append((completed, total))
            active_steps.update(steps)
            if measurement:
                measurements.append(measurement)
    _build(actual_session, monkeypatch, changes=changes, wanted=tuple(actual_session.engine.catalog),
           progress=Progress())
    assert states and len({total for completed, total in states}) == 1
    assert states == sorted(states)
    assert states[-1][0] == states[-1][1]
    assert '消息分词' in active_steps
    assert any(row['stepLabel'] == '消息分词' and row['totalUnits'] > 0 for row in measurements)
    def forbidden(*args, **kwargs):
        raise AssertionError('Sealed recipe output was recomputed')
    actual_session.engine.computations = {key: forbidden for key in actual_session.engine.catalog}
    actual = actual_session.run('after', changes=changes)
    assert not actual_session.engine.errors
    def output_contracts(report):
        return {key: {name: value for name, value in row.items() if name != 'signature'}
                for key, row in report['results'].items()}
    assert output_contracts(actual) == output_contracts(expected)
    assert actual['params'] == expected['params']
    assert actual['measures'] == expected['measures']
    close_readers()


def _crash_worker(*args):
    os._exit(9)


def test_abrupt_child_exit_fails_and_reaps_entire_pool(tmp_path, monkeypatch):
    from app.measure import parallel_sources
    session = _session(tmp_path)
    before = {child.pid for child in multiprocessing.active_children()}
    monkeypatch.setattr(parallel_sources, '_worker', _crash_worker)
    with pytest.raises(RuntimeError, match='Parallel analysis'):
        _build(session, monkeypatch)
    assert {child.pid for child in multiprocessing.active_children()} <= before
    assert not list(session.preprocessing.artifacts.root.glob('*.dag.tmp'))
    close_readers()


def test_branch_failure_diagnostics_record_locations_without_user_text():
    import json
    from app.measure.parallel_sources import _failure_details
    private_text = 'private chat and exception argument must not be logged'
    try:
        raise RuntimeError(private_text)
    except RuntimeError as error:
        event = _failure_details(error)
    assert event['event'] == 'branchFailure'
    assert event['errorType'] == 'RuntimeError'
    assert event['stack'][-1]['file'] == 'tests/measure/test_parallel_sources.py'
    assert event['stack'][-1]['function'] == 'test_branch_failure_diagnostics_record_locations_without_user_text'
    assert isinstance(event['stack'][-1]['line'], int)
    assert private_text not in json.dumps(event)
