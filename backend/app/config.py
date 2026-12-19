import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
for path in [ROOT / ".env", ROOT.parent / ".env"]:
    load_dotenv(path, override=False)
DATA = Path(os.getenv("REPOXRAY_DATA", ROOT / "data"))
MOCK = os.getenv("MOCK_SUBQ", "false").lower() == "true"
KEY = os.getenv("SUBQ_API_KEY", "").strip()
MODE = "mock" if MOCK else "live" if KEY else "showcase_only"
ORIGINS = [
    s.strip().rstrip("/")
    for s in os.getenv("CORS_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000").split(",")
]
BASE = "https://api.subq.ai/v1"
SAVANT = "subq-savant-1.4"
SNAP = "subq-snap-1.3"
PACK_CAP = 3_500_000
WARM = 1_400_000
CACHE_MIN = 15_000
IN_FLIGHT = 4_500_000
MB = 1024**2
ZIP_LIMIT = 50 * MB
INPUT_PRICE, CACHE_PRICE, OUTPUT_PRICE, SNAP_PRICE = 0.10, 0.01, 0.50, 0.04
