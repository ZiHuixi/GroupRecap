"""Migration alias; use app.deliver.html."""
from importlib import import_module
import sys
sys.modules[__name__] = import_module('app.deliver.html')
