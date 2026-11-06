"""Compatibility import; authoritative engine is forest_engine."""
import importlib
import sys
sys.modules[__name__] = importlib.import_module("backend.app.forest_engine.evidence")
