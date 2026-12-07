#!/usr/bin/env bash
# verify_and_complete.sh -- One self-contained command to finish Ultron.
#
# Pulls latest meta-tools fix, runs fast verification (cargo check --tests
# before full cargo test), commits Cargo.lock, and pushes.
#
# Usage: bash verify_and_complete.sh
set -euo pipefail

echo "========================================"
echo "Ultron: pull + verify + commit + push"
echo "========================================"

# Pull latest (handles unrelated histories)
git pull origin arena/f980ec06-all-my-repositories --no-rebase --allow-unrelated-histories 2>&1 || true

# Resolve any Cargo.lock / Cargo.toml conflicts by taking remote versions
if git status --porcelain | grep -qE '^(AA|UU)'; then
  echo "🔧 Resolving merge conflicts (taking remote versions)..."
  git checkout --theirs Cargo.lock crates/ultron-cdp/Cargo.toml 2>/dev/null || true
  git add Cargo.lock crates/ultron-cdp/Cargo.toml 2>/dev/null || true
  git commit -m "chore: resolve merge conflicts for Cargo.lock and CDP Cargo.toml" 2>/dev/null || true
fi

# Fast type-check first (catches E0308/E0277/E0599 in ~30s vs ~5min for full test build)
echo ""
echo "▶ Fast type-check (cargo check --tests)..."
if ! cargo check --tests --workspace 2>&1 | tail -5; then
  echo ""
  echo "❌ cargo check --tests FAILED — fix the type errors above first."
  echo "   See .meta_tools/reports/codespace_verify.json for details."
  exit 1
fi
echo "   ✅ Type-check passed"

# Run full verification (tests)
echo ""
echo "▶ Running full test verification..."
CHROME_PATH="${CHROME_PATH:-/usr/bin/chromium-browser}" ./verify_ultron.sh
VERIFY_EXIT=$?

if [ $VERIFY_EXIT -eq 0 ]; then
  echo ""
  echo "✅ All checks passed — committing Cargo.lock and pushing..."
  git add Cargo.lock 2>/dev/null || true
  git commit -m "chore: regenerate Cargo.lock after dependency resolution" 2>/dev/null || true
  git push origin arena/f980ec06-all-my-repositories
  echo ""
  echo "🎉 Ultron is done. All tests pass, Cargo.lock committed and pushed."
else
  echo ""
  echo "⚠️  Verification exit code: $VERIFY_EXIT"
  echo "   1 = tests failed (see .meta_tools/reports/VERIFY_REPORT.md)"
  echo "   2 = environment missing (need Chromium or crates.io access)"
  echo "   3 = needs human review"
  echo ""
  echo "   Fix the issues above, then run this script again."
fi

exit $VERIFY_EXIT
