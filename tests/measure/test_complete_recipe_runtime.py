"""Full-catalog boundaries, exact shared algorithms and parameter isolation."""

from dataclasses import replace
from types import SimpleNamespace
import math
import random

import pytest

from app.declare.recipes import RECIPES
from app.declare.registry import ITEMS_BY_ID
from app.measure.runtime import validate_runtime
from app.measure.metric_members import member_twins
from app.measure.toolkit.matching import PhraseMatcher
from tests.fixture_messages import load_export
from tests._helpers import msg, user, text_element, write_export


def test_all_observations_use_recipes_and_metric_code_cannot_emit():
    from pathlib import Path
    import ast

    validate_runtime()
    assert set(RECIPES) == set(ITEMS_BY_ID)
    for path in (Path(__file__).resolve().parents[2] / "app/measure").glob("metric_*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        assert not any(
            isinstance(node, ast.Attribute)
            and node.attr in ("facts", "group", "person", "detail", "edge")
            and isinstance(node.value, ast.Name)
            and node.value.id == "out"
            for node in ast.walk(tree)
        ), path


def test_overlapping_phrase_matches_count_once_per_message():
    matcher = PhraseMatcher(["aba", "ba", "a", "哈哈", "哈哈哈", "aba", ""])
    assert matcher.matches("ababa 哈哈哈哈") == {"a", "aba", "ba", "哈哈", "哈哈哈"}
    assert not matcher.matches("xyz")
    rng = random.Random(12)
    phrases = {"".join(rng.choices("abcd", k=rng.randint(1, 8))) for _ in range(90)}
    matcher = PhraseMatcher(phrases)
    for _ in range(50):
        text = "".join(rng.choices("abcd", k=100))
        assert matcher.matches(text) == {p for p in phrases if p in text}


def test_exact_twin_search_matches_brute_force_and_keeps_wider_cohort():
    rng = random.Random(4)
    people = {
        str(i): dict(
            count=100 + i,
            chars=rng.randint(500, 10000),
            images=rng.randint(0, 60),
            stickers=rng.randint(0, 30),
            faces=rng.randint(0, 80),
            market=0,
            hours=[rng.randint(0, 10) for _ in range(24)],
            replies=rng.randint(0, 30),
            mentions=rng.randint(0, 25),
            links=rng.randint(0, 8),
            days=set(range(rng.randint(1, 30))),
            sort_key=str(i).zfill(5),
        )
        for i in range(40)
    }
    people["40"] = dict(people["1"], sort_key="00040")
    people["41"] = dict(people["1"], sort_key="00041")
    metric = member_twins(SimpleNamespace(people=people), minimum=100, top=10, start=0, end=6)
    assert len(metric["reference"]) == 10 and len(metric["nearest"]) == 42
    normal = {
        pid: [(v - metric["means"][i]) / metric["deviations"][i] for i, v in enumerate(vector)]
        for pid, vector in metric["vectors"].items()
    }
    for pid, vector in normal.items():
        expected = min(
            (math.dist(vector, other), target) for target, other in normal.items() if target != pid
        )
        assert metric["nearest"][pid] == round(expected[0], 3)
        assert metric["partners"][pid] == expected[1]


def test_single_export_sort_is_chronological_and_stable_for_equal_times(tmp_path):
    messages = [
        msg(
            msg_id=str(i),
            seq=i + 1,
            ts=ts,
            sender=user("10001", "甲"),
            elements=[text_element("正文")],
        )
        for i, ts in enumerate((3000, 1000, 2000, 1000))
    ]
    export = load_export(str(write_export(tmp_path, messages)))
    assert [m.message_id for m in export.messages] == ["1", "3", "2", "0"]


def test_recipe_binding_dependencies_are_checked(monkeypatch):
    import app.declare.recipes as declarations

    recipe = RECIPES["time.night"]
    broken = replace(recipe, arguments=(("start", "@word_pairs"), ("end", 6)))
    monkeypatch.setattr(declarations, "RECIPES", {**RECIPES, recipe.id: broken})
    with pytest.raises(ValueError, match="binding source is not declared"):
        declarations.validate_recipes()


def test_surge_equal_standardized_peaks_use_count_then_word_not_float_noise():
    from app.measure.metric_language import surge

    # Every word occurs on one of ten days. Their z scores are all exactly 3
    # mathematically, even though cancellation can change floating point bits.
    def result(words):
        data = SimpleNamespace(
            daily={}, personal_daily={"p": dict(words)}, first_last={"p": (0, 9)}
        )
        return surge(data, start_day=0, end_day=9, minimum=1, z_limit=2, personal_minimum=1)[1]["p"]

    words = [("z", {2: 5}), ("a", {2: 5}), ("b", {2: 1})]
    assert result(words)["word"] == result(reversed(words))["word"] == "a"
