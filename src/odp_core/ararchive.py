"""Read ``.deb`` archives in pure Python.

Why this exists
---------------
A Debian package is an ``ar`` archive. On Linux the easy route is to shell out
to ``dpkg-deb`` or ``ar``; on Windows neither exists, and the tools that do come
with Git for Windows behave differently enough to be a trap. Relying on them
means "works on my machine" — the exact problem this module removes.

Everything here is the Python standard library, so the same code runs on
Windows, macOS and Arch with identical results.

Scope
-----
Reading only: list members, fetch one member, and decompress ``.zst`` members
when a zstd library happens to be available. Nothing here writes an archive.
Parsing is guarded: sizes and offsets are checked against the real file length
before anything is read, so a crafted package cannot walk off the end of the
file or make us allocate gigabytes from a 40-byte header.

The format, briefly
-------------------
    !<arch>\\n                     8-byte magic
    name/            60 bytes     member name, padded with spaces
    mtime            12           decimal seconds
    uid              6
    gid              6
    mode             8            octal
    size             10           decimal bytes
    end              2            "`\\n"
    <size bytes of data>          padded to an even offset with "\\n"

Debian long names use the GNU form ``/`` + offset into the string table
(``//``), which is also handled here.
"""
from __future__ import annotations

import ctypes
import ctypes.util
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

MAGIC = b"!<arch>\n"
_HEADER_SIZE = 60


class ArError(ValueError):
    """Raised when bytes are not a well-formed ``ar`` archive."""


@dataclass(frozen=True)
class ArMember:
    name: str
    offset: int  # of the data, not the header
    size: int
    mode: int = 0o644


def _parse_size(field: bytes, what: str) -> int:
    try:
        return int(field.decode("ascii").strip() or "0")
    except (UnicodeDecodeError, ValueError) as exc:
        raise ArError(f"corrupt archive: bad {what} field") from exc


def members(data: bytes) -> list[ArMember]:
    """Return the members of an ``ar`` archive, in file order."""
    if not isinstance(data, (bytes, bytearray)):
        raise ArError("archive content must be bytes")
    blob = bytes(data)
    if not blob.startswith(MAGIC):
        raise ArError("not an ar archive")
    found: list[ArMember] = []
    string_table = ""
    offset = len(MAGIC)
    length = len(blob)
    while offset + _HEADER_SIZE <= length:
        header = blob[offset:offset + _HEADER_SIZE]
        if header[58:60] != b"`\n":
            raise ArError("corrupt archive: bad member header terminator")
        raw_name = header[0:16].decode("ascii", "replace").rstrip()
        mode_text = header[40:48].decode("ascii", "replace").strip()
        size = _parse_size(header[48:58], "size")
        if size < 0:
            raise ArError("corrupt archive: negative member size")
        data_start = offset + _HEADER_SIZE
        data_end = data_start + size
        if data_end > length:
            # A truncated download must be reported, never half-read.
            raise ArError(f"corrupt archive: member {raw_name!r} runs past end of file")
        mode = int(mode_text, 8) if mode_text and mode_text.isdigit() else 0o644
        name = raw_name
        if raw_name == "//":
            string_table = blob[data_start:data_end].decode("utf-8", "replace")
        elif raw_name.startswith("/") and raw_name[1:].strip().isdigit():
            index = int(raw_name[1:].strip())
            if 0 <= index < len(string_table):
                stop = string_table.find("\n", index)
                name = string_table[index:stop if stop >= 0 else None].rstrip("/")
            else:
                raise ArError("corrupt archive: long name points outside string table")
        elif raw_name in {"/", "/SYM64/"}:
            name = raw_name  # symbol table; not interesting to us
        found.append(ArMember(name=name, offset=data_start, size=size, mode=mode))
        offset = data_end + (size % 2)  # members are padded to even offsets
    return found


def read_member(data: bytes, name_prefix: str) -> tuple[str, bytes] | None:
    """Return ``(member_name, bytes)`` for the first member starting with prefix."""
    for member in members(data):
        if member.name.startswith(name_prefix):
            return member.name, data[member.offset:member.offset + member.size]
    return None


def decompress_if_needed(name: str, payload: bytes) -> bytes:
    """Undo the member's compression, or return it unchanged for plain tar.

    gzip, xz and bzip2 are stdlib. zstd is not, so it is attempted through
    whatever is present: the ``zstandard`` module, then the ``libzstd`` shared
    library, then a ``zstd`` command. If none of them is there, say so clearly
    instead of returning half a tar file.
    """
    lowered = name.lower()
    if lowered.endswith(".gz"):
        import gzip
        return gzip.decompress(payload)
    if lowered.endswith(".xz"):
        import lzma
        return lzma.decompress(payload)
    if lowered.endswith(".bz2"):
        import bz2
        return bz2.decompress(payload)
    if lowered.endswith(".zst"):
        return _decompress_zstd(payload)
    if lowered.endswith(".tar"):
        return payload
    # Unknown suffix: a Debian package always names its compression, so treat
    # the bytes as plain tar rather than inventing a codec.
    return payload


def zstd_available() -> bool:
    return _zstd_backend() is not None


def _decompress_zstd(payload: bytes) -> bytes:
    backend = _zstd_backend()
    if backend is None:
        raise ArError(
            "this package uses zstd compression, which this Python cannot read. "
            "Install the 'zstandard' package (python -m pip install zstandard) "
            "and try again."
        )
    kind, opener = backend
    if kind == "module":
        return opener.decompress(payload)
    if kind == "cli":
        return zstd_cli(payload, opener)
    return _zstd_via_shared_library(opener, payload)


def _zstd_backend():
    try:  # a real module is the most reliable and has no size guessing
        import zstandard
        return ("module", zstandard)
    except ImportError:
        pass
    library = _load_libzstd()
    if library is not None:
        return ("lib", library)
    binary = shutil.which("zstd")
    if binary:
        return ("cli", binary)
    return None


def _load_libzstd():
    candidates = ["libzstd.so.1", "libzstd.so", "libzstd.1.dylib", "libzstd.dylib", "zstd.dll", "libzstd.dll"]
    found = ctypes.util.find_library("zstd")
    if found:
        candidates.insert(0, found)
    for name in candidates:
        try:
            library = ctypes.CDLL(name)
        except OSError:
            continue
        if getattr(library, "ZSTD_decompress", None) is not None:
            return library
    return None


def _zstd_via_shared_library(library, payload: bytes) -> bytes:
    """Call ZSTD_decompress through ctypes, growing the buffer until it fits.

    The frame header states the decompressed size, but a hostile frame can lie
    about it, so the size is treated as a hint and every call is bounded.
    """
    library.ZSTD_decompress.restype = ctypes.c_size_t
    library.ZSTD_decompress.argtypes = [ctypes.c_void_p, ctypes.c_size_t,
                                        ctypes.c_void_p, ctypes.c_size_t]
    library.ZSTD_isError.restype = ctypes.c_uint
    library.ZSTD_isError.argtypes = [ctypes.c_size_t]
    library.ZSTD_getFrameContentSize.restype = ctypes.c_ulonglong
    library.ZSTD_getFrameContentSize.argtypes = [ctypes.c_void_p, ctypes.c_size_t]

    source = ctypes.create_string_buffer(payload, len(payload))
    hint = int(library.ZSTD_getFrameContentSize(source, len(payload)))
    # 0 means empty, 0xFFFFFFFFFFFFFFFF means unknown/error: start small and grow.
    capacity = hint if 0 < hint <= 512 * 1024 * 1024 else max(len(payload) * 8, 1 << 16)
    for _ in range(24):
        target = ctypes.create_string_buffer(capacity)
        written = int(library.ZSTD_decompress(target, capacity, source, len(payload)))
        if not library.ZSTD_isError(written):
            return target.raw[:written]
        if capacity >= 2 * 1024 * 1024 * 1024:
            break
        capacity *= 2
    raise ArError("could not decompress a zstd member (unsupported or corrupted frame)")


def extract_member_to_file(data: bytes, name: str, destination: Path) -> Path:
    """Write one member, decompressed, to a file. Used for offline inspection."""
    found = read_member(data, name)
    if found is None:
        raise ArError(f"archive has no {name} member")
    member_name, payload = found
    destination.write_bytes(decompress_if_needed(member_name, payload))
    return destination


def zstd_cli(payload: bytes, binary: str) -> bytes:
    result = subprocess.run([binary, "-d", "-c"], input=payload,
                            capture_output=True, check=False)
    if result.returncode != 0:
        raise ArError("zstd could not decompress a member of this package")
    return result.stdout
