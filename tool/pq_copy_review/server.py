#!/usr/bin/env python3
"""Local HTTP server for the Vizor Post-quantum / Bonsai Copy Review Workbench.

Zero third-party dependencies — uses Python 3 standard library only.

Usage:
  python3 tool/pq_copy_review/server.py
  python3 tool/pq_copy_review/server.py --port 4173 --open
"""

from __future__ import annotations

import argparse
import base64
import csv
import io
import json
import mimetypes
import os
import re
import sys
import urllib.parse
import webbrowser
from datetime import datetime, timezone
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from apply_edits import compute_arb_updates, format_unified_diff
from figma_sync import sync_all as sync_figma
from translate import translate_keys
from inventory import (
    FIGMA_ASSETS_DIR,
    FIGMA_REFS_PATH,
    REPO_ROOT,
    REVIEW_STATE_PATH,
    TOOL_DIR,
    build_inventory,
    load_json,
    render_markdown_report,
)

STATIC_DIR = TOOL_DIR / "static"
BUILD_DIR = REPO_ROOT / "build"

SAFE_ID_RE = re.compile(r"^[a-z0-9_-]{1,64}$")


def atomic_write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


def load_review_state() -> dict[str, Any]:
    state = load_json(REVIEW_STATE_PATH)
    if not state:
        state = {"version": 1, "updatedAt": "", "reviews": {}}
    state.setdefault("reviews", {})
    return state


def render_csv(inv: dict[str, Any], review_state: dict[str, Any]) -> str:
    reviews = review_state.get("reviews", {})
    screens_by_id = {s["id"]: s["title"] for s in inv["screens"]}
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "Screen",
            "Key",
            "Kind",
            "Status",
            "Current EN",
            "Proposed EN",
            "Figma EN",
            "Current KO",
            "Proposed KO",
            "Current ZH",
            "Proposed ZH",
            "Lint Issues",
            "Reviewer Comment",
            "Source Refs",
        ]
    )
    for it in inv["items"]:
        rev = reviews.get(it["key"], {})
        writer.writerow(
            [
                screens_by_id.get(it["screenId"], it["screenId"]),
                it["key"],
                it["kind"],
                rev.get("status", "pending"),
                it["en"],
                rev.get("en", ""),
                it.get("figmaCopy", ""),
                it["ko"],
                rev.get("ko", ""),
                it["zh"],
                rev.get("zh", ""),
                "; ".join(f"[{iss['severity']}] {iss['code']}: {iss['message']}" for iss in it["issues"]),
                rev.get("comment", ""),
                ", ".join(it.get("refs", [])),
            ]
        )
    return buf.getvalue()


class CopyReviewHandler(BaseHTTPRequestHandler):
    server_version = "VizorPQCopyReview/1.0"

    def log_message(self, format: str, *args: Any) -> None:
        if os.environ.get("PQ_REVIEW_QUIET"):
            return
        super().log_message(format, *args)

    def _send_json(self, payload: Any, status: int = HTTPStatus.OK) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _send_bytes(
        self,
        body: bytes,
        content_type: str,
        status: int = HTTPStatus.OK,
        download_name: str | None = None,
    ) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        if download_name:
            self.send_header("Content-Disposition", f'attachment; filename="{download_name}"')
        self.end_headers()
        self.wfile.write(body)

    def _read_json_body(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0"))
        if length > 25 * 1024 * 1024:
            raise ValueError("Payload too large (max 25MB)")
        raw = self.rfile.read(length) if length > 0 else b"{}"
        return json.loads(raw.decode("utf-8"))

    def _serve_safe_file(self, root: Path, rel_path: str) -> None:
        cleaned = urllib.parse.unquote(rel_path).lstrip("/")
        target = (root / cleaned).resolve()
        try:
            target.relative_to(root.resolve())
        except ValueError:
            self._send_json({"error": "Forbidden path"}, HTTPStatus.FORBIDDEN)
            return
        if not target.is_file():
            self._send_json({"error": "File not found"}, HTTPStatus.NOT_FOUND)
            return
        ctype, _ = mimetypes.guess_type(str(target))
        self._send_bytes(target.read_bytes(), ctype or "application/octet-stream")

    def do_GET(self) -> None:
        parsed = urllib.parse.urlsplit(self.path)
        path = parsed.path
        qs = urllib.parse.parse_qs(parsed.query)

        if path == "/" or path == "/index.html":
            self._serve_safe_file(STATIC_DIR, "index.html")
            return
        if path.startswith("/static/"):
            self._serve_safe_file(STATIC_DIR, path[len("/static/"):])
            return
        if path.startswith("/images/flutter/"):
            rel = path[len("/images/flutter/"):]
            if rel.startswith("build/"):
                rel = rel[len("build/"):]
            self._serve_safe_file(BUILD_DIR, rel)
            return
        if path.startswith("/images/figma/"):
            self._serve_safe_file(FIGMA_ASSETS_DIR, path[len("/images/figma/"):])
            return

        if path == "/api/data":
            inv = build_inventory()
            review_state = load_review_state()
            updates = compute_arb_updates(review_state, only_approved=False, delete_unused=False)
            self._send_json(
                {
                    "inventory": inv,
                    "reviewState": review_state,
                    "pendingDiff": format_unified_diff(updates),
                    "pendingEditCount": sum(len(ch) for _, _, ch in updates.values()),
                }
            )
            return

        if path == "/api/export":
            fmt = (qs.get("format") or ["markdown"])[0]
            download = (qs.get("download") or ["0"])[0] == "1"
            inv = build_inventory()
            review_state = load_review_state()
            if fmt == "markdown":
                md = render_markdown_report(inv, review_state)
                self._send_bytes(
                    md.encode("utf-8"),
                    "text/markdown; charset=utf-8",
                    download_name="pq-copy-review.md" if download else None,
                )
                return
            if fmt == "csv":
                text = render_csv(inv, review_state)
                self._send_bytes(
                    text.encode("utf-8"),
                    "text/csv; charset=utf-8",
                    download_name="pq-copy-review.csv" if download else None,
                )
                return
            if fmt == "json":
                payload = json.dumps({"inventory": inv, "reviewState": review_state}, ensure_ascii=False, indent=2)
                self._send_bytes(
                    payload.encode("utf-8"),
                    "application/json; charset=utf-8",
                    download_name="pq-copy-review.json" if download else None,
                )
                return
            if fmt == "diff":
                only_approved = (qs.get("onlyApproved") or ["0"])[0] == "1"
                delete_unused = (qs.get("deleteUnused") or ["0"])[0] == "1"
                updates = compute_arb_updates(
                    review_state,
                    only_approved=only_approved,
                    delete_unused=delete_unused,
                )
                diff = format_unified_diff(updates)
                self._send_bytes(
                    diff.encode("utf-8"),
                    "text/plain; charset=utf-8",
                    download_name="pq-copy-edits.patch" if download else None,
                )
                return
            self._send_json({"error": f"Unknown export format: {fmt}"}, HTTPStatus.BAD_REQUEST)
            return

        self._send_json({"error": "Not found"}, HTTPStatus.NOT_FOUND)

    def do_POST(self) -> None:
        parsed = urllib.parse.urlsplit(self.path)
        path = parsed.path
        try:
            body = self._read_json_body()
        except Exception as exc:
            self._send_json({"error": f"Invalid JSON body: {exc}"}, HTTPStatus.BAD_REQUEST)
            return

        if path == "/api/review":
            key = str(body.get("key", "")).strip()
            if not key:
                self._send_json({"error": "Missing key"}, HTTPStatus.BAD_REQUEST)
                return
            state = load_review_state()
            entry = state["reviews"].get(key, {})
            for field in ("status", "en", "ko", "zh", "comment"):
                if field in body:
                    entry[field] = body[field]
            entry["updatedAt"] = datetime.now(timezone.utc).isoformat()
            state["reviews"][key] = entry
            state["updatedAt"] = entry["updatedAt"]
            atomic_write_json(REVIEW_STATE_PATH, state)

            # Also allow saving per-key figmaCopy into figma_refs.json if supplied
            if "figmaCopy" in body and "screenId" in body:
                screen_id = str(body["screenId"])
                refs = load_json(FIGMA_REFS_PATH)
                sc = refs.setdefault("screens", {}).setdefault(
                    screen_id,
                    {"title": screen_id, "figmaDesktopUrl": "", "figmaMobileUrl": "", "figmaCopies": {}},
                )
                copies = sc.setdefault("figmaCopies", {})
                val = str(body["figmaCopy"]).strip()
                if val:
                    copies[key] = val
                else:
                    copies.pop(key, None)
                atomic_write_json(FIGMA_REFS_PATH, refs)

            updates = compute_arb_updates(state, only_approved=False, delete_unused=False)
            self._send_json(
                {
                    "ok": True,
                    "entry": entry,
                    "pendingDiff": format_unified_diff(updates),
                    "pendingEditCount": sum(len(ch) for _, _, ch in updates.values()),
                }
            )
            return

        if path == "/api/review/bulk":
            keys = body.get("keys") or []
            status = str(body.get("status", "approved"))
            state = load_review_state()
            now = datetime.now(timezone.utc).isoformat()
            for k in keys:
                entry = state["reviews"].get(k, {})
                entry["status"] = status
                entry["updatedAt"] = now
                state["reviews"][k] = entry
            state["updatedAt"] = now
            atomic_write_json(REVIEW_STATE_PATH, state)
            self._send_json({"ok": True, "count": len(keys)})
            return

        if path == "/api/figma/screen":
            screen_id = str(body.get("screenId", "")).strip()
            refs = load_json(FIGMA_REFS_PATH)
            if "figmaFileUrl" in body:
                refs["figmaFileUrl"] = str(body["figmaFileUrl"]).strip()
            if screen_id and SAFE_ID_RE.match(screen_id):
                sc = refs.setdefault("screens", {}).setdefault(
                    screen_id,
                    {"title": screen_id, "figmaDesktopUrl": "", "figmaMobileUrl": "", "figmaCopies": {}},
                )
                if "figmaDesktopUrl" in body:
                    sc["figmaDesktopUrl"] = str(body["figmaDesktopUrl"]).strip()
                if "figmaMobileUrl" in body:
                    sc["figmaMobileUrl"] = str(body["figmaMobileUrl"]).strip()
            atomic_write_json(FIGMA_REFS_PATH, refs)
            self._send_json({"ok": True})
            return

        if path == "/api/figma/upload":
            screen_id = str(body.get("screenId", "")).strip()
            form = str(body.get("form", "desktop")).strip()
            theme = str(body.get("theme", "dark")).strip()
            data_url = str(body.get("dataUrl", ""))
            if not SAFE_ID_RE.match(screen_id) or form not in ("desktop", "mobile") or theme not in ("dark", "light"):
                self._send_json({"error": "Invalid screenId, form, or theme"}, HTTPStatus.BAD_REQUEST)
                return
            if "," not in data_url:
                self._send_json({"error": "Invalid image dataUrl"}, HTTPStatus.BAD_REQUEST)
                return
            _, b64 = data_url.split(",", 1)
            raw = base64.b64decode(b64)
            FIGMA_ASSETS_DIR.mkdir(parents=True, exist_ok=True)
            out_name = f"{screen_id}-{form}-{theme}.png"
            (FIGMA_ASSETS_DIR / out_name).write_bytes(raw)
            self._send_json({"ok": True, "path": out_name})
            return

        if path == "/api/figma/sync":
            token = str(body.get("token", "")).strip() or None
            result = sync_figma(token=token)
            self._send_json({"ok": not (result["errors"] and result["syncedFrames"] == 0), "result": result})
            return

        if path == "/api/translate":
            keys = body.get("keys")
            overwrite = bool(body.get("overwrite", False))
            backend = str(body.get("backend", "auto")).strip() or "auto"
            try:
                result = translate_keys(
                    keys=keys if isinstance(keys, list) and keys else None,
                    overwrite=overwrite,
                    backend=backend,
                    state_path=REVIEW_STATE_PATH,
                    save=True,
                )
            except Exception as exc:
                self._send_json({"error": str(exc)}, HTTPStatus.INTERNAL_SERVER_ERROR)
                return
            state = load_review_state()
            updates = compute_arb_updates(state, only_approved=False, delete_unused=False)
            self._send_json(
                {
                    "ok": True,
                    "backend": result.get("backend"),
                    "translated": result.get("translated", {}),
                    "skipped": result.get("skipped"),
                    "pendingDiff": format_unified_diff(updates),
                    "pendingEditCount": sum(len(ch) for _, _, ch in updates.values()),
                }
            )
            return

        self._send_json({"error": "Not found"}, HTTPStatus.NOT_FOUND)


def run_server(host: str = "127.0.0.1", port: int = 4173, open_browser: bool = False) -> None:
    httpd = ThreadingHTTPServer((host, port), CopyReviewHandler)
    url = f"http://{host}:{port}"
    print(f"Vizor PQ / Bonsai Copy Review Workbench running at {url}")
    print(f"Review state saves locally to: {REVIEW_STATE_PATH} (gitignored)")
    print(f"Figma drop folder:             {FIGMA_ASSETS_DIR} (gitignored)")
    print("Press Ctrl+C to stop.")
    if open_browser:
        webbrowser.open(url)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        httpd.server_close()


def main() -> int:
    parser = argparse.ArgumentParser(description="Start the Vizor PQ / Bonsai Copy Review Workbench.")
    parser.add_argument("--host", default="127.0.0.1", help="Bind host (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=4173, help="Bind port (default: 4173)")
    parser.add_argument("--open", action="store_true", help="Open browser automatically")
    args = parser.parse_args()
    run_server(host=args.host, port=args.port, open_browser=args.open)
    return 0


if __name__ == "__main__":
    sys.exit(main())
