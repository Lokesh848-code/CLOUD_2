"""Validate that every JSON policy file parses cleanly."""

import json
import sys
from pathlib import Path


def main() -> int:
    repo_root = Path(__file__).resolve().parent.parent
    policies_dir = repo_root / "policies"

    if not policies_dir.is_dir():
        print(f"ERROR: policies directory not found: {policies_dir}")
        return 1

    json_files = sorted(policies_dir.glob("*.json"))
    if not json_files:
        print("ERROR: no JSON files found in policies/")
        return 1

    failed = False
    for path in json_files:
        try:
            with path.open("r", encoding="utf-8") as handle:
                data = json.load(handle)
        except json.JSONDecodeError as exc:
            print(f"FAIL: {path.relative_to(repo_root)} -> {exc}")
            failed = True
            continue

        if not isinstance(data, dict) or "Version" not in data or "Statement" not in data:
            print(f"FAIL: {path.relative_to(repo_root)} -> missing 'Version' or 'Statement'")
            failed = True
            continue

        print(f"OK:   {path.relative_to(repo_root)} ({len(data['Statement'])} statement(s))")

    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
