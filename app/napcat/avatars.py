"""Prepare report thumbnails in parallel with native history acquisition."""
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from statistics import median
from threading import Condition, Thread
import time

import httpx

from ..declare.avatars import remote_avatar
from ..deliver.raster_avatars import AvatarCache


class CaptureAvatars:
    workers = 4
    finish_budget = 12

    def __init__(self, data_root, cancel):
        self.cache = AvatarCache(data_root)
        self.cancel = cancel
        self.changed = Condition()
        self.seen = set()
        self.ready = self.failed = self.pending = 0
        self.samples = deque(maxlen=16)
        self.client = self.pool = None

    def add(self, identifiers):
        for ident in identifiers:
            if self.cancel.is_set():
                break
            url = remote_avatar(ident)
            if not url or url in self.seen:
                continue
            self.seen.add(url)
            with self.changed:
                self.pending += 1
            if self.pool is None:
                self.client = httpx.Client()
                self.pool = ThreadPoolExecutor(max_workers=self.workers, thread_name_prefix='qq-avatar')
            self.pool.submit(self._download, url)

    def _download(self, url):
        if self.cancel.is_set():
            return
        ready = False
        requested_at = None
        try:
            ready = bool(self.cache.read(url))
            if not ready:
                requested_at = time.monotonic()
                ready = bool(self.cache.download(url, self.client))
        finally:
            with self.changed:
                if requested_at is not None:
                    self.samples.append(time.monotonic() - requested_at)
                self.pending -= 1
                self.ready += ready
                self.failed += not ready
                self.changed.notify_all()

    def progress(self):
        with self.changed:
            seconds_per_image = median(self.samples) if self.samples else .8
            parallel = max(1, min(self.pending, self.workers))
            eta = self.pending * seconds_per_image / parallel
            return dict(total=self.ready + self.failed + self.pending, ready=self.ready,
                        failed=self.failed, pending=self.pending), eta

    def finish(self, report):
        deadline = time.monotonic() + self.finish_budget
        while not self.cancel.is_set():
            with self.changed:
                remaining = deadline - time.monotonic()
                if not self.pending or remaining <= 0:
                    return
            report(remaining)
            with self.changed:
                self.changed.wait_for(lambda: not self.pending or self.cancel.is_set(),
                                      timeout=min(1, remaining))
        raise InterruptedError()

    def close(self):
        if self.pool is None:
            return

        def release():
            self.pool.shutdown(wait=True, cancel_futures=True)
            self.client.close()

        # A stopped capture releases its lease while already-issued HTTP calls finish.
        self.pool.shutdown(wait=False, cancel_futures=True)
        if self.pending:
            Thread(target=release, daemon=True, name='qq-avatar-close').start()
        else:
            release()
