import argparse
import asyncio
import json
import sys
from pathlib import Path
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.config import KEY
from app.exporters import public
from app.main import error_message
from app.orchestrator import audit
from app.repo_packer import from_github


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", required=True)
    parser.add_argument("--branch", default="")
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    if not KEY or args.out.exists():
        sys.exit("Supply SUBQ_API_KEY and a new output path.")

    async def emit(event, **data):
        if event in ("stage_started", "pass_completed"):
            print(event, data["stage"], flush=True)

    try:
        run = await audit("show-" + uuid4().hex, lambda: from_github(args.repo, args.branch), KEY, emit)
    except Exception as exc:
        sys.exit(error_message(exc))
    payload = json.dumps({**public(run), "showcase": True}, ensure_ascii=False, indent=2)
    if KEY in payload:
        sys.exit("Credential in snapshot; refusing to write.")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("x", encoding="utf-8") as f:
        f.write(payload)
    print(args.out)


if __name__ == "__main__":
    asyncio.run(main())
