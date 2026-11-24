"""Work progress and remaining-time estimates for supervised analysis."""
from contextvars import ContextVar
from math import ceil, sqrt
import time

DETAIL = ContextVar('analysis_stage_detail', default=None)


def report(message, measurement=None):
    callback = DETAIL.get()
    if callback:
        callback(message, measurement)


def partial_work(measurement):
    if not measurement or not measurement.get('totalUnits'):
        return 0.
    return .85 * min(1., measurement['completedUnits'] / measurement['totalUnits'])


class StepEstimate:
    """Estimate one countable loop once its recent rate agrees with its average."""

    def __init__(self):
        self.first = None
        self.last = None

    def observe(self, completed, total, label, unit):
        now = time.monotonic()
        if self.last and now - self.last[0] < 1:
            return None
        if self.first is None:
            self.first = now, completed
        elapsed, processed = now - self.first[0], completed - self.first[1]
        measurement = dict(completedUnits=completed, totalUnits=total, stepLabel=label, unitLabel=unit)
        if elapsed >= 4 and processed > 0 and self.last and completed < total:
            rate = processed / elapsed
            recent_rate = (completed-self.last[1]) / max(now-self.last[0], .001)
            if .6 * rate <= recent_rate <= 1.4 * rate:
                measurement.update(remainingSeconds=max(1, round((total-completed)/rate)), estimateAt=time.time())
        self.last = now, completed
        return measurement


class AnalysisEstimate:
    """Combine observations of the current phase with forecasts for later phases."""

    BOUNDS = dict(measure=(.05, .84), review=(.84, .96), save=(.96, .995))

    def __init__(self, messages, *, workers, reanalyzing):
        # The capacity reports put cold serial analysis near 3.7 ms/message
        # including publication. Startup estimates allow for group and CPU variation.
        cold = 4 + messages * .0034 / sqrt(min(max(1, workers), 4))
        measure = 2 + messages * .00040 if reanalyzing else cold
        review = 2 + messages * .00024
        save = 2 + messages * .00004
        self.forecasts = dict(measure=(measure, measure * .35, cold * 3),
                              review=(review, review * .25, review * 3),
                              save=(save, save * .4, save * 3))
        self.phase = None
        self.phase_started = 0.
        self.fraction = 0.

    def observe(self, phase, fraction=0., step=None):
        now = time.monotonic()
        if phase != self.phase:
            self.phase, self.phase_started, self.fraction = phase, now, 0.
        self.fraction = max(self.fraction, min(1., fraction))
        start, end = self.BOUNDS[phase]
        position = start + (end - start) * self.fraction

        middle, lower, upper = self.forecasts[phase]
        elapsed = now - self.phase_started
        if elapsed >= 2 and self.fraction >= .04:
            observed = elapsed / self.fraction
            weight = min(.85, self.fraction * 2)
            middle = middle * (1 - weight) + observed * weight
            lower = min(middle * .7, lower * (1 - weight) + observed * .65 * weight)
            upper = max(middle * 1.4, upper * (1 - weight) + observed * 1.8 * weight)
        unprocessed = 1 - self.fraction
        middle, lower, upper = (value * unprocessed for value in (middle, lower, upper))
        if step and step.get('remainingSeconds') and step.get('estimateAt', 0) >= time.time() - 5:
            # An observed long-running loop can extend the forecast for its phase.
            remaining_step = step['remainingSeconds']
            middle = max(middle, remaining_step)
            lower = max(lower, remaining_step * .6)
            upper = max(upper, remaining_step * 1.6)
        phases = tuple(self.BOUNDS)
        for later in phases[phases.index(phase) + 1:]:
            later_middle, later_lower, later_upper = self.forecasts[later]
            middle += later_middle
            lower += later_lower
            upper += later_upper
        return position, dict(remainingSeconds=max(1, ceil(middle)), estimateAt=time.time(),
            remainingRange=dict(minSeconds=max(1, ceil(lower)), maxSeconds=max(1, ceil(upper))))
