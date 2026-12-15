#!/usr/bin/env python3
"""Export the FastAPI OpenAPI document for client generation.

Usage (from the repository root, with the backend environment):

    python scripts/export_openapi.py [-o docs/openapi.json]

The script imports the app without starting a server, so it needs the backend
dependencies installed. Client generation is a separate step, for example:

    npx openapi-typescript docs/openapi.json -o frontend/src/api/openapi.d.ts
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_SRC = REPO_ROOT / "backend" / "src"
if str(BACKEND_SRC) not in sys.path:
    sys.path.insert(0, str(BACKEND_SRC))

from induhub.main import app


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "-o",
        "--output",
        default=str(REPO_ROOT / "docs" / "openapi.json"),
        help="output path (default: docs/openapi.json)",
    )
    args = parser.parse_args(argv)

    document = app.openapi()
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(document, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(f"wrote {output} ({len(document.get('paths', {}))} paths)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
