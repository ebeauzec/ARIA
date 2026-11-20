"""Make the packages shipped in the repository's vendor/ folder importable (pure-Python dependencies such as graphql-core), so a fresh clone runs
without `pip install`. A copy installed on the machine wins; the shipped one is the fallback. Import this module before importing a vendored package."""
import os
import sys

_VENDOR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "vendor")
if os.path.isdir(_VENDOR) and _VENDOR not in sys.path:
    sys.path.append(_VENDOR)
