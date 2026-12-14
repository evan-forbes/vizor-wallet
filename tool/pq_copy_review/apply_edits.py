#!/usr/bin/env python3
"""Apply approved copy edits from copy-review.json back into Vizor's ARB files.

Usage:
  # Preview exact unified diffs without touching any repo files (default):
  python3 tool/pq_copy_review/apply_edits.py --dry-run

  # Apply edited EN / KO / ZH strings to lib/l10n/{app_en.arb,source/app_ko.arb,app_zh.arb}:
  python3 tool/pq_copy_review/apply_edits.py --apply

  # Apply edits AND regenerate Dart localizations + bundled UI font subsets:
  python3 tool/pq_copy_review/apply_edits.py --apply --generate

  # Also remove keys marked status='remove' (only if unused in lib/src):
  python3 tool/pq_copy_review/apply_edits.py --apply --delete-unused --generate
"""

from __future__ import annotations

import argparse
import difflib
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

from inventory import (
    ARB_EN_PATH,
    ARB_KO_SOURCE_PATH,
    ARB_ZH_PATH,
    REPO_ROOT,
    REVIEW_STATE_PATH,
    build_inventory,
    load_json,
)

LOCALE_FILES: dict[str, Path] = {
    "en": ARB_EN_PATH,
    "ko": ARB_KO_SOURCE_PATH,
    "zh": ARB_ZH_PATH,
}


def compute_arb_updates(
    review_state: dict[str, Any],
    *,
    only_approved: bool = False,
    delete_unused: bool = False,
) -> dict[Path, tuple[str, str, list[str]]]:
    """Compute (old_text, new_text, change_descriptions) for each modified ARB file."""
    reviews = review_state.get("reviews", {})
    inv = build_inventory()
    unused_keys = {it["key"] for it in inv["items"] if it["kind"] == "arb" and it["isUnused"]}
    arb_keys = {it["key"] for it in inv["items"] if it["kind"] == "arb"}

    updates: dict[Path, tuple[str, str, list[str]]] = {}

    for locale, path in LOCALE_FILES.items():
        old_raw = path.read_text(encoding="utf-8")
        data = json.loads(old_raw)
        changes: list[str] = []

        for key, rev in sorted(reviews.items()):
            if key not in arb_keys:
                continue
            status = rev.get("status", "pending")
            if status == "remove" and delete_unused:
                if key not in unused_keys:
                    continue
                removed = False
                if key in data:
                    del data[key]
                    removed = True
                meta_key = f"@{key}"
                if meta_key in data:
                    del data[meta_key]
                    removed = True
                if removed:
                    changes.append(f"REMOVE {key}")
                continue

            if only_approved and status != "approved":
                continue

            proposed = rev.get(locale)
            if isinstance(proposed, str) and proposed != "" and key in data and data[key] != proposed:
                changes.append(f"UPDATE {key}: {data[key]!r} -> {proposed!r}")
                data[key] = proposed

        if changes:
            new_raw = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
            updates[path] = (old_raw, new_raw, changes)

    return updates


def format_unified_diff(updates: dict[Path, tuple[str, str, list[str]]]) -> str:
    chunks: list[str] = []
    for path, (old_raw, new_raw, _changes) in updates.items():
        rel = str(path.relative_to(REPO_ROOT))
        diff = difflib.unified_diff(
            old_raw.splitlines(keepends=True),
            new_raw.splitlines(keepends=True),
            fromfile=f"a/{rel}",
            tofile=f"b/{rel}",
            n=2,
        )
        chunks.append("".join(diff))
    return "".join(chunks)


def main() -> int:
    parser = argparse.ArgumentParser(description="Apply PQ/Bonsai copy review edits to ARB files.")
    parser.add_argument("--state", type=Path, default=REVIEW_STATE_PATH, help="Path to copy-review.json")
    parser.add_argument("--dry-run", action="store_true", help="Show unified diff without writing files")
    parser.add_argument("--apply", action="store_true", help="Write changes to ARB files")
    parser.add_argument("--only-approved", action="store_true", help="Apply only items marked status='approved'")
    parser.add_argument("--delete-unused", action="store_true", help="Delete unused keys marked status='remove'")
    parser.add_argument("--generate", action="store_true", help="Run `fvm dart run tool/l10n/generate.dart` after applying")
    args = parser.parse_args()

    if not args.state.exists():
        print(f"No review state file found at {args.state}. Save edits in the workbench first.", file=sys.stderr)
        return 1

    review_state = load_json(args.state)
    updates = compute_arb_updates(
        review_state,
        only_approved=args.only_approved,
        delete_unused=args.delete_unused,
    )

    if not updates:
        print("No ARB edits pending.")
        return 0

    diff_text = format_unified_diff(updates)
    if not args.apply or args.dry_run:
        print(diff_text)
        total_changes = sum(len(ch) for _, _, ch in updates.values())
        print(f"\n[dry-run] {total_changes} change(s) across {len(updates)} file(s). Pass --apply to write.")
        return 0

    for path, (_old_raw, new_raw, changes) in updates.items():
        path.write_text(new_raw, encoding="utf-8")
        print(f"Updated {path.relative_to(REPO_ROOT)} ({len(changes)} change(s)):")
        for line in changes:
            print(f"  - {line}")

    if args.generate:
        print("\nRunning `fvm dart run tool/l10n/generate.dart`...")
        proc = subprocess.run(["fvm", "dart", "run", "tool/l10n/generate.dart"], cwd=REPO_ROOT)
        return proc.returncode

    print("\nNext step: run `fvm dart run tool/l10n/generate.dart` to regenerate Dart localizations and UI font subsets.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
