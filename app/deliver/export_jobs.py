"""Serialize report exports and expose their execution state to the workbench."""
from __future__ import annotations

from collections import deque
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timezone
import math
from threading import Lock
from time import monotonic

from ..infra.log import get
from ..infra.diagnostics import error_evidence, format_summary, merge_evidence, operation_id, record


class ExportCancelled(Exception):
    pass


class ExportFailure(Exception):
    def __init__(self, status: int, message: str, *, budget=None, evidence=None):
        super().__init__(message)
        self.status = status
        self.budget = budget
        self.evidence = dict(evidence) if evidence else {}


@dataclass
class ExportJob:
    id: str
    analysis_id: str
    name: str
    created_at: str
    status: str = "queued"
    stage: str = "queued"
    progress: int = 0
    error: str | None = None
    budget: dict | None = None
    result: dict | None = None
    cancel_requested: bool = False
    started: float = 0
    observed: float = 0
    future: Future | None = None
    operation_id: str = field(default_factory=operation_id)
    diagnostic: dict | None = None

    @property
    def can_cancel(self):
        return self.status in ("queued", "running") and self.stage != "saving" and not self.cancel_requested

    def view(self, position=None):
        eta = None
        if self.status == "running" and self.progress > 0 and not self.cancel_requested:
            measured = self.observed - self.started
            remaining = measured * 100 / self.progress - (monotonic() - self.started)
            if remaining > 0:
                eta = math.ceil(remaining)
        return {"id": self.id, "analysisId": self.analysis_id, "name": self.name,
                "createdAt": self.created_at, "status": self.status, "stage": self.stage,
                "progress": self.progress, "etaSeconds": eta, "queuePosition": position,
                "error": self.error, "budget": self.budget, "result": self.result,
                "cancelRequested": self.cancel_requested, "canCancel": self.can_cancel,
                "operationId": self.operation_id, "diagnostic": self.diagnostic}


class ExportJobs:
    def __init__(self, diagnostic_root=None):
        self.diagnostic_root = diagnostic_root
        self._lock = Lock()
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="report-export")
        self._active: dict[str, ExportJob] = {}
        self._recent: deque[ExportJob] = deque(maxlen=50)
        self._closed = False

    def submit(self, export_id, analysis_id, name, run):
        with self._lock:
            if self._closed:
                raise ExportFailure(503, "程序正在退出，无法提交导出")
            job = ExportJob(export_id, analysis_id, name, datetime.now(timezone.utc).isoformat())
            self._active[job.id] = job
            job.future = self._pool.submit(self._run, job, run)
            position = sum(item.status == "queued" for item in self._active.values())
            return job.view(position), job.future

    def list(self, analysis_id=None):
        with self._lock:
            jobs = []
            position = 0
            for job in self._active.values():
                queued = job.status == "queued"
                position += queued
                if analysis_id is None or job.analysis_id == analysis_id:
                    jobs.append(job.view(position if queued else None))
            jobs.extend(job.view() for job in self._recent if analysis_id is None or job.analysis_id == analysis_id)
            return jobs

    def active(self, analysis_id):
        with self._lock:
            return any(job.analysis_id == analysis_id for job in self._active.values())

    def forget_report(self, analysis_id):
        with self._lock:
            self._recent = deque((job for job in self._recent if job.analysis_id != analysis_id), maxlen=self._recent.maxlen)

    def forget_exports(self, export_ids):
        with self._lock:
            self._recent = deque((job for job in self._recent if job.id not in export_ids), maxlen=self._recent.maxlen)

    def _finish(self, job, status, error=None):
        job.status = status
        job.error = error
        job.future = None
        self._active.pop(job.id)
        self._recent.appendleft(job)

    def _cancel(self, job):
        job.cancel_requested = True
        if job.status == "queued":
            job.future.cancel()
            self._finish(job, "cancelled")

    def cancel(self, export_id):
        with self._lock:
            job = self._active.get(export_id)
            if job is None:
                if any(item.id == export_id for item in self._recent):
                    raise ExportFailure(409, "导出任务已经结束")
                raise ExportFailure(404, "找不到导出任务")
            if job.stage == "saving":
                raise ExportFailure(409, "文件正在保存，请等待完成")
            self._cancel(job)
            return job.view()

    def _run(self, job, run):
        with self._lock:
            if job.cancel_requested:
                raise ExportCancelled()
            job.status = "running"
            job.stage = "prepare"
            job.started = monotonic()

        def advance(stage, progress):
            with self._lock:
                if job.cancel_requested:
                    raise ExportCancelled()
                job.stage = stage
                if progress > job.progress:
                    job.progress = progress
                    job.observed = monotonic()

        try:
            result = run(advance)
        except ExportCancelled:
            with self._lock:
                self._finish(job, "cancelled")
            raise
        except ExportFailure as error:
            self._record_failure(job, error)
            with self._lock:
                job.budget = error.budget
                self._finish(job, "failed", str(error))
            get("exports").warning("报告导出 %s · 未完成 · %s · %s", job.id[-8:], error,
                                   format_summary(job.diagnostic))
            raise
        except Exception as error:
            self._record_failure(job, error)
            with self._lock:
                self._finish(job, "failed", "导出失败，请查看本地日志后重试。")
            get("exports").exception("报告导出 %s · 失败 · %s", job.id[-8:],
                                     format_summary(job.diagnostic))
            raise
        with self._lock:
            job.progress = 100
            job.budget = result.get("site")
            job.result = {key: result[key] for key in ("name", "path", "bytes", "privacy") if key in result}
            self._finish(job, "done")
        return result

    def _record_failure(self, job, error):
        stage = {'assets': 'prepare', 'package': 'deliver', 'saving': 'save'}.get(job.stage, job.stage)
        budget = isinstance(error, ExportFailure) and error.budget is not None
        diagnostic = record(
            self.diagnostic_root,
            'export.budget.exceeded' if budget else 'export.write.failed',
            'export', stage, operation=job.operation_id, recovery='not_published',
            evidence=merge_evidence(
                error_evidence(error),
                {'subReason': 'export_budget_exceeded' if budget else 'export_write_failed',
                 'failureStage': 'export_save' if stage == 'save' else 'export_render',
                 'httpStatus': getattr(error, 'status', None)},
            ),
        )
        job.diagnostic = diagnostic
        if isinstance(error, ExportFailure):
            error.diagnostic = diagnostic

    def close(self):
        with self._lock:
            self._closed = True
            for job in list(self._active.values()):
                if job.can_cancel:
                    self._cancel(job)
        self._pool.shutdown(wait=True)
