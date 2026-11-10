"""Text rows keep message identity after textless messages have been removed."""
from collections import Counter, defaultdict
import math

from app.declare.params import effective_values
from app.declare.registry import ITEMS_BY_ID
from app.declare.sources import effective_keys
from app.ingest.identity import build_identity_index
from app.ingest.qce import load_export
from app.measure.analysis import AnalysisSession
from app.measure.context import cjk_count, is_punct_only
from tests._helpers import msg, user, text_element, image_element, reply_element, write_export


CORRECTED_WORD_ITEMS = {"word.density", "word.repeatInMsg", "word.punctOnly", "word.habit", "play.undercover"}


def assert_word_source_alignment(snapshot, session):
    for item_id in ("word.density", "word.repeatInMsg", "word.punctOnly"):
        item = ITEMS_BY_ID[item_id]
        params = effective_values(effective_keys(item))
        sources, _ = session.preprocessing.graph.resolve(item.sources, params, "independent-alignment")
        messages = sources["messages"].kept
        identities = [session.identity.key_of(message.sender) for message in messages if message.text]
        rows = snapshot["measures"][item_id]["main"]["rows"]
        counts, characters = Counter(), Counter()
        if item_id == "word.punctOnly":
            for pid, message in zip(identities, (message for message in messages if message.text)):
                counts[pid] += int(is_punct_only(message.text))
        else:
            data = sources["tokens"]
            assert identities == data.keys
            for pid, text, tokens in zip(data.keys, data.texts, data.tokens):
                eligible = [token for token in tokens if token and not is_punct_only(token)]
                if item_id == "word.density":
                    counts[pid] += len(eligible)
                    characters[pid] += cjk_count(text)
                else:
                    counts[pid] += int(max(Counter(eligible).values(), default=0) >= params["threshold.word.repeat_in_msg_min"])
        for pid, cell in rows.items():
            if cell.get("state") == "insufficient":
                continue
            if item_id == "word.density":
                expected = counts[pid]/characters[pid] if characters[pid] >= params["threshold.word.density_min_chars"] else 0
            else:
                expected = counts[pid]
            assert cell.get("v", 0) == expected, (item_id, pid)
    assert_undercover_source_alignment(snapshot, session)


def assert_undercover_source_alignment(snapshot, session):
    item_id = "play.undercover"
    item = ITEMS_BY_ID[item_id]
    params = snapshot["params"][item_id]
    sources, _ = session.preprocessing.graph.resolve(item.sources, params, "independent-undercover")
    data = sources["word_freq"].raw.word_freq
    token_source, _ = session.preprocessing.graph.resolve(("tokens",), params, "independent-undercover")
    tokens = token_source["tokens"]
    profiles = defaultdict(Counter)
    for pid, words in zip(tokens.keys, tokens.tokens):
        profiles[pid].update(word for word in words if len(word) >= 2)
    speech = Counter(session.identity.key_of(message.sender) for message in sources["messages"].kept)
    for pid, cell in snapshot["measures"][item_id]["main"]["rows"].items():
        profile = profiles[pid]
        assert cell["x"]["messages"] == speech[pid]
        assert cell["x"]["words"] == sum(profile.values())
        if "v" not in cell:
            continue
        assert cell["n"] == speech[pid] >= params["threshold.play.undercover_min_messages"]
        expected = sum(count/sum(profile.values()) * math.log((count/sum(profile.values())) /
                       (data[word]/sum(data.values()) if data.get(word, 0) > 0 else 1e-9))
                       for word, count in profile.items())
        assert cell["v"] == round(expected, 4)


def test_mixed_image_and_text_messages_do_not_shift_ownership(tmp_path):
    messages = [msg(msg_id="image", seq=1, ts=1793080800000, sender=user("10001", "图片成员"), elements=[image_element()]),
                msg(msg_id="text", seq=2, ts=1793080860000, sender=user("10002", "文字成员"), elements=[text_element("苹果 " * 260)]),
                msg(msg_id="image2", seq=3, ts=1793080920000, sender=user("10001", "图片成员"), elements=[image_element()]),
                msg(msg_id="punct", seq=4, ts=1793080980000, sender=user("10002", "文字成员"), elements=[text_element("？？？")])]
    export = load_export(str(write_export(tmp_path, messages)))
    session = AnalysisSession(export, build_identity_index(export.messages), "alignment-fixture")
    items = ["word.density", "word.repeatInMsg", "word.punctOnly"]
    snapshot = session.run("aligned", item_ids=items, changes={"word.punctOnly": {"samples.minimum": 1}})
    assert snapshot["measures"]["word.repeatInMsg"]["main"]["rows"]["10002"]["v"] == 1
    assert snapshot["measures"]["word.repeatInMsg"]["main"]["rows"]["10001"]["v"] == 0
    assert snapshot["measures"]["word.punctOnly"]["main"]["rows"]["10002"]["v"] == 1
    assert snapshot["measures"]["word.density"]["main"]["rows"]["10002"]["v"] > 0
    assert snapshot["measures"]["word.density"]["main"]["rows"]["10001"]["v"] == 0


def test_insufficient_reply_and_typing_states_keep_actual_sample_counts(tmp_path):
    messages = [msg(msg_id=str(index), seq=index+1, ts=1793080800000+index*10000,
                    sender=user("10001", "甲"), elements=[text_element("正常消息")]) for index in range(3)]
    messages.append(msg(msg_id="reply", seq=4, ts=1793080830000, sender=user("10002", "乙"),
                        elements=[text_element("回复"), reply_element("0", "10001", "甲")]))
    export = load_export(str(write_export(tmp_path, messages)))
    session = AnalysisSession(export, build_identity_index(export.messages), "sample-count-fixture")
    snapshot = session.run("samples", item_ids=["msg.latency", "msg.typing"])
    for item_id, count in (("msg.latency", 1), ("msg.typing", 2)):
        cell = snapshot["measures"][item_id]["main"]["rows"]["10001"]
        assert cell["state"] == "insufficient" and cell["n"] == count and cell["minN"] >= 5
