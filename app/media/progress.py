"""Progress shared by the report's media acquisition adapters."""

import time
from ..infra.log import get


class MediaProgress:
    def __init__(self, job, total):
        self.job = job
        self.total = total
        self.ready = self.failed = 0
        self.start('正在查找图片对应的原消息')

    def start(self, label, phase_total=0):
        self.job.stage, self.job.message = 'fetching', label
        self.phase_total, self.phase_done = phase_total, 0
        self.phase_started = time.monotonic()
        self.last_logged = self.phase_started
        self._publish()

    def settle(self, status):
        self.ready += status == 'ready'
        self.failed += status == 'missing'

    def advance(self):
        self.phase_done += 1
        self._publish()
        now = time.monotonic()
        if now - self.last_logged >= 15:
            get('media').info('报告素材 %s · %s · %d/%d · 就绪 %d 张',
                              self.job.analysis_id[-8:], self.job.message, self.phase_done, self.phase_total, self.ready)
            self.last_logged = now

    def _publish(self):
        done = self.ready + self.failed
        left = self.phase_total - self.phase_done
        estimate = None
        if self.phase_done and left > 0:
            estimate = max(1, round((time.monotonic() - self.phase_started) * left / self.phase_done))
        self.job.progress = done / max(1, self.total)
        self.job.progress_detail = {'mediaProgress': dict(
            total=self.total, processed=done, ready=self.ready, failed=self.failed,
            phaseTotal=self.phase_total, phaseCompleted=self.phase_done,
            phaseRemainingSeconds=estimate,
        )}
