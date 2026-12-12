import json
import os
import time

import pytest

from app.infra.performance import CURRENT, Recorder, recording, span, timed


def events(path):
    return [json.loads(line) for line in path.read_text().splitlines()]


def test_corpus_benchmark_requires_complete_capability_aware_results():
    from app.declare.registry import ITEMS_BY_ID
    from tools.benchmark_corpus_api import validate_results
    from tools.theme import load_analysis

    sample = load_analysis()
    report = validate_results(sample)
    assert report['items'] == len(ITEMS_BY_ID)
    assert report['completedItems'] + len(report['unsupportedItems']) == report['items']
    rows = dict(sample['results'])
    skipped = report['unsupportedItems'][0]
    enabled = next(key for key, row in rows.items() if row['status'] == 'ok')
    for key, replacement in ((enabled, {'status': 'failed'}),
                             (enabled, rows[skipped]),
                             (skipped, {'status': 'skipped', 'reasonCode': 'disabled_by_parameter'})):
        with pytest.raises(ValueError, match=key):
            validate_results({**sample, 'results': {**rows, key: replacement}})
    del rows[enabled]
    with pytest.raises(ValueError, match='missing'):
        validate_results({**sample, 'results': rows})


def test_nested_timings_are_exclusive_and_do_not_capture_arguments_or_errors(tmp_path):
    path = tmp_path/'timings.jsonl'
    secret = 'private input and exception content'
    @timed('test', 'function')
    def fail(value):
        raise ValueError(value)
    with recording(path):
        with span('test', 'outer') as metadata:
            metadata['cache'] = 'build'
            with pytest.raises(ValueError, match=secret):
                fail(secret)
    rows = events(path)
    assert rows[0]['event'] == 'start' and rows[-1]['event'] == 'stop'
    ends = {row['name']: row for row in rows if row['event'] == 'end'}
    assert ends['function']['status'] == 'error'
    assert ends['outer']['attributes'] == {'cache': 'build'}
    assert ends['outer']['seconds'] >= ends['function']['seconds']
    assert ends['outer']['selfSeconds'] == pytest.approx(ends['outer']['seconds']-ends['function']['seconds'])
    assert secret not in path.read_text()
    assert CURRENT.get() is None


def test_recording_failure_and_disabled_context_do_not_change_computation(tmp_path):
    parent = tmp_path/'file'
    parent.write_text('existing')
    @timed('test', 'result')
    def result():
        return 42
    assert result() == 42
    with recording(parent/'unwritable.jsonl'):
        assert result() == 42
    assert CURRENT.get() is None and parent.read_text() == 'existing'


def test_record_count_is_bounded(tmp_path):
    path = tmp_path/'bounded.jsonl'
    recorder = Recorder(path, limit=3)
    for _ in range(100):
        recorder.write(dict(event='test'))
    assert [row['event'] for row in events(path)] == ['test', 'test', 'test', 'truncated']


def test_incremental_reader_handles_live_partial_lines_and_new_attempt(tmp_path):
    from tools.analysis_performance import Timings
    path = tmp_path/'live.jsonl'
    reader = Timings()
    reader.read(path)
    assert not reader.summary()['timings']
    with recording(path) as recorder:
        with span('source', 'messages') as metadata:
            metadata['cache'] = 'build'
            reader.read(path)
            assert reader.summary()['active'][-1]['name'] == 'messages'
        recorder.write(dict(event='outcome', status='done'))
    data = path.read_bytes()
    path.write_bytes(data[:-1])
    reader.read(path)
    assert not reader.stopped
    with path.open('ab') as output:
        output.write(b'\n')
    reader.read(path)
    assert reader.stopped and reader.outcome == 'done' and not reader.active
    group = next(row for row in reader.summary()['timings'] if row['kind'] == 'source')
    assert group['calls'] == 1 and group['cache'] == 'build'
    with recording(path):
        pass
    reader.read(path)
    assert reader.stopped and reader.outcome is None
    assert len(reader.summary()['timings']) == 1


def test_roster_records_each_call_once(tmp_path):
    from app.ingest.identity import build_identity_index
    from tests.fixture_messages import load_export
    from app.measure.analysis import AnalysisSession
    from tests._helpers import msg, user, text_element, write_export
    export = load_export(str(write_export(tmp_path, [msg(msg_id='1', seq=1,
        ts=1793080800000, sender=user('10001', '合成成员'), elements=[text_element('你好')])])))
    session = AnalysisSession(export, build_identity_index(export.messages), 'timing-roster')
    path = tmp_path/'roster.jsonl'
    with recording(path):
        assert len(session.roster()) == 1
    calls = [row for row in events(path) if row['event']=='end' and row['name']=='roster']
    assert len(calls) == 1


@pytest.mark.skipif(os.name != 'nt', reason='Windows process diagnostic handle')
def test_live_monitor_ignores_a_pid_reused_after_the_log_started():
    from tools.analysis_performance import live_process
    value = live_process(os.getpid(), time.time())
    assert value['processAlive'] is True and value['liveCpuSeconds'] >= 0
    assert live_process(os.getpid(), 0)['processAlive'] is False


def test_dead_worker_does_not_accumulate_fictitious_runtime(monkeypatch):
    from tools.analysis_performance import Timings
    monkeypatch.setattr('tools.analysis_performance.live_process', lambda *args: {'processAlive': False})
    timings = Timings()
    timings.started, timings.elapsed, timings.pid = time.time()-3600, 42, 123
    assert timings.summary()['elapsed'] == 42


@pytest.mark.skipif(os.name != 'nt', reason='Windows process and Job accounting')
def test_job_memory_is_only_queried_inside_supervised_scope(monkeypatch):
    from app.infra import performance, analysis_job
    from app.infra.analysis_execution import execution_scope
    calls = []
    def usage():
        calls.append(True)
        return dict(peakCommitBytes=123, cpuSeconds=5., activeProcesses=3,
                    totalProcesses=4, memoryLimitBytes=456)
    monkeypatch.setattr(analysis_job, 'current_job_usage', usage)
    assert 'treePeakCommitBytes' not in performance.memory()
    assert not calls
    with execution_scope({'maxWorkers': 2}, supervised=True):
        result = performance.memory()
        assert result['treePeakCommitBytes'] == 123
        assert result['treeCpuSeconds'] == 5.
        assert result['treeMemoryLimitBytes'] == 456
        assert result['treeActiveProcesses'] == 3
    assert calls == [True]


def test_resource_sampling_is_bounded_and_retains_exited_child_cpu(tmp_path, monkeypatch):
    from app.infra import performance
    from tools.analysis_performance import Timings
    path = tmp_path/'resources.jsonl'
    monkeypatch.setattr(performance, 'memory', lambda: dict(
        treePeakCommitBytes=1000, treeCpuSeconds=80., rootCpuSeconds=50.))
    with recording(path):
        for _ in range(100): performance.sample_resources()
    assert len([row for row in events(path) if row['event']=='resources']) == 1
    monkeypatch.setattr('tools.analysis_performance.live_process',
        lambda *_args: dict(processAlive=True, liveCpuSeconds=60.))
    reader = Timings()
    reader.read(path)
    # A stopped log never invents further worker CPU or runtime.
    assert reader.summary()['treeCpuSeconds'] == 80.
    reader.stopped = False
    assert reader.summary()['treeCpuSeconds'] == 90.
