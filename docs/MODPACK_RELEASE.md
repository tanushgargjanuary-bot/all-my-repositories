# Publishing the modpack as one download

Two separate questions, two separate answers:

1. **Why is there no release in the sidebar?** Because the one release that exists is a
   *prerelease* that also says "do not call this the latest".
2. **How does "download the whole pack once" work?** Not from the repository as it stands:
   the pack is assembled from the mod jars on your own machine, because the repository
   deliberately does not store other authors' jars.

Nothing here needs a paid plan, an account, or a service. It is one file you upload, once
per version.

---

## Part 1 — why you see "1 tag" and no release

The repository has exactly one release:

| field | value |
| --- | --- |
| title | Bureaucracy Sync (Latest) |
| tag | `sync-latest` |
| created by | `github-actions[bot]` |
| `prerelease` | **true** |
| `make_latest` | **false** |
| asset | `BureaucracySync.exe` (43 KB) |

GitHub's release sidebar shows the *latest stable* release. That release is marked
**prerelease**, which means "this is a test build, don't feature it", and `make_latest:
false` is a second, explicit "don't promote this". So the sidebar shows the tag count and
the "Create a new release" button, and no release card. Nothing is broken — the setting
does exactly what it says.

That EXE is also not a pack installer. It updates `config/`, `kubejs/`,
`resourcepacks/` and `schematics/` inside an instance you already made. The README says it
plainly: *"It does not replace mods, saves, options, or server lists."* So even once it is
visible, it is not the "download everything" file.

**Two ways to make a release visible:**

* *Promote the existing one* — edit the release, untick "Set as a pre-release", tick "Set
  as the latest release". One minute, no new files. The download is still only the EXE.
* *Publish the real pack* — a new release with a `.mrpack` asset, which is the thing
  launchers can import. This is Part 2.

Doing both is normal: stable pack release as "Latest", the sync EXE as a prerelease that
always points at the newest build.

---

## Part 2 — building the one-click pack

### Why it is a local step

A modpack is "every mod, exact version, plus config". The repository holds the config. It
does not hold the jars, and that is not an oversight:

* re-hosting someone else's jar is a licence question per mod, so it must be your decision,
  not a default;
* CurseForge forbids automated downloads for most authors, so CI cannot fetch them;
* a checked-in mod list would rot silently the moment a mod updates.

`WIP.md` says the same thing: the packaging step "needs the user's installed mod inventory".

### Two honest shapes, pick one

`.mrpack` (Modrinth pack) is a zip with `modrinth.index.json` at its root. The spec gives
every mod entry a `downloads` URL, and Modrinth only accepts links to `cdn.modrinth.com`,
`github.com`, `raw.githubusercontent.com`, `gitlab.com`. That leaves exactly two options:

| mode | what the file holds | good for | cost |
| --- | --- | --- | --- |
| `link` (default) | hashes + the mod's own URL | public packs; small file; mods stay with their authors | every jar needs a URL in `sources.json`, and a delisted mod breaks the install |
| `bundle` | the jars themselves, under `overrides/mods/` | your own group, or mods whose licences allow re-hosting | big file; you are redistributing |

The tool refuses to guess. In `link` mode it stops and names every jar with no URL rather
than writing a pack that imports to an empty instance; in `bundle` mode nothing is fetched
at all, so nothing can rot.

### Steps on Windows (PowerShell, in the repository folder)

The versions above are the ones this repository targets: Minecraft **1.20.1**, Forge
**47.3.0** (README and the runtime inventory both refuse other runtimes). If your launcher
has a different Forge build installed, put that build number in `--loader` instead — it is
what a launcher installs before adding the mods.

Worth knowing: the CurseForge export stays incomplete because CurseForge wants numeric
project/file IDs that do not exist until every mod is registered there (README says so).
Modrinth's `.mrpack` works from hashes and URLs, which is why it is the format used here.

You need Python 3.11+ (`py --version`) and your launcher's `mods` folder. Prism Launcher:
`%APPDATA%\PrismLauncher\instances\<instance>\minecraft\mods`. CurseForge app:
`C:\Users\<you>\curseforge\minecraft\Instances\<instance>\mods`.

```powershell
# 1. build. bundle mode = one file, works offline, no URL hunting.
py tools\modpack_release.py build `
  --mods-dir "$env:APPDATA\PrismLauncher\instances\Bureaucracy\minecraft\mods" `
  --repo . --out dist\Bureaucracy-1.0.0.mrpack `
  --name "Bureaucracy" --version 1.0.0 `
  --loader forge@47.3.0 --minecraft 1.20.1 --mode bundle
```

```powershell
# 2. verify it the way a launcher reads it: index parses, sizes match, hashes match,
#    no path escapes the instance, at least one jar is actually installable.
py tools\modpack_release.py verify dist\Bureaucracy-1.0.0.mrpack `
  --mods-dir "$env:APPDATA\PrismLauncher\instances\Bureaucracy\minecraft\mods"
```

Step 2 prints JSON and exits 0 only when `"ok": true`. If it exits 1, the `problems` list
says exactly what a launcher would choke on — read that, do not upload past it.

```powershell
# 3. publish. A normal release, marked latest, with the pack attached.
gh release create v1.0.0 dist\Bureaucracy-1.0.0.mrpack `
  --title "Bureaucracy 1.0.0" `
  --notes "Import the .mrpack in Prism Launcher or the Modrinth App (Add Instance -> Import). Includes all mods and config."
```

Download page then shows one `.mrpack`; the launcher installs Minecraft, Forge and every
mod from it. That is the "download the modpack at once" the question asked for.

### What the release notes must say

The first line decides whether the download is honest:

* `bundle` — "includes the mod jars; licences checked for this private pack". Do not
  publish bundles publicly without checking each mod's licence.
* `link` — "downloads mods from their original pages; needs internet on first import".

---

## What the verifier actually checks

`verify` is the part worth trusting, because it reads the archive from the outside:

* it is a real zip, and every entry survives a CRC check;
* `modrinth.index.json` exists at the root and parses as JSON with `formatVersion: 1`;
* every `files[]` entry has a positive `fileSize`, both `sha1` and `sha512`, and either a
  download URL **or** the file present under `overrides/` — no third state;
* no path is absolute, drive-relative, contains `..`, uses Windows-invalid punctuation, or
  ends in a dot/space (the same policy as the sibling repository's filename safety doc);
* `--mods-dir` re-hashes the source jars: a mismatch, or a jar in the index that is missing
  from the folder, fails the check.

30 unit tests cover the builder and the verifier, including the bad packs: a zip with no
index, malformed JSON, an empty `files[]` with nothing bundled, a path traversal entry, a
tampered jar, a jar deleted from the source folder, and a wrong `formatVersion`.

## Re-running the checks

```bash
python3 -m unittest tests.test_modpack_release     # builder + verifier
ruff check .                                       # style, same as CI
```
