"""Local media selections and private acquisition settings, outside snapshots."""

import base64
import hashlib
import sqlite3
import threading

import httpx

from ..infra import plan_store, asset_store
from .plan import demand, settings
from .images import prepare
from .progress import MediaProgress
from . import qce, discovery, cdn

LOCK = threading.RLock()


def state(paths, analysis_id):
    return plan_store.read(paths.root / "media" / "reports", analysis_id) or {
        "options": None,
        "assets": {},
    }


def save(paths, analysis_id, value):
    plan_store.write(paths.root / "media" / "reports", analysis_id, value)


def connection(paths):
    return qce.settings(plan_store.read(paths.root / "media", "qce"))


def usable(paths, snapshot, asset, options):
    if asset.get("status") != "ready" or asset.get("edge") != options["edge"]:
        return False
    try:
        data = asset_store.read(
            paths.assets,
            snapshot["provenance"].get("uploadId", snapshot["analysisId"]),
            asset["resourceId"],
        )
        return len(data) == asset.get("bytes")
    except (OSError, ValueError, KeyError):
        return False


def planned(snapshot, group, personal, options):
    result = demand(snapshot, group, personal, options)
    if options is None:
        result = demand(
            snapshot, group, personal, {"personalTop": result["recommendedPersonalTop"]}
        )
    return result


def selection(paths, snapshot, group, personal):
    saved = state(paths, snapshot["analysisId"])
    primary = planned(snapshot, group, personal, saved["options"])
    assets = saved["assets"]
    unavailable = {key for key, asset in assets.items() if asset.get("status") == "missing"}
    result = demand(snapshot, group, personal, primary["options"], unavailable=unavailable) if unavailable else primary
    if unavailable:
        for key in ("recommendedPersonalTop", "recommendationComplete", "choices", "requestedDistinct", "groupDistinct"):
            result[key] = primary[key]
        selected = set(result["selected"])
        result["resources"].extend(row for row in primary["resources"]
                                   if row["key"] not in selected and row["key"] in unavailable)
    used = 0
    for row in result["resources"]:
        asset = assets.get(row["key"], {})
        if usable(paths, snapshot, asset, result["options"]):
            if used + asset["bytes"] <= result["options"]["mediaBytes"]:
                row.update(asset)
                used += asset["bytes"]
            else:
                row.update(status="missing", failed=True, reason="超出当前素材字节预算；请降低数量或压缩尺寸")
        else:
            row.update(
                status="missing", failed=asset.get("status") == "missing",
                reason=asset.get("reason", "尚未获取，或文件/压缩配置已变化")
            )
        row.pop("resourceId", None)  # Keep storage identities behind the asset route.
    result["ready"] = sum(row["status"] == "ready" for row in result["resources"])
    result["bytes"] = sum(
        row.get("bytes", 0) for row in result["resources"] if row["status"] == "ready"
    )
    return result


def fetch_to_target(paths, snapshot, group, personal, options, export, job):
    selected = demand(snapshot, group, personal, options)
    target = len(selected["selected"])
    failed = set()
    result = {"ready": 0}
    while selected["selected"]:
        if job.cancel_flag.is_set():
            raise InterruptedError()
        result = fetch(paths, snapshot, selected, export, job)
        assets = state(paths, snapshot["analysisId"])["assets"]
        missed = {key for key in selected["selected"] if assets.get(key, {}).get("status") == "missing"}
        if not missed - failed:
            break
        failed.update(missed)
        next_selection = demand(snapshot, group, personal, options, unavailable=failed)
        if set(next_selection["selected"]) <= set(selected["selected"]):
            break
        selected = next_selection
    final = selection(paths, snapshot, group, personal)
    return {**result, "ready": final["ready"], "total": target, "requested": target, "failed": len(failed)}


def fetch(paths, snapshot, selected, export, job):
    if export.meta.raw.get('importFormat') != 'qce':
        from ..napcat.media import fetch as fetch_native
        return fetch_native(paths, snapshot, selected, export, job)
    analysis_id = snapshot["analysisId"]
    config = connection(paths)
    options = settings(selected["options"])
    with LOCK:
        saved = state(paths, analysis_id)
        saved["options"] = options
        save(paths, analysis_id, saved)
    assets = saved["assets"]
    wanted = selected["selected"]
    progress = MediaProgress(job, len(wanted))
    detected = None
    if config["autoLocate"]:
        job.stage, job.message = "indexing", "正在查找本机图片、原消息缓存和补图桥接"
        detected = discovery.locate(config)
        config["cacheRoots"] = list(dict.fromkeys(config["cacheRoots"] + [r["path"] for r in detected["cacheRoots"]]))
        config["rawCaches"] = list(dict.fromkeys([config["rawCache"]] + [r["path"] for r in detected["rawCaches"]]))
        # Prefer the configured endpoint; use a proven live alternative if it moved.
        live = next((r for r in detected["bridges"] if r.get("connected")), None)
        if live:
            config["bridgeUrl"] = live["url"]
    job.stage, job.message = "indexing", "正在定位清单中的原消息"
    refs = export.messages.media(wanted, kind='qce-image')
    sizes = {key: {ref["bytes"] for ref in rows if type(ref.get("bytes")) is int and ref["bytes"] > 0}
             for key, rows in refs.items()}
    candidates = qce.cache_index(config["cacheRoots"], wanted, job.cancel_flag, sizes=sizes)
    bridge = qce.Bridge(config["bridgeUrl"])
    remote = cdn.Client()
    used = 0
    for key in wanted:
        asset = assets.get(key, {})
        if (
            usable(paths, snapshot, asset, options)
            and used + asset["bytes"] <= options["mediaBytes"]
        ):
            used += asset["bytes"]
        else:
            assets.pop(key, None)
    if detected is not None:
        bridge.available = any(r.get("connected") and r["url"] == config["bridgeUrl"] for r in detected["bridges"])
    else:
        try:
            bridge.health()
        except (ValueError, httpx.HTTPError):
            bridge.available = False
    progress.start('正在获取素材', len(wanted))
    try:
        for key in wanted:
            if job.cancel_flag.is_set():
                raise InterruptedError()
            if assets.get(key, {}).get("status") == "ready":
                progress.settle('ready')
                progress.advance()
                continue
            try:
                token = hashlib.sha256(key.encode()).hexdigest()
                try:
                    source, evidence = qce.acquire(
                        key,
                        refs.get(key, []),
                        config,
                        bridge,
                        paths.cache / "qce-media" / analysis_id / (token + ".bin"),
                        candidates.get(key, []),
                        cancel=job.cancel_flag,
                        remote=remote,
                    )
                except InterruptedError:
                    raise
                except (OSError, ValueError, httpx.HTTPError, sqlite3.Error) as error:
                    try:
                        source, evidence = remote.acquire(key, refs.get(key, []), job.cancel_flag)
                    except ValueError:
                        # Keep the actionable native failure; signed URLs stay private.
                        raise ValueError((str(error) if isinstance(error, ValueError) else "未能通过本地缓存或桥接取图")
                                         + "；腾讯图片地址也未取到可校验原图") from None
                data, info = prepare(source, options["edge"])
                if used + len(data) > options["mediaBytes"]:
                    raise ValueError(
                        "素材总预算不足；请降低图片数量或尺寸后重新获取，动图不会转成静态图"
                    )
                rid = asset_store.publish(
                    paths.assets, snapshot["provenance"].get("uploadId", analysis_id), data
                )
                assets[key] = dict(
                    status="ready",
                    resourceId=rid,
                    bytes=len(data),
                    sourceBytes=len(source),
                    evidence=evidence,
                    edge=options["edge"],
                    **info,
                )
                used += len(data)
            except InterruptedError:
                raise
            except (OSError, ValueError, httpx.HTTPError, sqlite3.Error) as error:
                reason = (
                    str(error)
                    if isinstance(error, ValueError)
                    else "获取失败，请检查补图连接、本机缓存及原消息后重试"
                )
                assets[key] = dict(status="missing", reason=reason)
            with LOCK:
                current = state(paths, analysis_id)
                current["assets"][key] = assets[key]
                save(paths, analysis_id, current)
            progress.settle(assets[key]['status'])
            progress.advance()
            (
                paths.cache
                / "qce-media"
                / analysis_id
                / (hashlib.sha256(key.encode()).hexdigest() + ".bin")
            ).unlink(missing_ok=True)
    finally:
        bridge.close()
        remote.close()
    return dict(
        ready=sum(assets.get(key, {}).get("status") == "ready" for key in wanted),
        requested=len(wanted),
    )


def bundle(paths, snapshot, group, personal, *, preview=False):
    selected = selection(paths, snapshot, group, personal)
    saved = state(paths, snapshot["analysisId"])
    images = {}
    used = 0
    for key in selected["selected"]:
        asset = saved["assets"].get(key, {})
        if (
            not usable(paths, snapshot, asset, selected["options"])
            or used + asset.get("bytes", 0) > selected["options"]["mediaBytes"]
        ):
            continue
        try:
            data = asset_store.read(
                paths.assets,
                snapshot["provenance"].get("uploadId", snapshot["analysisId"]),
                asset["resourceId"],
            )
        except (OSError, ValueError):
            continue
        used += len(data)
        images[key] = (
            f"/api/analysis/{snapshot['analysisId']}/media/image/{key}"
            if preview
            else "data:" + asset["mime"] + ";base64," + base64.b64encode(data).decode("ascii")
        )
    return dict(
        images=images,
        personal=selected["personal"],
        summary=dict(
            selected=len(selected["selected"]),
            ready=len(images),
            bytes=used,
            personalTop=selected["options"]["personalTop"],
            omitted=selected["omitted"],
        ),
    )
