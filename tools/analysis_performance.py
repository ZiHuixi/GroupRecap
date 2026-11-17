"""Read/watch a bounded performance log without loading private analysis facts."""
from collections import defaultdict
import argparse
import json
from pathlib import Path
import time


class Timings:
    def __init__(self):
        self.offset = 0
        self.active, self.groups, self.peak = {}, defaultdict(lambda: dict(calls=0, seconds=0., selfSeconds=0., cpuSeconds=0., selfCpuSeconds=0.)), {}
        self.stopped, self.outcome, self.truncated, self.elapsed = False, None, False, 0.

    def read(self, path):
        if not path.exists():
            return
        with path.open('rb') as source:
            if path.stat().st_size < self.offset:
                self.__init__()
            source.seek(self.offset)
            while line := source.readline():
                if not line.endswith(b'\n'):
                    break
                self.offset = source.tell()
                value = json.loads(line)
                if value['event'] == 'start':
                    offset = self.offset
                    self.__init__()
                    self.offset = offset
                self.elapsed = value.get('elapsed', self.elapsed)
                if value['event'] == 'begin':
                    self.active[value['id']] = value
                elif value['event'] == 'end':
                    self.active.pop(value['id'], None)
                    row = self.groups[(value['kind'], value['name'], value.get('attributes', {}).get('cache'))]
                    row['calls'] += 1
                    for key in ('seconds', 'selfSeconds', 'cpuSeconds', 'selfCpuSeconds'):
                        row[key] += value[key]
                elif value['event'] == 'outcome':
                    self.outcome = value['status']
                elif value['event'] == 'stop':
                    self.stopped = True
                elif value['event'] == 'truncated':
                    self.truncated = True
                for key, amount in value.get('memory', {}).items():
                    self.peak[key] = max(self.peak.get(key, 0), amount)

    def summary(self):
        return dict(elapsed=self.elapsed, stopped=self.stopped, outcome=self.outcome,
                    truncated=self.truncated, memory=self.peak,
                    active=[dict(kind=v['kind'], name=v['name'], since=v['elapsed']) for v in self.active.values()],
                    timings=[dict(kind=kind, name=name, cache=cache, **values)
                             for (kind, name, cache), values in sorted(self.groups.items(), key=lambda row: -row[1]['selfSeconds'])])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('log', type=Path)
    parser.add_argument('--watch', action='store_true')
    args = parser.parse_args()
    timings = Timings()
    while True:
        timings.read(args.log)
        value = timings.summary()
        if args.watch:
            value['timings'] = value['timings'][:8]
        print(json.dumps(value, ensure_ascii=False), flush=True)
        if not args.watch or timings.stopped or timings.truncated:
            break
        time.sleep(2)


if __name__ == '__main__':
    main()
