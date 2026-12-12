# Using this on Windows

The owner moves between Windows and Arch. Everything here is meant to work the
same on both, with no Linux tools required.

## The short version

1. Install Python 3.11 or newer from [python.org](https://www.python.org/downloads/windows/).
   During setup, tick **Add python.exe to PATH**.
2. Double-click `tools\windows\start-converter.bat`.
3. A console window opens showing an address and a password. Open the address in
   your browser, paste the password, drop a `.deb` on the page, click the
   download link.
4. Close the console window (or press `Ctrl-C` twice) to stop it.

Nothing is installed system-wide, nothing is sent anywhere, and no port is
opened to the internet: it listens on `127.0.0.1` only.

## What does *not* need to be installed on Windows

| Linux tool | Needed before | Now |
| --- | --- | --- |
| `dpkg-deb` | reading the package | read in Python instead |
| `ar` | listing package members | read in Python instead |
| `zstd` | uncompressing newer packages | uses Python or the zstd library if present, otherwise says so plainly |

That is why the same code runs on both systems. The Windows path is not a
second implementation that could drift from the Linux one.

## Optional: zstd

Some `.deb` files built after about 2023 are compressed with zstd. Python has no
built-in zstd support, so with no zstd available the converter will say
"install zstandard" instead of guessing. To enable it:

```
py -m pip install zstandard
```

Without it, the tool still works for gzip and xz packages, and it tells you
clearly when a package needs zstd.

## What Windows changes about the output

- **File permissions.** Windows has no executable bit, so the converter sets
  them itself: files under `usr/bin/` and the launcher scripts are marked
  executable in the package. Without this, archiving on Windows would produce a
  package that installs a program that cannot run. This is tested.
- **Line endings.** The package contents are copied byte for byte, so nothing
  is converted. Scripts inside a `.deb` keep their original endings.
- **Paths.** Package paths are always written with forward slashes, as Arch
  expects, regardless of the Windows path separator.

## What is the same as before

- The same command works, and the same safety rules apply: an explicit password,
  a local-only address, a size limit, and a check that the upload really is a
  Debian package before anything reads it.
- The result is still a `.pkg.tar.gz` file you install on Arch yourself with
  `pacman -U`.

## If something goes wrong

- **"Python was not found"** — Python is installed without PATH. Reinstall and
  tick the PATH option, or run the command with `py` from a new terminal.
- **The page says "unauthorized"** — the password is per run. Restart the
  converter and use the password it prints now.
- **Download does nothing** — the link expires after 10 minutes. Convert again
  or reuse the reported hash to confirm a file you already have.
- **"zstd-compressed… install zstandard"** — see the optional section above.

If a problem only happens on one operating system, that is worth reporting: the
point of the pure-Python reader is that there should be no such difference.
