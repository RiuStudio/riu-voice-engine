"""Prove vieneu does not need `gradio` at runtime (engine is headless).

`gradio` is ~75 MB of vieneu's declared deps but the engine never serves a
Gradio UI. If this test fails, A8's trim step (dropping gradio) is unsafe.
"""

import builtins
import sys

real_import = builtins.__import__


def blocked(name, *args, **kwargs):
    if name == "gradio" or name.startswith("gradio."):
        raise ImportError("gradio blocked for this test")
    return real_import(name, *args, **kwargs)


builtins.__import__ = blocked
try:
    import vieneu  # noqa: F401
    from vieneu import Vieneu  # noqa: F401
    from vieneu.v3turbo import V3TurboVieNeuTTS  # noqa: F401
    print("PASS vieneu imports with gradio blocked")
except ImportError as error:
    print(f"FAIL vieneu needs gradio at import time: {error}")
    sys.exit(1)
finally:
    builtins.__import__ = real_import
