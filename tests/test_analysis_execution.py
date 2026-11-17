"""Execution preferences never change report inputs or escape worker scope."""
import pytest

from app.infra import analysis_execution as execution


@pytest.mark.parametrize('workers', (1, 2, 4, 8))
def test_supported_execution_settings(workers):
    assert execution.normalize_execution({'maxWorkers': workers}) == {'maxWorkers': workers}


@pytest.mark.parametrize('value', ([], 2, {'maxWorkers': True}, {'maxWorkers': 3},
                                  {'maxWorkers': 16}, {'unknown': 1}))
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
