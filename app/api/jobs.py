"""Compatibility runner for the legacy pipeline during workflow migration."""
from __future__ import annotations

import threading
import time
import traceback
from typing import Any, Callable, Optional

from ..infra.jobs import Job, JobRegistry, REGISTRY
from ..pipeline import AnalysisCancelled, AnalyzeOptions, RunCache, run_analysis



def start_job(
    report_id: str,
    export_path: str,
    options: AnalyzeOptions,
    output_path: str,
    on_success: Optional[Callable[[Any], None]] = None,
    cache: Optional[RunCache] = None,
    job: Optional[Job] = None,
) -> Job:
    """起一个后台线程跑分析，立刻返回 job 供 SSE 订阅。

    on_success 在分析成功后、线程内调用（参数是 AnalysisResult）。它用来把报告
    写进 SQLite 索引 —— 写库是「锦上添花」的旁路，所以这里刻意用 try/except 兜住：
    索引写失败不能把一次成功的分析变成失败任务。

    cache 是上一轮的中间结果，配合 ``RunCache.prepare()`` 只重跑真正变了的那几层。
    job 传进来就复用它（重新分析沿用同一个 job，SSE 不用重连）。
    """

    if job is None:
        job = REGISTRY.create(report_id)
    else:
        REGISTRY.put(job)
        job.stage = "queued"
        job.message = "排队中"
        job.done = False
        job.error = ""
        job.cancelled = False
        job.progress = 0.0
        job.cancel_flag.clear()

    def on_progress(stage: str, message: str, ratio: float) -> None:
        job.stage = stage
        job.message = message
        job.progress = ratio
        job.push("progress", {"stage": stage, "message": message, "progress": round(ratio, 4)})

    def worker() -> None:
        try:
            result = run_analysis(
                export_path,
                options=options,
                report_id=report_id,
                output_path=output_path,
                progress=on_progress,
                should_stop=job.cancel_flag.is_set,
                cache=cache,
            )
            job.report = result.report
            job.json_path = str(result.json_path)
            job.json_bytes = result.json_bytes
            job.word_pairs = list(result.word_pairs)
            job.seconds = result.seconds
            job.layers = list(result.layers)
            if on_success is not None:
                try:
                    on_success(result)
                except Exception:  # noqa: BLE001 - 索引失败不影响报告本身
                    traceback.print_exc()
            job.progress = 1.0
            job.stage = "done"
            job.message = "报告已生成"
            job.done = True
            job.finished_at = time.time()
            job.push("done", job.snapshot())
        except AnalysisCancelled:
            #: 取消不是错误：stage 用 cancelled 而不是 error，前端据此显示灰条
            #: 而不是红色报错。磁盘上此时没有报告文件（落盘是最后一段）。
            job.cancelled = True
            job.stage = "cancelled"
            job.message = "已取消"
            job.done = True
            job.finished_at = time.time()
            job.push("cancelled", {"report_id": report_id})
        except Exception as exc:  # noqa: BLE001 - 后台线程必须自己兜住所有异常
            job.error = "%s: %s" % (type(exc).__name__, exc)
            job.message = job.error
            job.stage = "error"
            job.done = True
            job.finished_at = time.time()
            job.push("error", {"message": job.error, "traceback": traceback.format_exc()})

    thread = threading.Thread(target=worker, name="groupreport-" + report_id, daemon=True)
    thread.start()
    return job
