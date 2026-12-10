"""Demand deduplication, native addressing, animation and bounded delivery."""

from hashlib import md5
from io import BytesIO
import json

import httpx
from PIL import Image

from app.deliver.export_limits import DEFAULT_LIMITS
from app.media.budget import MediaBudget
from app.media.images import prepare
from app.media import plan
from app.media.plan import demand, settings


def analysis(lists):
    return {
        "measures": {
            "pack.top": {
                "personal": {
                    "rows": {
                        str(pid): {
                            "x": {
                                "top": [dict(md5=key, count=10 - i) for i, key in enumerate(rows)]
                            }
                        }
                        for pid, rows in enumerate(lists)
                    }
                }
            }
        }
    }


PERSONAL = {"scenes": [{"modules": [{"source": "pack.top::personal"}]}]}


def test_slots_and_group_placements_determine_presets():
    snapshot = analysis([[f"{p}-{i}" for i in range(10)] for p in range(20)])
    personal = {**PERSONAL, "personalImageLimit": 4}
    module = {"source": "pack.top::main", "options": {"visibleCount": 50},
              "payload": {"rows": [{"key": f"g{i}"} for i in range(80)]}}
    group = {"scenes": [{"modules": [module]}]}
    result = demand(snapshot, group, personal, {"personalTop": 8})
    assert result["options"]["personalTop"] == 4
    assert [(p["personalTop"], p["selectedCount"]) for p in result["presets"]] == [
        (0, 0), (0, 50), (1, 70), (3, 110), (4, 130),
    ]
    module["options"]["visibleCount"] = 80
    assert demand(snapshot, group, personal)["presets"][1]["selectedCount"] == 80


def test_highest_tier_tracks_capacity_and_recommendation_tracks_coverage():
    snapshot = analysis([[f"{p}-{i}" for i in range(24)] for p in range(6)])
    personal = {**PERSONAL, "personalImageLimit": 20}
    result = demand(snapshot, {}, personal, {"personalTop": 20})
    assert [(choice["tier"], choice["personalTop"]) for choice in result["presets"]] == [
        (0, 0), (1, 0), (2, 1), (3, 5), (4, 20),
    ]
    assert result["recommendedOptions"]["personalTop"] == 5
    assert len(result["selected"]) == 120

    budget = MediaBudget(10_000_000, 12, 1_000_000)
    limited = demand(snapshot, {}, personal, budget=budget)
    assert [(choice["tier"], choice["personalTop"]) for choice in limited["presets"]] == [
        (0, 0), (1, 0), (2, 1), (4, 2),
    ]
    assert limited["recommendedOptions"]["personalTop"] == 2

    sparse = analysis([[f"p-{i}" for i in range(20)]] + [[str(i)] for i in range(6)])
    result = demand(sparse, {}, personal)
    assert [(choice["tier"], choice["personalTop"]) for choice in result["presets"]] == [
        (0, 0), (1, 0), (2, 1), (4, 20),
    ]
    assert result["recommendedOptions"]["personalTop"] == 1


def test_limited_capacity_offers_ranked_prefix_and_custom_activity_threshold():
    snapshot = analysis([[str(i)] for i in range(2000)])
    snapshot["roster"] = [dict(pid=str(i), messages=i + 1) for i in range(2000)]
    personal = {**PERSONAL, "personalImageLimit": 4}
    budget = MediaBudget(15_000_000, 120, 1_000_000)
    result = demand(snapshot, {}, personal, budget=budget)
    assert [preset["tier"] for preset in result["presets"]] == [0, 1, 2]
    assert result["recommendedOptions"] == dict(personalTop=1, memberScope="top", memberValue=120, groupImages=True)
    actual = demand(snapshot, {}, personal, result["recommendedOptions"], budget=budget)
    assert set(actual["selected"]) == {str(i) for i in range(1880, 2000)}
    custom = demand(snapshot, {}, personal, dict(personalTop=1, memberScope="minMessages", memberValue=1999))
    assert custom["selected"] == ["1998", "1999"]
    measured = demand(snapshot, {}, personal, result["recommendedOptions"], budget=budget,
                      sizes={key: 1_000 for key in actual["selected"]})
    assert measured["choices"][1]["knownBytes"] == 120_000
    assert measured["choices"][1]["unknown"] == 0


def test_media_packs_can_admit_more_images_than_remaining_file_slots():
    import base64
    from app.deliver.site import measure_baseline, site_archive

    limits = dict(file_limit=8_000_000, total_limit=20_000_000, zip_limit=20_000_000, file_count_limit=2000)
    baseline = measure_baseline("<body><script>let images = [];</script></body>", **limits)
    budget = MediaBudget.from_site(baseline)
    keys = [str(i) for i in range(2001)]
    selected = demand(analysis([[key] for key in keys]), {}, PERSONAL, {"personalTop": 1},
                      budget=budget, sizes={key: 8 for key in keys})
    assert len(selected["selected"]) == 2001 > budget.files
    images = ["data:image/png;base64," + base64.b64encode(key.encode().zfill(8)).decode() for key in keys]
    _, info = site_archive("<body><script>let images = " + json.dumps(images) + ";</script></body>", **limits)
    assert info["fileCount"] < 2000
    assert info["optimization"]["mergedAssets"] > 0


def test_recommendation_varies_with_group_scale_and_keeps_available_space():
    group = {"scenes": [{"modules": [{"source": "pack.top::main", "options": {"visibleCount": 24},
                                     "payload": {"rows": [{"key": f"g{i}"} for i in range(24)]}}]}]}
    budget = MediaBudget.from_site(dict(deployedBytes=50_000_000, totalLimit=100_000_000,
                                        zipBytes=20_000_000, zipLimit=50_000_000,
                                        largestFileBytes=5_000_000, fileLimit=6_000_000,
                                        fileCount=100, fileCountLimit=400))

    def report(members):
        return demand(analysis([[f"{p}-{i}" for i in range(10)] for p in range(members)]),
                      group, PERSONAL, budget=budget)

    small, large = report(20), report(2000)
    small_choice = small["choices"][small["recommendedPersonalTop"]]
    large_choice = large["choices"][large["recommendedPersonalTop"]]
    assert small["groupDistinct"] == large["groupDistinct"] == 24
    assert 1 < small["recommendedPersonalTop"] < 10
    assert small_choice["coveredMembers"] == 20
    assert large["recommendedPersonalTop"] == 1
    assert large_choice["coveredMembers"] < 2000
    assert large_choice["selectedCount"] > small_choice["selectedCount"]
    assert large_choice["selectedCount"] > 100


def test_two_thousand_people_share_fifty_pictures_and_still_get_ten_each():
    snapshot = analysis([[str((person + i) % 50) for i in range(10)] for person in range(2000)])
    result = demand(snapshot, {}, PERSONAL)
    assert result["recommendedPersonalTop"] == 10
    assert len(result["selected"]) == 50
    assert len(result["personal"]) == 2000
    assert all(len(rows) == 10 for rows in result["personal"].values())
    assert not result["affectedMembers"]


def test_distinct_budget_and_placed_module_counts_are_enforced():
    snapshot = analysis([[str(p * 10 + i) for i in range(10)] for p in range(40)])
    group = {
        "scenes": [
            {
                "modules": [
                    {
                        "source": "pack.top::main",
                        "options": {"visibleCount": 10},
                        "payload": {"bins": [{"key": "group" + str(i)} for i in range(30)]},
                    }
                ]
            }
        ]
    }
    result = demand(snapshot, group, PERSONAL, budget=MediaBudget(100_000_000, 100, 1_000_000))
    assert result["recommendedPersonalTop"] == 2
    assert result["groupDistinct"] == 10
    assert len(result["selected"]) == 100
    assert result["omitted"] == 310
    assert result["selected"][:10] == ["group" + str(i) for i in range(10)]
    assert demand(snapshot, {}, {})["selected"] == []
    assert settings({"limit": 100, "mediaBytes": 60_000_000}) == settings()


def test_sticker_display_limit_and_minimum_are_independent_of_media_budget():
    module = {
        "module": "recap-stickers", "source": "pack.top::main",
        "options": {"visibleCount": 9, "minimumValue": 2},
        "payload": {"rows": [dict(key=f"kept{i}", value=3) for i in range(15)] + [dict(key="below", value=1)]},
    }
    group = {"scenes": [{"modules": [module]}]}
    assert demand({}, group, {})["selected"] == [f"kept{i}" for i in range(9)]
    module["options"]["visibleCount"] = 0
    result = demand({}, group, {}, budget=MediaBudget(100_000_000, 12, 1_000_000))
    assert result["groupDistinct"] == 15
    assert result["selected"] == [f"kept{i}" for i in range(12)]
    assert result["omitted"] == 3


def test_a_single_personal_favorite_can_exceed_budget_without_lying_about_coverage():
    result = demand(analysis([[str(i)] for i in range(200)]), {}, PERSONAL,
                    budget=MediaBudget(100_000_000, 100, 1_000_000))
    assert result["recommendedPersonalTop"] == 1
    assert not result["recommendationComplete"]
    assert result["affectedMembers"] == result["omitted"] == 100


def test_missing_pictures_do_not_promote_lower_ranked_pictures():
    group = {"scenes": [{"modules": [{
        "inputSources": {"pictures": "pack.top::main"},
        "inputs": {"pictures": {"rows": [{"key": key} for key in ("g1", "g2", "g3")]}},
        "options": {"visibleCount": 2},
    }]}]}
    expanded = demand(analysis([["p1", "p2", "p3"]]), group, PERSONAL,
                      {"personalTop": 2}, unavailable={"g1", "p1"})
    assert expanded["selected"] == ["g2", "p2"]
    assert [row["md5"] for row in expanded["personal"]["0"]] == ["p2"]


def test_actual_module_placements_win_over_statistics_and_personal_cache_breaks_ties():
    pairs = {"pairs": [{"stickerIds": [f"shared{i}"]} for i in range(820)]}
    statistics = {"source": "pack.spread::main", "payload": pairs}
    pictured = {**statistics, "options": {"displayLimit": 2},
                "reportImages": [{"limitOption": "displayLimit", "representative": True}]}
    related = {"inputSources": {"favorite": "pack.favorite::main"},
               "inputs": {"favorite": {"rows": [{"md5": "ignored", "eligible": False}, {"md5": "g2"}]}},
               "reportImages": [{"input": "favorite", "limit": 1, "eligibleOnly": True}]}
    ranking = {"source": "pack.top::main", "payload": {"rows": [{"key": f"g{i}"} for i in range(5)]},
               "options": {"visibleCount": 3}, "reportImages": [{"limitOption": "visibleCount", "primary": True}]}
    group = {"scenes": [{"modules": [statistics, pictured, related, ranking]}]}
    result = demand(analysis([["a"], ["b"], ["c"], ["c"]]), group, PERSONAL,
                    {"personalTop": 1}, budget=MediaBudget(100_000_000, 7, 1_000_000),
                    sizes={"b": 10_000})
    assert result["selected"] == ["g0", "g1", "g2", "shared0", "shared1", "c", "b"]
    assert result["groupDistinct"] == 5


def test_animated_source_keeps_motion_and_frame_timing():
    out = BytesIO()
    frames = [Image.new("RGBA", (512, 512), color) for color in ("red", "green", "blue")]
    frames[0].save(
        out, format="GIF", save_all=True, append_images=frames[1:], duration=[80, 120, 160], loop=2
    )
    encoded, info = prepare(out.getvalue(), 192)
    assert info["animated"] and info["frames"] == 3
    with Image.open(BytesIO(encoded)) as check:
        assert check.n_frames == 3 and check.info["loop"] == 2
        durations = []
        for i in range(check.n_frames):
            check.seek(i)
            check.load()
            durations.append(check.info["duration"])
        assert durations == [80, 120, 160]


def test_media_api_recovers_assets_and_exports_one_animated_file(tmp_path, monkeypatch):
    import time
    import zipfile
    from fastapi.testclient import TestClient
    from app.server import create_app
    from app.deliver.html import read_manifest, template_dir
    from app.infra import asset_store
    from app.media import store
    from tests.fixture_messages import analyze_fixture
    from tests._helpers import msg, user, image_element, write_export, site_scripts, confirm_text_review
    from pathlib import Path

    stream = BytesIO()
    frames = [Image.new("RGB", (64, 64), color) for color in ("red", "blue", "green")]
    frames[0].save(
        stream,
        format="GIF",
        save_all=True,
        append_images=frames[1:],
        duration=[80, 120, 160],
        loop=0,
    )
    data = stream.getvalue()
    key = md5(data).hexdigest()
    original = tmp_path / "original.gif"
    original.write_bytes(data)
    element = image_element("sticker", md5=key)
    element["data"]["sourcePath"] = str(original)
    source = tmp_path / "input"
    source.mkdir()
    raw = write_export(
        source,
        [
            msg(
                msg_id=str(i),
                seq=i + 1,
                ts=1793080800000 + i * 1000,
                sender=user(str(10001 + i % 2), "甲" if i % 2 == 0 else "乙"),
                elements=[element],
            )
            for i in range(12)
        ],
    ).read_bytes()

    theme = read_manifest(template_dir("standard"))

    def node(source, scope):
        module = next(
            k
            for k, m in theme["modules"].items()
            if m.get("scope", "group") == scope
            and source in m.get("accepts", [])
            and m["tier"] == "full"
        )
        return dict(id=scope, module=module, source=source, options=dict(visibleCount=1))

    plan = dict(
        theme="standard",
        mode="custom",
        items=[node("pack.top::main", "group")],
        personal=dict(
            theme="standard", mode="custom", items=[node("pack.top::personal", "person")]
        ),
    )
    with TestClient(create_app(str(tmp_path / "app-data"))) as client:
        snapshot = analyze_fixture(client, raw).json()
        base = "/api/analysis/" + snapshot["analysisId"]
        context = dict(template="standard", plan=plan)
        from app.api import media

        measurements = []
        measure = media.media_baseline

        def count_measurement(*args, **kwargs):
            measurements.append(True)
            return measure(*args, **kwargs)

        monkeypatch.setattr(media, "media_baseline", count_measurement)
        manifest = client.post(base + "/media/manifest", json=context).json()
        assert (
            manifest["selected"] == [key]
            and manifest["ready"] == 0
            and manifest["recommendedPersonalTop"] == 1
        )
        assert manifest["capacity"]["baseline"]["zipBytes"] > 0
        assert client.post(base + "/media/manifest", json=context).json() == manifest
        assert len(measurements) == 1
        assert client.post(base + "/media/manifest", json={**context, "remeasure": True}).status_code == 200
        assert len(measurements) == 2
        limit_url = "/api/settings/export-limits"
        tight = {**DEFAULT_LIMITS, "fileCountLimit": manifest["capacity"]["baseline"]["fileCount"] + 1}
        assert client.put(limit_url, json=tight).status_code == 200
        blocked = client.post(base + "/media/manifest", json=context).json()
        assert len(measurements) == 3
        assert blocked["capacity"]["files"] == blocked["capacity"]["bytes"] == 0
        assert blocked["selected"] == [] and blocked["omitted"] == 1
        assert client.post(base + "/media/fetch", json={**context, "keys": [key]}).status_code == 409
        assert client.put(limit_url, json=DEFAULT_LIMITS).status_code == 200
        assert client.post(base + "/media/fetch", json={**context, "keys": []}).status_code == 409
        preview = client.post(base + "/html", json=context)
        assert preview.status_code == 200
        assert preview.headers["X-Report-Media"] == "0"
        assert preview.headers["X-Report-Media-Selected"] == "1"

        def fetch():
            response = client.post(base + "/media/fetch", json={**context, "keys": [key]})
            assert response.status_code == 200, response.text
            until = time.monotonic() + 30
            while time.monotonic() < until:
                job = client.get("/api/media/jobs/" + response.json()["jobId"]).json()
                if job["done"]:
                    assert not job.get("error"), job
                    assert job["result"]["ready"] == 1
                    assert job["message"] == "已获取 1 / 1 张"
                    return
                time.sleep(0.01)
            raise AssertionError("media job did not finish")

        fetch()
        manifest = client.post(base + "/media/manifest", json=context).json()
        assert manifest["ready"] == 1 and manifest["resources"][0]["animated"]
        preview = client.post(base + "/html", json=context)
        assert preview.status_code == 200
        assert preview.headers["X-Report-Media"] == "1"
        assert preview.headers["X-Report-Media-Selected"] == "1"
        personal_only = {**plan, "items": []}
        preview = client.post(base + "/html", json={**context, "plan": personal_only,
                              "privacy": {"hide": ["personal_entry"]}})
        assert preview.status_code == 200
        assert preview.headers["X-Report-Media"] == "0"
        assert preview.headers["X-Report-Media-Selected"] == "0"
        saved = store.state(client.app.state.paths, snapshot["analysisId"])
        asset = saved["assets"][key]
        target = asset_store.resource_path(
            client.app.state.paths.assets, snapshot["provenance"]["uploadId"], asset["resourceId"]
        )
        target.write_bytes(b"corrupted")
        assert client.post(base + "/media/manifest", json=context).json()["ready"] == 0
        fetch()
        assert client.get(base + "/media/image/" + key).status_code == 200
        confirm_text_review(client, snapshot["analysisId"])
        response = client.post(base + "/exports", json=context)
        assert response.status_code == 200, response.text
        output = Path(response.json()["path"])
        with zipfile.ZipFile(output) as archive:
            images = [name for name in archive.namelist() if name.startswith("assets/")]
            expected = asset_store.read(
                client.app.state.paths.assets,
                snapshot["provenance"]["uploadId"],
                asset["resourceId"],
            )
            acquired = [name for name in images if archive.read(name) == expected]
            assert len(acquired) == 1  # Other files are the theme QQ face icons.
            with Image.open(BytesIO(archive.read(acquired[0]))) as image:
                assert image.n_frames == 3
            assert max(row.file_size for row in archive.infolist()) <= 25_000_000
            assert sum(row.file_size for row in archive.infolist()) <= 100_000_000
        scripts = site_scripts(output)
        assert str(original.parent).replace("\\", "\\\\") not in scripts
        assert "download-cache.sqlite3" not in scripts
        assert (
            client.put(
                base + "/media/options", json={**manifest["options"], "edge": 192}
            ).status_code
            == 200
        )
        assert client.post(base + "/media/manifest", json=context).json()["ready"] == 0


def test_single_play_gif_is_not_changed_to_infinite_loop():
    out = BytesIO()
    frames = [Image.new("RGB", (32, 32), color) for color in ("red", "blue")]
    frames[0].save(out, format="GIF", save_all=True, append_images=frames[1:], duration=[80, 120])
    data, info = prepare(out.getvalue())
    assert data == out.getvalue() and info["animated"]
    with Image.open(BytesIO(data)) as image:
        assert image.n_frames == 2 and "loop" not in image.info


def test_lowered_byte_budget_agrees_between_manifest_and_export(tmp_path):
    from app.infra import asset_store
    from app.infra.paths import _build
    from app.media import store

    paths = _build(tmp_path, True).ensure()
    snapshot = {"analysisId": "budget", "provenance": {"uploadId": "budget"}, "measures": {}}
    assets = {}
    for key in ("first", "second"):
        data = key.encode()[:1] * 600_000
        resource = asset_store.publish(paths.assets, "budget", data)
        assets[key] = dict(
            status="ready", resourceId=resource, bytes=len(data), edge=256, mime="image/webp"
        )
    store.save(paths, "budget", dict(options=settings({"mediaBytes": 1_000_000}), assets=assets))
    layout = {
        "scenes": [
            {
                "modules": [
                    {
                        "source": "pack.top::main",
                        "options": {"visibleCount": 2},
                        "payload": {"rows": [{"key": key} for key in assets]},
                    }
                ]
            }
        ]
    }
    budget = MediaBudget(1_000_000, 20, 1_000_000)
    manifest = store.selection(paths, snapshot, layout, {}, budget=budget)
    bundle = store.bundle(paths, snapshot, layout, {}, budget=budget)
    assert manifest["ready"] == bundle["summary"]["ready"] == 1
    assert manifest["bytes"] == bundle["summary"]["bytes"] == 600_000
    assert list(bundle["images"]) == ["first"]
    assert store.bundle(paths, snapshot, layout, {})["summary"]["ready"] == 2


def test_network_provider_recommends_the_group_page_tier_and_escalates_the_warning():
    """WeChat pictures only come from the vendor, so more tiers mean more requests."""
    snapshot = analysis([[f"{p}-{i}" for i in range(24)] for p in range(6)])
    personal = {**PERSONAL, "personalImageLimit": 20}
    local = demand(snapshot, {}, personal, {"personalTop": 20})
    assert local["recommendedOptions"]["personalTop"] == 5
    assert all("risk" not in preset for preset in local["presets"])

    network = demand(snapshot, {}, personal, {"personalTop": 20}, network=True)
    # Same tiers plus the one that fetches nothing, and tier 1 is the recommendation.
    assert [(choice["tier"], choice["personalTop"]) for choice in network["presets"]] == [
        (0, 0), (1, 0), (2, 1), (3, 5), (4, 20),
    ]
    assert network["recommendedOptions"] == dict(
        personalTop=0, memberScope="all", memberValue=1, groupImages=True)
    assert network["presets"][0]["selectedCount"] == 0
    assert "risk" not in network["presets"][0]
    # The warning must name the vendor and admit what is unknown.
    assert "腾讯" in plan.NETWORK_RISK_NOTE and "未知" in plan.NETWORK_RISK_NOTE
    assert all(preset["risk"] == plan.NETWORK_RISK_NOTE for preset in network["presets"][2:])
    assert all(preset["riskLevel"] == "strong" for preset in network["presets"][2:])


def test_network_provider_states_the_group_page_count_without_the_unknown_risk():
    snapshot = analysis([[f"{p}-{i}" for i in range(4)] for p in range(30)])
    personal = {**PERSONAL, "personalImageLimit": 1}
    group = {"scenes": [{"modules": [{
        "source": "pack.top::main", "options": {"visibleCount": 9},
        "payload": {"rows": [{"key": f"g{i}"} for i in range(40)]}}]}]}
    result = demand(snapshot, group, personal, {"personalTop": 1}, network=True)
    tier0, tier1 = result["presets"][0], result["presets"][1]
    assert tier0["selectedCount"] == 0 and "risk" not in tier0
    assert tier1["selectedCount"] == 9
    assert tier1["risk"] == plan.NETWORK_LIGHT_NOTE.format(count=9)
    assert tier1["riskLevel"] == "light"
    assert result["recommendedOptions"] == dict(
        personalTop=0, memberScope="all", memberValue=1, groupImages=True)


def test_network_provider_flags_a_ranked_prefix_tier():
    snapshot = analysis([[f"{p}-{i}" for i in range(4)] for p in range(30)])
    personal = {**PERSONAL, "personalImageLimit": 1}
    budget = MediaBudget(bytes=40 * 96 * 1024, files=40, file_bytes=1024 * 1024)
    result = demand(snapshot, {}, personal, {"personalTop": 1}, budget=budget, network=True)
    assert [preset["tier"] for preset in result["presets"]] == [0, 1, 2]
    assert result["recommendedOptions"] == dict(
        personalTop=0, memberScope="all", memberValue=1, groupImages=True)
    assert result["presets"][2]["risk"] == plan.NETWORK_RISK_NOTE


def test_group_images_can_be_switched_off_for_a_provider_that_downloads():
    snapshot = analysis([[f"{p}-{i}" for i in range(4)] for p in range(30)])
    personal = {**PERSONAL, "personalImageLimit": 4}
    group = {"scenes": [{"modules": [{
        "source": "pack.top::main", "options": {"visibleCount": 9},
        "payload": {"rows": [{"key": f"g{i}"} for i in range(40)]}}]}]}
    result = demand(snapshot, group, personal, {"personalTop": 0, "groupImages": False})
    assert result["selected"] == []
    assert result["resources"] == []
    assert result["groupDistinct"] == 9
    # The presets still describe what the layout wants, so the choice can be undone.
    assert result["presets"][1]["selectedCount"] == 9
