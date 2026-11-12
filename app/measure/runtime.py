"""Validate and compile the single metric/recipe execution path."""

from ..declare.registry import ITEMS_BY_ID
from ..declare.recipes import RECIPES, validate_recipes
from ..declare.metrics import METRICS


def validate_runtime():
    from .metrics import METRIC_EVALUATORS

    validate_recipes()
    if set(METRIC_EVALUATORS) != set(METRICS):
        raise ValueError("Metric implementation/catalog mismatch")
    if set(RECIPES) != set(ITEMS_BY_ID):
        raise ValueError("Recipe/catalog mismatch")


def computations(context_factory):
    from .recipes import computations as compile_recipes

    validate_runtime()
    return compile_recipes(context_factory)
