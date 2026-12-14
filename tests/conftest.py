"""Shared setup of the tests: the repo's tools/ and extract/vin/ are importable.

Run on a host (never on the PC): uv run --with pytest pytest tests/
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT / 'tools', ROOT / 'extract' / 'vin'):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))
