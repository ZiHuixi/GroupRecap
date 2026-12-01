"""Discovery diagnostics remain complete, serializable facts below display cutoffs."""
import json
from collections import Counter
from types import SimpleNamespace

from app.declare.analysis import validate_analysis
from app.declare.privacy import schemas_for_analysis
from app.ingest.analysis_privacy import apply_analysis_privacy
from app.ingest.identity import build_identity_index
from app.ingest.privacy import PrivacyPolicy
from tests.fixture_messages import load_export
from app.measure.analysis import AnalysisSession
from app.measure.metric_language import cloud
from app.measure.recipe_language import language_recipe
from app.measure.toolkit.words import WordMiningResult
from app.view.blocks import blocks
from tests._helpers import msg, user, text_element, write_export


def result(applied):
    evidence = dict(freq=12, documentFreq=4, minPMI=3.5, leftEntropy=1.5,
                    rightEntropy=2.0, leftAccessorVariety=3, rightAccessorVariety=4)
    return WordMiningResult(
        discovered={"星际鲸落"}, merged={},
        word_freq=Counter({"聊天": 30, **({"星际鲸落": applied} if applied else {})}),
        word_forms={"星际鲸落": Counter({"星际鲸落": applied})},
        word_contributors={}, word_samples={}, discovery_evidence={"星际鲸落": evidence})


def test_cloud_keeps_discovery_evidence_beyond_visible_top_and_for_both_outputs():
    metric = cloud(SimpleNamespace(raw=result(3), dedup=result(0)), settings=(), keep=1)
    assert metric["main"]["entries"][0][0] == "聊天"
    for output, applied in (("main", 3), ("dedup", 0)):
        row = metric[output]
        assert len(row["discoveryEvidence"]) == 1
        assert row["discoveryEvidence"][0]["text"] == "星际鲸落"
        assert row["discoveryEvidence"][0]["appliedCount"] == applied
        assert dict(row["discoverySummary"]) == dict(discovered=1, applied=int(applied > 0),
                                                     unapplied=int(applied == 0))


def test_cloud_recipe_converts_immutable_diagnostics_to_json_facts():
    metric = cloud(SimpleNamespace(raw=result(3), dedup=result(0)), settings=(), keep=1)

    class Output:
        facts_by_output = {}

        def facts(self, output, **facts):
            self.facts_by_output[output] = facts

        def group(self, *args, **kwargs):
            pass

    output = Output()
    language_recipe("cloud", metric, SimpleNamespace(message_facts=SimpleNamespace(rows=())), output)
    restored = json.loads(json.dumps(output.facts_by_output, ensure_ascii=False))
    assert restored["main"]["discoveryEvidence"][0]["appliedCount"] == 3
    assert restored["dedup"]["discoverySummary"]["unapplied"] == 1


def integrated_session(tmp_path, settings=None):
    # Candidate is also a nickname: lexical content must not become an identity ref.
    candidate = "星际鲸落者"
    left, right = "春夏秋冬", "天地玄黄"
    messages = [msg(msg_id=str(index), seq=index + 1,
                    ts=1793080800000 + index * 3600000,
                    sender=user(str(10001 + index % 3), candidate),
                    elements=[text_element(left[index % 4] + candidate + right[index % 4])])
                for index in range(32)]
    export = load_export(str(write_export(tmp_path, messages)))
    return AnalysisSession(export, build_identity_index(export.messages), "word-evidence-integration",
                           input_settings=settings), candidate


def run_cloud(session, name):
    snapshot = session.run(name, item_ids=["word.cloud"], changes={
        "word.cloud": {"analyze.collapse_repeats": True, "words.new_word_min_freq": 2,
                       "words.pmi_threshold": 0, "words.entropy_threshold": .1}})
    assert not session.engine.errors, session.engine.errors
    return snapshot


def test_full_analysis_keeps_evidence_but_views_omit_it_and_public_privacy_preserves_vocabulary(tmp_path):
    session, candidate = integrated_session(tmp_path)
    snapshot = run_cloud(session, "word-evidence")
    view = blocks(snapshot, items=["word.cloud"], output="*")
    assert not view["diagnostics"]
    for output in ("main", "dedup"):
        facts = snapshot["measures"]["word.cloud"][output]["facts"]
        assert candidate in {row["text"] for row in facts["discoveryEvidence"]}
        assert facts["discoverySummary"]["discovered"] >= 1
        assert "discoveryEvidence" not in view["blocks"]["word.cloud"][output].get("facts", {})
    assert "discoveryEvidence" not in json.dumps(view)

    public = apply_analysis_privacy(snapshot, PrivacyPolicy.from_mode("public"), schemas_for_analysis(snapshot))
    validate_analysis(public)
    assert all(row["pid"].startswith("群友") and row["name"] != candidate for row in public["roster"])
    for output in ("main", "dedup"):
        assert public["measures"]["word.cloud"][output]["facts"] == snapshot["measures"]["word.cloud"][output]["facts"]
        assert all("sample" not in row.get("x", {}) for row in public["measures"]["word.cloud"][output]["rows"].values())


def test_exclusion_prunes_internal_and_emitted_diagnostics_for_raw_and_dedup(tmp_path):
    session, candidate = integrated_session(tmp_path)
    baseline = run_cloud(session, "before-exclusion")
    assert candidate in {row["text"] for row in baseline["measures"]["word.cloud"]["main"]["facts"]["discoveryEvidence"]}
    excluded, _ = integrated_session(tmp_path, {"excludedWords": [candidate]})
    snapshot = run_cloud(excluded, "after-exclusion")
    for output in ("main", "dedup"):
        measure = snapshot["measures"]["word.cloud"][output]
        assert candidate not in measure["rows"]
        assert candidate not in {row["text"] for row in measure["facts"]["discoveryEvidence"]}
    # Inspect both branch results, independently of the serialized cloud fact projection.
    from app.declare.params import effective_values
    from app.declare.registry import ITEMS_BY_ID
    from app.declare.sources import effective_keys
    values = effective_values(effective_keys(ITEMS_BY_ID["word.cloud"]))
    values.update(snapshot["params"]["word.cloud"])
    sources, _ = excluded.preprocessing.graph.resolve(("word_freq",), values, "after-exclusion")
    for mining in (sources["word_freq"].raw, sources["word_freq"].dedup):
        assert mining is not None
        assert candidate not in mining.discovery_evidence
        assert candidate not in mining.applied_terms
        assert candidate not in mining.unapplied_discovered
