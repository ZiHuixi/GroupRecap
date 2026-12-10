"""Local media selections and private acquisition settings, outside snapshots."""

import base64
import threading

from ..infra import plan_store, asset_store
from .budget import Allocation
from .images import needs_animation_refresh, prepare
from .plan import demand, settings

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


def usable_sizes(paths, snapshot, assets, options):
    return {key: asset["bytes"] for key, asset in assets.items()
            if usable(paths, snapshot, asset, options)}


def _channels_for(export, snapshot, group, personal):
    if export is None:
        return None
    from .. import providers

    probe = demand(snapshot, group, personal, {"personalTop": 999999}, with_presets=False)
    keys = [row["key"] for row in probe["resources"]]
    return providers.for_export(export).media.classify_keys(export, keys)


def selection(paths, snapshot, group, personal, *, budget=None, network=False, channels=None, export=None):
    saved = state(paths, snapshot["analysisId"])
    assets = saved["assets"]
    options = settings(saved["options"])
    sizes = usable_sizes(paths, snapshot, assets, options)
    if channels is None and export is not None:
        channels = _channels_for(export, snapshot, group, personal)
    primary = demand(snapshot, group, personal, options, budget=budget, sizes=sizes,
                     network=network, channels=channels)
    if saved["options"] is None:
        options.update(primary["recommendedOptions"])
        primary = demand(snapshot, group, personal, options, budget=budget, sizes=sizes,
                         network=network, channels=channels)
    options = primary["options"]
    unavailable = {key for key, asset in assets.items() if asset.get("status") == "missing"}
    result = primary
    if unavailable:
        result = demand(snapshot, group, personal, options, unavailable=unavailable, budget=budget, sizes=sizes,
                        with_presets=False)
        for key in ("recommendedPersonalTop", "recommendationComplete", "choices", "requestedDistinct",
                    "groupDistinct", "omitted", "affectedMembers", "presets", "recommendedOptions"):
            result[key] = primary[key]
        selected = set(result["selected"])
        result["resources"].extend(row for row in primary["resources"]
                                   if row["key"] not in selected and row["key"] in unavailable)
    ready = demand(snapshot, group, personal, options, budget=budget, sizes=sizes, available_only=True,
                   with_presets=False)
    ready_keys = set(ready["selected"])
    listed = {row["key"] for row in result["resources"]}
    result["resources"].extend(row for row in ready["resources"] if row["key"] not in listed)
    for row in result["resources"]:
        asset = assets.get(row["key"], {})
        if row["key"] in ready_keys:
            row.update(asset)
        elif row["key"] in sizes:
            row.update(status="excluded", reason="已获取，当前报告容量不足")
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
    result["readyKeys"] = ready["selected"]
    result["readyMembers"] = ready["choices"][options["personalTop"]]["coveredMembers"]
    result["capacityExcluded"] = ready["omitted"]
    result["personal"] = ready["personal"]
    return result


def fetch_to_target(paths, snapshot, group, personal, options, export, job, *, budget=None):
    from .. import providers

    adapter = providers.for_export(export).media
    assets = state(paths, snapshot["analysisId"])["assets"]
    sizes = usable_sizes(paths, snapshot, assets, options)
    channels = _channels_for(export, snapshot, group, personal)
    selected = demand(snapshot, group, personal, options, budget=budget, sizes=sizes,
                      with_presets=False, channels=channels)
    keys = list(dict.fromkeys([*selected["selected"], *selection(
        paths, snapshot, group, personal, budget=budget, channels=channels,
    )["selected"]]))
    selected["selected"] = keys
    result = adapter.fetch(paths, snapshot, selected, export, job) if keys else {}
    final = selection(paths, snapshot, group, personal, budget=budget, channels=channels)
    assets = state(paths, snapshot["analysisId"])["assets"]
    ready_keys = set(final["readyKeys"])
    excluded = sum(assets.get(key, {}).get("status") == "ready" and key not in ready_keys for key in keys)
    return dict(ready=len(ready_keys.intersection(keys)), total=len(keys), requested=len(keys),
                onlineSkipped=result.get("onlineSkipped", 0), capacityExcluded=excluded)


def _refresh_animation(paths, snapshot, key, asset, data, edge):
    payload, info = prepare(data, edge)
    analysis_id = snapshot["analysisId"]
    resource_id = asset_store.publish(paths.assets, snapshot["provenance"].get("uploadId", analysis_id), payload)
    updated = {**asset, **info, "bytes": len(payload), "resourceId": resource_id}
    with LOCK:
        saved = state(paths, analysis_id)
        if saved["assets"].get(key) == asset:
            saved["assets"][key] = updated
            save(paths, analysis_id, saved)
    return updated, payload


def bundle(paths, snapshot, group, personal, *, preview=False, budget=None):
    selected = selection(paths, snapshot, group, personal, budget=budget)
    saved = state(paths, snapshot["analysisId"])
    images = {}
    used = 0
    allocation = Allocation(budget)
    for key in selected["readyKeys"]:
        asset = saved["assets"].get(key, {})
        if not usable(paths, snapshot, asset, selected["options"]):
            continue
        try:
            data = asset_store.read(
                paths.assets,
                snapshot["provenance"].get("uploadId", snapshot["analysisId"]),
                asset["resourceId"],
            )
            if not preview and needs_animation_refresh(asset):
                asset, data = _refresh_animation(paths, snapshot, key, asset, data, selected["options"]["edge"])
        except (OSError, ValueError):
            continue
        if not allocation.add(len(data)):
            continue
        used += len(data)
        images[key] = (
            f"/api/analysis/{snapshot['analysisId']}/media/image/{key}?v={asset['resourceId']}"
            if preview
            else "data:" + asset["mime"] + ";base64," + base64.b64encode(data).decode("ascii")
        )
    return dict(
        images=images,
        personal={pid: [row for row in rows if row["md5"] in images]
                  for pid, rows in selected["personal"].items()},
        summary=dict(
            selected=len(selected["selected"]),
            ready=len(images),
            bytes=used,
            personalTop=selected["options"]["personalTop"],
            omitted=selected["omitted"],
        ),
    )
