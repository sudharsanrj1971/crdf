import os
import tempfile
from pathlib import Path

# Ensure CrewAI's token_manager can create its credentials directory even in sandboxed environments
_local_app = os.environ.get("LOCALAPPDATA")
if _local_app:
    _probe = Path(_local_app) / "crewai" / "credentials"
    try:
        _probe.mkdir(parents=True, exist_ok=True)
    except OSError:
        _fallback = Path(tempfile.gettempdir()) / "crdf_test_localappdata"
        _fallback.mkdir(parents=True, exist_ok=True)
        os.environ["LOCALAPPDATA"] = str(_fallback)
