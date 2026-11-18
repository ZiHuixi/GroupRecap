"""Live commit, reserved growth and missing telemetry govern DAG admission."""
from app.measure.parallel_sources import _admit_task, _task_peak, _MIB


def plan():
    tasks = {name: {'task': ('source', name, {}, {}, None)}
             for name in ('word_freq', 'language_facts', 'memes', 'messages')}
    children = [{'key': 'word_freq'}, {'key': None}, {'key': None}]
    return tasks, children


def test_admission_reserves_running_peak_and_chooses_a_smaller_ready_branch():
    tasks, children = plan()
    commits = [200*_MIB, 80*_MIB, 80*_MIB]
    selected = _admit_task(['language_facts', 'messages'], children[1], children,
        tasks, commits, 100*_MIB, budget=1400*_MIB)
    assert selected == 'messages'
    children[1]['key'] = selected
    # Reserving this first dispatch must prevent a second dispatch from
    # spending the same free memory, even before its OS commit rises.
    assert _admit_task(['language_facts'], children[2], children,
        tasks, commits, 100*_MIB, budget=1400*_MIB) is None


def test_idle_retained_memory_counts_even_when_it_exceeds_the_task_estimate():
    tasks, children = plan()
    commits = [1200*_MIB, 600*_MIB, 600*_MIB]
    assert _admit_task(['memes'], children[1], children, tasks,
        commits, 100*_MIB, budget=2500*_MIB) is None


def test_idle_pool_progresses_one_task_without_telemetry_or_a_fitting_estimate():
    tasks, children = plan()
    children[0]['key'] = None
    ready = ['word_freq', 'messages']
    assert _admit_task(ready, children[0], children, tasks,
        [None, 80*_MIB, 80*_MIB], None) == 'word_freq'
    children[0]['key'] = 'word_freq'
    assert _admit_task(ready[1:], children[1], children, tasks,
        [None, 80*_MIB, 80*_MIB], None) is None
    children[0]['key'] = None
    assert _admit_task(ready, children[0], children, tasks,
        [80*_MIB]*3, 100*_MIB, budget=300*_MIB) == 'word_freq'


def test_metric_estimate_uses_shared_metric_and_item_estimates_are_small():
    assert _task_peak(('metric', 'topic.cooccur')) == 420*_MIB
    assert _task_peak(('item', 'topic.cooccur')) == 96*_MIB


def test_large_waiting_critical_branch_is_not_starved_by_later_large_sources():
    tasks, children = plan()
    children[0]['key'] = 'language_facts'
    ready = ['word_freq', 'memes', 'messages']
    assert _admit_task(ready, children[1], children, tasks,
        [100*_MIB]*3, 100*_MIB, budget=1400*_MIB) == 'messages'


def test_admission_uses_the_current_task_budget_instead_of_import_time_default():
    from app.infra.analysis_execution import execution_scope
    tasks, children = plan()
    children[0]['key'] = 'memes'
    commits = [1600*_MIB, 600*_MIB, 600*_MIB]
    with execution_scope({'maxWorkers': 8, 'maxMemoryGiB': 3}, supervised=True):
        assert _admit_task(['word_freq'], children[1], children, tasks,
                           commits, 200*_MIB) is None
    with execution_scope({'maxWorkers': 8, 'maxMemoryGiB': 4}, supervised=True):
        assert _admit_task(['word_freq'], children[1], children, tasks,
                           commits, 200*_MIB) == 'word_freq'
