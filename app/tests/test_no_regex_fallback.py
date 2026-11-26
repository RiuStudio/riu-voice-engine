"""Check the normalizer still works when the optional `regex` module is absent."""

import runpy
import sys
from pathlib import Path

sys.modules["regex"] = None  # simulate a missing optional dependency
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

result = runpy.run_path(str(ROOT / "app" / "tests" / "test_normalize.py"), run_name="not_main")
failures = 0
for name, fn in sorted(result.items()):
    if name.startswith("test_") and callable(fn):
        try:
            fn()
            print(f"PASS(no-regex) {name}")
        except AssertionError as error:
            failures += 1
            print(f"FAIL(no-regex) {name}: {error}")
raise SystemExit(1 if failures else 0)
