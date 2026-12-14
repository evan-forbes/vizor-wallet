#!/usr/bin/env python3
"""Live extractor and copy-quality linter for all Post-quantum / Bonsai text in Vizor.

Reads:
  - lib/l10n/app_en.arb
  - lib/l10n/source/app_ko.arb
  - lib/l10n/app_zh.arb
  - lib/l10n/glossary.yaml
  - lib/src/**/*.dart (key reference tracking + hardcoded PQ strings)
  - rust/src/api/*.rs & rust/src/wallet/sync/bonsai*.rs (backend PQ/Bonsai error strings)
  - tool/pq_copy_review/figma_refs.json & .design-refs/pq-figma/ (Figma references)
  - build/post-quantum-captures/ & build/home-design-captures/ (Flutter renders)
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
TOOL_DIR = Path(__file__).resolve().parent
FIGMA_REFS_PATH = TOOL_DIR / "figma_refs.json"
FIGMA_ASSETS_DIR = REPO_ROOT / ".design-refs" / "pq-figma"
REVIEW_STATE_PATH = REPO_ROOT / "copy-review.json"

ARB_EN_PATH = REPO_ROOT / "lib" / "l10n" / "app_en.arb"
ARB_KO_SOURCE_PATH = REPO_ROOT / "lib" / "l10n" / "source" / "app_ko.arb"
ARB_ZH_PATH = REPO_ROOT / "lib" / "l10n" / "app_zh.arb"
GLOSSARY_PATH = REPO_ROOT / "lib" / "l10n" / "glossary.yaml"

# Dynamic matching so newly added PQ/Bonsai/Vault/NU8 keys are picked up automatically.
PQ_KEY_PATTERN = re.compile(
    r"(quantum|bonsai|vault|nu8|post.?quantum|umbra|"
    r"saplingRecipientClosed|receiveLegacy|receiveAboutPool|"
    r"receiveRequestPool|receiveShowPool|sendFunding|\btu1\b)",
    re.IGNORECASE,
)

# Screen definitions in user-journey order, with associated Flutter capture files.
SCREEN_SPECS: list[dict[str, Any]] = [
    {
        "id": "home_nav",
        "order": 1,
        "title": "Home & Navigation",
        "subtitle": "Post-quantum live banner, pool rows, sidebar & settings nav, NU8 Home setup cards",
        "captures": [
            {
                "id": "home-pq-empty",
                "label": "Home (PQ Banner)",
                "desktop": {
                    "dark": "build/home-design-captures/desktop-home-pq-empty-design-dark.png",
                    "light": "build/home-design-captures/desktop-home-pq-empty-design-light.png",
                },
                "mobile": {
                    "dark": "build/home-design-captures/mobile-home-pq-empty-design-dark.png",
                    "light": "build/home-design-captures/mobile-home-pq-empty-design-light.png",
                },
            },
            {
                "id": "home-quantum-safe",
                "label": "Home (PQ Balance)",
                "desktop": {
                    "dark": "build/post-quantum-captures/desktop/13-desktop-home-quantum-safe-dark.png",
                    "light": "build/post-quantum-captures/desktop/13-desktop-home-quantum-safe-light.png",
                },
                "mobile": {
                    "dark": "build/post-quantum-captures/mobile/mobile-home-quantum-safe-dark.png",
                    "light": "build/post-quantum-captures/mobile/mobile-home-quantum-safe-light.png",
                },
            },
            {
                "id": "home-recent-activity",
                "label": "Home (PQ Activity)",
                "desktop": {
                    "dark": "build/home-design-captures/desktop-home-recent-activity-design-dark.png",
                    "light": "build/home-design-captures/desktop-home-recent-activity-design-light.png",
                },
                "mobile": {
                    "dark": "build/home-design-captures/mobile-home-recent-activity-design-dark.png",
                    "light": "build/home-design-captures/mobile-home-recent-activity-design-light.png",
                },
            },
        ],
        "keys": [
            "postQuantumNav",
            "poolQuantumSafe",
            "postQuantumLive",
            "postQuantumLiveBody",
            "postQuantumOpen",
            "postQuantumOpenShort",
            "homeSetupBackupTitle",
            "homeSetupBackupCaption",
            "homeSetupEducationTitle",
            "homeSetupEducationCaption",
        ],
    },
    {
        "id": "vault_intro",
        "order": 2,
        "title": "Vault Intro & Education",
        "subtitle": "First-visit onboarding intro and 'How it works?' help page",
        "captures": [
            {
                "id": "pq-intro",
                "label": "Intro (First Visit)",
                "desktop": {
                    "dark": "build/post-quantum-captures/desktop/01-pq-intro-dark.png",
                    "light": "build/post-quantum-captures/desktop/01-pq-intro-light.png",
                },
                "mobile": {
                    "dark": "build/post-quantum-captures/mobile/pq-intro-dark.png",
                    "light": "build/post-quantum-captures/mobile/pq-intro-light.png",
                },
            },
            {
                "id": "pq-about",
                "label": "About (How it works?)",
                "desktop": {
                    "dark": "build/post-quantum-captures/desktop/02-pq-about-dark.png",
                    "light": "build/post-quantum-captures/desktop/02-pq-about-light.png",
                },
                "mobile": {
                    "dark": "build/post-quantum-captures/mobile/pq-about-dark.png",
                    "light": "build/post-quantum-captures/mobile/pq-about-light.png",
                },
            },
        ],
        "keys": [
            "postQuantumUpgrade",
            "quantumVaultEmptyTitle",
            "quantumSafeStorageHowItWorks",
            "quantumVaultEmptyBody",
            "postQuantumProtectedTitle",
            "quantumVaultEmptyProtected",
            "quantumVaultEmptyPublic",
            "quantumVaultBeforeWalletsTitle",
            "quantumVaultBeforeWalletsBody",
            "postQuantumGetStarted",
        ],
    },
    {
        "id": "vault_home",
        "order": 3,
        "title": "Post-quantum Vault Home",
        "subtitle": "Vault balance hero, Umbra orb states, primary Deposit/Withdraw actions, unavailable state",
        "captures": [
            {
                "id": "pq-vault",
                "label": "Vault (Funded)",
                "desktop": {
                    "dark": "build/post-quantum-captures/desktop/03-pq-vault-dark.png",
                    "light": "build/post-quantum-captures/desktop/03-pq-vault-light.png",
                },
                "mobile": {
                    "dark": "build/post-quantum-captures/mobile/pq-vault-dark.png",
                    "light": "build/post-quantum-captures/mobile/pq-vault-light.png",
                },
            },
            {
                "id": "pq-vault-empty",
                "label": "Vault (Empty)",
                "desktop": {
                    "dark": "build/post-quantum-captures/desktop/05-pq-vault-empty-dark.png",
                    "light": "build/post-quantum-captures/desktop/05-pq-vault-empty-light.png",
                },
                "mobile": {
                    "dark": "build/post-quantum-captures/mobile/pq-vault-empty-dark.png",
                    "light": "build/post-quantum-captures/mobile/pq-vault-empty-light.png",
                },
            },
            {
                "id": "pq-vault-phase",
                "label": "Vault (Phase State)",
                "desktop": {
                    "dark": "build/post-quantum-captures/desktop/04-pq-vault-phase-dark.png",
                    "light": "build/post-quantum-captures/desktop/04-pq-vault-phase-light.png",
                },
                "mobile": {
                    "dark": "build/post-quantum-captures/mobile/pq-vault-phase-dark.png",
                    "light": "build/post-quantum-captures/mobile/pq-vault-phase-light.png",
                },
            },
        ],
        "keys": [
            "quantumSafeStorageTitle",
            "postQuantumProtected",
            "postQuantumVisible",
            "quantumSafeStorageMoveIn",
            "quantumSafeStorageMoveOut",
            "quantumSafeStorageUnavailable",
        ],
    },
    {
        "id": "deposit_amount",
        "order": 4,
        "title": "Deposit Amount & Funding Picker",
        "subtitle": "Choosing source pool (Shielded / Transparent), entering amount, syncing/prep states",
        "captures": [
            {
                "id": "pq-deposit",
                "label": "Deposit Amount",
                "desktop": {
                    "dark": "build/post-quantum-captures/desktop/07-pq-deposit-dark.png",
                    "light": "build/post-quantum-captures/desktop/07-pq-deposit-light.png",
                },
                "mobile": {
                    "dark": "build/post-quantum-captures/mobile/pq-deposit-dark.png",
                    "light": "build/post-quantum-captures/mobile/pq-deposit-light.png",
                },
            },
            {
                "id": "pq-picker",
                "label": "Deposit Pool Picker",
                "desktop": {
                    "dark": "build/post-quantum-captures/desktop/14-pq-picker-dark.png",
                    "light": "build/post-quantum-captures/desktop/14-pq-picker-light.png",
                },
                "mobile": {
                    "dark": "build/post-quantum-captures/mobile/pq-picker-dark.png",
                    "light": "build/post-quantum-captures/mobile/pq-picker-light.png",
                },
            },
        ],
        "keys": [
            "quantumSafeMoveInTitle",
            "postQuantumDepositFrom",
            "sendFundingSource",
            "postQuantumToPool",
            "postQuantumEntireBalance",
            "postQuantumConfirm",
            "quantumSafeMoveInSyncing",
            "quantumSafeMoveInFailed",
        ],
    },
    {
        "id": "before_deposit",
        "order": 5,
        "title": "Before You Deposit (Consent)",
        "subtitle": "Security & fee trade-offs acknowledged before moving ZEC into the Post-quantum vault",
        "captures": [
            {
                "id": "pq-before-move",
                "label": "Before You Deposit",
                "desktop": {
                    "dark": "build/post-quantum-captures/desktop/08-pq-before-move-dark.png",
                    "light": "build/post-quantum-captures/desktop/08-pq-before-move-light.png",
                },
                "mobile": {
                    "dark": "build/post-quantum-captures/mobile/pq-before-move-dark.png",
                    "light": "build/post-quantum-captures/mobile/pq-before-move-light.png",
                },
            },
        ],
        "keys": [
            "quantumSafeBeforeTitle",
            "quantumSafeBeforePublicTitle",
            "quantumSafeBeforePublicBody",
            "quantumSafeBeforeFeeTitle",
            "quantumSafeBeforeFeeBody",
            "quantumSafeBeforeUnderstand",
        ],
    },
    {
        "id": "deposit_review_done",
        "order": 6,
        "title": "Deposit Review, Progress & Success",
        "subtitle": "Final deposit review details, irreversibility warning, sending progress, and completion",
        "captures": [
            {
                "id": "qv-review-shielded",
                "label": "Review Deposit",
                "desktop": {
                    "dark": "build/post-quantum-captures/desktop/09-qv-review-shielded-dark.png",
                    "light": "build/post-quantum-captures/desktop/09-qv-review-shielded-light.png",
                },
                "mobile": {
                    "dark": "build/post-quantum-captures/mobile/qv-review-shielded-dark.png",
                    "light": "build/post-quantum-captures/mobile/qv-review-shielded-light.png",
                },
            },
            {
                "id": "pq-deposited",
                "label": "Deposit Success (Mobile)",
                "desktop": {},
                "mobile": {
                    "dark": "build/post-quantum-captures/mobile/pq-deposited-dark.png",
                    "light": "build/post-quantum-captures/mobile/pq-deposited-light.png",
                },
            },
        ],
        "keys": [
            "quantumVaultReviewTitle",
            "postQuantumFromPool",
            "quantumVaultFromShielded",
            "quantumVaultFromTransparent",
            "quantumVaultInThisAccount",
            "quantumVaultTransactions",
            "quantumVaultReviewNote",
            "quantumVaultConfirmMove",
            "quantumVaultProgressTitle",
            "quantumVaultDoneTitle",
            "quantumVaultDoneNotice",
            "postQuantumDeposited",
        ],
    },
    {
        "id": "withdraw_flow",
        "order": 7,
        "title": "Withdraw Flow & Success",
        "subtitle": "Withdrawing from Post-quantum vault back to Shielded balance",
        "captures": [
            {
                "id": "pq-withdraw",
                "label": "Withdraw Amount",
                "desktop": {
                    "dark": "build/post-quantum-captures/desktop/06-pq-withdraw-dark.png",
                    "light": "build/post-quantum-captures/desktop/06-pq-withdraw-light.png",
                },
                "mobile": {
                    "dark": "build/post-quantum-captures/mobile/pq-withdraw-dark.png",
                    "light": "build/post-quantum-captures/mobile/pq-withdraw-light.png",
                },
            },
            {
                "id": "qv-move-out",
                "label": "Review Withdraw",
                "desktop": {
                    "dark": "build/post-quantum-captures/desktop/15-qv-move-out-dark.png",
                    "light": "build/post-quantum-captures/desktop/15-qv-move-out-light.png",
                },
                "mobile": {
                    "dark": "build/post-quantum-captures/mobile/qv-move-out-dark.png",
                    "light": "build/post-quantum-captures/mobile/qv-move-out-light.png",
                },
            },
            {
                "id": "pq-withdrawn",
                "label": "Withdraw Success (Mobile)",
                "desktop": {},
                "mobile": {
                    "dark": "build/post-quantum-captures/mobile/pq-withdrawn-dark.png",
                    "light": "build/post-quantum-captures/mobile/pq-withdrawn-light.png",
                },
            },
        ],
        "keys": [
            "postQuantumWithdrawTitle",
            "postQuantumWithdrawMobileTitle",
            "quantumVaultMoveOutTitle",
            "quantumVaultYouReceive",
            "quantumVaultConfirmMoveOut",
            "postQuantumWithdrawn",
        ],
    },
    {
        "id": "receive_qr",
        "order": 8,
        "title": "Receive & QR (PQ / Legacy / Shielded)",
        "subtitle": "Transparent Post-quantum vs Legacy selector, landing notices, overflow menu & accessibility",
        "captures": [
            {
                "id": "receive-quantum-safe",
                "label": "Receive (Post-quantum)",
                "desktop": {
                    "dark": "build/post-quantum-captures/desktop/10-receive-desktop-quantum-safe-dark.png",
                    "light": "build/post-quantum-captures/desktop/10-receive-desktop-quantum-safe-light.png",
                },
                "mobile": {
                    "dark": "build/post-quantum-captures/mobile/mobile-receive-quantum-safe-dark.png",
                    "light": "build/post-quantum-captures/mobile/mobile-receive-quantum-safe-light.png",
                },
            },
            {
                "id": "receive-legacy",
                "label": "Receive (Legacy)",
                "desktop": {
                    "dark": "build/post-quantum-captures/desktop/11-receive-desktop-legacy-dark.png",
                    "light": "build/post-quantum-captures/desktop/11-receive-desktop-legacy-light.png",
                },
                "mobile": {
                    "dark": "build/post-quantum-captures/mobile/mobile-receive-legacy-dark.png",
                    "light": "build/post-quantum-captures/mobile/mobile-receive-legacy-light.png",
                },
            },
            {
                "id": "receive-shielded",
                "label": "Receive (Shielded)",
                "desktop": {
                    "dark": "build/post-quantum-captures/desktop/12-receive-desktop-live-shielded-dark.png",
                    "light": "build/post-quantum-captures/desktop/12-receive-desktop-live-shielded-light.png",
                },
                "mobile": {
                    "dark": "build/post-quantum-captures/mobile/mobile-receive-shielded-dark.png",
                    "light": "build/post-quantum-captures/mobile/mobile-receive-shielded-light.png",
                },
            },
        ],
        "keys": [
            "receiveBonsaiTransparent",
            "receiveLegacy",
            "receiveQuantumSafeLanding",
            "quantumVaultReceiveNote",
            "receiveCopyPostQuantumAddress",
            "receiveAboutPostQuantumVault",
            "receiveAboutPoolAddresses",
            "receiveShowPoolAddress",
            "receiveRequestPoolZec",
        ],
    },
    {
        "id": "send_verify",
        "order": 9,
        "title": "Send, Funding & Verification",
        "subtitle": "Public funding control, PQ memo/balance errors, address verification, NU8 Sapling sunset",
        "captures": [],
        "keys": [
            "sendFundingPublic",
            "sendQuantumSafeInsufficient",
            "sendQuantumSafeMemoUnsupported",
            "unknownQuantumSafeAddress",
            "sendErrorSaplingRecipientClosed",
        ],
    },
    {
        "id": "swap_quantum",
        "order": 10,
        "title": "Swap Quantum-Resistance Info",
        "subtitle": "Existing swap privacy copy mentioning future quantum computers",
        "captures": [],
        "keys": [
            "settingsNearSwapPrivacyInfoLead",
            "swapOneTimeAddressPayoutExplanation",
            "swapOneTimeAddressRefundExplanation",
        ],
    },
    {
        "id": "unused_orphan",
        "order": 11,
        "title": "Unused / Orphan ARB Keys",
        "subtitle": "PQ/Vault keys currently unreferenced in lib/src/ — candidates for cleanup",
        "captures": [],
        "keys": [],
    },
    {
        "id": "rust_and_hardcoded",
        "order": 12,
        "title": "Rust & Hardcoded Dart Errors",
        "subtitle": "Non-ARB strings in Rust/Dart (many still use 'Quantum-Safe' or are unlocalized)",
        "captures": [],
        "keys": [],
    },
]

# Known near-duplicate key pairs worth flagging for consolidation review.
NEAR_DUPLICATE_PAIRS: dict[str, tuple[str, str]] = {
    "quantumVaultReceiveNote": (
        "receiveQuantumSafeLanding",
        "Two very similar Receive landing notes exist; check whether both are still needed.",
    ),
    "receiveQuantumSafeLanding": (
        "quantumVaultReceiveNote",
        "Two very similar Receive landing notes exist; check whether both are still needed.",
    ),
    "quantumVaultDoneTitle": (
        "postQuantumDeposited",
        "Desktop uses 'Moved to your Post-quantum vault' while mobile uses 'Deposited to\\nPost-quantum vault' — verify verb alignment (Move vs Deposit).",
    ),
    "postQuantumDeposited": (
        "quantumVaultDoneTitle",
        "Mobile uses 'Deposited to\\nPost-quantum vault' while quantumVaultDoneTitle uses 'Moved to your Post-quantum vault'.",
    ),
    "poolQuantumSafe": (
        "receiveBonsaiTransparent",
        "poolQuantumSafe, postQuantumNav, and receiveBonsaiTransparent all say 'Post-quantum' in EN, but KO/ZH diverge between 'Post-quantum' vs '포스트퀀텀' / '后量子'.",
    ),
    "postQuantumNav": (
        "poolQuantumSafe",
        "postQuantumNav translates as '포스트퀀텀' / '后量子' while poolQuantumSafe keeps 'Post-quantum' in KO/ZH.",
    ),
    "receiveBonsaiTransparent": (
        "poolQuantumSafe",
        "Same EN text as poolQuantumSafe ('Post-quantum'); check whether KO/ZH should match.",
    ),
}

# Expected sentence-case exceptions (display titles / headings allowed to keep Title Case).
TITLE_CASE_ALLOWED_KEYS = {
    "postQuantumUpgrade",  # Figma-authored brand/release badge
}


def load_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def get_main_arb_keys() -> set[str]:
    try:
        raw = subprocess.check_output(
            ["git", "show", "main:lib/l10n/app_en.arb"],
            cwd=REPO_ROOT,
            stderr=subprocess.DEVNULL,
        )
        data = json.loads(raw.decode("utf-8"))
        return {k for k in data if not k.startswith("@")}
    except Exception:
        return set()


def scan_dart_references(keys: set[str]) -> dict[str, list[str]]:
    refs: dict[str, list[str]] = {k: [] for k in keys}
    dart_files = sorted(glob.glob(str(REPO_ROOT / "lib" / "src" / "**" / "*.dart"), recursive=True))
    dot_re = re.compile(r"\.([a-z][a-zA-Z0-9_]+)\b")
    for filepath in dart_files:
        rel = os.path.relpath(filepath, REPO_ROOT)
        with open(filepath, "r", encoding="utf-8") as f:
            for lineno, line in enumerate(f, 1):
                for m in dot_re.finditer(line):
                    ident = m.group(1)
                    if ident in refs:
                        refs[ident].append(f"{rel}:{lineno}")
    return refs


def scan_non_arb_strings() -> list[dict[str, Any]]:
    """Extract hardcoded Dart and Rust user-facing/error strings mentioning PQ/Bonsai."""
    items: list[dict[str, Any]] = []

    # 1. Known hardcoded Dart exceptions
    dart_targets = [
        REPO_ROOT / "lib" / "src" / "features" / "send" / "services" / "quantum_safe_operation_lifecycle.dart",
    ]
    dart_str_re = re.compile(r"['\"]([^'\"]*(?:Quantum-Safe|Post-quantum|Bonsai|vault)[^'\"]*)['\"]")
    for path in dart_targets:
        if not path.exists():
            continue
        rel = os.path.relpath(path, REPO_ROOT)
        with path.open("r", encoding="utf-8") as f:
            for lineno, line in enumerate(f, 1):
                if "log(" in line or "logContext" in line or line.strip().startswith("//"):
                    continue
                for m in dart_str_re.finditer(line):
                    text = m.group(1)
                    items.append(
                        {
                            "key": f"dart:{Path(rel).stem}:{lineno}",
                            "kind": "dart_hardcoded",
                            "screenId": "rust_and_hardcoded",
                            "en": text,
                            "ko": "",
                            "zh": "",
                            "description": "Hardcoded Dart string outside ARB localization.",
                            "isSecurity": False,
                            "placeholders": [],
                            "refs": [f"{rel}:{lineno}"],
                            "isUnused": False,
                            "addedSinceMain": True,
                            "issues": lint_non_arb(text, "dart_hardcoded"),
                        }
                    )

    # 2. Rust user-facing / Err(...) strings in Bonsai & API modules
    rust_files = [
        REPO_ROOT / "rust" / "src" / "api" / "sync.rs",
        REPO_ROOT / "rust" / "src" / "api" / "wallet.rs",
        REPO_ROOT / "rust" / "src" / "api" / "simple.rs",
        REPO_ROOT / "rust" / "src" / "wallet" / "sync" / "bonsai.rs",
        REPO_ROOT / "rust" / "src" / "wallet" / "sync" / "bonsai" / "shielded.rs",
        REPO_ROOT / "rust" / "src" / "wallet" / "sync" / "bonsai" / "conversion.rs",
    ]
    rust_err_re = re.compile(
        r'(?:Err\(|ok_or\(|map_err\([^)]*)\s*(?:format!\()?"([^"]*(?:Quantum-Safe|Post-quantum|Bonsai|vault)[^"]*)"'
    )
    seen_texts: set[tuple[str, str]] = set()
    for path in rust_files:
        if not path.exists():
            continue
        rel = os.path.relpath(path, REPO_ROOT)
        with path.open("r", encoding="utf-8") as f:
            for lineno, line in enumerate(f, 1):
                stripped = line.strip()
                if stripped.startswith("//") or "log::" in stripped:
                    continue
                for m in rust_err_re.finditer(line):
                    text = m.group(1)
                    dedupe = (rel, text)
                    if dedupe in seen_texts:
                        continue
                    seen_texts.add(dedupe)
                    items.append(
                        {
                            "key": f"rust:{Path(rel).stem}:{lineno}",
                            "kind": "rust_error",
                            "screenId": "rust_and_hardcoded",
                            "en": text,
                            "ko": "",
                            "zh": "",
                            "description": "Rust error string returned across FFI (may surface in Show details or fallback banners).",
                            "isSecurity": False,
                            "placeholders": [],
                            "refs": [f"{rel}:{lineno}"],
                            "isUnused": False,
                            "addedSinceMain": True,
                            "issues": lint_non_arb(text, "rust_error"),
                        }
                    )

    return items


def lint_non_arb(text: str, kind: str) -> list[dict[str, str]]:
    issues: list[dict[str, str]] = []
    if "Quantum-Safe" in text:
        issues.append(
            {
                "code": "legacy-term-quantum-safe",
                "severity": "warn",
                "locale": "en",
                "message": "Uses older term 'Quantum-Safe' instead of UI term 'Post-quantum'.",
            }
        )
    if kind == "dart_hardcoded":
        issues.append(
            {
                "code": "hardcoded-dart-copy",
                "severity": "error",
                "locale": "en",
                "message": "Hardcoded in Dart instead of lib/l10n/app_en.arb (not localized for KO/ZH).",
            }
        )
    return issues


def lint_arb_entry(
    key: str,
    en: str,
    ko: str,
    zh: str,
    description: str,
    refs: list[str],
    figma_copy: str | None = None,
) -> list[dict[str, str]]:
    issues: list[dict[str, str]] = []

    # 1. Unused key
    if not refs:
        issues.append(
            {
                "code": "unused-key",
                "severity": "warn",
                "locale": "all",
                "message": "No references found in lib/src/. Likely leftover from an earlier vault iteration.",
            }
        )

    # 2. Terminology casing: 'post-quantum' / 'quantum-safe' must NOT be capitalized mid-sentence
    # Sentence start (index 0 or right after '. ', '? ', '! ') may capitalize 'Post-quantum'.
    for m in re.finditer(r"\b(Post-quantum|Quantum-safe|Quantum-Safe)\b", en):
        prefix = en[: m.start()]
        is_sentence_start = not prefix.strip() or bool(re.search(r"[.!?]\s+$", prefix))
        if m.group(1) in ("Quantum-safe", "Quantum-Safe"):
            issues.append(
                {
                    "code": "legacy-term-quantum-safe",
                    "severity": "warn",
                    "locale": "en",
                    "message": f"Uses '{m.group(1)}' instead of 'post-quantum'.",
                }
            )
            break
        if not is_sentence_start:
            issues.append(
                {
                    "code": "pq-mid-sentence-caps",
                    "severity": "warn",
                    "locale": "en",
                    "message": "Capitalizes 'Post-quantum' mid-sentence. Use lowercase 'post-quantum' unless starting a sentence.",
                }
            )
            break

    # 3. Verb consistency: Move / Moved vs Deposit / Withdraw
    if key.startswith("quantum") and re.search(r"\b(move|moved|moving)\b", en, re.I):
        if key not in {"quantumVaultEmptyProtected", "quantumVaultReviewNote"}:
            issues.append(
                {
                    "code": "verb-move-vs-deposit",
                    "severity": "info",
                    "locale": "en",
                    "message": "Uses 'move/moved/moving' while primary buttons & titles now use 'Deposit' / 'Withdraw'. Check whether to align.",
                }
            )

    # 4. Sentence case check (AGENTS.md default is sentence case)
    if key not in TITLE_CASE_ALLOWED_KEYS:
        words = [
            w
            for w in re.split(r"\s+", en.strip())
            if w and not w.startswith("{") and any(ch.isalpha() for ch in w)
        ]
        if len(words) >= 2 and all(w[0].isupper() for w in words if w[0].isalpha()):
            # Exclude proper nouns / acronyms / short 2-word proper phrases
            non_proper = [
                w
                for w in words[1:]
                if w.strip(".,?!'’:") not in {"ZEC", "Zcash", "Bonsai", "Vizor", "NEAR", "Intents", "Post-quantum", "Sapling", "Shielded", "Transparent", "Legacy"}
            ]
            if non_proper:
                issues.append(
                    {
                        "code": "title-case",
                        "severity": "warn",
                        "locale": "en",
                        "message": f"Uses Title Case ({en!r}). AGENTS.md defaults UI labels/buttons to sentence case unless display heading.",
                    }
                )

    # 5. Apostrophe style inconsistency (curly ’ vs straight ')
    if "’" in en:
        issues.append(
            {
                "code": "curly-apostrophe",
                "severity": "info",
                "locale": "en",
                "message": "Uses curly apostrophe (’) while most other PQ keys use straight apostrophe (').",
            }
        )

    # 6. Description contradicts actual string (e.g., 'Do not state a number' vs '~26 times more')
    if "do not state a number" in description.lower() and re.search(r"\d", en):
        issues.append(
            {
                "code": "description-contradiction",
                "severity": "error",
                "locale": "en",
                "message": "Copy contains hardcoded numbers (~26x / ~0.00265 ZEC) even though @description warns: 'Do not state a number; fees depend on the network.'",
            }
        )

    # 7. Missing translations
    if not ko:
        issues.append(
            {
                "code": "missing-ko",
                "severity": "error",
                "locale": "ko",
                "message": "Missing Korean translation in lib/l10n/source/app_ko.arb.",
            }
        )
    if not zh:
        issues.append(
            {
                "code": "missing-zh",
                "severity": "error",
                "locale": "zh",
                "message": "Missing Simplified Chinese translation in lib/l10n/app_zh.arb.",
            }
        )

    # 8. Korean consistency & style-ko.md rules
    if ko:
        if "Post-quantum" in ko:
            issues.append(
                {
                    "code": "ko-untranslated-pq",
                    "severity": "warn",
                    "locale": "ko",
                    "message": "Keeps Latin 'Post-quantum' in Korean, while other keys use '포스트퀀텀'. Pick one convention and add to glossary.yaml.",
                }
            )
        if re.search(r"(합니다|습니다|십시오)\.?$", ko.strip()):
            issues.append(
                {
                    "code": "ko-politeness-style",
                    "severity": "warn",
                    "locale": "ko",
                    "message": "Uses 합니다체/하십시오체 instead of Vizor's 해요체 (docs/i18n/style-ko.md).",
                }
            )
        if "양자 안전" in ko or "양자 금고" in ko:
            issues.append(
                {
                    "code": "ko-term-drift",
                    "severity": "warn",
                    "locale": "ko",
                    "message": "Uses older Korean term ('양자 안전' / '양자 금고') instead of '포스트퀀텀 금고'.",
                }
            )

    # 9. Chinese consistency & style-zh.md rules
    if zh:
        if "Post-quantum" in zh:
            issues.append(
                {
                    "code": "zh-untranslated-pq",
                    "severity": "warn",
                    "locale": "zh",
                    "message": "Keeps Latin 'Post-quantum' in Chinese, while other keys use '后量子'. Pick one convention and add to glossary.yaml.",
                }
            )
        if "您" in zh:
            issues.append(
                {
                    "code": "zh-pronoun-style",
                    "severity": "warn",
                    "locale": "zh",
                    "message": "Uses formal '您' instead of '你' or pronoun-free phrasing (docs/i18n/style-zh.md).",
                }
            )
        if "抗量子" in zh or "量子金库" in zh and "后量子金库" not in zh:
            issues.append(
                {
                    "code": "zh-term-drift",
                    "severity": "warn",
                    "locale": "zh",
                    "message": "Uses variant Chinese term instead of '后量子' / '后量子金库'.",
                }
            )

    # 10. Near-duplicate warning
    if key in NEAR_DUPLICATE_PAIRS:
        other, reason = NEAR_DUPLICATE_PAIRS[key]
        issues.append(
            {
                "code": "near-duplicate",
                "severity": "info",
                "locale": "all",
                "message": f"Related to `{other}`: {reason}",
            }
        )

    # 11. Figma copy mismatch (when Figma copy has been populated or synced)
    if figma_copy is not None and figma_copy.strip() and figma_copy.strip() != en.strip():
        issues.append(
            {
                "code": "figma-mismatch",
                "severity": "warn",
                "locale": "en",
                "message": f"Differs from Figma copy: {figma_copy!r}",
            }
        )

    return issues


def check_glossary_gaps() -> list[dict[str, Any]]:
    raw = GLOSSARY_PATH.read_text(encoding="utf-8") if GLOSSARY_PATH.exists() else ""
    candidates = [
        {
            "term": "Bonsai",
            "present": bool(re.search(r"\bid:\s*bonsai\b", raw, re.I)),
            "recommendation": "Add as `dnt: true` (brand/protocol name, like Orchard/Sapling/Ironwood).",
        },
        {
            "term": "Post-quantum",
            "present": bool(re.search(r"\bid:\s*post_quantum\b", raw, re.I)),
            "recommendation": "Decide EN casing (`Post-quantum` vs `post-quantum`), KO (`포스트퀀텀` vs `Post-quantum`), ZH (`后量子` vs `Post-quantum`).",
        },
        {
            "term": "Post-quantum vault",
            "present": bool(re.search(r"\bid:\s*(post_quantum_vault|quantum_vault|vault)\b", raw, re.I)),
            "recommendation": "Standardize KO (`포스트퀀텀 금고`) and ZH (`后量子金库`) and disallow legacy `양자 금고` / `量子金库`.",
        },
        {
            "term": "Legacy (address)",
            "present": bool(re.search(r"\bid:\s*legacy\b", raw, re.I)),
            "recommendation": "Define term for legacy transparent addresses vs Post-quantum transparent addresses.",
        },
    ]
    return candidates


def discover_figma_images(screen_id: str) -> dict[str, dict[str, str]]:
    """Return available Figma PNGs in .design-refs/pq-figma/ for a screen."""
    result: dict[str, dict[str, str]] = {"desktop": {}, "mobile": {}}
    if not FIGMA_ASSETS_DIR.exists():
        return result
    for form in ("desktop", "mobile"):
        for theme in ("dark", "light"):
            candidate = FIGMA_ASSETS_DIR / f"{screen_id}-{form}-{theme}.png"
            if candidate.exists():
                result[form][theme] = os.path.relpath(candidate, FIGMA_ASSETS_DIR)
        # Also allow theme-agnostic fallback `<screen>-desktop.png`
        fallback = FIGMA_ASSETS_DIR / f"{screen_id}-{form}.png"
        if fallback.exists():
            for theme in ("dark", "light"):
                result[form].setdefault(theme, os.path.relpath(fallback, FIGMA_ASSETS_DIR))
    return result


def build_inventory() -> dict[str, Any]:
    en_arb = load_json(ARB_EN_PATH)
    ko_arb = load_json(ARB_KO_SOURCE_PATH)
    zh_arb = load_json(ARB_ZH_PATH)
    figma_refs = load_json(FIGMA_REFS_PATH)
    figma_screens = figma_refs.get("screens", {})

    # Optional extracted Figma text layers from figma_sync.py
    figma_extract_path = FIGMA_ASSETS_DIR / "figma_text_extract.json"
    figma_extracted = load_json(figma_extract_path) if figma_extract_path.exists() else {}

    main_keys = get_main_arb_keys()
    added_since_main = {k for k in en_arb if not k.startswith("@") and k not in main_keys}

    pattern_keys = set()
    for k, v in en_arb.items():
        if k.startswith("@"):
            continue
        meta = en_arb.get(f"@{k}", {})
        desc = meta.get("description", "") if isinstance(meta, dict) else ""
        if PQ_KEY_PATTERN.search(k) or (isinstance(v, str) and PQ_KEY_PATTERN.search(v)) or PQ_KEY_PATTERN.search(desc):
            pattern_keys.add(k)

    # All assigned keys from SCREEN_SPECS + any newly added / matched keys
    assigned_key_to_screen: dict[str, str] = {}
    for spec in SCREEN_SPECS:
        for k in spec["keys"]:
            assigned_key_to_screen[k] = spec["id"]

    all_target_keys = sorted(added_since_main | pattern_keys | set(assigned_key_to_screen.keys()))
    all_target_keys = [k for k in all_target_keys if k in en_arb and not k.startswith("@")]
    dart_refs = scan_dart_references(set(all_target_keys))

    items: list[dict[str, Any]] = []
    for key in all_target_keys:
        refs = dart_refs.get(key, [])
        is_unused = len(refs) == 0
        screen_id = "unused_orphan" if is_unused else assigned_key_to_screen.get(key, "home_nav")

        en_val = en_arb.get(key, "")
        ko_val = ko_arb.get(key, "")
        zh_val = zh_arb.get(key, "")
        meta = en_arb.get(f"@{key}", {}) if isinstance(en_arb.get(f"@{key}"), dict) else {}
        desc = meta.get("description", "")
        placeholders = sorted(meta.get("placeholders", {}).keys()) if isinstance(meta.get("placeholders"), dict) else []

        figma_screen_cfg = figma_screens.get(screen_id, {})
        figma_copy = figma_screen_cfg.get("figmaCopies", {}).get(key)

        issues = lint_arb_entry(key, en_val, ko_val, zh_val, desc, refs, figma_copy=figma_copy)
        items.append(
            {
                "key": key,
                "kind": "arb",
                "screenId": screen_id,
                "en": en_val,
                "ko": ko_val,
                "zh": zh_val,
                "figmaCopy": figma_copy or "",
                "description": desc,
                "isSecurity": desc.startswith("[security]"),
                "placeholders": placeholders,
                "refs": refs,
                "isUnused": is_unused,
                "addedSinceMain": key in added_since_main,
                "issues": issues,
            }
        )

    # Append Rust & hardcoded Dart items
    non_arb_items = scan_non_arb_strings()
    items.extend(non_arb_items)

    # Build enriched screen metadata with capture availability & Figma links/images
    screens: list[dict[str, Any]] = []
    for spec in SCREEN_SPECS:
        sid = spec["id"]
        screen_items = [it for it in items if it["screenId"] == sid]
        captures = []
        for cap in spec["captures"]:
            resolved_desktop = {}
            for theme, rel_path in cap.get("desktop", {}).items():
                if (REPO_ROOT / rel_path).exists():
                    resolved_desktop[theme] = rel_path
            resolved_mobile = {}
            for theme, rel_path in cap.get("mobile", {}).items():
                if (REPO_ROOT / rel_path).exists():
                    resolved_mobile[theme] = rel_path
            captures.append(
                {
                    "id": cap["id"],
                    "label": cap["label"],
                    "desktop": resolved_desktop,
                    "mobile": resolved_mobile,
                }
            )
        fcfg = figma_screens.get(sid, {})
        screens.append(
            {
                "id": sid,
                "order": spec["order"],
                "title": spec["title"],
                "subtitle": spec["subtitle"],
                "captures": captures,
                "figmaDesktopUrl": fcfg.get("figmaDesktopUrl", ""),
                "figmaMobileUrl": fcfg.get("figmaMobileUrl", ""),
                "figmaImages": discover_figma_images(sid),
                "figmaExtractedTexts": figma_extracted.get(sid, []),
                "itemCount": len(screen_items),
                "issueCount": sum(len(it["issues"]) for it in screen_items),
            }
        )

    # Terminology matrix for Consistency tab
    terminology = build_terminology_summary(items)

    return {
        "generatedFromBranch": get_git_branch(),
        "generatedFromCommit": get_git_sha(),
        "figmaFileUrl": figma_refs.get("figmaFileUrl", ""),
        "figmaTokenConfigured": bool(os.environ.get("FIGMA_TOKEN")),
        "screens": screens,
        "items": items,
        "glossaryGaps": check_glossary_gaps(),
        "terminology": terminology,
        "stats": {
            "totalItems": len(items),
            "arbItems": sum(1 for it in items if it["kind"] == "arb"),
            "unusedArbItems": sum(1 for it in items if it["isUnused"]),
            "nonArbItems": sum(1 for it in items if it["kind"] != "arb"),
            "itemsWithIssues": sum(1 for it in items if it["issues"]),
            "totalIssues": sum(len(it["issues"]) for it in items),
            "errorIssues": sum(1 for it in items for iss in it["issues"] if iss["severity"] == "error"),
            "warnIssues": sum(1 for it in items for iss in it["issues"] if iss["severity"] == "warn"),
        },
    }


def build_terminology_summary(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    arb_items = [it for it in items if it["kind"] == "arb"]
    rust_items = [it for it in items if it["kind"] != "arb"]

    def count_matches(seq: list[dict[str, Any]], field: str, regex: str) -> list[str]:
        rx = re.compile(regex)
        return [it["key"] for it in seq if rx.search(it.get(field, ""))]

    return [
        {
            "category": "English — PQ term",
            "variants": [
                {"label": "Post-quantum", "keys": count_matches(arb_items, "en", r"\bPost-quantum\b")},
                {"label": "post-quantum (lowercase)", "keys": count_matches(arb_items, "en", r"\bpost-quantum\b")},
                {"label": "Quantum-Safe (Rust/Dart)", "keys": count_matches(rust_items, "en", r"\bQuantum-Safe\b")},
                {"label": "Bonsai", "keys": count_matches(arb_items, "en", r"\bBonsai\b")},
                {"label": "quantum-resistant", "keys": count_matches(arb_items, "en", r"\bquantum-resistant\b")},
            ],
        },
        {
            "category": "English — Action verbs",
            "variants": [
                {"label": "Deposit / Deposited", "keys": count_matches(arb_items, "en", r"\b[Dd]eposit(ed)?\b")},
                {"label": "Withdraw / Withdrawn", "keys": count_matches(arb_items, "en", r"\b[Ww]ithdraw(n|ing)?\b")},
                {"label": "Move / Moved / Moving", "keys": count_matches(arb_items, "en", r"\b[Mm]ov(e|ed|ing)\b")},
            ],
        },
        {
            "category": "English — Apostrophes",
            "variants": [
                {"label": "Straight (')", "keys": count_matches(arb_items, "en", r"'")},
                {"label": "Curly (’)", "keys": count_matches(arb_items, "en", r"’")},
            ],
        },
        {
            "category": "Korean — PQ term & style",
            "variants": [
                {"label": "포스트퀀텀", "keys": count_matches(arb_items, "ko", r"포스트퀀텀")},
                {"label": "Post-quantum (untranslated)", "keys": count_matches(arb_items, "ko", r"Post-quantum")},
                {"label": "양자 (quantum)", "keys": count_matches(arb_items, "ko", r"양자")},
                {"label": "합니다체/하십시오체 (style violation)", "keys": count_matches(arb_items, "ko", r"(합니다|습니다|십시오)\.?$")},
            ],
        },
        {
            "category": "Chinese — PQ term & style",
            "variants": [
                {"label": "后量子", "keys": count_matches(arb_items, "zh", r"后量子")},
                {"label": "Post-quantum (untranslated)", "keys": count_matches(arb_items, "zh", r"Post-quantum")},
                {"label": "您 (formal pronoun violation)", "keys": count_matches(arb_items, "zh", r"您")},
            ],
        },
    ]


def get_git_branch() -> str:
    try:
        return subprocess.check_output(["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd=REPO_ROOT).decode().strip()
    except Exception:
        return "unknown"


def get_git_sha() -> str:
    try:
        return subprocess.check_output(["git", "rev-parse", "--short", "HEAD"], cwd=REPO_ROOT).decode().strip()
    except Exception:
        return "unknown"


def render_markdown_report(inv: dict[str, Any], review_state: dict[str, Any] | None = None) -> str:
    reviews = (review_state or {}).get("reviews", {})
    lines = [
        f"# Vizor Post-quantum / Bonsai Copy Review",
        "",
        f"- **Branch:** `{inv['generatedFromBranch']}` (`{inv['generatedFromCommit']}`)",
        f"- **Total entries:** {inv['stats']['totalItems']} ({inv['stats']['arbItems']} ARB, {inv['stats']['unusedArbItems']} unused, {inv['stats']['nonArbItems']} Rust/Dart)",
        f"- **Automated lint findings:** {inv['stats']['totalIssues']} across {inv['stats']['itemsWithIssues']} entries ({inv['stats']['errorIssues']} errors, {inv['stats']['warnIssues']} warnings)",
        "",
    ]
    for screen in inv["screens"]:
        screen_items = [it for it in inv["items"] if it["screenId"] == screen["id"]]
        if not screen_items:
            continue
        lines.append(f"## {screen['order']:02d}. {screen['title']}")
        lines.append("")
        lines.append(f"_{screen['subtitle']}_")
        if screen["figmaDesktopUrl"]:
            lines.append(f"- Figma Desktop: {screen['figmaDesktopUrl']}")
        if screen["figmaMobileUrl"]:
            lines.append(f"- Figma Mobile: {screen['figmaMobileUrl']}")
        lines.append("")
        lines.append("| Key | Status | EN | KO | ZH | Issues / Notes |")
        lines.append("| --- | --- | --- | --- | --- | --- |")
        for it in screen_items:
            rev = reviews.get(it["key"], {})
            status = rev.get("status", "pending")
            en_text = (rev.get("en") or it["en"]).replace("\n", "\\n").replace("|", "\\|")
            ko_text = (rev.get("ko") or it["ko"]).replace("\n", "\\n").replace("|", "\\|")
            zh_text = (rev.get("zh") or it["zh"]).replace("\n", "\\n").replace("|", "\\|")
            notes = []
            for iss in it["issues"]:
                notes.append(f"[{iss['severity']}] {iss['code']}: {iss['message']}")
            if rev.get("comment"):
                notes.append(f"Reviewer: {rev['comment']}")
            note_str = "<br>".join(notes).replace("|", "\\|")
            lines.append(f"| `{it['key']}` | {status} | {en_text} | {ko_text} | {zh_text} | {note_str} |")
        lines.append("")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Extract and lint all Vizor PQ / Bonsai copy.")
    parser.add_argument("--json", action="store_true", help="Output full inventory as JSON")
    parser.add_argument("--markdown", action="store_true", help="Output Markdown review report")
    parser.add_argument("--summary", action="store_true", help="Print concise summary of findings")
    args = parser.parse_args()

    inv = build_inventory()
    review_state = load_json(REVIEW_STATE_PATH)

    if args.json:
        print(json.dumps(inv, ensure_ascii=False, indent=2))
        return 0
    if args.markdown:
        print(render_markdown_report(inv, review_state))
        return 0

    # Default: summary
    st = inv["stats"]
    print(
        f"Vizor PQ/Bonsai Copy Inventory ({inv['generatedFromBranch']} @ {inv['generatedFromCommit']})\n"
        f"  ARB keys:      {st['arbItems']} ({st['unusedArbItems']} unused)\n"
        f"  Rust/Dart:     {st['nonArbItems']}\n"
        f"  Lint findings: {st['totalIssues']} across {st['itemsWithIssues']} items "
        f"({st['errorIssues']} errors, {st['warnIssues']} warnings)\n"
    )
    for sc in inv["screens"]:
        print(f"  {sc['order']:02d}. {sc['title']:42s} {sc['itemCount']:2d} items, {sc['issueCount']:2d} findings")
    return 0


if __name__ == "__main__":
    sys.exit(main())
