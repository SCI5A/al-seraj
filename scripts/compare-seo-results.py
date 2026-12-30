#!/usr/bin/env python3
"""Compare two SEO Quality Gate JSON reports.

Usage:
  python3 scripts/compare-seo-results.py current.json previous.json regression.json
"""
from __future__ import annotations

import json
import sys
from pathlib import Path


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def main() -> int:
    if len(sys.argv) != 4:
        print(__doc__.strip())
        return 2
    current_path, previous_path, output_path = map(Path, sys.argv[1:])
    current = load(current_path)
    previous = load(previous_path) if previous_path.exists() else None
    current_errors = set(current.get("errors", []))
    previous_errors = set(previous.get("errors", [])) if previous else set()
    result = {
        "current_status": current.get("status"),
        "previous_status": previous.get("status") if previous else "NOT_AVAILABLE",
        "baseline_available": previous is not None,
        "new_errors": sorted(current_errors - previous_errors),
        "resolved_errors": sorted(previous_errors - current_errors),
        "current_error_count": len(current_errors),
        "previous_error_count": len(previous_errors),
        "regression": bool(current_errors - previous_errors),
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 1 if result["regression"] else 0


if __name__ == "__main__":
    sys.exit(main())
