"""Default view rules. These never change stored facts."""
from .item import OutputDecl


def default_rule(output: OutputDecl) -> dict:
    if output.prim in ("rank", "person", "cloud"):
        rule = {"rank": "desc", "top": 20 if output.subject == "person" else 50, "filter": "nonzero"}
    else:
        rule = {"rank": "none", "filter": "all"}
    return dict(rule, **output.rule)


def merge_rules(output: OutputDecl, *overrides) -> dict:
    rule = default_rule(output)
    for override in overrides:
        if override is not None:
            rule.update(override)
    if rule.get("rank") not in ("none", "asc", "desc", "absdesc"):
        raise ValueError("Unknown ranking rule")
    if rule.get("filter") not in ("all", "nonzero", "positive"):
        raise ValueError("Unknown filter rule")
    top = rule.get("top")
    if top is not None and (type(top) is not int or not 1 <= top <= 5000):
        raise ValueError("top must be an integer between 1 and 5000")
    return rule
