"""Construct algorithm options from canonical effective parameters."""
from dataclasses import fields

from ..declare.params import PARAMS


def options_for(group, cls, values):
    options = {}
    for field in fields(cls):
        key = group + "." + field.name
        spec = PARAMS.get(key)
        if spec is None:
            continue
        canonical = spec.derived_from if spec.derived else key
        if canonical in PARAMS:
            options[field.name] = values.get(canonical, PARAMS[canonical].default)
    if group in ("chains", "repeat"):
        options["top_n"] = 10 ** 9
    return cls(**options)
