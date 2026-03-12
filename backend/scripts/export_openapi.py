#!/usr/bin/env python3
"""
Export FastAPI OpenAPI schema to a versioned JSON contract file.

Usage:
  python backend/scripts/export_openapi.py
"""

import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from api.main import app


def main():
    schema = app.openapi()
    out_dir = Path(__file__).resolve().parents[2] / "contracts"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_file = out_dir / "openapi.json"
    out_file.write_text(json.dumps(schema, indent=2), encoding="utf-8")
    print(f"Wrote {out_file}")


if __name__ == "__main__":
    main()
