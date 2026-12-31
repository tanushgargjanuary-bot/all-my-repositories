#!/usr/bin/env bash
# Close code-complete Ultron-Jarvis issues, verifying every step.
# Safe to re-run: already-closed items are skipped.
REPO="tanushgargjanuary-bot/Ultron-Jarvis"
ISSUES=(162 163 164 171 172 173)
DRAFTS=(221 222)

if ! command -v gh >/dev/null 2>&1; then
  echo "ERROR: gh CLI not found in this codespace."; exit 1
fi
if ! gh auth status >/dev/null 2>&1; then
  echo "ERROR: gh is not authenticated. Run: gh auth login"; exit 1
fi
if ! gh repo view "$REPO" >/dev/null 2>&1; then
  echo "ERROR: no access to $REPO with current gh auth."; exit 1
fi

echo "Will close with reason=completed: ${ISSUES[*]}"
read -r -p "Proceed? [y/N] " ans
case "$ans" in
  y|Y|yes|YES) ;;
  *) echo "Aborted - nothing changed."; exit 0 ;;
esac

closed=0; skipped=0; failed=0
for n in "${ISSUES[@]}"; do
  state=$(gh issue view "$n" --repo "$REPO" --json state -q .state 2>/dev/null)
  if [[ "$state" == "CLOSED" ]]; then
    echo "#$n already closed - skipping"; skipped=$((skipped+1)); continue
  elif [[ "$state" != "OPEN" ]]; then
    echo "#$n state check failed (got '${state:-empty}') - skipping"; failed=$((failed+1)); continue
  fi
  if gh issue close "$n" --repo "$REPO" --reason completed >/dev/null 2>&1; then
    verify=$(gh issue view "$n" --repo "$REPO" --json state -q .state 2>/dev/null)
    if [[ "$verify" == "CLOSED" ]]; then
      echo "#$n closed and verified"; closed=$((closed+1))
    else
      echo "#$n close ran but verify shows '$verify'"; failed=$((failed+1))
    fi
  else
    echo "#$n close FAILED (check permissions)"; failed=$((failed+1))
  fi
done

read -r -p "Also close superseded draft PRs ${DRAFTS[*]}? [y/N] " ans2
case "$ans2" in
  y|Y|yes|YES)
    for n in "${DRAFTS[@]}"; do
      state=$(gh pr view "$n" --repo "$REPO" --json state -q .state 2>/dev/null)
      if [[ "$state" == "CLOSED" || "$state" == "MERGED" ]]; then
        echo "PR #$n already $state - skipping"; continue
      elif [[ "$state" != "OPEN" ]]; then
        echo "PR #$n state check failed ('${state:-empty}') - skipping"; continue
      fi
      if gh pr close "$n" --repo "$REPO" >/dev/null 2>&1; then
        verify=$(gh pr view "$n" --repo "$REPO" --json state -q .state 2>/dev/null)
        if [[ "$verify" == "CLOSED" ]]; then
          echo "PR #$n closed and verified"
        else
          echo "PR #$n close ran but verify shows '$verify'"
        fi
      else
        echo "PR #$n close FAILED"
      fi
    done
    ;;
  *) echo "Draft PRs skipped." ;;
esac

echo "Summary: closed=$closed skipped=$skipped failed=$failed"
echo "Remaining open issues:"
gh issue list --repo "$REPO" --state open --limit 30
[[ $failed -eq 0 ]] && exit 0 || exit 1
