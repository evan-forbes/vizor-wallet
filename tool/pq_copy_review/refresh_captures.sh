#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT_DIR"

echo "Refreshing Desktop PQ/Vault & Home captures (light + dark)..."
fvm flutter test --update-goldens --tags figma-capture --run-skipped \
  test/figma_compare/quantum_vault_capture_desktop_test.dart \
  test/figma_compare/home_design_capture_desktop_test.dart

echo "Refreshing Mobile PQ/Vault & Home captures (light + dark)..."
fvm flutter test --update-goldens --tags figma-capture --run-skipped \
  --dart-define=VIZOR_FORM_FACTOR=mobile \
  test/figma_compare/quantum_vault_capture_mobile_test.dart \
  test/figma_compare/home_design_capture_mobile_test.dart

echo "Done! Captures updated in build/post-quantum-captures/ and build/home-design-captures/."
