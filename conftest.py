"""Pytest bootstrap: put the repository root on sys.path so `tests.*` imports
resolve the same way they do when the suite is run as `python tests/run.py`."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
