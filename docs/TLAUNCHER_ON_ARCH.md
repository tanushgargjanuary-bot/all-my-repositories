# TLauncher `.deb` on Arch — plain walkthrough

Goal: run the TLauncher `.deb` you downloaded on Arch **without breaking Arch**.

## Why a `.deb` does not just run on Arch

- Arch uses a different package system. A `.deb` is Debian's format, not Arch's.
- Even when unpacked, a program may expect Debian-only libraries.
- Sometimes it works anyway (Arch has most libraries). Sometimes it breaks your
  Arch system by pulling in mismatched versions. That risk is why we check first.

## Two possible routes

The owner's decision (2026-12-05): no DistroBridge, no Debian container. Switch
operating systems instead of maintaining a container.

1. **Convert to an Arch package.** Build it with this repository's converter,
   install it with `pacman -U`, and remove it with `pacman -R` if it misbehaves.
   Reversible, and no second system to keep patched.
2. **Unpack and run from a folder.** Nothing is installed. Good for a program
   that needs no system-wide setup.

Do this only for software you trust enough to run: both routes execute the same
program the package ships.

## Step A — read the package (safe, no install)

Run this in this repository, on either Windows or Arch:

```
python3 tools/analyze_deb.py ~/Downloads/TLauncher*.deb
```

- It reads the file only. It does not install, extract or run anything.
- Note the "What it needs" list, and any warning about `maintainer scripts`.
  Those scripts run on install; the converter deliberately does not copy them,
  so any setup they would have done is skipped and you may need to do it by hand.
- TLauncher is a Java program, so it needs a Java runtime. It also tends to
  download more of itself on first launch, so it needs internet.

## Step B — convert it

```
python3 -m odp_core.cli convert-deb ~/Downloads/TLauncher*.deb --out ./converted
```

Or use the drag-and-drop page: `tools/windows/start-converter.bat` on Windows,
or `python3 -m odp_core.cli converter-serve --yes-i-want-this` anywhere else.

The report tells you which Debian dependencies were not translated. Install the
Arch equivalents yourself; Arch has most of the same libraries under similar
names, and `pacman -Ss <name>` finds them.

## Step C — install and try it

```
sudo pacman -U ./converted/tlauncher-*.pkg.tar.gz
tlauncher
```

If it does not start, remove it completely and try route 2:

```
sudo pacman -R tlauncher
```

## Honest limits

- Dependencies are **not** translated; the Arch package declares none, and the
  report lists what to check. A program can start and then fail on a missing
  library.
- Install scripts from the `.deb` are never copied, so anything they did (adding
  a menu entry, creating a user, downloading an extra file) does not happen.
- The resulting package is not signed and not repository quality.
- Running foreign software is a judgment call about trust, not something a tool
  can decide for you.

