"""Railway entry point for the PaperPilot background worker."""

from __future__ import annotations

import os
import sys
from pathlib import Path


PROJECT_DIR = Path(__file__).resolve().parent
BACKEND_DIR = PROJECT_DIR / "webapp" / "backend"
sys.path.insert(0, str(BACKEND_DIR))


def main() -> None:
    required = [name for name in ("MONGODB_URI", "GROQ_API_KEY") if not os.getenv(name)]
    if required:
        print(
            "PaperPilot worker is missing required Railway variable(s): "
            + ", ".join(required),
            file=sys.stderr,
        )
        raise SystemExit(1)

    from app.worker import run_worker

    run_worker()


if __name__ == "__main__":
    main()
