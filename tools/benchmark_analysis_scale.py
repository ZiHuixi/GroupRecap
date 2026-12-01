"""Bounded, isolated scaling probes; synthetic enlargement is not a full-corpus benchmark."""

import argparse
from dataclasses import replace
import json
from pathlib import Path
import pickle
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def worker(args):
    from app.ingest.identity import build_identity_index
    from app.measure.analysis import AnalysisSession

    start = time.perf_counter()
    with args.cache.open("rb") as stream:
        export = pickle.load(stream)  # Only a trusted local cache created by this tool.
    source = sorted(export.messages, key=lambda message: message.timestamp_ms)
    wanted = int(len(source) * args.factor)
    if args.factor <= 1:
        export.messages = source[:wanted]
    else:
        # Whole-day shifts keep the normalized hour consistent with timestamps.
        duration = (
            (max(m.timestamp_ms for m in source) - min(m.timestamp_ms for m in source)) // 86400000
            + 1
        ) * 86400000
        rows = []
        while len(rows) < wanted:
            block = len(rows) // len(source)
            for message in source[: min(len(source), wanted - len(rows))]:
                reply = message.reply_to
                if reply and reply.message_id:
                    reply = replace(reply, message_id=f"{block}/{reply.message_id}")
                rows.append(
                    replace(
                        message,
                        index=len(rows),
                        message_id=f"{block}/{message.message_id}",
                        seq=str(len(rows) + 1),
                        timestamp_ms=message.timestamp_ms + duration * block,
                        reply_to=reply,
                    )
                )
        export.messages = rows
    del source
    loaded = time.perf_counter()
    identity = build_identity_index(export.messages)
    session = AnalysisSession(export, identity, "synthetic-scale-probe")
    prepared = time.perf_counter()
    last = [None, prepared]

    def progress(item, index, total):
        now = time.perf_counter()
        if last[0]:
            print(
                json.dumps({"phase": "item", "id": last[0], "seconds": round(now - last[1], 3)}),
                flush=True,
            )
        last[:] = [item, now]
        if item:
            print(
                json.dumps({"phase": "started", "id": item, "index": index, "total": total}),
                flush=True,
            )

    snapshot = session.run(
        "scale-probe",
        item_ids=None if args.items == "all" else args.items.split(","),
        progress=progress,
    )
    print(
        json.dumps(
            {
                "phase": "complete",
                "messages": len(export.messages),
                "participants": len(snapshot["roster"]),
                "prepareSeconds": round(prepared - loaded, 3),
                "cacheAndExpansionSeconds": round(loaded - start, 3),
                "analysisSeconds": round(time.perf_counter() - prepared, 3),
                "statuses": {key: value["status"] for key, value in snapshot["results"].items()},
            }
        ),
        flush=True,
    )

    if session.engine.errors:
        raise RuntimeError("Failed recipe ids: " + ", ".join(sorted(session.engine.errors)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, help="Completed NapCat task state.json")
    parser.add_argument("--out", type=Path, default=ROOT / "tools/out/scale-probe")
    parser.add_argument("--cache", type=Path)
    parser.add_argument("--worker", action="store_true")
    parser.add_argument("--factor", type=float, default=1)
    parser.add_argument("--factors", default="1,2,5")
    parser.add_argument("--items", default="msg.count,time.hour,time.night,social.at")
    parser.add_argument("--timeout", type=float, default=240)
    parser.add_argument("--memory-mib", type=int, default=4600)
    args = parser.parse_args()
    if args.worker:
        worker(args)
        return
    import psutil

    args.out.mkdir(parents=True, exist_ok=True)
    cache = args.cache or args.out / "normalized.pickle"
    if not cache.exists():
        from tools.native_dataset import load_capture

        start = time.perf_counter()
        export = load_capture(str(args.source))
        print(
            f"Normalized {len(export.messages)} messages in {time.perf_counter() - start:.2f}s",
            flush=True,
        )
        with cache.open("wb") as stream:
            pickle.dump(export, stream, protocol=pickle.HIGHEST_PROTOCOL)
        del export
    records = []
    for factor in map(float, args.factors.split(",")):
        logfile = args.out / f"factor-{factor:g}.log"
        command = [
            sys.executable,
            "-X",
            "utf8",
            __file__,
            "--worker",
            "--cache",
            str(cache),
            "--factor",
            str(factor),
            "--items",
            args.items,
        ]
        start = time.perf_counter()
        peak_rss = peak_private = 0
        stopped = None
        with logfile.open("w", encoding="utf-8") as stream:
            process = subprocess.Popen(command, stdout=stream, stderr=subprocess.STDOUT, cwd=ROOT)
            observed = psutil.Process(process.pid)
            while process.poll() is None:
                try:
                    memory = observed.memory_info()
                    peak_rss = max(peak_rss, memory.rss)
                    peak_private = max(peak_private, getattr(memory, "private", memory.vms))
                    if peak_private > args.memory_mib * 1024**2:
                        stopped = "memory_budget"
                    elif time.perf_counter() - start > args.timeout:
                        stopped = "time_budget"
                    elif psutil.virtual_memory().available < 900 * 1024**2:
                        stopped = "low_available_memory"
                    if stopped:
                        process.kill()
                        break
                except psutil.NoSuchProcess:
                    break
                time.sleep(0.15)
            process.wait()
        output = [
            json.loads(line)
            for line in logfile.read_text(encoding="utf-8").splitlines()
            if line.startswith("{")
        ]
        record = {
            "factor": factor,
            "items": args.items.split(","),
            "exitCode": process.returncode,
            "stopped": stopped,
            "wallSeconds": round(time.perf_counter() - start, 3),
            "peakWorkingSetMiB": round(peak_rss / 1024**2, 1),
            "peakPrivateMiB": round(peak_private / 1024**2, 1),
            "events": output,
        }
        records.append(record)
        print(json.dumps(record), flush=True)
        (args.out / "results.json").write_text(json.dumps(records, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
