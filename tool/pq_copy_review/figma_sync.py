#!/usr/bin/env python3
"""Sync Figma frame renders and TEXT layers into the PQ/Bonsai Copy Review Workbench.

Usage:
  export FIGMA_TOKEN="figd_..."
  python3 tool/pq_copy_review/figma_sync.py

  # Or link a single screen from the command line and fetch it immediately:
  python3 tool/pq_copy_review/figma_sync.py \
    --screen vault_home \
    --form desktop \
    --url "https://www.figma.com/design/<fileKey>/<name>?node-id=1234-5678"
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

from inventory import FIGMA_ASSETS_DIR, FIGMA_REFS_PATH, load_json

FIGMA_API_BASE = "https://api.figma.com/v1"

FIGMA_URL_RE = re.compile(
    r"figma\.com/(?:design|file|proto)/([A-Za-z0-9]+)(?:/[^?]*)?(?:\?(.*))?",
    re.IGNORECASE,
)


def parse_figma_url(url: str) -> tuple[str, str] | None:
    """Extract (file_key, colon_node_id) from a Figma design/file URL."""
    m = FIGMA_URL_RE.search(url.strip())
    if not m:
        return None
    file_key = m.group(1)
    query = urllib.parse.parse_qs(m.group(2) or "")
    raw_node = (query.get("node-id") or query.get("node_id") or [""])[0]
    if not raw_node:
        return (file_key, "")
    node_id = urllib.parse.unquote(raw_node).replace("-", ":")
    return (file_key, node_id)


def _figma_get(path: str, token: str) -> dict[str, Any]:
    req = urllib.request.Request(
        f"{FIGMA_API_BASE}{path}",
        headers={"X-Figma-Token": token, "Accept": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", errors="replace")[:400]
        raise RuntimeError(f"Figma API HTTP {e.code} for {path}: {body}") from e


def _collect_text_nodes(node: dict[str, Any], out: list[dict[str, str]]) -> None:
    if node.get("visible") is False:
        return
    if node.get("type") == "TEXT":
        chars = (node.get("characters") or "").strip()
        if chars:
            out.append(
                {
                    "id": str(node.get("id", "")),
                    "name": str(node.get("name", "")),
                    "text": chars,
                }
            )
    for child in node.get("children") or []:
        _collect_text_nodes(child, out)


def sync_all(token: str | None = None) -> dict[str, Any]:
    token = token or os.environ.get("FIGMA_TOKEN", "").strip()
    refs = load_json(FIGMA_REFS_PATH)
    screens = refs.get("screens", {})
    FIGMA_ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    extract_path = FIGMA_ASSETS_DIR / "figma_text_extract.json"
    extracted: dict[str, list[dict[str, str]]] = load_json(extract_path) if extract_path.exists() else {}

    summary = {"syncedFrames": 0, "extractedTexts": 0, "skipped": [], "errors": []}

    if not token:
        summary["errors"].append(
            "FIGMA_TOKEN is not set. Export FIGMA_TOKEN to fetch Figma renders & text layers automatically, "
            "or drop exported Figma PNGs into .design-refs/pq-figma/<screen>-<desktop|mobile>-<dark|light>.png."
        )
        return summary

    # Group nodes by file_key so we minimize API requests.
    # entries: (screen_id, form, file_key, node_id)
    targets: list[tuple[str, str, str, str]] = []
    for screen_id, cfg in screens.items():
        for form, field in (("desktop", "figmaDesktopUrl"), ("mobile", "figmaMobileUrl")):
            url = (cfg.get(field) or "").strip()
            if not url:
                continue
            parsed = parse_figma_url(url)
            if not parsed or not parsed[1]:
                summary["skipped"].append(f"{screen_id}:{form} (URL missing node-id)")
                continue
            targets.append((screen_id, form, parsed[0], parsed[1]))

    if not targets:
        summary["skipped"].append("No Figma frame URLs with node-id configured in figma_refs.json yet.")
        return summary

    by_file: dict[str, list[tuple[str, str, str]]] = {}
    for screen_id, form, file_key, node_id in targets:
        by_file.setdefault(file_key, []).append((screen_id, form, node_id))

    for file_key, entries in by_file.items():
        unique_ids = sorted({nid for _, _, nid in entries})
        ids_param = urllib.parse.quote(",".join(unique_ids), safe=",:")
        try:
            nodes_resp = _figma_get(f"/files/{file_key}/nodes?ids={ids_param}", token)
            img_resp = _figma_get(f"/images/{file_key}?ids={ids_param}&format=png&scale=2", token)
        except Exception as exc:
            summary["errors"].append(str(exc))
            continue

        nodes_map = nodes_resp.get("nodes", {})
        images_map = img_resp.get("images", {})

        for screen_id, form, node_id in entries:
            node_doc = (nodes_map.get(node_id) or {}).get("document")
            if node_doc:
                texts: list[dict[str, str]] = []
                _collect_text_nodes(node_doc, texts)
                # Deduplicate while preserving order
                seen = set()
                existing = extracted.get(screen_id, [])
                merged = list(existing)
                for t in existing:
                    seen.add((t.get("text"), t.get("name")))
                for t in texts:
                    key_pair = (t["text"], t["name"])
                    if key_pair not in seen:
                        seen.add(key_pair)
                        t["form"] = form
                        merged.append(t)
                        summary["extractedTexts"] += 1
                extracted[screen_id] = merged

            img_url = images_map.get(node_id)
            if img_url:
                out_path = FIGMA_ASSETS_DIR / f"{screen_id}-{form}.png"
                try:
                    urllib.request.urlretrieve(img_url, out_path)
                    summary["syncedFrames"] += 1
                except Exception as exc:
                    summary["errors"].append(f"Failed downloading image for {screen_id}:{form}: {exc}")

    extract_path.write_text(json.dumps(extracted, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description="Sync Figma frame images and text layers for PQ copy review.")
    parser.add_argument("--screen", help="Screen ID in figma_refs.json to update before syncing")
    parser.add_argument("--form", choices=("desktop", "mobile"), default="desktop", help="Form factor for --url")
    parser.add_argument("--url", help="Figma frame URL (with ?node-id=...) to save into figma_refs.json")
    args = parser.parse_args()

    if args.screen and args.url:
        refs = load_json(FIGMA_REFS_PATH)
        screens = refs.setdefault("screens", {})
        entry = screens.setdefault(args.screen, {"title": args.screen, "figmaDesktopUrl": "", "figmaMobileUrl": "", "figmaCopies": {}})
        field = "figmaDesktopUrl" if args.form == "desktop" else "figmaMobileUrl"
        entry[field] = args.url.strip()
        FIGMA_REFS_PATH.write_text(json.dumps(refs, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"Saved {args.form} Figma URL for {args.screen} in {FIGMA_REFS_PATH}")

    result = sync_all()
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 1 if result["errors"] and result["syncedFrames"] == 0 else 0


if __name__ == "__main__":
    sys.exit(main())
