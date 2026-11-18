"""Execution preferences never change report inputs or escape worker scope."""
import pytest

from app.infra import analysis_execution as execution


@pytest.mark.parametrize('workers', (1, 2, 4, 8))
def test_supported_execution_settings(workers):
    assert execution.normalize_execution({'maxWorkers': workers}) == {'maxWorkers': workers, 'maxMemoryGiB': 3}


@pytest.mark.parametrize('value', ([], 2, {'maxWorkers': True}, {'maxWorkers': 3},
                                  {'maxWorkers': 16}, {'unknown': 1}, {'maxMemoryGiB': True},
                                  {'maxMemoryGiB': 2}, {'maxMemoryGiB': 8}, {'maxMemoryGiB': 4.0}))
def test_invalid_execution_settings_are_rejected(value):
    with pytest.raises(ValueError): execution.normalize_execution(value)


def test_parallel_requires_supervised_worker_and_scopes_restore(monkeypatch):
    monkeypatch.setattr(execution.os, 'name', 'nt')
    monkeypatch.setattr(execution.os, 'cpu_count', lambda: 16)
    assert execution.counting_workers() == 1
    with execution.execution_scope({'maxWorkers': 4}):
        assert execution.counting_workers() == 1
    with execution.execution_scope({'maxWorkers': 4}, supervised=True):
        assert execution.counting_workers() == 4
        with execution.execution_scope({'maxWorkers': 2}, supervised=True):
            assert execution.counting_workers() == 2
        assert execution.counting_workers() == 4
    assert execution.counting_workers() == 1


def test_parallel_caps_cpu_and_has_safe_non_windows_fallback(monkeypatch):
    with execution.execution_scope({'maxWorkers': 4}, supervised=True):
        monkeypatch.setattr(execution.os, 'name', 'nt')
        monkeypatch.setattr(execution.os, 'cpu_count', lambda: 1)
        assert execution.counting_workers() == 1
        monkeypatch.setattr(execution.os, 'cpu_count', lambda: None)
        assert execution.counting_workers() == 1
        monkeypatch.setattr(execution.os, 'name', 'posix')
        assert execution.counting_workers() == 1


@pytest.mark.parametrize('memory_gib', (3, 4, 6))
def test_memory_budget_is_validated_and_scoped_independently_from_facts(memory_gib):
    settings = {'maxWorkers': 8, 'maxMemoryGiB': memory_gib}
    assert execution.normalize_execution(settings) == settings
    assert execution.memory_limit_bytes(settings) == memory_gib * 1024**3
    with execution.execution_scope(settings, supervised=True):
        assert execution.memory_budget_bytes() == memory_gib * 1024**3
        with execution.execution_scope({'maxWorkers': 1}, supervised=True):
            assert execution.memory_budget_bytes() == 3 * 1024**3
        assert execution.memory_budget_bytes() == memory_gib * 1024**3
    assert execution.memory_budget_bytes() == 3 * 1024**3
