#!/usr/bin/env python3
"""Translate edited English copy into Vizor-compliant Korean and Simplified Chinese.

Reads Vizor's style guides (docs/i18n/style-ko.md, docs/i18n/style-zh.md) and
glossary (lib/l10n/glossary.yaml), translates one or more keys from their
proposed (or current) English text, validates placeholder preservation, and
writes the proposed KO/ZH text into copy-review.json for human review.

Usage:
  # Translate all EN-edited keys in copy-review.json that don't yet have KO/ZH edits:
  python3 tool/pq_copy_review/translate.py

  # Translate specific keys:
  python3 tool/pq_copy_review/translate.py --keys postQuantumLive postQuantumLiveBody

  # Force re-translation even if KO/ZH already has a proposed edit:
  python3 tool/pq_copy_review/translate.py --overwrite
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from inventory import (
    GLOSSARY_PATH,
    REPO_ROOT,
    REVIEW_STATE_PATH,
    build_inventory,
    load_json,
)

STYLE_KO_PATH = REPO_ROOT / "docs" / "i18n" / "style-ko.md"
STYLE_ZH_PATH = REPO_ROOT / "docs" / "i18n" / "style-zh.md"

PLACEHOLDER_RE = re.compile(r"\{[a-zA-Z0-9_]+\}")


def detect_backend(preferred: str | None = None) -> str:
    candidates = [preferred] if preferred and preferred != "auto" else ["claude", "gemini", "codex"]
    for name in candidates:
        if name and shutil.which(name):
            return name
    raise RuntimeError(
        "No supported translation CLI found on PATH (looked for: claude, gemini, codex)."
    )


def build_translation_prompt(entries: list[dict[str, Any]]) -> str:
    style_ko = STYLE_KO_PATH.read_text(encoding="utf-8") if STYLE_KO_PATH.exists() else ""
    style_zh = STYLE_ZH_PATH.read_text(encoding="utf-8") if STYLE_ZH_PATH.exists() else ""
    glossary = GLOSSARY_PATH.read_text(encoding="utf-8") if GLOSSARY_PATH.exists() else ""

    payload = [
        {
            "key": e["key"],
            "english": e["targetEn"],
            "previousEnglish": e["currentEn"],
            "previousKo": e["currentKo"],
            "previousZh": e["currentZh"],
            "description": e["description"],
            "placeholders": e["placeholders"],
        }
        for e in entries
    ]

    return f"""You are translating UI copy for Vizor (a Zcash wallet) from English into Korean (`ko`) and Simplified Chinese (`zh`).

Follow Vizor's style guides and glossary strictly:

### Korean style guide (docs/i18n/style-ko.md)
{style_ko}

### Simplified Chinese style guide (docs/i18n/style-zh.md)
{style_zh}

### Glossary (lib/l10n/glossary.yaml)
{glossary}

### Additional Post-quantum / Bonsai rules
- Keep `Zcash`, `ZEC`, `Vizor`, `Bonsai`, `tu1` in Latin script verbatim.
- In English, `post-quantum` and `quantum-safe` are lowercase mid-sentence (only capitalized at the start of a sentence or standalone label).
- Translate `post-quantum vault` as `포스트퀀텀 금고` (KO) and `后量子金库` (ZH).
- Translate `post-quantum` / `Post-quantum` consistently as `포스트퀀텀` (KO) and `后量子` (ZH).
- Preserve every ICU placeholder (e.g. `{{pool}}`, `{{amount}}`, `{{ticker}}`, `{{address}}`) and explicit `\\n` line breaks verbatim.
- Match the punctuation style of the English source (if the English label/title has no trailing period, omit the trailing period in KO/ZH too).
- Korean MUST use 해요체 (never 합니다체/하십시오체).
- Chinese MUST avoid `您` (use pronoun-free phrasing or `你` sparingly) and use full-width Chinese punctuation (`，。！？`) with spaces around Latin words/numbers.
- Never insert invisible Unicode joiners (U+200D); write normal Korean spaces.

### Strings to translate
```json
{json.dumps(payload, ensure_ascii=False, indent=2)}
```

Return ONLY a valid JSON object mapping each key to `{{"ko": "...", "zh": "..."}}`. No markdown fences, no commentary."""


def extract_json_object(raw: str) -> dict[str, Any]:
    text = raw.strip()
    # Strip markdown code fences if present
    fence = re.search(r"```(?:json)?\s*(\{[\s\S]*\})\s*```", text)
    if fence:
        text = fence.group(1)
    else:
        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end != -1 and end > start:
            text = text[start : end + 1]
    parsed = json.loads(text)
    if not isinstance(parsed, dict):
        raise ValueError("Translator response must be a JSON object")
    return parsed


def validate_placeholders(source_en: str, translated: str, key: str, locale: str) -> None:
    expected = sorted(PLACEHOLDER_RE.findall(source_en))
    actual = sorted(PLACEHOLDER_RE.findall(translated))
    if expected != actual:
        raise ValueError(
            f"Placeholder mismatch for {key} ({locale}): expected {expected}, got {actual} in {translated!r}"
        )


def invoke_backend(prompt: str, backend: str) -> str:
    env = os.environ.copy()
    # Avoid nested Claude Code session guard if invoked from inside a Claude Code shell.
    env.pop("CLAUDECODE", None)

    if backend == "claude":
        cmd = [
            "claude",
            "-p",
            "--no-session-persistence",
            "--tools",
            "",
            "--output-format",
            "text",
        ]
        proc = subprocess.run(cmd, input=prompt, text=True, capture_output=True, timeout=120, env=env)
    elif backend == "gemini":
        cmd = ["gemini", "-p", prompt]
        proc = subprocess.run(cmd, text=True, capture_output=True, timeout=120, env=env)
    elif backend == "codex":
        cmd = ["codex", "exec", "--skip-git-repo-check", "-"]
        proc = subprocess.run(cmd, input=prompt, text=True, capture_output=True, timeout=120, env=env)
    else:
        raise ValueError(f"Unsupported backend: {backend}")

    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "").strip()[:500]
        raise RuntimeError(f"{backend} exited with code {proc.returncode}: {err}")
    return proc.stdout


def translate_keys(
    keys: list[str] | None = None,
    *,
    overwrite: bool = False,
    backend: str | None = None,
    state_path: Path = REVIEW_STATE_PATH,
    save: bool = True,
) -> dict[str, Any]:
    inv = build_inventory()
    by_key = {it["key"]: it for it in inv["items"] if it["kind"] == "arb"}
    state = load_json(state_path) or {"version": 1, "updatedAt": "", "reviews": {}}
    reviews = state.setdefault("reviews", {})

    entries: list[dict[str, Any]] = []
    if keys:
        target_keys = [k for k in keys if k in by_key]
    else:
        # Auto-select every ARB key with a proposed EN edit where KO or ZH is blank (or all edited if overwrite=True)
        target_keys = []
        for k, rev in reviews.items():
            if k not in by_key:
                continue
            proposed_en = (rev.get("en") or "").strip()
            if not proposed_en or proposed_en == by_key[k]["en"]:
                continue
            if overwrite or not (rev.get("ko") or "").strip() or not (rev.get("zh") or "").strip():
                target_keys.append(k)

    for k in target_keys:
        it = by_key[k]
        rev = reviews.get(k, {})
        target_en = (rev.get("en") or "").strip() or it["en"]
        entries.append(
            {
                "key": k,
                "targetEn": target_en,
                "currentEn": it["en"],
                "currentKo": it["ko"],
                "currentZh": it["zh"],
                "description": it["description"],
                "placeholders": it["placeholders"],
            }
        )

    if not entries:
        return {"backend": None, "translated": {}, "skipped": "No EN-edited keys needing KO/ZH translation."}

    chosen_backend = detect_backend(backend)
    prompt = build_translation_prompt(entries)
    raw = invoke_backend(prompt, chosen_backend)
    parsed = extract_json_object(raw)

    translated: dict[str, dict[str, str]] = {}
    now = datetime.now(timezone.utc).isoformat()
    for e in entries:
        k = e["key"]
        item_res = parsed.get(k)
        if not isinstance(item_res, dict):
            continue
        ko_new = str(item_res.get("ko", "")).strip()
        zh_new = str(item_res.get("zh", "")).strip()
        if ko_new:
            validate_placeholders(e["targetEn"], ko_new, k, "ko")
        if zh_new:
            validate_placeholders(e["targetEn"], zh_new, k, "zh")

        rev = reviews.get(k, {"status": "needs_edit", "en": e["targetEn"], "ko": "", "zh": "", "comment": ""})
        if overwrite or not (rev.get("ko") or "").strip():
            rev["ko"] = ko_new
        if overwrite or not (rev.get("zh") or "").strip():
            rev["zh"] = zh_new
        rev["updatedAt"] = now
        reviews[k] = rev
        translated[k] = {"ko": rev["ko"], "zh": rev["zh"]}

    if save and translated:
        state["updatedAt"] = now
        tmp = state_path.with_suffix(state_path.suffix + ".tmp")
        tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        tmp.replace(state_path)

    return {"backend": chosen_backend, "translated": translated}


def main() -> int:
    parser = argparse.ArgumentParser(description="Translate EN copy edits into Vizor KO & ZH.")
    parser.add_argument("--keys", nargs="*", help="Specific ARB keys to translate (default: all EN-edited keys)")
    parser.add_argument("--overwrite", action="store_true", help="Overwrite existing proposed KO/ZH edits")
    parser.add_argument("--backend", choices=("auto", "claude", "gemini", "codex"), default="auto")
    parser.add_argument("--dry-run", action="store_true", help="Print translations without writing copy-review.json")
    args = parser.parse_args()

    res = translate_keys(
        keys=args.keys or None,
        overwrite=args.overwrite,
        backend=args.backend,
        save=not args.dry_run,
    )
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
