"""Register direct fact writers and bind their declared source contexts."""
from __future__ import annotations

from importlib import import_module

from ..declare.registry import DOMAIN_ORDER, ITEMS_BY_ID

CALCULATORS = {}


def register_item(item_id, *, context="aggregate"):
    if context not in ("aggregate", "sources"):
        raise ValueError("Unknown calculation context")
    if item_id not in ITEMS_BY_ID:
        raise ValueError("Unrecognized calculator: " + item_id)

    def register(fn):
        if item_id in CALCULATORS:
            raise ValueError("Duplicate calculator: " + item_id)
        CALCULATORS[item_id] = fn
        fn.direct_emit = True
        fn.source_context = context == "sources"
        return fn
    return register


def load_calculators():
    from ..declare.recipes import RECIPES, validate_recipes
    from ..declare.metrics import METRICS
    from .metrics import METRIC_EVALUATORS
    validate_recipes()
    if set(METRIC_EVALUATORS) != set(METRICS):
        raise ValueError("Metric implementation/catalog mismatch")
    for domain in DOMAIN_ORDER:
        if any(item.domain == domain and item.id not in RECIPES for item in ITEMS_BY_ID.values()):
            import_module(".domains." + domain, __package__)
    if set(CALCULATORS) | set(RECIPES) != set(ITEMS_BY_ID) or set(CALCULATORS) & set(RECIPES):
        raise ValueError("Calculator/catalog mismatch")
    if not all(calculator.direct_emit for calculator in CALCULATORS.values()):
        raise ValueError("All calculators must write named facts directly")
    return CALCULATORS


def computations(context_factory):
    result = {}
    for item_id, calculator in load_calculators().items():
        def compute(context, out, calculator=calculator, item_id=item_id):
            if calculator.source_context:
                calculator(context, out)
            else:
                ctx = context_factory(context)
                ctx.current_item = item_id
                calculator(ctx, out)
        result[item_id] = compute
    from .recipes import computations as recipe_computations
    result.update(recipe_computations(context_factory))
    return result
