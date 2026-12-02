"""Local media selections and private acquisition settings, outside snapshots."""

import base64
import threading

from ..infra import plan_store, asset_store
from .plan import demand

LOCK = threading.RLock()


def state(paths, analysis_id):
    return plan_store.read(paths.root / "media" / "reports", analysis_id) or {
        "options": None,
        "assets": {},
    }


def save(paths, analysis_id, value):
    plan_store.write(paths.root / "media" / "reports", analysis_id, value)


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


def preferred_keys(assets, options):
    return {key for key, asset in assets.items()
            if asset.get("status") == "ready" and asset.get("edge") == options["edge"]}


def planned(snapshot, group, personal, options, assets):
    preferred = preferred_keys(assets, options or settings())
    result = demand(snapshot, group, personal, options, preferred=preferred)
    if options is None:
        result = demand(
            snapshot, group, personal, {"personalTop": result["recommendedPersonalTop"]}, preferred=preferred
        )
    return result


def selection(paths, snapshot, group, personal):
    saved = state(paths, snapshot["analysisId"])
    assets = saved["assets"]
    primary = planned(snapshot, group, personal, saved["options"], assets)
    unavailable = {key for key, asset in assets.items() if asset.get("status") == "missing"}
    result = primary
    if unavailable:
        result = demand(snapshot, group, personal, primary["options"], unavailable=unavailable,
                        preferred=preferred_keys(assets, primary["options"]))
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
    from ..napcat.media import fetch

    assets = state(paths, snapshot["analysisId"])["assets"]
    preferred = preferred_keys(assets, options)
    selected = demand(snapshot, group, personal, options, preferred=preferred)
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
        next_selection = demand(snapshot, group, personal, options, unavailable=failed, preferred=preferred)
        if set(next_selection["selected"]) <= set(selected["selected"]):
            break
        selected = next_selection
    final = selection(paths, snapshot, group, personal)
    return {**result, "ready": final["ready"], "total": target, "requested": target, "failed": len(failed)}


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
