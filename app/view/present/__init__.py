"""Presenter dispatch; importing this module never imports algorithms."""
from importlib import import_module

from ...declare.item import PRIMITIVES


def present(measure, output, roster=(), rule=None, ops=None):
    if output.prim not in PRIMITIVES:
        raise ValueError("Unsupported primitive")
    if measure.get("subject") != output.subject:
        raise ValueError("Measure subject differs from output declaration")
    return import_module("." + output.prim, __package__).present(measure, output, roster, rule, ops)
