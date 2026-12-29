# Bundle: mino-issues-a

Applied to `MinoCraft` by `.github/workflows/dispatch-bundle.yml`
(`workflow_dispatch`), which runs the test command below on a GitHub runner and
opens a pull request only if the tests pass.

## Issues addressed

| Issue | Change |
| --- | --- |
| #36 invalid YAML | `configs/plugins/DiscordSRV/console-overrides.yml` filter keys are single-quoted; CI now validates every YAML file. |
| #37 webhook safety | New `WebhookPayload` builds the JSON with `"allowed_mentions":{"parse":[]}`, escapes all `U+0000`–`U+001F` characters, caps content at 2000 characters, and honours `discord.owner-webhook-env` / `discord.staff-webhook-env`. |
| #38 combat lock | Only the acting staff member is locked. The target is no longer locked, so a rule-breaker cannot buy immunity by hitting someone every few minutes. `fairplay.admin` bypasses the lock entirely. Expired entries are evicted. |
| #41 staff duration guard | Aliases (`eban`, `ipban`, `banip`, `tban`, `etempban`, `emute`, `muteip`, …) resolve to their root command; namespaced labels are stripped; bare numbers are refused instead of guessed; flags such as `-s` no longer hide the duration; the duplicated colon-strip block is gone. |
| #44 maintenance scripts | `cron-maintenance.sh` and `cleanup.sh` canonicalize `SERVER_ROOT`/`LOG_DIR` before the containment check, refuse `LOG_DIR == SERVER_ROOT`, only delete log files, never delete `latest.log`, and validate `LOG_KEEP_DAYS`. CI runs `bash -n` on `cleanup.sh` and parses every `*.ps1`. `check-staging-logs.ps1` now flags `Exception in thread` in the final-log pass too. |

## Not addressed here (still open)

- #39 playtime accounting, #40 `/fp grant`, #42 usage store, #43 backup streaming,
  #45 checksums/RCON strictness, #46 broader doc drift. These need larger,
  separately reviewed changes.

## Test command

```
bash -n scripts/*.sh && bash scripts/test-backup-encrypted.sh && cd plugins/FairPlayRetention && mvn -B -ntp clean verify
```
