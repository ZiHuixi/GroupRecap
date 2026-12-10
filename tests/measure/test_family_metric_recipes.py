"""Families share aggregates while preserving per-observation thresholds and scope."""

from dataclasses import replace

import pytest

from app.declare.recipes import RECIPES, validate_recipes
from app.declare.registry import ITEMS_BY_ID
from app.measure.datasets.gaps import GapDataset
from app.measure.datasets.resources import ResourceDataset
from tests._helpers import msg, user, image_element, file_element
from tests.measure.test_lifecycle_facts import session_for, stamp
from tests.measure.test_pack_facts import session_for as resource_session


def test_group_quality_selection_skips_resource_inventory(tmp_path, monkeypatch):
    items = ['group.volume', 'qa.missingField']
    session = resource_session(tmp_path, [
        msg(msg_id='a', seq=1, ts=stamp('2025-12-31T23:00:00'), sender=user('10001', '甲'),
            elements=[file_element('example.pdf', 1000)]),
    ])

    def unexpected(*args):
        pytest.fail('Quality items should not build the detailed resource inventory')

    monkeypatch.setattr(ResourceDataset, 'build', classmethod(unexpected))
    result = session.run('quality-only', item_ids=items)
    assert all(result['results'][item]['status'] == 'ok' for item in items)
    assert not session.engine.errors


def test_group_scope_and_original_quality_build_only_their_own_observations(tmp_path, monkeypatch):
    from app.measure.datasets import report

    session = resource_session(tmp_path, [
        msg(msg_id='a', seq=1, ts=stamp('2025-12-31T23:00:00'), sender=user('10001', '甲'),
            elements=[file_element('example.pdf', 1000)]),
    ])

    def unexpected(*args):
        pytest.fail('Unrequested report observations were built')

    with monkeypatch.context() as patch:
        patch.setattr(report, 'quality_observations', unexpected)
        result = session.run('scope-only', item_ids=['group.volume'])
        assert result['results']['group.volume']['status'] == 'ok'
    with monkeypatch.context() as patch:
        patch.setattr(report.ReportDataset, 'build', unexpected)
        result = session.run('qa-only', item_ids=['qa.missingField'])
        assert result['results']['qa.missingField']['status'] == 'ok'
    assert not session.engine.errors


def test_media_and_sticker_families_share_metrics_but_not_display_thresholds(tmp_path, monkeypatch):
    built = []
    build = ResourceDataset.build.__func__

    def counted(cls, *args):
        result = build(cls, *args)
        built.append(result)
        return result

    monkeypatch.setattr(ResourceDataset, "build", classmethod(counted))
    messages = [
        msg(
            msg_id="a",
            seq=1,
            ts=stamp("2025-12-31T23:00:00"),
            sender=user("10001", "甲"),
            elements=[
                image_element("sticker", md5="a" * 32, size=100),
                image_element("sticker", md5="a" * 32, size=100),
            ],
        ),
        msg(
            msg_id="b",
            seq=2,
            ts=stamp("2026-01-01T00:00:00"),
            sender=user("10002", "乙"),
            elements=[
                image_element("sticker", md5="a" * 32, size=200),
                file_element("book.pdf", 1000),
            ],
        ),
        msg(
            msg_id="c",
            seq=3,
            ts=stamp("2026-01-02T00:00:00"),
            sender=user("10002", "乙"),
            elements=[image_element("sticker", md5="b" * 32, size=300)],
        ),
    ]
    session = resource_session(tmp_path, messages)
    items = [item.id for item in ITEMS_BY_ID.values() if item.domain in ("pack", "media")]
    before = session.run("before", item_ids=items)
    assert not session.engine.errors
    assert all(item in RECIPES for item in items)
    assert session.preprocessing.metrics.evaluations == {
        "resource.stickers": 1,
        "resource.stickerSpread": 1,
        "resource.media": 1,
    }
    rows = before["measures"]
    assert rows["pack.count"]["main"]["rows"]["10001"]["v"] == 2
    assert rows["pack.people"]["main"]["rows"]["10001"]["v"] == 1
    assert rows["pack.solo"]["main"]["rows"]["10002"]["v"] == 1
    assert rows["pack.space"]["main"]["rows"]["."]["v"] == 700
    assert rows["media.space"]["main"]["rows"]["10002"]["v"] == 1500
    assert rows["pack.spread"]["personal"]["rows"]["10001"]["v"] == 1
    after = session.run(
        "after",
        previous=before,
        item_ids=items,
        changes={
            "pack.favorite": {"threshold.pack.favorite_min": 1},
            "pack.density": {"samples.minimum": 1},
        },
    )
    assert not session.engine.errors
    for key in set(items) - {"pack.favorite", "pack.density"}:
        prior, current = before["results"][key], after["results"][key]
        if prior["status"] == "skipped":
            assert prior["reasonCode"] == "unsupported_capability"
            assert current == prior
        else:
            assert current["signature"] == prior["signature"]
    assert rows["pack.count"] == after["measures"]["pack.count"]
    assert after["measures"]["pack.density"]["main"]["rows"]["10001"]["v"] == 2
    assert session.preprocessing.metrics.evaluations["resource.stickers"] == 1
    assert len(built) == 1
    with pytest.raises(TypeError):
        built[0].person_images["10001"] = 100
    metric = next(
        value
        for value in session.preprocessing.metrics.cache.values()
        if hasattr(value, "personal_new")
    )
    with pytest.raises(TypeError):
        metric.people["10001"]["a" * 32] = 100


def test_calendar_and_silence_share_results_with_independent_parameters(tmp_path, monkeypatch):
    builds = []
    build = GapDataset.build.__func__

    def counted(cls, *args):
        dataset = build(cls, *args)
        builds.append(dataset)
        return dataset

    monkeypatch.setattr(GapDataset, "build", classmethod(counted))
    session = session_for(
        tmp_path,
        [
            ("2025-12-31T00:00:00", "10001", "甲"),
            ("2026-01-01T00:00:00", "10002", "乙"),
            ("2026-01-01T06:00:00", "10001", "甲"),
        ],
    )
    items = [
        key
        for key, recipe in RECIPES.items()
        if recipe.metric in ("activity.calendar", "activity.silence")
    ]
    before = session.run("before", item_ids=items)
    assert not session.engine.errors
    assert session.preprocessing.metrics.evaluations == {
        "activity.calendar": 1,
        "member.returns": 1,
        "activity.silence": 1,
    }
    rows = before["measures"]
    assert rows["life.silence"]["main"]["rows"]["."]["v"] == 24
    assert rows["life.silence"]["personal"]["rows"]["10001"]["v"] == 30
    assert rows["life.monthlyPeople"]["main"]["rows"]["2026-01"]["v"] == 2
    assert rows["life.curve"]["main"]["rows"]["2026-01-01"]["x"]["label"] == 1.5
    after = session.run(
        "after",
        previous=before,
        item_ids=items,
        changes={"life.silence": {"threshold.life.silence_seconds": 48 * 3600}},
    )
    assert not session.engine.errors
    assert not after["measures"]["life.silence"]["main"]["rows"]
    assert after["measures"]["life.silence"]["personal"] == rows["life.silence"]["personal"]
    assert after["measures"]["life.revival"] == rows["life.revival"]
    assert session.preprocessing.metrics.evaluations == {
        "activity.calendar": 1,
        "member.returns": 1,
        "activity.silence": 2,
    }
    assert len(builds) == 1
    with pytest.raises(TypeError):
        builds[0].personal["10001"] = (100, 100)


def test_recipe_contract_rejects_missing_sources_and_unbound_parameters(monkeypatch):
    import app.declare.recipes as declarations

    validate_recipes()
    recipe = RECIPES["time.night"]
    with monkeypatch.context() as patch:
        patch.setattr(
            declarations,
            "RECIPES",
            {
                **RECIPES,
                recipe.id: replace(recipe, metric="activity.silence", arguments=(("seconds", 1),)),
            },
        )
        with pytest.raises(ValueError, match="dataset is not declared"):
            declarations.validate_recipes()
    with monkeypatch.context() as patch:
        patch.setattr(
            declarations,
            "RECIPES",
            {**RECIPES, recipe.id: replace(recipe, arguments=(("start", "$missing"), ("end", 6)))},
        )
        with pytest.raises(ValueError, match="parameter is not declared"):
            declarations.validate_recipes()


def test_catalog_reflects_live_recipe_status():
    from tools.theme_catalog import catalog

    migration = catalog()["migration"]
    assert migration["recipes"] == len(RECIPES)
    assert migration["specialized"] == len(ITEMS_BY_ID) - len(RECIPES)
    assert migration["domains"]["pack"] == {"items": 10, "recipes": 10}
    assert migration["domains"]["media"] == {"items": 12, "recipes": 12}
