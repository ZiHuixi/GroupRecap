"""Unicode facts preserve identities and the full glyph pool before presentation."""
from copy import deepcopy

import pytest

from app.compose.paint import available, paint
from app.declare.analysis import validate_analysis
from app.declare.registry import ITEMS_BY_ID
from app.ingest.identity import build_identity_index
from app.ingest.qce import load_export
from app.measure.analysis import AnalysisSession
from app.measure.emit import Emit
from app.view.blocks import blocks
from app.view.personal import personal
from app.view.legacy_persons import persons
from app.view.report import report
from tests._helpers import msg, user, text_element, face_element, write_export


ITEMS = ["emoji.count", "emoji.top", "emoji.mood", "emoji.diversity", "emote.count"]


def session_for(tmp_path, texts):
    messages = [msg(msg_id=str(index), seq=index, ts=1793080800000 + index * 60000, sender=user(pid, "同名"),
                    elements=[text_element(text), face_element()])
                for index, (pid, text) in enumerate(texts, 1)]
    export = load_export(str(write_export(tmp_path, messages)))
    return AnalysisSession(export, build_identity_index(export.messages), "unicode-fixture")


def test_same_names_do_not_merge_and_non_users_retain_zero(tmp_path):
    session = session_for(tmp_path, [("10001", "😀😀😁"), ("10002", "😁"), ("10003", "普通文字")])
    result = session.run("same-name", item_ids=ITEMS)
    assert all(row["status"] == "ok" for row in result["results"].values()), session.engine.errors
    rows = result["measures"]["emoji.count"]["main"]["rows"]
    assert {pid: cell["v"] for pid, cell in rows.items()} == {"10001": 3, "10002": 1, "10003": 0}
    assert {pid: cell["v"] for pid, cell in result["measures"]["emote.count"]["main"]["rows"].items()} == {"10001": 4, "10002": 2, "10003": 1}
    top = result["measures"]["emoji.top"]
    assert top["main"]["subject"] == "group"
    assert top["main"]["rows"]["😁"]["x"]["users"] == 2
    assert top["personal"]["rows"]["10001"]["x"]["glyph"] == "😀"
    assert top["personal"]["rows"]["10003"]["v"] == 0
    # Simple Unicode measures do not inherit presentation knobs from the old
    # monolithic emoji source, nor build that source as an incidental dependency.
    assert all("emoji" not in ITEMS_BY_ID[item_id].sources for item_id in ITEMS)
    assert "emoji.top_n" not in result["params"]["emoji.top"]


def test_diversity_uses_all_glyphs_instead_of_the_old_120_row_display_cap(tmp_path):
    glyphs = [chr(code) for code in range(0x1F600, 0x1F650)] + [chr(code) for code in range(0x1F680, 0x1F6C0)]
    assert len(glyphs) == 144
    session = session_for(tmp_path, [("10001", "".join(glyphs)), ("10002", glyphs[0] * 10)])
    result = session.run("complete", item_ids=ITEMS)
    facts = result["measures"]["emoji.diversity"]["main"]["facts"]
    assert facts["occurrences"] == 154 and facts["distinct"] == 144
    assert facts["top30Share"] == pytest.approx(40 / 154)
    assert sum(cell["v"] for cell in result["measures"]["emoji.diversity"]["main"]["rows"].values()) == 154
    assert len(result["measures"]["emoji.top"]["main"]["rows"]) == 144
    assert len(blocks(result, items=["emoji.top"])["blocks"]["emoji.top"]["main"]["rows"]) == 50
    assert len(blocks(result, items=["emoji.top"], rule={"top": 200})["blocks"]["emoji.top"]["main"]["rows"]) == 144
    bins = blocks(result, items=["emoji.diversity"])["blocks"]["emoji.diversity"]["main"]["bins"]
    assert [row["key"] for row in bins] == ["top10", "next20", "rest"]


def test_initial_person_only_snapshot_keeps_its_meaning_without_changing_facts(tmp_path):
    session = session_for(tmp_path, [("10001", "😀😀"), ("10002", "😁")])
    current = session.run("current", item_ids=["emoji.top"])
    historical = deepcopy(current)
    historical["results"]["emoji.top"]["outputRevisions"] = {"main": 1}
    historical["measures"]["emoji.top"] = {"main": deepcopy(current["measures"]["emoji.top"]["personal"])}
    original = deepcopy(historical)
    validate_analysis(historical)
    view = blocks(historical, items=["emoji.top"])
    assert view["blocks"]["emoji.top"]["main"]["rows"][0]["key"] == "10001"
    assert view["diagnostics"] == [{"itemId": "emoji.top", "code": "legacy_personal_only"}]
    assert personal(historical, "10001")["cells"]["emoji.top"]["personal"]["v"] == 2
    assert persons(historical)["cells"]["emoji.top"]["v"] == [2, 1]
    assert report(historical)["blocks"]["items"]["emoji.top"]["scope"] == "person"
    assert "全群排行需重新分析" in report(historical)["meta"]["warnings"][0]
    ref = {"itemId": "emoji.top", "outputId": "main"}
    assert available(historical, ref)
    assert not available(historical, {**ref, "outputId": "personal"})
    manifest = {"modules": {"rank": {"accepts": ["prim:rank"]}}}
    assert paint(manifest, historical, {"module": "rank", "source": ref})["payload"]["rows"][0]["key"] == "10001"
    assert historical == original
    rerun = session.run("rerun", previous=historical, item_ids=["emoji.top"])
    assert rerun["measures"]["emoji.top"] == current["measures"]["emoji.top"]

    # Only the registered old shape is readable; this does not permit missing
    # current outputs, future revisions or group cells disguised as old facts.
    for revision, subject in ((2, "person"), (999, "person"), (1, "group")):
        broken = deepcopy(historical)
        broken["results"]["emoji.top"]["outputRevisions"]["main"] = revision
        broken["measures"]["emoji.top"]["main"]["subject"] = subject
        with pytest.raises(ValueError):
            validate_analysis(broken)
    with pytest.raises(ValueError, match="subject"):
        Emit(ITEMS_BY_ID["emoji.top"], ["10001"]).person("main", "10001", v=2)
