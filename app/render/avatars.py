"""Migration alias; use app.deliver.assets."""
from importlib import import_module
import sys
sys.modules[__name__] = import_module('app.deliver.assets')
