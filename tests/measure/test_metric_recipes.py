"""Verify shared facts, exact argument caching and independent recipe options."""
from app.declare.metrics import METRICS
from app.declare.recipes import RECIPES
from app.declare.registry import ITEMS_BY_ID
from app.declare.privacy import schemas_for_analysis
from app.ingest.analysis_privacy import apply_analysis_privacy
from app.ingest.privacy import PrivacyPolicy
from app.measure.datasets.temporal import TemporalDataset
from app.measure.context import InsightContext
from tests.measure.test_lifecycle_facts import session_for, stamp
from tests.measure.test_pack_facts import session_for as resource_session
from tests._helpers import msg, user, image_element, text_element


def test_same_metric_is_shared_and_options_are_isolated(tmp_path, monkeypatch):
    counts = {"dataset": 0, "activity": 0}
    build = TemporalDataset.build.__func__
    initialize = InsightContext.__init__
    def counted_build(cls, *args):
        counts["dataset"] += 1
        return build(cls, *args)
    def counted_initialize(self, *args, **kwargs):
        counts["activity"] += 1
        initialize(self, *args, **kwargs)
    monkeypatch.setattr(TemporalDataset, "build", classmethod(counted_build))
    monkeypatch.setattr(InsightContext, "__init__", counted_initialize)
    session = session_for(tmp_path, [("2026-01-01T%02d:00:00" % hour, "10001", "甲")
                                    for hour in [0, 1, 5, 6, 7, 12, 23]])
    items = ["time.night", "time.early", "time.hour", "time.weekday", "time.month", "life.curve", "msg.count"]
    before = session.run("first", item_ids=items, changes={"time.night": {"night.start_hour": 5, "night.end_hour": 8}})
    assert all(row["status"] == "ok" for row in before["results"].values()), session.engine.errors
    assert counts == {"dataset": 1, "activity": 1}
    assert session.preprocessing.metrics.evaluations["activity.hourShare"] == 1
    assert before["measures"]["time.night"]["main"]["rows"]["10001"]["v"] == 3/7
    after = session.run("second", previous=before, item_ids=items,
                        changes={"time.night": {"night.start_hour": 23, "night.end_hour": 2}})
    assert after["measures"]["time.night"]["main"]["rows"]["10001"]["x"] == {"numerator": 3, "denominator": 7}
    assert after["measures"]["time.early"] == before["measures"]["time.early"]
    assert session.preprocessing.metrics.evaluations["activity.hourShare"] == 2
    assert counts == {"dataset": 1, "activity": 1}


def test_calendar_recipe_retains_years_and_personal_vectors(tmp_path):
    session = session_for(tmp_path, [("2025-01-01T00:00:00", "10001", "甲"),
                                    ("2026-01-01T00:00:00", "10001", "甲"),
                                    ("2026-01-02T00:00:00", "10002", "乙")])
    snapshot = session.run("calendar", item_ids=["time.month"])
    main = snapshot["measures"]["time.month"]["main"]["rows"]
    assert main["2025-01"]["v"] == 1 and main["2026-01"]["v"] == 2
    assert len(main) == 13 and main["2025-02"]["v"] == 0
    own = snapshot["measures"]["time.month"]["personal"]["rows"]["10002"]
    assert own["x"]["month"] == "2026-01" and own["x"]["total"] == 1
    assert own["x"]["bins"] == [0]*12+[1]
    assert own["x"]["labels"] == list(main)


def test_repeat_views_share_the_same_edges_and_member_event_counts(tmp_path):
    session = session_for(tmp_path, [("2026-01-01T00:00:0%d" % index, pid, "成员")
                                    for index, pid in enumerate(["10001", "10002", "10001", "10003"])])
    snapshot = session.run("repeat", item_ids=["social.repeatFaction", "cross.repeatNet"])
    assert all(row["status"] == "ok" for row in snapshot["results"].values()), session.engine.errors
    pair_rows = snapshot["measures"]["social.repeatFaction"]["main"]["rows"]
    graph = snapshot["measures"]["cross.repeatNet"]["main"]
    assert {(row["x"]["a"], row["x"]["b"]): row["v"] for row in pair_rows.values()} == {
        (edge["source"], edge["target"]): edge["v"] for edge in graph["edges"]}
    assert session.preprocessing.metrics.evaluations["repeat.coParticipation"] == 1
    assert len(pair_rows) == 3
    assert all(row["v"] == 1 for row in graph["rows"].values())


def test_sticker_image_survives_analysis_and_is_removed_by_privacy(tmp_path):
    image = image_element("sticker", size=1234)
    image["data"]["url"] = "https://example.com/sticker.png?token=example"
    # The normalized source accepts the explicit resource URL from QCE.
    session = resource_session(tmp_path, [msg(msg_id="1", seq=1, ts=stamp("2026-01-01T00:00:00"),
                                           sender=user("10001", "甲"), elements=[image])])
    snapshot = session.run("stickers", item_ids=["pack.top", "media.space", "group.resources"])
    assert all(row["status"] == "ok" for row in snapshot["results"].values()), session.engine.errors
    row = next(iter(snapshot["measures"]["pack.top"]["main"]["rows"].values()))
    assert row["x"]["imageUrl"].startswith("https://example.com/")
    assert snapshot["measures"]["media.space"]["main"]["rows"]["10001"]["v"] == 1234
    public = apply_analysis_privacy(snapshot, PrivacyPolicy.from_mode("public"), schemas_for_analysis(snapshot))
    assert "token=example" not in str(public)


def test_removed_observations_have_no_runtime_aliases():
    assert not {"cmp.dayNight", "person.robotLike", "pack.reuse", "meme.long"} & ITEMS_BY_ID.keys()
    assert all(recipe.metric in METRICS for recipe in RECIPES.values())


def test_metric_definition_revision_invalidates_recipe_cache(tmp_path, monkeypatch):
    from dataclasses import replace
    import app.measure.engine as engine
    session = session_for(tmp_path, [("2026-01-01T00:00:00", "10001", "甲")])
    before = session.run("before", item_ids=["time.night", "time.hour"])
    changed = dict(METRICS)
    changed["activity.hourShare"] = replace(changed["activity.hourShare"], computeRevision=2)
    monkeypatch.setattr(engine, "METRICS", changed)
    after = session.run("after", previous=before, item_ids=["time.night", "time.hour"])
    assert before["results"]["time.night"]["signature"] != after["results"]["time.night"]["signature"]
    assert before["results"]["time.hour"]["signature"] == after["results"]["time.hour"]["signature"]
