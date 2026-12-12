#!/usr/bin/env bash
# verify_and_complete.sh -- One self-contained command to finish Ultron.
# Optimised for speed: fmt + clippy + check --tests first, then full tests.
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

# ---------------------------------------------------------------------------
# Step 0: Format check
# ---------------------------------------------------------------------------
echo ""
echo "▶ Step 0/4: cargo fmt --check --all..."
if ! cargo fmt --check --all 2>&1 | tail -3; then
  echo ""
  echo "❌ cargo fmt --check FAILED — run 'cargo fmt --all' to fix."
  echo "   See full output above. Re-run this script after fixing."
  exit 1
fi
echo "   ✅ Format check passed"

# ---------------------------------------------------------------------------
# Step 1: Lint check
# ---------------------------------------------------------------------------
echo ""
echo "▶ Step 1/4: cargo clippy --workspace -- -D warnings..."
if ! cargo clippy --workspace -- -D warnings 2>&1 | tail -5; then
  echo ""
  echo "❌ cargo clippy FAILED — fix lint errors first."
  echo "   See full output above. Re-run this script after fixing."
  exit 1
fi
echo "   ✅ Clippy passed"

# ---------------------------------------------------------------------------
# Step 2: Fast type-check (catches E0308/E0277/E0599 in ~30s)
# ---------------------------------------------------------------------------
echo ""
echo "▶ Step 2/4: cargo check --tests --workspace (fast type-check)..."
if ! cargo check --tests --workspace 2>&1 | tail -3; then
  echo ""
  echo "❌ cargo check --tests FAILED — fix type errors first."
  echo "   See full output above. Re-run this script after fixing."
  exit 1
fi
echo "   ✅ Type-check passed"

# ---------------------------------------------------------------------------
# Step 3: Full tests (only if check passed)
# ---------------------------------------------------------------------------
echo ""
echo "▶ Step 3/4: cargo test --workspace --no-fail-fast..."
export CHROME_PATH="${CHROME_PATH:-/usr/bin/chromium-browser}"

if ! cargo test --workspace --no-fail-fast 2>&1 | tail -15; then
  echo ""
  echo "❌ cargo test --workspace FAILED — see errors above."
  echo "   Fix them, then re-run this script."
  exit 1
fi
echo "   ✅ All tests passed"

# ---------------------------------------------------------------------------
# Step 4: Commit + push
# ---------------------------------------------------------------------------
echo ""
echo "▶ Step 4/4: Commit Cargo.lock and push..."
git add Cargo.lock 2>/dev/null || true
git commit -m "chore: regenerate Cargo.lock after dependency resolution" 2>/dev/null || true
git push origin arena/f980ec06-all-my-repositories

echo ""
echo "🎉 Ultron is done. All tests pass, Cargo.lock committed and pushed."
exit 0
