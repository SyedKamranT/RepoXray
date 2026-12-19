"""Usage: python scripts/run_ablation.py --repo https://github.com/owner/project --out report.json"""

import asyncio
import sys

from precompute_showcase import main

if __name__ == "__main__":
    sys.argv.append("--with-ablation")
    asyncio.run(main())
