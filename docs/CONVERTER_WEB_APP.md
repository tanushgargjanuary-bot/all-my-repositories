# The converter website: what it does, and how to host it for free

## 1. What the site is

- Drag a `.deb` file in, get an Arch package (`.pkg.tar.gz`) plus a report.
- It runs the same safe converter the command line uses; nothing is uploaded
  anywhere else, and nothing from the package is executed.
- It is **opt-in and password-protected**. Without `ODP_CONVERTER_ENABLED=1` and
  `ODP_CONVERTER_TOKEN` it refuses to start. That is deliberate: an upload page
  that anyone can find will be abused.

## 2. The honest warning the page shows

A converted package is a **foreign package** on Arch:

- files land in the right places and the metadata is real;
- **Debian dependencies are not translated** (e.g. `libgtk-3-0` is not
  automatically `gtk3`); the report lists suggestions to check;
- Debian install scripts are **never** copied;
- it is not signed and not an official Arch package.

So: it often works, but it is not a supported Arch package. The safest route for
a game launcher like TLauncher is still the private Debian container in
`docs/TLAUNCHER_ON_ARCH.md`.

## 3. How to run it (no cost, on your own machine)

**Decision taken by the owner: personal use only for now.**

One command, no setup:

```bash
PYTHONPATH=src python3 -m odp_core.cli converter-serve --yes-i-want-this
```

It prints the address and a password for this run:

```
odp:   open      http://127.0.0.1:8090
odp:   password  47BGPk_BhHIWQXzG4YUp2vSCfJtvdjX1  (generated for this run)
odp:   saves to  /home/you/all-my-repositories/registry/converted
```

Open the address, paste the password, drop the file, then click the download
link it shows. That link is a signed ticket valid for 10 minutes and for that one
file only, because a browser cannot attach a password to a plain link click.

- The password is fresh each run and only usable from this computer.
- It does **not** open a firewall port or reach the internet.
- Press `Ctrl-C` to stop; nothing keeps running.
- For a fixed password, set `ODP_CONVERTER_TOKEN` yourself instead of the flag.
- Binding to `0.0.0.0` still demands a real `ODP_CONVERTER_TOKEN`: an upload page
  on a shared network must never be anonymous.

Output files and a receipt database are written under `registry/` (both ignored
by git).

Command line, same engine, no server:

```bash
PYTHONPATH=src python3 -m odp_core.cli convert-deb ~/Downloads/TLauncher.deb --out ~/arch-pkgs
```

## 4. Hosting for free — the real options

You said you do not want to pay. Here is the honest comparison. **No option is
free *and* safe *and* permanent at the same time** — pick which trade you accept.

| Option | Cost | Reachable by others | Catch |
|---|---|---|---|
| **Own machine only** (`127.0.0.1`) | Free | No | Only works at that computer |
| **Own machine on your home Wi-Fi** | Free | Same house only | Not over the internet |
| **Cloudflare Tunnel** (`cloudflared tunnel --url http://localhost:8090`) | Free | Yes, temporary link | Link changes each run; their terms; no login unless you add one (ours has a token) |
| **Free-tier host** (Render / Fly.io / Koyeb) | Free tier | Yes | Needs a card on file for some, sleeps when idle, small upload size limits, their storage is temporary |
| **GitHub Pages** | Free | Yes | **Cannot run Python**, so the actual conversion cannot happen there |
| **GitHub Actions as the worker** | Free minutes | Yes, clunky | You upload, a robot converts, result is committed; ~1 minute per job, quota limits, no drag-and-drop unless we add a small front page |
| **Rented small server** | Paid (~few $/month) | Yes | The only option that is free of the others' catches |

### My recommendation

1. **Start local.** Run it on your Arch machine, use it yourself. Zero cost, zero
   exposure, no secrets to manage.
2. **When a friend needs it,** use a Cloudflare Tunnel for a day. It is free and
   the password still applies. Do not leave it open when unused.
3. **Only if this becomes a real service for many people,** pay for a small
   server, or move the conversion into a GitHub Actions job so the heavy lifting
   uses free minutes.

### What "hosted" costs you in risk

- Anyone with the link can upload files. Even with a password, the file is
  parsed on your machine. A hostile `.deb` is a malicious archive; our checks
  reduce the danger but are not a sandbox.
- Free tiers usually store files temporarily and may delete them; do not treat
  them as permanent storage.
- The password (`ODP_CONVERTER_TOKEN`) must be long and private. It is a real
  gate, so do not reuse a password you use elsewhere.

## 5. What is not built yet (be honest)

- No user accounts; one shared token only.
- No upload queue; one conversion at a time per process.
- No hard sandbox around parsing (separate process isolation is deferred).
- No automatic apt→pacman dependency translation, by design.
- The page cannot install the package for you; you still run
  `sudo pacman -U yourfile.pkg.tar.gz` yourself.

## 6. You must decide

- **Who should be able to use it?** Just you / a few friends / anyone.
- **Which route?** Local only / temporary tunnel / free-tier host / paid server.
- **Where do converted files live?** On your machine (default) or deleted after
  download.

Tell me the answers and I will wire the matching setup. I cannot create accounts
on hosting services, add payment methods or click through their sign-up forms for
you.
