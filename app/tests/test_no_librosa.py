"""Prove the engine does not need the librosa stack (numba/llvmlite/scipy/sklearn/pandas).

Those five packages are ~400 MB of librosa's transitive dependency tree. vieneu
declares librosa, but the engine only synthesises speech — it never analyses
audio. If this test ever fails, the A8 trim (dropping librosa) is unsafe.
"""

import builtins
import sys

BLOCKED = {"librosa", "numba", "llvmlite", "scipy", "sklearn", "pandas"}
real_import = builtins.__import__


def guard(name, *args, **kwargs):
    if name.split(".")[0] in BLOCKED:
        raise ImportError(f"blocked for test: {name}")
    return real_import(name, *args, **kwargs)


builtins.__import__ = guard
try:
    import vieneu  # noqa: F401
    from vieneu.v3turbo import V3TurboVieNeuTTS  # noqa: F401

    import app.api  # noqa: F401

    print("PASS engine imports without librosa/numba/llvmlite/scipy/sklearn/pandas")
except ImportError as error:
    print(f"FAIL engine needs a blocked package: {error}")
    sys.exit(1)
finally:
    builtins.__import__ = real_import
