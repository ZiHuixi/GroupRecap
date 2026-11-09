"""Migration import alias; implementation lives in measure.toolkit."""
from importlib import import_module
import sys
sys.modules[__name__] = import_module('app.measure.toolkit.shortmeme')
