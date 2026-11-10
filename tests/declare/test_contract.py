"""Catalog contracts protect the separation of declarations from computation."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

from app.declare.analysis import fingerprint, validate_cell
from app.declare.params import effective_values
from app.declare.registry import ITEMS, ITEMS_BY_ID
from app.declare.sources import effective_keys


def test_catalog_import_does_not_load_algorithms():
    source = "import sys; import app.declare.registry; import app.declare.params; assert not any(n.startswith(('app.core', 'app.measure', 'jieba')) for n in sys.modules)"
    subprocess.run([sys.executable, "-c", source], check=True)


def test_all_existing_insights_survive_catalog_split():
    original = json.loads((Path(__file__).resolve().parents[2] / "migration/catalog-baseline.json").read_text(encoding="utf-8"))
    assert set(ITEMS_BY_ID) == {row["id"] for row in original}
    for old in original:
        new = ITEMS_BY_ID[old["id"]]
        if old["id"] == "cmp.halfYear":
            # Confirmed wording correction: retain the actual period-halving
            # algorithm without implying January–June versus July–December.
            assert new.name == "前半段 vs 后半段"
            assert new.grade == old["tier"]
        elif old["id"] == "cross.deadAirBond":
            assert new.name == "高低冷场率对比"
            assert new.grade == old["tier"]
        else:
            assert (new.name, new.desc, new.grade) == (old["name"], old["desc"], old["tier"])
        assert "main" in new.outputs
        effective_values(effective_keys(new))


def test_double_subject_outputs_have_distinct_addresses():
    item = ITEMS_BY_ID["meme.hot"]
    assert item.outputs["main"].subject == "group"
    assert item.outputs["personal"].subject == "person"
    with pytest.raises(TypeError):
        item.outputs["personal"] = item.outputs["main"]


@pytest.mark.parametrize("cell", [{}, {"v": True}, {"v": float("nan")}, {"n": -1},
    {"state": "insufficient", "n": 3}, {"state": "insufficient", "n": 8, "minN": 5}])
def test_invalid_facts_rejected(cell):
    with pytest.raises(ValueError):
        validate_cell(cell)


def test_fingerprint_ignores_mapping_insertion_order():
    assert fingerprint({"a": 1, "b": [2, 3]}) == fingerprint({"b": [2, 3], "a": 1})


def test_joint_night_and_sample_validation():
    with pytest.raises(ValueError):
        effective_values(("night.start_hour", "night.end_hour"), changes={"night.start_hour": 4, "night.end_hour": 4})
    assert len(ITEMS) == 207
