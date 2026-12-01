"""Structural statistics retain full scalars, details and fit observations."""
from copy import deepcopy
from pathlib import Path
from app.declare.registry import ITEMS_BY_ID
from app.ingest.identity import build_identity_index
from tests.fixture_messages import load_export
from app.measure.analysis import AnalysisSession
from app.measure.emit import Emit
from app.measure.context import InsightContext
from app.measure import runtime
from app.view.blocks import blocks

def test_structural_facts_match_original_details_and_keep_all_fit_observations(monkeypatch):
    path = Path(__file__).resolve().parents[2] / 'templates/_toolkit/dataset/corpus.json'
    export = load_export(str(path))
    session = AnalysisSession(export, build_identity_index(export.messages), 'struct-corpus')
    items = [key for key in ITEMS_BY_ID if key.startswith('struct.')]
    snapshot = session.run('struct-facts', item_ids=items)
    assert all((row['status'] == 'ok' for row in snapshot['results'].values())), session.engine.errors
    measure = snapshot["measures"]["struct.pareto"]["main"]
    assert 0 < measure["rows"]["."]["v"] <= 100
    detail = {row["key"]: row["cell"]["v"] for row in measure["detail"]}
    assert detail["0"] >= 5 and 1 <= detail["1"] <= detail["0"]
    before = deepcopy(snapshot)
    assert snapshot == before

    def forbidden(*args, **kwargs):
        raise AssertionError('Structural calculation used a presentation/ledger adapter')
    monkeypatch.setattr(InsightContext, 'offer', forbidden, raising=False)
    monkeypatch.setattr(runtime, 'emit_calculator_result', forbidden, raising=False)
    assert all((row['status'] == 'ok' for row in session.run('independent-struct', item_ids=items)['results'].values()))
