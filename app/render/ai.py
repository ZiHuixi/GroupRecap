"""Migration alias; use app.deliver.ai."""
from importlib import import_module
import sys
sys.modules[__name__] = import_module('app.deliver.ai')
