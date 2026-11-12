"""Media/record facts keep typed participants, calendar years and full details."""

from copy import deepcopy
from pathlib import Path

from app.declare.analysis import validate_analysis
from app.declare.privacy import schemas_for_analysis
from app.declare.registry import ITEMS_BY_ID
from app.ingest.analysis_privacy import apply_analysis_privacy
from app.ingest.identity import build_identity_index
from app.ingest.privacy import PrivacyPolicy
from app.ingest.qce import load_export
from app.measure import runtime
from app.measure.analysis import AnalysisSession
from app.measure.context import InsightContext
from app.view.blocks import blocks
from tests._helpers import (
    msg,
    user,
    text_element,
    image_element,
    file_element,
    face_element,
    market_face_element,
    reply_element,
    write_export,
)
from tests.measure.test_lifecycle_facts import stamp


def test_media_and_records_retain_observations_and_derive_private_labels(tmp_path):
    early, late = stamp("2025-01-01T12:00:00"), stamp("2026-01-01T12:00:00")
    messages = [
        msg(
            msg_id="old",
            seq=1,
            ts=early,
            sender=user("10001", "同名"),
            elements=[
                text_element("长消息内容" * 40),
                image_element(size=2 * 1024 * 1024),
                file_element("私密文件.pdf", 4 * 1024 * 1024),
                face_element("1", "/笑"),
                market_face_element(),
            ],
        )
    ]
    messages.extend(
        msg(
            msg_id=str(index),
            seq=index + 1,
            ts=late,
            sender=user(str(10000 + index), "同名"),
            elements=[text_element("重复文本 😀😀😀")],
        )
        for index in range(1, 9)
    )
    messages.append(
        msg(
            msg_id="reply",
            seq=10,
            ts=late + 60000,
            sender=user("10002", "同名"),
            elements=[
                reply_element("old", "10001", "同名"),
                image_element(size=512),
                face_element("1", "[笑]"),
                market_face_element(),
            ],
        )
    )
    export = load_export(str(write_export(tmp_path, messages)))
    session = AnalysisSession(export, build_identity_index(export.messages), "media-record-fixture")
    items = [
        item.id
        for item in ITEMS_BY_ID.values()
        if item.domain in ("media", "rec", "hist", "face", "market")
    ]
    snapshot = session.run("records", item_ids=items)
    assert all(row["status"] == "ok" for row in snapshot["results"].values()), session.engine.errors
    measures = snapshot["measures"]
    assert set(measures["media.spaceTrend"]["main"]["rows"]) == {"2025-01", "2026-01"}
    assert set(measures["hist.types"]["main"]["rows"]) == {"2025-01", "2026-01"}
    assert sum(row["v"] for row in measures["hist.types"]["main"]["rows"].values()) == len(messages)
    assert len(measures["rec.sameSecond"]["main"]["rows"]["."]["x"]["members"]) == 8
    assert measures["media.fileSize"]["main"]["rows"]["10001"]["x"]["filename"] == "私密文件.pdf"
    assert measures["media.biggest"]["main"]["rows"]["."]["v"] == 2 * 1024 * 1024
    assert measures["media.dedup"]["main"]["rows"]["."]["x"]["ratio"] == 0.5
    face = measures["face.top"]["main"]["rows"]["笑"]
    assert face["v"] == 2 and face["x"]["users"] == 2
    view = blocks(snapshot, items=items)["blocks"]
    assert "2 人用过" in view["face.top"]["main"]["rows"][0]["display"]
    assert view["media.biggest"]["main"]["display"] == "2.0 MB"
    assert (
        next(row for row in view["media.dedup"]["main"]["detail"] if row["key"] == "ratio")[
            "display"
        ]
        == "50.0%"
    )
    before = deepcopy(snapshot)
    public = apply_analysis_privacy(
        snapshot, PrivacyPolicy.from_mode("public"), schemas_for_analysis(snapshot)
    )
    validate_analysis(public)
    aliases = {raw["pid"]: new["pid"] for raw, new in zip(snapshot["roster"], public["roster"])}
    public_view = blocks(public, items=items)["blocks"]
    necro = public_view["hist.necro"]["main"]
    assert necro["who"] == aliases["10001"]
    assert necro["text"].startswith(aliases["10002"] + " 隔了")
    assert public_view["media.biggest"]["main"]["who"] == aliases["10001"]
    assert len(public_view["rec.sameSecond"]["main"]["members"]) == 8
    assert "同名" not in public_view["rec.sameSecond"]["main"]["who"]
    assert "私密文件.pdf" not in str(public["measures"])
    assert snapshot == before


def test_migrated_media_record_and_face_domains_do_not_construct_payloads(monkeypatch):
    import importlib

    def forbidden(*args, **kwargs):
        raise AssertionError("Facts must not construct a presentation or ledger")

    monkeypatch.setattr(runtime, "emit_calculator_result", forbidden, raising=False)
    monkeypatch.setattr(InsightContext, "offer", forbidden, raising=False)
    domains = ("media", "rec", "hist", "face", "market", "life")
    for domain in (value for value in domains if value != "media"):
        module = importlib.import_module(
            "app.measure.recipe_history"
            if domain == "hist"
            else "app.measure.recipe_records"
            if domain == "rec"
            else "app.measure.recipe_calendar"
            if domain == "life"
            else "app.measure.recipe_" + domain
            if domain in ("face", "market")
            else "app.measure.domains." + domain
        )
        for name in (
            "hand",
            "rank_payload",
            "rank_rows",
            "keyed_rows",
            "record_payload",
            "dist_payload",
            "series_payload",
            "stat_payload",
            "cloud_payload",
        ):
            if hasattr(module, name):
                monkeypatch.setattr(module, name, forbidden)
    path = Path(__file__).resolve().parents[2] / "templates/_toolkit/dataset/corpus.json"
    export = load_export(str(path))
    session = AnalysisSession(export, build_identity_index(export.messages), "independent-domains")
    items = [item.id for item in ITEMS_BY_ID.values() if item.domain in domains]
    snapshot = session.run("independent", item_ids=items)
    assert all(row["status"] == "ok" for row in snapshot["results"].values()), session.engine.errors
