"""Ends with 3 and the reason when the real Proton of the tests cannot run here, so that nothing counts as skipped or passed."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import helpers  # noqa: E402, F401
import proton_setup  # noqa: E402

if why := proton_setup.why_not():
    print(f"BLOCKED: {why}", flush=True)
    sys.exit(3)
