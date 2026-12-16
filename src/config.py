"""Project paths and the FRED API key loader.

The key lives in .env in the project root. We accept either
    FRED_API_KEY=abc123...
or a bare 32 character key on its own line. The key is never printed.

Two environment variables exist for running the tests without network access
(this is how CI runs them):
    TIPS_DATA_RAW   read raw data from this folder instead of data/raw
                    (CI points it at tests/fixtures/raw)
    TIPS_OFFLINE=1  use cached files whatever their age; never download
"""
import os
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_RAW = Path(os.environ.get("TIPS_DATA_RAW", ROOT / "data" / "raw")).resolve()
OFFLINE = os.environ.get("TIPS_OFFLINE", "") == "1"
DATA_PROCESSED = ROOT / "data" / "processed"
DATA_MANUAL = ROOT / "data" / "manual"
OUTPUTS = ROOT / "outputs"

for _p in (DATA_RAW, DATA_PROCESSED, OUTPUTS):
    _p.mkdir(parents=True, exist_ok=True)


def fred_api_key():
    """Return the FRED key from the environment or .env. Raises if missing."""
    key = os.environ.get("FRED_API_KEY", "").strip()
    if re.fullmatch(r"[a-z0-9]{32}", key):
        return key
    env_file = ROOT / ".env"
    if env_file.exists():
        text = env_file.read_text()
        m = re.search(r"FRED_API_KEY\s*=\s*['\"]?([a-z0-9]{32})", text)
        if m is None:
            m = re.search(r"\b([a-z0-9]{32})\b", text)
        if m:
            return m.group(1)
    raise RuntimeError("No valid FRED_API_KEY found in environment or .env")
