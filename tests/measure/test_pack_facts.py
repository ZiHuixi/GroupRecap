"""Sticker facts retain complete inventories, propagation and temporal details."""
from app.declare.privacy import schemas_for_analysis
from app.declare.registry import ITEMS_BY_ID
from app.ingest.analysis_privacy import apply_analysis_privacy
from app.ingest.identity import build_identity_index
from app.ingest.privacy import PrivacyPolicy
from tests.fixture_messages import load_export
from app.measure import runtime
from app.measure.analysis import AnalysisSession
from app.measure.context import InsightContext
from app.view.blocks import blocks
from app.view.reader import reader
from tests._helpers import msg, user, image_element, write_export
from tests.measure.test_lifecycle_facts import stamp


def session_for(tmp_path, messages):
    export = load_export(str(write_export(tmp_path, messages)))
    return AnalysisSession(export, build_identity_index(export.messages), "sticker-facts")


def test_complete_propagation_counts_and_favorite_thresholds(tmp_path, monkeypatch):
    import app.measure.recipe_resources as domain
    def forbidden(*args, **kwargs):
        raise AssertionError("Sticker observations must not construct a ledger or payload")
    monkeypatch.setattr(InsightContext, "offer", forbidden, raising=False)
    monkeypatch.setattr(runtime, "emit_calculator_result", forbidden, raising=False)
    assert not hasattr(domain, "hand")
    start = stamp("2026-01-01T09:00:00")
    messages = [msg(msg_id=str(index), seq=index+1, ts=start+index*1000, sender=user("10001", "同名"),
                    elements=[image_element("sticker", md5="%032x" % index, size=1234)]) for index in range(21)]
    messages.extend(msg(msg_id="later%d" % index, seq=22+index, ts=start+3600000+index*1000,
                         sender=user(str(10002+index), "同名"),
                         elements=[image_element("sticker", md5="%032x" % index, size=2234)]) for index in range(21))
    session = session_for(tmp_path, messages)
    items = [item_id for item_id in ITEMS_BY_ID if item_id.startswith("pack.")]
    snapshot = session.run("stickers", item_ids=items)
    assert all(row["status"] == "ok" for row in snapshot["results"].values()), session.engine.errors
    measures = snapshot["measures"]
    personal = measures["pack.top"]["personal"]["rows"]["10001"]["x"]["top"]
    assert len(personal) == 21
    public_top = reader(snapshot, member="10001", personal_image_limit=20)["outputs"]["pack.top::personal"]["rows"]["10001"]["top"]
    assert public_top == personal[:20]
    assert len(reader(snapshot, member="10001")["outputs"]["pack.top::personal"]["rows"]["10001"]["top"]) == 10
    assert measures["pack.inventory"]["main"]["rows"]["."]["v"] == 21
    assert len(measures["pack.spread"]["main"]["rows"]) == 21
    assert len(blocks(snapshot, items=["pack.spread"])["blocks"]["pack.spread"]["main"]["pairs"]) == 20
    assert len(blocks(snapshot, items=["pack.spread"], rule={"top": 50})["blocks"]["pack.spread"]["main"]["pairs"]) == 21
    assert all(row["x"]["samplesHours"] == [1] for row in measures["pack.spread"]["main"]["rows"].values())
    assert {row["x"]["stickerIds"][0] for row in measures["pack.spread"]["main"]["rows"].values()} == {
        "%032x" % index for index in range(21)
    }
    assert measures["pack.space"]["main"]["rows"]["."]["v"] == 21*(1234+2234)
    details = {row["key"]: row["cell"] for row in measures["pack.space"]["main"]["detail"]}
    assert details["unique"]["v"] == 21*2234
    assert not blocks(snapshot, items=["pack.favorite"])["blocks"]["pack.favorite"]["main"]["rows"]
    adjusted = session.run("lower-threshold", previous=snapshot, item_ids=items,
                           changes={"pack.favorite": {"threshold.pack.favorite_min": 1}})
    assert len(blocks(adjusted, items=["pack.favorite"])["blocks"]["pack.favorite"]["main"]["rows"]) > 0
    assert adjusted["measures"]["pack.top"] == measures["pack.top"]
    assert measures["pack.favorite"]["main"]["rows"]["10001"]["v"] == adjusted["measures"]["pack.favorite"]["main"]["rows"]["10001"]["v"] == 1
    public = apply_analysis_privacy(snapshot, PrivacyPolicy.from_mode("public"), schemas_for_analysis(snapshot))
    view = blocks(public, items=["pack.spread"])["blocks"]["pack.spread"]["main"]
    assert all(row["a_name"].startswith("群友") and row["b_name"].startswith("群友") for row in view["pairs"])
    assert all("10001" not in row["x"]["members"] for row in public["measures"]["pack.top"]["main"]["rows"].values())


def test_calendar_years_and_global_new_image_definition_are_preserved(tmp_path):
    messages = [msg(msg_id="first", seq=1, ts=stamp("2025-01-01T00:00:00"), sender=user("10001", "甲"),
                    elements=[image_element("sticker")]),
                msg(msg_id="reuse", seq=2, ts=stamp("2026-01-01T00:00:00"), sender=user("10002", "乙"),
                    elements=[image_element("sticker")])]
    snapshot = session_for(tmp_path, messages).run("calendar", item_ids=["pack.timeline"])
    output = snapshot["measures"]["pack.timeline"]
    assert set(output["main"]["rows"]) == {"2025-01", "2026-01"}
    assert output["main"]["rows"]["2025-01"]["x"]["new"] == 1
    assert output["main"]["rows"]["2026-01"]["x"]["new"] == 0
    assert output["personal"]["rows"]["10002"]["x"]["groupNew"] == 0
    assert "当月全群新增" in output["personal"]["rows"]["10002"]["d"]


def test_personal_top_sticker_retains_full_resource_identity(tmp_path):
    tokens = ["12345678" + suffix * 24 for suffix in ("a", "b")]
    messages = [msg(msg_id=str(i), seq=i, ts=stamp("2026-01-01T00:00:00") + i,
                    sender=user(str(10001 + i), "成员"),
                    elements=[image_element("sticker", md5=token)])
                for i, token in enumerate(tokens)]
    snapshot = session_for(tmp_path, messages).run("identity", item_ids=["pack.top"])
    output = snapshot["measures"]["pack.top"]
    assert set(output["main"]["rows"]) == set(tokens)
    assert {r["x"]["md5"] for r in output["personal"]["rows"].values()} == set(tokens)
