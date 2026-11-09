"""Migration alias; use app.compose._legacy_expand."""
from importlib import import_module
import sys
sys.modules[__name__] = import_module('app.compose._legacy_expand')
