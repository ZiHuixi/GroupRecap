"""Build exact source, metric and recipe branches inside the supervised job.

Only descriptors and completion signals cross process boundaries. Message rows
and sealed artifacts remain on disk. Each worker owns its graph, SQLite handles,
signature namespace and caches; no mutable builder is shared across threads.
"""
from __future__ import annotations

from contextlib import nullcontext
import gc
import multiprocessing
from pathlib import Path
import tempfile
import time

from ..declare.analysis import fingerprint
from ..declare.metrics import METRICS
from ..declare.recipes import RECIPES
from ..declare.registry import ITEMS_BY_ID
from ..declare.sources import source_order, SOURCES
from ..infra.analysis_execution import counting_workers, execution_scope
from ..infra.diagnostics import error_evidence
from ..infra.performance import CURRENT, recording, span
from ..infra.analysis_execution import memory_budget_bytes
from .artifacts import CURRENT_BUILD, ArtifactPickler, ArtifactUnpickler, close_readers
from .engine import Context, Engine, ItemSignatures
from .progress import DETAIL, partial_work


# Scheduling and progress use the same relative work estimates. All branches
# still run with their exact semantic keys.
_COST = {'memes': 125, 'short_memes': 130, 'word_freq': 75,
         'baseline_tokens': 31, 'language_facts': 90, 'message_facts': 84,
         'relation_facts': 65, 'member_facts': 50, 'temporal': 70, 'meme_facts': 21, 'word_pairs': 32,
         'language.cooccurrence': 79, 'message.records': 30,
         'message.contentRepetition': 7, 'language.preferences': 8,
         'word.cloud': 10}

_SOURCE_LABELS = {
    'numeric_facts': '数字表达统计', 'short_meme_facts': '短表达汇总',
    'meme_facts': '群内表达汇总', 'culture_messages': '筛选群内表达',
    'member_facts': '群成员统计', 'report_facts': '汇总报告基础数据',
    'report_quality': '检查统计覆盖范围', 'event_facts': '群聊事件统计',
    'language_facts': '词语使用统计', 'relation_facts': '互动关系统计',
    'message_facts': '消息量统计', 'emote_facts': '表情统计',
    'bot_population': '机器人消息统计', 'temporal': '活跃时段统计',
    'message_gaps': '发言间隔统计', 'resource_facts': '图片和附件统计',
    'known_words': '加载常用词库', 'memes': '识别群内长表达',
    'messages': '筛选聊天记录', 'numerics': '识别数字表达',
    'repeats': '识别重复发言', 'repeat_facts': '重复发言统计',
    'short_memes': '识别群内短表达', 'texts': '整理消息文本',
    'tokens': '校正分词结果', 'word_freq': '统计高频词', 'word_pairs': '识别常见词语组合',
    'clean_corpus': '清洗消息文本', 'baseline_segmenter': '准备分词词典',
    'baseline_tokens': '消息分词',
}


def _step_label(task):
    kind, name = task[:2]
    if kind == 'source':
        return _SOURCE_LABELS.get(name, '准备统计数据')
    if kind == 'activity':
        return '生成群聊活跃度数据'
    return ITEMS_BY_ID[name].name

# Admission estimates are scheduling hints, not allocations or a replacement
# for the Windows Job's hard whole-tree limit. Include retained worker memory
# in every decision; starting eight large sources together can exceed that cap.
_MIB = 1024**2
# The observed cold peaks include the worker baseline. Language retains
# person/word/day counters, while the message and vocabulary builders spill
# their largest intermediates to disk. Keep headroom above the measured peaks.
_PEAK = {'word_freq': 576, 'word_pairs': 850, 'short_memes': 600,
         'language_facts': 800, 'message_facts': 192, 'memes': 340,
         'language.cooccurrence': 420}


def _task_peak(task):
    kind, name = task[:2]
    if kind == 'metric':
        name = RECIPES[name].metric
    return _PEAK.get(name, 160 if kind == 'source' else 96) * _MIB


def _admit_task(ready, child, children, tasks, commits, root_commit, *, budget=None):
    """Choose a ready task whose projected live process tree fits the budget."""
    if budget is None:
        budget = memory_budget_bytes()
    active = any(row['key'] for row in children)
    # If an OS query fails, serialize until it recovers. Do not silently infer
    # that a process with unknown usage consumes no memory.
    if root_commit is None or any(value is None for value in commits):
        return ready[0] if ready and not active else None
    used = root_commit + 128 * _MIB
    for row, commit in zip(children, commits):
        used += max(commit, _task_peak(tasks[row['key']]['task'])) if row['key'] else commit
    blocked_large = False
    for key in ready:
        peak = _task_peak(tasks[key]['task'])
        if blocked_large and peak > 256 * _MIB:
            continue
        index = children.index(child)
        growth = max(0, peak - commits[index])
        if used + growth <= budget:
            return key
        # Keep capacity available for the longest waiting branch. Otherwise a
        # stream of smaller, but still large, sources can postpone a critical
        # vocabulary→cooccurrence chain until every other source finishes.
        blocked_large |= peak > 256 * _MIB
    # One source must be able to make progress even on an unusually large
    # input. Its actual allocations remain guarded by the hard Job budget.
    return ready[0] if ready and not active else None


def _build_task(preprocessing, engine, task, roster):
    """Release branch-local sources and outputs before the next admission."""
    graph = preprocessing.graph
    kind, name, params, signatures, output_key = task
    if kind == 'source':
        graph.materialize((name,), params, signatures)
    elif kind == 'activity':
        token = CURRENT_BUILD.set((graph.artifacts, output_key))
        try:
            summary = preprocessing.activity(preprocessing.messages({}, {}))
            graph.artifacts.save(output_key, summary)
        finally:
            CURRENT_BUILD.reset(token)
    elif kind == 'metric':
        values = graph.materialize(ITEMS_BY_ID[name].sources, params, signatures)
        context = preprocessing.context(Context(name, params, values, signatures))
        from .recipes import resolve_arguments
        recipe = RECIPES[name]
        preprocessing.metrics.evaluate(context, recipe.metric, resolve_arguments(recipe, context))
    else:
        values = graph.materialize(ITEMS_BY_ID[name].sources, params, signatures)
        result = engine.compute_item(name, params, values, signatures, roster)
        graph.artifacts.save(output_key, result)


def _failure_details(error):
    """Record code locations only: exception messages and locals can contain chat."""
    root = Path(__file__).resolve().parents[2]
    frames, trace = [], error.__traceback__
    while trace is not None and len(frames) < 64:
        code = trace.tb_frame.f_code
        path = Path(code.co_filename)
        try:
            filename = path.resolve().relative_to(root).as_posix()
        except ValueError:
            filename = path.name
        frames.append(dict(file=filename, function=code.co_name, line=trace.tb_lineno))
        trace = trace.tb_next
    return dict(event='branchFailure', errorType=type(error).__name__, stack=frames)


def _worker(bootstrap, connection, cancel, log, memory_gib=3):
    """One persistent spawn child; the parent's Windows job contains its life."""
    from .preprocess import Preprocessing
    path = Path(bootstrap)
    with path.open('rb') as file:
        export, identity, resources, settings, prepared, roster = ArtifactUnpickler(file, path.parent).load()
    preprocessing = Preprocessing(export, identity, resources=resources,
                                  input_settings=settings, prepared=prepared)
    graph = preprocessing.graph
    graph.should_stop = cancel.is_set
    graph.artifacts.should_stop = cancel.is_set
    graph.cache_budget = 32 * 1024 * 1024
    preprocessing.metrics.budget = 24 * 1024 * 1024
    from .runtime import computations
    engine = Engine(graph, computations(preprocessing.context))
    # The shared process budget is spent on independent DAG branches. A metric
    # here counts locally rather than creating another nested process pool.
    with execution_scope({'maxWorkers': 1, 'maxMemoryGiB': memory_gib}, supervised=True), (
            recording(log) if log else nullcontext()):
        last_detail_at, was_measured = 0., False

        def report_detail(message, measurement):
            nonlocal last_detail_at, was_measured
            now = time.monotonic()
            measured = bool(measurement)
            if measured or was_measured or now - last_detail_at >= 1:
                last_detail_at = now
                was_measured = measured
                connection.send((message.replace('长梗：', '群内长表达：', 1), measurement or {}))

        try:
            while not cancel.is_set():
                task = connection.recv()
                if task is None:
                    break
                last_detail_at, was_measured = 0., False
                token = DETAIL.set(report_detail)
                try:
                    _build_task(preprocessing, engine, task, roster)
                    # Cycles in a completed branch should not reserve memory
                    # while another independent branch is admitted.
                    gc.collect()
                    connection.send(True)
                except BaseException as error:
                    recorder = CURRENT.get()
                    if recorder:
                        try:
                            recorder.write(_failure_details(error))
                        except MemoryError:
                            pass
                    from ..infra.diagnostics import allocation_failed, error_evidence
                    if allocation_failed(error):
                        connection.send('memory_allocation')
                    else:
                        connection.send(('error', error_evidence(error)))
                    break
                finally:
                    DETAIL.reset(token)
        except (EOFError, BrokenPipeError):
            pass
        finally:
            close_readers()
            connection.close()


def _source_tasks(graph, catalog, wanted, parameters, calculation_input):
    tasks = {}
    metrics = []
    for item_id in wanted:
        item, params = catalog[item_id], parameters[item_id]
        signatures = graph.signatures(item.sources, params, calculation_input)
        for name in source_order(item.sources):
            signature = signatures[name]
            tasks.setdefault(signature, {
                'task': ('source', name, params, signatures, None),
                'parents': frozenset(signatures[parent] for parent in SOURCES[name].sources),
                'cost': _COST.get(name, 5)})
        recipe = RECIPES.get(item_id)
        if recipe:
            metrics.append((item_id, params, signatures,
                            frozenset(signatures[name] for name in item.sources)))
    names = {node['task'][1] for node in tasks.values()}
    if {'memes', 'short_memes', 'language_facts'} <= names:
        # Keep the initial corpus read lane free for the shared text stream.
        # With more workers the message aggregate can overlap segmentation.
        # In a two-process pool, let the short and language branches get ready first.
        barrier = 'clean_corpus' if counting_workers() >= 4 else 'baseline_tokens'
        baselines = frozenset(key for key, node in tasks.items() if node['task'][1] == barrier)
        for node in tasks.values():
            if node['task'][1] == 'message_facts':
                node['parents'] |= baselines
    return tasks, metrics


def _ranks(tasks, metric_plans):
    children = {key: [] for key in tasks}
    for key, node in tasks.items():
        for parent in node['parents']:
            children[parent].append(key)
    ranks = {}
    tails = {}
    for item_id, params, signatures, parents in metric_plans:
        cost = _COST.get(RECIPES[item_id].metric, 3) + _COST.get(item_id, 1)
        for parent in parents:
            tails[parent] = max(tails.get(parent, 0), cost)
    def visit(key):
        if key not in ranks:
            ranks[key] = tasks[key]['cost'] + max(tails.get(key, 0),
                max((visit(child) for child in children[key]), default=0))
        return ranks[key]
    for key in tasks:
        visit(key)
    return ranks


def prebuild(preprocessing, catalog, wanted, parameters, calculation_input, roster, *, should_stop=None,
             progress=None, item_signatures=None):
    graph, store = preprocessing.graph, preprocessing.artifacts
    tasks, metric_plans = _source_tasks(graph, catalog, wanted, parameters, calculation_input)
    if not tasks:
        return
    activity_key = None
    if metric_plans:
        activity_key = fingerprint(['activity-summary-v1', calculation_input])
        tasks[activity_key] = {'task': ('activity', 'activity', {}, {}, activity_key),
                               'parents': frozenset(), 'cost': 105}
        metric_plans = [(item, params, signatures, parents | {activity_key})
                        for item, params, signatures, parents in metric_plans]
    # Attribute each recipe's share when its metric key becomes known. The
    # total weight is fixed even if several recipes resolve to the same key.
    progress_weights = {key: task['cost'] for key, task in tasks.items()}
    total_work = sum(progress_weights.values()) + sum(
        _COST.get(RECIPES[item_id].metric, 3) + _COST.get(item_id, 1) for item_id, *_ in metric_plans)
    done = set()
    for key in tasks:
        if should_stop and should_stop():
            raise InterruptedError('Analysis cancelled')
        if key in graph.cache or store.load(key) is not None:
            done.add(key)
    if len(done) == len(tasks) and not metric_plans:
        return
    ranks = _ranks(tasks, metric_plans)
    bundle = preprocessing.messages({}, {})
    preprocessing._activity_signature = activity_key
    prepared = {'scoped': preprocessing.scoped, 'messages': bundle,
                'member_scope': preprocessing.member_scope(), 'activity_signature': activity_key}
    context = multiprocessing.get_context('spawn')
    cancel = context.Event()
    children, pending = [], set(tasks) - done
    metric_keys = set()
    item_keys = set()
    recorder = CURRENT.get()
    if item_signatures is None:
        item_signatures = ItemSignatures(catalog, parameters, calculation_input, roster,
                                         preprocessing.provider.capabilities_for(preprocessing.export))

    def resolve_ready_metrics():
        # Resolve actual arguments before deduplication, so two recipes sharing
        # a metric write one and only one immutable namespace.
        for plan in tuple(metric_plans):
            item_id, params, signatures, parents = plan
            if not parents <= done:
                continue
            metric_plans.remove(plan)
            values = graph.materialize(catalog[item_id].sources, params, signatures)
            scope = preprocessing.context(Context(item_id, params, values, signatures))
            from .recipes import resolve_arguments
            recipe = RECIPES[item_id]
            arguments = resolve_arguments(recipe, scope)
            source_id = scope.source_signatures[METRICS[recipe.metric].dataset]
            key = fingerprint(['metric-v1', (recipe.metric,
                METRICS[recipe.metric].computeRevision, source_id, fingerprint(arguments))])
            metric_cost = _COST.get(recipe.metric, 3)
            item_cost = _COST.get(item_id, 1)
            progress_weights[key] = progress_weights.get(key, 0) + metric_cost
            if key not in metric_keys:
                metric_keys.add(key)
                tasks[key] = {'task': ('metric', item_id, params, signatures, None),
                              'parents': parents, 'cost': metric_cost}
                ranks[key] = metric_cost + item_cost
                if store.load(key) is not None:
                    done.add(key)
                else:
                    pending.add(key)
            item_key = Engine.item_key(item_signatures.get(item_id, signatures))
            progress_weights[item_key] = progress_weights.get(item_key, 0) + item_cost
            if item_key not in item_keys:
                item_keys.add(item_key)
                tasks[item_key] = {'task': ('item', item_id, params, signatures, item_key),
                    'parents': parents | {key}, 'cost': item_cost}
                ranks[item_key] = item_cost
                if store.load(item_key) is not None:
                    done.add(item_key)
                else:
                    pending.add(item_key)
    resolve_ready_metrics()
    if not pending and not metric_plans:
        return
    notify = getattr(progress, 'preparing', None)
    last_state = None
    reported_work = 0.
    try:
        with tempfile.NamedTemporaryFile(dir=store.root, suffix='.dag.tmp', delete=False) as file:
            bootstrap = Path(file.name)
            ArtifactPickler(file, store.root).dump((preprocessing.export, preprocessing.identity,
                graph.resources, preprocessing.input_settings, prepared, roster))
        with span('pipeline', 'sources.prebuild') as measurement:
            for index in range(min(counting_workers(), len(pending)+len(metric_plans))):
                parent, child = context.Pipe()
                log = str(recorder.path.with_name(recorder.path.stem + f'.dag-{index}.jsonl')) if recorder else None
                process = context.Process(target=_worker,
                    args=(str(bootstrap), child, cancel, log, memory_budget_bytes() // 1024**3),
                    name='analysis-source')
                try:
                    process.start()
                except BaseException:
                    parent.close()
                    child.close()
                    process.close()
                    raise
                child.close()
                children.append({'process': process, 'connection': parent, 'key': None, 'detail': '', 'measurement': {}})
            while pending or any(child['key'] for child in children) or metric_plans:
                if should_stop and should_stop():
                    raise InterruptedError('Analysis cancelled')
                for child in children:
                    key, connection = child['key'], child['connection']
                    try:
                        available = key and connection.poll()
                        if available:
                            response = connection.recv()
                    except (OSError, EOFError) as error:
                        err = RuntimeError('Parallel analysis process connection failed')
                        err.evidence = dict(error_evidence(error), subReason='worker_parallel_ipc_failed',
                                            failureStage='worker_measure')
                        raise err from None
                    if available:
                        if isinstance(response, tuple) and len(response) == 2 and response[0] == 'error':
                            err = RuntimeError('Parallel analysis branch failed')
                            err.evidence = dict(response[1] or {}, subReason='worker_parallel_branch_failed',
                                                failureStage='worker_measure')
                            raise err
                        if isinstance(response, tuple):
                            child['detail'], child['measurement'] = response
                        elif response == 'memory_allocation':
                            raise MemoryError('Parallel analysis branch reported allocation failure')
                        elif not response:
                            err = RuntimeError('Parallel analysis branch failed')
                            err.evidence = {'subReason': 'worker_parallel_branch_failed',
                                            'failureStage': 'worker_measure'}
                            raise err
                        else:
                            done.add(key)
                            child['key'] = None
                    if not child['process'].is_alive():
                        err = RuntimeError('Parallel analysis process exited')
                        err.evidence = {'subReason': 'worker_parallel_exit', 'failureStage': 'worker_measure',
                                        'exitCode': child['process'].exitcode}
                        raise err
                resolve_ready_metrics()
                ready = sorted((key for key in pending if tasks[key]['parents'] <= done),
                               key=lambda key: (-ranks[key], key))
                from ..infra.performance import process_memory
                commits = [process_memory(row['process'].sentinel).get('commitBytes') for row in children]
                root_commit = process_memory().get('commitBytes')
                for child in children:
                    if child['key'] is None and ready:
                        key = _admit_task(ready, child, children, tasks, commits, root_commit)
                        if key is None:
                            continue
                        ready.remove(key)
                        try:
                            child['connection'].send(tasks[key]['task'])
                        except (OSError, EOFError) as error:
                            err = RuntimeError('Parallel analysis process connection failed')
                            err.evidence = dict(error_evidence(error), subReason='worker_parallel_ipc_failed',
                                                failureStage='worker_measure')
                            raise err from None
                        child['key'] = key
                        child['detail'] = ''
                        child['measurement'] = {}
                        pending.remove(key)
                if notify:
                    steps = tuple(dict.fromkeys(child['detail'] or _step_label(tasks[child['key']]['task'])
                        for child in children if child['key'] is not None))
                    measurement = next((child['measurement'] for child in children
                        if child['key'] is not None and child['measurement']), {})
                    active_work = sum(progress_weights[child['key']] * partial_work(child['measurement'])
                                      for child in children if child['key'] is not None)
                    reported_work = max(reported_work, sum(progress_weights[key] for key in done) + active_work)
                    state = reported_work, total_work, steps, measurement
                    if state != last_state:
                        notify(*state)
                        last_state = state
                if pending and not any(child['key'] for child in children):
                    raise RuntimeError('Analysis dependency graph cannot advance')
                time.sleep(.02)
            measurement.update(processes=len(children), sources=len(tasks)-len(metric_keys)-len(item_keys),
                               metrics=len(metric_keys), items=len(item_keys))
    finally:
        cancel.set()
        for child in children:
            try:
                child['connection'].send(None)
            except (OSError, EOFError):
                pass
        deadline = time.monotonic() + 2
        for child in children:
            process = child['process']
            process.join(max(0, deadline-time.monotonic()))
        for child in children:
            process = child['process']
            if process.is_alive():
                process.terminate()
            process.join(2)
            if process.is_alive():
                process.kill()
                process.join(2)
            child['connection'].close()
            if not process.is_alive():
                process.close()
        if 'bootstrap' in locals():
            bootstrap.unlink(missing_ok=True)
