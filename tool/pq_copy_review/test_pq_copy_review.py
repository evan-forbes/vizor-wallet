#!/usr/bin/env python3
"""Automated tests for the Vizor PQ / Bonsai Copy Review System."""

from __future__ import annotations

import json
import sys
import tempfile
import threading
import unittest
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

TOOL_DIR = Path(__file__).resolve().parent
if str(TOOL_DIR) not in sys.path:
    sys.path.insert(0, str(TOOL_DIR))

import apply_edits
import figma_sync
import inventory
import server
import translate


class InventoryTests(unittest.TestCase):
    def test_inventory_extracts_all_pq_keys_and_findings(self) -> None:
        inv = inventory.build_inventory()
        self.assertGreaterEqual(inv["stats"]["arbItems"], 75)
        self.assertGreaterEqual(inv["stats"]["nonArbItems"], 15)
        self.assertGreaterEqual(inv["stats"]["totalIssues"], 10)

        by_key = {it["key"]: it for it in inv["items"]}

        # Spot-check key screens and automated findings
        self.assertIn("quantumSafeBeforeFeeBody", by_key)
        fee_codes = {i["code"] for i in by_key["quantumSafeBeforeFeeBody"]["issues"]}
        self.assertIn("description-contradiction", fee_codes)
        self.assertNotIn("pq-mid-sentence-caps", fee_codes)

        self.assertIn("quantumSafeBeforePublicBody", by_key)
        self.assertIn(
            "pq-mid-sentence-caps",
            {i["code"] for i in by_key["quantumSafeBeforePublicBody"]["issues"]},
        )

        self.assertIn("postQuantumGetStarted", by_key)
        self.assertIn("title-case", {i["code"] for i in by_key["postQuantumGetStarted"]["issues"]})

        self.assertIn("sendQuantumSafeInsufficient", by_key)
        ko_codes = {i["code"] for i in by_key["sendQuantumSafeInsufficient"]["issues"]}
        self.assertIn("ko-untranslated-pq", ko_codes)
        self.assertIn("ko-politeness-style", ko_codes)

        self.assertIn("postQuantumLiveBody", by_key)
        self.assertIn("zh-pronoun-style", {i["code"] for i in by_key["postQuantumLiveBody"]["issues"]})

        # Unused keys are automatically moved to unused_orphan
        self.assertEqual(by_key["quantumVaultCoins"]["screenId"], "unused_orphan")
        self.assertTrue(by_key["quantumVaultCoins"]["isUnused"])

        # Glossary gaps detected
        gap_terms = {g["term"] for g in inv["glossaryGaps"] if not g["present"]}
        self.assertIn("Bonsai", gap_terms)
        self.assertIn("Post-quantum", gap_terms)

    def test_markdown_export_renders_tables(self) -> None:
        inv = inventory.build_inventory()
        md = inventory.render_markdown_report(inv, {})
        self.assertIn("# Vizor Post-quantum / Bonsai Copy Review", md)
        self.assertIn("`quantumSafeStorageTitle`", md)


class FigmaSyncTests(unittest.TestCase):
    def test_parse_figma_url_variants(self) -> None:
        self.assertEqual(
            figma_sync.parse_figma_url("https://www.figma.com/design/HJxo289BJD7R6tz0OoGSQu/Vizor?node-id=5572-69081&m=dev"),
            ("HJxo289BJD7R6tz0OoGSQu", "5572:69081"),
        )
        self.assertEqual(
            figma_sync.parse_figma_url("https://www.figma.com/file/AbC123/Vault?node-id=12%3A34"),
            ("AbC123", "12:34"),
        )
        self.assertIsNone(figma_sync.parse_figma_url("https://example.com/not-figma"))


class ApplyEditsTests(unittest.TestCase):
    def test_compute_updates_and_diff_without_mutating_repo(self) -> None:
        review_state = {
            "reviews": {
                "postQuantumGetStarted": {
                    "status": "approved",
                    "en": "Get started",
                },
                "quantumVaultCoins": {
                    "status": "remove",
                },
            }
        }
        updates = apply_edits.compute_arb_updates(
            review_state,
            only_approved=True,
            delete_unused=True,
        )
        self.assertIn(inventory.ARB_EN_PATH, updates)
        diff = apply_edits.format_unified_diff(updates)
        self.assertIn('-  "postQuantumGetStarted": "Get Started",', diff)
        self.assertIn('+  "postQuantumGetStarted": "Get started",', diff)
        self.assertIn('-  "quantumVaultCoins": "Coins",', diff)


class TranslateTests(unittest.TestCase):
    def test_extract_json_and_placeholder_validation(self) -> None:
        raw = '```json\n{"postQuantumFromPool": {"ko": "{pool}에서", "zh": "来自 {pool}"}}\n```'
        parsed = translate.extract_json_object(raw)
        self.assertEqual(parsed["postQuantumFromPool"]["ko"], "{pool}에서")

        translate.validate_placeholders("From {pool}", "{pool}에서", "postQuantumFromPool", "ko")
        with self.assertRaises(ValueError):
            translate.validate_placeholders("From {pool}", "에서", "postQuantumFromPool", "ko")

    def test_translate_keys_mocked_backend_writes_state(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            state_path = Path(td) / "copy-review.json"
            state_path.write_text(
                json.dumps(
                    {
                        "version": 1,
                        "reviews": {
                            "postQuantumLive": {"status": "needs_edit", "en": "Post-quantum vault is live", "ko": "", "zh": ""}
                        },
                    }
                ),
                encoding="utf-8",
            )
            fake_out = json.dumps(
                {"postQuantumLive": {"ko": "포스트퀀텀 금고를 사용할 수 있어요", "zh": "后量子金库已上线"}},
                ensure_ascii=False,
            )
            with mock.patch.object(translate, "detect_backend", return_value="claude"), mock.patch.object(
                translate, "invoke_backend", return_value=fake_out
            ):
                res = translate.translate_keys(state_path=state_path, save=True)
            self.assertEqual(res["backend"], "claude")
            saved = json.loads(state_path.read_text(encoding="utf-8"))
            self.assertEqual(saved["reviews"]["postQuantumLive"]["ko"], "포스트퀀텀 금고를 사용할 수 있어요")
            self.assertEqual(saved["reviews"]["postQuantumLive"]["zh"], "后量子金库已上线")


class ServerIntegrationTests(unittest.TestCase):
    def test_http_endpoints_and_isolated_state_write(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp_state = Path(td) / "copy-review.json"
            with mock.patch.object(server, "REVIEW_STATE_PATH", tmp_state):
                httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.CopyReviewHandler)
                port = httpd.server_address[1]
                t = threading.Thread(target=httpd.serve_forever, daemon=True)
                t.start()
                try:
                    with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/data") as resp:
                        self.assertEqual(resp.status, 200)
                        payload = json.loads(resp.read().decode("utf-8"))
                        self.assertIn("inventory", payload)
                        self.assertGreater(len(payload["inventory"]["screens"]), 5)

                    req = urllib.request.Request(
                        f"http://127.0.0.1:{port}/api/review",
                        data=json.dumps({
                            "key": "postQuantumGetStarted",
                            "status": "needs_edit",
                            "en": "Get started",
                            "comment": "Sentence case per AGENTS.md",
                        }).encode("utf-8"),
                        headers={"Content-Type": "application/json"},
                        method="POST",
                    )
                    with urllib.request.urlopen(req) as resp:
                        self.assertEqual(resp.status, 200)
                        res = json.loads(resp.read().decode("utf-8"))
                        self.assertTrue(res["ok"])
                        self.assertEqual(res["pendingEditCount"], 1)

                    saved = json.loads(tmp_state.read_text(encoding="utf-8"))
                    self.assertEqual(saved["reviews"]["postQuantumGetStarted"]["en"], "Get started")

                    with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/export?format=csv") as resp:
                        self.assertEqual(resp.status, 200)
                        csv_text = resp.read().decode("utf-8")
                        self.assertIn("postQuantumGetStarted", csv_text)
                finally:
                    httpd.shutdown()
                    httpd.server_close()


if __name__ == "__main__":
    unittest.main()
