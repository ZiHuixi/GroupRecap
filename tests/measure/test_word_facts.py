"""Word observations keep full pools and parameterized extraction before views."""

from pathlib import Path
from copy import deepcopy
from dataclasses import replace

from app.declare.registry import ITEMS_BY_ID
from app.ingest.identity import build_identity_index
from tests.fixture_messages import load_export
from app.measure import runtime
from app.measure.analysis import AnalysisSession
from app.measure.context import InsightContext
from app.view.blocks import blocks
from app.view.present import present
from tests._helpers import msg, user, text_element, image_element, write_export


def test_personal_pair_representative_is_stable_when_counts_tie(monkeypatch):
    from types import SimpleNamespace
    import app.measure.recipe_language as domain
    readings = []
    monkeypatch.setattr(domain, 'write_projection', lambda ctx, out, compute, **kwargs:
        readings.append(compute('member')))
    for phrases in (('银河证据', '星际统计'), ('星际统计', '银河证据')):
        counts = {phrase: 4 for phrase in phrases}
        counts['低频表达'] = 1
        domain.language_recipe('pairs', {'member': counts}, SimpleNamespace(word_pairs=()), None)
    assert readings[0] == readings[1]
    assert readings[0][0] == 3 and readings[0][2] == {'pairs': 3, 'best': '星际统计'}


def test_cloud_pool_and_kaomoji_length_are_independent_of_display_limits(tmp_path):
    words = ["A" + chr(65 + index // 26) + chr(65 + index % 26) for index in range(100)]
    face = "(" + "☆" * 16 + ")"
    messages = [
        msg(
            msg_id="text",
            seq=1,
            ts=1793080800000,
            sender=user("10001", "甲"),
            elements=[text_element(" ".join(words) + " " + face)],
        )
    ]
    export = load_export(str(write_export(tmp_path, messages)))
    session = AnalysisSession(export, build_identity_index(export.messages), "word-pool")
    original = session.run("default", item_ids=["word.abbrev", "word.kaomoji"])
    assert len(original["measures"]["word.abbrev"]["main"]["rows"]) == 100
    assert (
        len(blocks(original, items=["word.abbrev"])["blocks"]["word.abbrev"]["main"]["words"]) == 80
    )
    assert (
        len(
            blocks(original, items=["word.abbrev"], rule={"top": 200})["blocks"]["word.abbrev"][
                "main"
            ]["words"]
        )
        == 100
    )
    assert not original["measures"]["word.kaomoji"]["main"]["rows"]
    adjusted = session.run(
        "longer",
        previous=original,
        item_ids=["word.abbrev", "word.kaomoji"],
        changes={"word.kaomoji": {"threshold.word.kaomoji_max_chars": 20}},
    )
    assert adjusted["measures"]["word.kaomoji"]["main"]["rows"][face]["v"] == 1
    assert adjusted["measures"]["word.abbrev"] == original["measures"]["word.abbrev"]
    assert (
        adjusted["results"]["word.abbrev"]["signature"]
        == original["results"]["word.abbrev"]["signature"]
    )


def test_personal_habits_belong_to_text_sender_after_an_image(tmp_path):
    messages = [
        msg(
            msg_id="image",
            seq=1,
            ts=1793080800000,
            sender=user("10001", "图片成员"),
            elements=[image_element()],
        )
    ]
    messages.extend(
        msg(
            msg_id=str(index),
            seq=index + 1,
            ts=1793080800000 + index * 86400000,
            sender=user("10002", "文字成员"),
            elements=[text_element("苹果 苹果 苹果 香蕉 葡萄 西瓜")],
        )
        for index in range(1, 7)
    )
    export = load_export(str(write_export(tmp_path, messages)))
    session = AnalysisSession(export, build_identity_index(export.messages), "habit-owner")
    snapshot = session.run("habits", item_ids=["word.habit"])
    rows = snapshot["measures"]["word.habit"]["main"]["rows"]
    assert "苹果" in [row["word"] for row in rows["10002"]["x"]["preferences"]]
    assert len(rows["10002"]["x"]["preferences"]) >= 4
    view = blocks(snapshot, items=["word.habit"])["blocks"]["word.habit"]["main"]
    preferred = next(row for row in view["rows"] if row["key"] == "10002")
    assert "苹果" in preferred["display"] and len(preferred["words"]) == 3
    before = deepcopy(snapshot)
    declaration = ITEMS_BY_ID["word.habit"].outputs["main"]
    expanded = present(
        snapshot["measures"]["word.habit"]["main"],
        replace(declaration, format={**declaration.format, "wordsTop": 10}),
        snapshot["roster"],
    )
    assert len(next(row for row in expanded["rows"] if row["key"] == "10002")["words"]) >= 4
    assert snapshot == before
    assert rows["10001"]["state"] == "insufficient" and "x" not in rows["10001"]


def test_complete_word_domain_calculates_without_presentation_helpers(monkeypatch):
    import app.measure.recipe_language as domain

    def forbidden(*args, **kwargs):
        raise AssertionError("Word facts must not construct a ledger or payload")

    monkeypatch.setattr(InsightContext, "offer", forbidden, raising=False)
    monkeypatch.setattr(runtime, "emit_calculator_result", forbidden, raising=False)
    for name in ("hand", "cloud_payload", "person_payload", "pairs_payload", "_word_rows"):
        assert not hasattr(domain, name)
    path = Path(__file__).resolve().parents[2] / "templates/_toolkit/dataset/corpus.json"
    export = load_export(str(path))
    session = AnalysisSession(export, build_identity_index(export.messages), "independent-words")
    items = [item_id for item_id in ITEMS_BY_ID if item_id.startswith("word.")]
    snapshot = session.run("words", item_ids=items)
    assert all(row["status"] == "ok" for row in snapshot["results"].values()), session.engine.errors
