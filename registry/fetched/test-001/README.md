# MinoCraft

Server-as-code for an Indian Minecraft 1.8.8/1.8.9 cracked PvP server.

## Repository map

- `configs/server/` — server properties and Java 17 launch script
- `configs/plugins/` — plugin configuration and compatibility notes
- `plugins/FairPlayRetention/` — Java 17 plugin, tests and Maven build
- `docs/` — deployment and production-readiness gates
- `scripts/` — safe maintenance scripts

## Phase 1 runtime

- Minecraft server: PandaSpigot 1.8.8
- Java: 17
- Container: 2 GiB; JVM heap: `-Xms1300M -Xmx1300M`
- Player cap: 30
- FairPlayRetention: HikariCP + MySQL when all credentials are supplied; persistent embedded H2 otherwise
- Daily reset: 00:00 Asia/Kolkata

## Production plugin set

Live production should contain only the gameplay/runtime plugins listed below and FairPlayRetention. FastAsyncWorldEdit (FAWE) is **setup-only**: do not keep it in the live production plugins directory on the 2 GiB host. Build/enable the pinned legacy FAWE fork in a separate build/staging environment to prepare maps, then remove it before production startup.

## Pinned server and plugin candidates

These are version-pinned upstream sources/download pages for the intended 1.8.8 + Java 17 stack. Compatibility is not inferred from the version number alone: the production-readiness matrix must be run on the exact PandaSpigot build before deployment.

| Component | Pinned version/source | Download or source |
|---|---|---|
| PandaSpigot | Minecraft 1.8.8 build 226; SHA256 `ac73146b275230cbd0612ef0f3d6b40333abd3182beae457cad5321efff6359b` | [Source commit](https://github.com/hpfxd/PandaSpigot/commit/6bee6735a5d5503a312c61a2b4da3df8a7212586) · [Build 226 paperclip](https://downloads.hpfxd.com/v2/projects/pandaspigot/versions/1.8.8/builds/226/downloads/paperclip) |
| LuckPerms Bukkit | 5.4.145 | [Bukkit release](https://modrinth.com/plugin/luckperms/version/v5.4.145-bukkit) |
| AuthMeReloaded | 5.6.0 legacy JAR for 1.8.x–1.17.x | [Official release](https://github.com/AuthMe/AuthMeReloaded/releases/tag/5.6.0) |
| SkinsRestorer | 15.12.6 Bukkit JAR | [Official release](https://github.com/SkinsRestorer/SkinsRestorer/releases/tag/15.12.6) |
| ViaVersion | 5.12.3 | [Hangar release](https://hangar.papermc.io/ViaVersion/ViaVersion/versions/5.12.3/) |
| GrimAC | 2.3.74 | [Official release](https://github.com/GrimAnticheat/Grim/releases/tag/v2.3.74) |
| DiscordSRV | 1.30.5 | [Official release](https://github.com/DiscordSRV/DiscordSRV/releases/tag/v1.30.5) |
| spark | 1.10.119 | [Spigot version history](https://www.spigotmc.org/resources/spark.57242/history) |
| FastAsyncWorldEdit | Legacy 1.8.8 fork, source commit `d4fd5a1fec09e8a74e82f9193ec56346d6cb9a72` | [Pinned legacy source](https://github.com/RefineDevelopment/FastAsyncWorldEdit-Legacy/tree/d4fd5a1fec09e8a74e82f9193ec56346d6cb9a72) |

**FAWE setup-only note:** modern upstream FAWE releases target newer Minecraft versions; do not install current FAWE 2.x on 1.8.8. The legacy fork above is source-pinned and must be built with its Gradle wrapper. It has no published immutable release artifact at the pinned source revision. Use it only in a separate map-building environment, then remove it before deploying the lean live plugins directory.

**PandaSpigot pin:** staging and CI use PandaSpigot 1.8.8 build 226 from the fixed build URL above and verify SHA256 `ac73146b275230cbd0612ef0f3d6b40333abd3182beae457cad5321efff6359b` before boot.

## FairPlayRetention behavior

- No StrikePractice or Duels API dependencies.
- Configurable command interception for Ranked-only commands.
- Three-day `trial_vip` grace period.
- 45 minutes of online playtime per IST day after grace; restriction is permission/group based and never kicks players.
- LuckPerms group transitions for `trial_vip`, `supporter`, and `restricted`.
- Staff punishment guard: helpers are limited to 30-minute mutes and cannot ban/kick; moderators are limited to 24-hour temporary mutes/bans and cannot permanently ban; `fairplay.admin` bypasses these caps.
- Five-minute PvP combat lock for staff moderation commands.
- Async Discord webhooks for reports and staff moderation audit.
- `/howitworks` uses configurable lines and funding placeholders.
- `/report <player> <reason>` has a per-player cooldown.

Build locally with `cd plugins/FairPlayRetention && mvn clean verify`. GitHub Actions runs Maven unit tests and a headless PandaSpigot 1.8.8 build 226 boot smoke test with pinned Java 17 plugin artifacts; it verifies the server SHA256 and fails on plugin load exceptions.

See [docs/production-readiness.md](docs/production-readiness.md) before deploying. LuckPerms rank setup is in [configs/plugins/LuckPerms/](configs/plugins/LuckPerms/). Local Docker staging instructions are in [staging/README.md](staging/README.md); use `docker-compose.staging.yml` and `scripts/check-staging-logs.ps1` on Windows Docker Desktop.
