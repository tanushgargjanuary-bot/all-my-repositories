# TLauncher `.deb` on Arch — plain walkthrough

Goal: run the TLauncher `.deb` you downloaded on Arch **without breaking Arch**.

## Why a `.deb` does not just run on Arch

- Arch uses a different package system. A `.deb` is Debian's format, not Arch's.
- Even when unpacked, a program may expect Debian-only libraries.
- Sometimes it works anyway (Arch has most libraries). Sometimes it breaks your
  Arch system by pulling in mismatched versions. That risk is why we check first.

## Three possible routes

**Status note (2026-12-05): DistroBridge is parked.** It is left out of current
work; the owner will return to it later. Route 1 below is therefore written but
not the one to start with today — start with route 1b (convert) or route 2
(unpack). Nothing about route 1 has been removed, so it still works when you
pick it back up.

1. **Private Debian space (parked).** Install it inside a small Debian
   container managed by DistroBridge. Your Arch files stay untouched.
2. **Unpack only.** Extract the files and point at the launcher, without
   installing anything. Works for simple Java apps that need no setup.
3. **Arch native package.** Only if a trusted Arch package exists. Do not convert
   the `.deb` into an Arch package unless you can read what it runs on install.

You can do steps A and 1b on **Windows or Arch** — reading and converting need no
Linux tools. Installing the result happens on Arch.

## Step A — read the package (safe, no install)

Run this on Arch, in this repository:

```bash
python tools/analyze_deb.py ~/Downloads/TLauncher*.deb
```

- It reads the file only. It does not install, extract or run anything.
- Note the "What it needs" list, and any warning about `maintainer scripts`.
  Maintainer scripts run on install — exactly why route 1 is preferred.
- TLauncher is normally a Java program, so it needs a Java runtime. It also tends
  to download more of itself on first launch, so it needs internet.

## Step B — create the private Debian space (once)

```bash
distrobridge doctor                  # checks Podman/Docker is present
distrobridge environment create debian-stable
```

- If you want sound or display forwarding, add `--pipewire` or `--wayland` when
  creating. It cannot be added later; recreate the environment instead.
- Everything after this happens inside that space, not on Arch.

## Step C — install inside the space (asks your approval)

```bash
distrobridge install ~/Downloads/TLauncher*.deb
```

- It asks before downloading an image, updating package lists, or installing.
- Add `--yes` **only** when you already meant to approve all of those.
- Your Arch system packages and libraries are not changed.

## Step D — run it

```bash
distrobridge run --environment debian-stable --command /usr/bin/tlauncher
```

- If the path is wrong, the install step lists the executable candidates; use
  that path instead.
- The first launch is slow because it downloads its own files.

## You need a desktop session for a game launcher

- TLauncher opens a window. Inside the container, a window needs graph
  forwarding, and **full graphics acceleration and X11 are not supported** by
  DistroBridge today.
- If a window does not appear, run it in a normal desktop session with Wayland
  forwarding (`--wayland` at creation) and expect limits: no GPU acceleration,
  no clipboard, no audio except the opt-in PipeWire option.
- For a game launcher, expect this to be rough. That is a known limit of the
  preview, not a fault in your setup.

## Route 1b — build an Arch package from the .deb

Works on Windows and Arch. On Windows, double-click
`tools\windows\start-converter.bat` for the drag-and-drop page, or run the
command below in a terminal.

```bash
PYTHONPATH=src python3 -m odp_core.cli convert-deb ~/Downloads/TLauncher*.deb --out ~/arch-pkgs
sudo pacman -U ~/arch-pkgs/tlauncher-*.pkg.tar.gz
```

- Fast and no container. Read the report: Arch dependency names are **suggestions
  to check**, not automatic translations.
- Tell pacman it is a foreign package if it asks; it is not an official package.
- This is a converted package, so a broken update cannot be blamed on Arch.

## Route 2 — unpack only, no container (simplest, least isolated)

```bash
python tools/analyze_deb.py ~/Downloads/TLauncher*.deb --extract-to ~/tlauncher-files
```

- This only unpacks files. It does not install or run anything.
- Then start the `.jar` with the **system** Java: `java -jar ~/tlauncher-files/opt/.../TLauncher.jar`
- Why use it: no container needed, easy. Why not: the app runs with your normal
  user permissions, so treat it as untrusted software.

## What I cannot do for you (needs your machine or your accounts)

- I cannot see or copy the `.deb` from your computer, and I cannot run Podman on
  your Arch desktop from here.
- I cannot install anything on your Arch machine; that needs your hands.
- If you want this automated later, you must add a self-hosted runner on your
  machine and approve it — you previously said not to use local machine runners,
  so this stays manual.
- I cannot confirm TLauncher's own behaviour; it is closed-source software that
  downloads its own updates. Treat it as untrusted.

## Safety rules for the owner

- Never install the `.deb` directly with `dpkg`/`apt` on Arch "just to test".
- Never run the installer as root/sudo.
- If you do not trust the download source, do not run it even in a container.
- Container use protects Arch, not your personal files. Keep it in its own space.

## Honest limits of DistroBridge today

- It is a preview; it has not passed full real-world Debian/Fedora testing.
- Only terminal-style apps run well inside the space. Desktop apps with graphics
  are the weak spot.
- First install downloads large images; needs internet and disk space.
