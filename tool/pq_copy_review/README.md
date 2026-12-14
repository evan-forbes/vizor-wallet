# Post-quantum / Bonsai Copy Review System

A zero-dependency local workbench and CLI toolkit to review, compare against Figma, lint, edit, and apply all Post-quantum / Bonsai copy across Vizor (`EN`, `KO`, `ZH`, hardcoded Dart strings, and Rust FFI errors).

## Quick start

```bash
# 1. Start the interactive Copy Review Workbench (opens http://127.0.0.1:4173)
python3 tool/pq_copy_review/server.py --open
```

Everything you edit or comment on is saved immediately to gitignored `copy-review.json` at the repo root.

## What's included

| File | Purpose |
| --- | --- |
| `server.py` | Local web workbench (`http://127.0.0.1:4173`) with visual screen renders, Figma side-by-side comparison, inline EN/KO/ZH editing, filters, Consistency & Glossary audit, and live diff/export. |
| `inventory.py` | Live extractor & automated linter across `lib/l10n/{app_en.arb,source/app_ko.arb,app_zh.arb}`, `glossary.yaml`, `lib/src/**/*.dart`, and `rust/src/`. Run `--summary`, `--markdown`, or `--json`. |
| `figma_sync.py` | Fetches Figma frame renders (`PNG`) and `TEXT` layers from linked Figma frame URLs (`FIGMA_TOKEN`) into gitignored `.design-refs/pq-figma/`. |
| `figma_refs.json` | Maps each PQ/Bonsai screen to its Desktop & Mobile Figma frame URLs and optional per-key Figma copy snapshots. |
| `translate.py` | Translates EN copy edits into Vizor-compliant `KO` & `ZH` using `docs/i18n/style-{ko,zh}.md` and `glossary.yaml` (via `claude` / `gemini` / `codex` CLI), writing proposals into `copy-review.json`. |
| `apply_edits.py` | Generates a unified ARB diff (`--dry-run`) and writes approved edits back to `lib/l10n/{app_en.arb,source/app_ko.arb,app_zh.arb}` (`--apply --generate`). |
| `refresh_captures.sh` | Re-runs the Desktop and Mobile `figma-capture` tests to refresh all 80 light/dark Flutter renders after copy edits. |
| `test_pq_copy_review.py` | Unit & HTTP integration tests (`python3 -m unittest tool/pq_copy_review/test_pq_copy_review.py`). |

## Connecting Figma designs

You have two ways to compare Flutter renders and copy against Figma:

1. **Drag & drop / paste URLs in the UI (no token required):**
   - Open any screen in the workbench, paste the Desktop/Mobile Figma frame URL (`?node-id=...`), and drop an exported Figma PNG onto the **Figma Reference** slot.
   - Images save to gitignored `.design-refs/pq-figma/<screen>-<desktop|mobile>-<dark|light>.png`.
   - Paste any Figma text layer copy into the **FIGMA COPY REF** box on a copy card to flag mismatches automatically.
2. **Automatic Figma REST API sync (`FIGMA_TOKEN`):**
   - Paste frame URLs into `tool/pq_copy_review/figma_refs.json` (or via the UI) and run:
     ```bash
     export FIGMA_TOKEN="figd_..."
     python3 tool/pq_copy_review/figma_sync.py
     ```
   - Or click **Sync Figma Now** on the **Export & Apply** tab.

## Applying approved edits back to Vizor

```bash
# Preview exact unified diff across EN / KO / ZH ARB files
python3 tool/pq_copy_review/apply_edits.py --dry-run

# Apply edits and regenerate Dart l10n + bundled UI font subsets
python3 tool/pq_copy_review/apply_edits.py --apply --generate

# (Optional) Also delete unused keys marked 'Remove'
python3 tool/pq_copy_review/apply_edits.py --apply --delete-unused --generate

# Refresh Flutter captures to visually verify the updated copy
tool/pq_copy_review/refresh_captures.sh
```
