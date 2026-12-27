"""Predetermined 'is Ultron actually working on this machine?' checks.

One fixed, ordered list of checks with bounded work each, so the answer
does not depend on who pokes the system or in what order. Run it as a
module (``python -m ultron_workers.health_check [--root DIR] [--json]``)
or from the Jarvis GUI's Tools panel button, which shells out to exactly
that command off the UI thread. Exit code is 1 only when a check FAILs.

Status semantics, kept honest on purpose:

- PASS: the thing was exercised (or enumerated) and works.
- FAIL: it was determined absent or broken where Ultron needs it
  (core subsystems), or it raised unexpectedly.
- SKIP: it cannot be determined here, or it is an optional capability
  that is absent (no camera, no GPU tooling, headless session, no local
  model server running). A SKIP always names its reason; nothing is
  silently passed.

Stdlib only, no check may hang: every subprocess/socket/filesystem probe
is timeout- or cap-bounded, and the whole run never raises into its
caller — an unexpected exception becomes a FAIL line with the repr.
"""

from __future__ import annotations

import argparse
import importlib
import json
import platform
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Callable


class Status(Enum):
    PASS = "pass"
    FAIL = "fail"
    SKIP = "skip"


@dataclass(frozen=True)
class CheckResult:
    name: str
    status: Status
    detail: str = ""
    duration_ms: int = 0


# A check returns (status, detail) or raises; _run_one converts raises.
CheckFn = Callable[[dict], tuple[Status, str]]

_WORKER_MODULES = (
    "ultron_workers.base",
    "ultron_workers.computer_use",
    "ultron_workers.context_manager",
    "ultron_workers.echo",
    "ultron_workers.emergencies",
    "ultron_workers.model_discovery",
    "ultron_workers.ring",
)

_JARVIS_MODULES = (
    "core.local_detector",
    "core.conversation_context",
    "plugins.local_models",
)


def _pass(detail: str) -> tuple[Status, str]:
    return Status.PASS, detail


def _fail(detail: str) -> tuple[Status, str]:
    return Status.FAIL, detail


def _skip(detail: str) -> tuple[Status, str]:
    return Status.SKIP, detail


def _check_python_version(ctx: dict) -> tuple[Status, str]:
    v = sys.version_info
    detail = f"python {v.major}.{v.minor}.{v.micro} ({sys.executable})"
    if v < (3, 11):
        return _fail(f"{detail}; ultron_workers needs >= 3.11")
    if v >= (3, 14):
        return _pass(f"{detail}; note: Jarvis's launch guard refuses some 3.14 imports")
    return _pass(detail)


def _check_worker_imports(ctx: dict) -> tuple[Status, str]:
    for name in _WORKER_MODULES:
        try:
            importlib.import_module(name)
        except Exception as exc:
            return _fail(f"{name} failed to import: {exc!r}")
    return _pass(f"{len(_WORKER_MODULES)} worker modules import cleanly")


def _check_loopback_bind(ctx: dict) -> tuple[Status, str]:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    return _pass(f"bound 127.0.0.1:{port} (local model servers can run)")


def _check_ring_roundtrip(ctx: dict) -> tuple[Status, str]:
    from ultron_workers.base import RingWriter
    from ultron_workers.ring import (
        CONTROL_SEGMENT_SIZE,
        MAGIC,
        MAGIC_OFFSET,
        RingReader,
    )

    capacity = 4096
    epoch = 7
    payload = b"ultron-health-check"
    header = bytearray(CONTROL_SEGMENT_SIZE)
    header[MAGIC_OFFSET : MAGIC_OFFSET + len(MAGIC)] = MAGIC
    struct.pack_into("<Q", header, 16, capacity)  # CAPACITY_OFFSET
    struct.pack_into("<Q", header, 32, epoch)  # EPOCH_OFFSET
    with tempfile.TemporaryDirectory() as td:
        path = Path(td) / "health-ring"
        path.write_bytes(bytes(header) + b"\x00" * capacity)
        writer = RingWriter(str(path), epoch)
        try:
            writer.write_frame(0x05, payload)  # LOG frame
        finally:
            writer.close()
        with RingReader(path, epoch) as reader:
            frame = reader.read_frame()
            got = bytes(frame.payload) if frame is not None else None
            frame_type = frame.frame_type if frame is not None else ""
            del frame  # release the payload memoryview before the mmap closes
    if got is None:
        return _fail("ring reader returned no frame after a write")
    if got != payload:
        return _fail(f"ring payload mismatch: wrote {payload!r}, read {got!r}")
    return _pass(f"frame round-trip ok ({frame_type}, {len(got)} bytes)")


def _check_disk_scan(ctx: dict) -> tuple[Status, str]:
    scan_fn = ctx.get("scan_fn")
    if scan_fn is None:
        from ultron_workers.model_discovery import scan_disk_models

        scan_fn = scan_disk_models
    result = scan_fn(home=ctx.get("home"))
    models = list(result.models)
    ctx["models"] = models
    corrupt = sum(1 for m in models if not m.header_ok)
    detail = f"{len(models)} model(s) found on disk, {corrupt} with unreadable headers"
    if getattr(result, "truncated", False):
        detail += " (scan hit its cap; list may be partial)"
    return _pass(detail)


def _check_gguf_headers(ctx: dict) -> tuple[Status, str]:
    from ultron_workers.model_discovery import read_gguf_info

    gguf = [m for m in ctx.get("models", []) if m.source == "gguf" and m.location]
    if not gguf:
        return _skip("no .gguf models in the disk scan (optional until one is installed)")
    parsed = 0
    with_context = 0
    first = ""
    for model in gguf[:5]:
        info = read_gguf_info(Path(model.location))
        if info is None:
            continue
        parsed += 1
        if info.context_tokens > 0:
            with_context += 1
            if not first:
                first = f"{info.name or model.name} ctx={info.context_tokens}"
    if parsed == 0:
        return _fail(f"{len(gguf)} .gguf file(s) present but none had a readable header")
    detail = f"{parsed}/{min(len(gguf), 5)} sampled .gguf headers parsed, {with_context} with known context"
    return _pass(f"{detail}; first: {first}" if first else detail)


def _check_local_servers(ctx: dict) -> tuple[Status, str]:
    from ultron_workers.model_discovery import probe_local_servers

    found = probe_local_servers(fetcher=ctx.get("fetcher"))
    if not found:
        return _skip("no local model server answering on loopback (fine if none is running)")
    names = ", ".join(m.name for m in found[:4])
    return _pass(f"{len(found)} model(s) answering: {names}")


def _check_audio_devices(ctx: dict) -> tuple[Status, str]:
    try:
        import sounddevice  # optional Jarvis dependency, absent in minimal envs
    except ImportError:
        return _audio_without_sounddevice()
    devices = sounddevice.query_devices()
    inputs = sum(1 for d in devices if int(d.get("max_input_channels", 0)) > 0)
    outputs = sum(1 for d in devices if int(d.get("max_output_channels", 0)) > 0)
    if inputs == 0 or outputs == 0:
        return _fail(f"sounddevice sees {inputs} input(s), {outputs} output(s); Ultron needs both")
    return _pass(f"{inputs} input(s), {outputs} output(s) via sounddevice")


def _audio_without_sounddevice() -> tuple[Status, str]:
    system = sys.platform
    if system.startswith("linux"):
        cards = Path("/proc/asound/cards")
        if not cards.is_file():
            return _skip("no ALSA (/proc/asound/cards missing) and sounddevice not installed")
        text = cards.read_text(encoding="utf-8", errors="replace").strip()
        if not text or "no soundcards" in text:
            return _fail("ALSA reports no soundcards (microphone/speakers cannot work)")
        first = text.splitlines()[0][:70]
        return _pass(f"ALSA soundcard present: {first} (sounddevice not installed)")
    if system == "win32":
        import ctypes

        winmm = ctypes.windll.winmm  # type: ignore[attr-defined]
        ins, outs = int(winmm.waveInGetNumDevs()), int(winmm.waveOutGetNumDevs())
        if ins == 0 or outs == 0:
            return _fail(f"winmm sees {ins} recording, {outs} playback device(s)")
        return _pass(f"{ins} recording, {outs} playback device(s) via winmm")
    return _skip(f"cannot enumerate audio devices on {system} without sounddevice installed")


def _check_camera(ctx: dict) -> tuple[Status, str]:
    if not sys.platform.startswith("linux"):
        return _skip(f"no stdlib camera enumeration on {sys.platform}; check Jarvis camera settings")
    devices = sorted(Path("/dev").glob("video*"))
    if not devices:
        return _skip("no /dev/video* camera found (optional capability)")
    return _pass(f"{len(devices)} /dev/video* device(s), first: {devices[0].name}")


def _run_bounded(argv: list[str], timeout: float = 5.0) -> str | None:
    try:
        proc = subprocess.run(argv, capture_output=True, text=True, timeout=timeout, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return proc.stdout.strip() or None


def _check_gpu(ctx: dict) -> tuple[Status, str]:
    nvidia = shutil.which("nvidia-smi")
    if nvidia:
        out = _run_bounded([nvidia, "--query-gpu=name", "--format=csv,noheader"])
        if out:
            return _pass(f"GPU: {out.splitlines()[0][:70]}")
        return _fail("nvidia-smi exists but returned no GPU name")
    if sys.platform.startswith("linux"):
        lspci = shutil.which("lspci")
        if lspci:
            out = _run_bounded([lspci])
            for line in (out or "").splitlines():
                if "VGA" in line or "3D controller" in line:
                    return _pass(f"GPU (lspci): {line[:70]}")
            return _skip("lspci found no VGA/3D device (CPU-only is fine)")
    return _skip("no nvidia-smi/lspci found (GPU is optional; CPU inference still works)")


def _check_display_session(ctx: dict) -> tuple[Status, str]:
    import os

    if sys.platform.startswith("linux"):
        if os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"):
            return _pass("graphical session present (DISPLAY/WAYLAND_DISPLAY set)")
        return _skip("headless: no DISPLAY/WAYLAND_DISPLAY (fine for server mode, HUD needs one)")
    return _pass(f"native desktop session on {platform.system()}")


def _check_jarvis_tree(ctx: dict) -> tuple[Status, str]:
    root: Path | None = ctx.get("root")
    if root is None:
        return _skip("no Jarvis root (--root); core-module imports not applicable here")
    added = str(root) not in sys.path
    if added:
        sys.path.insert(0, str(root))
    try:
        for name in _JARVIS_MODULES:
            try:
                importlib.import_module(name)
            except ImportError as exc:
                missing = exc.name or ""
                if missing == name or name.startswith(missing + "."):
                    return _fail(f"{name} is missing under {root}")
                return _skip(f"{name} needs an optional dependency that is absent here: {missing or exc}")
            except SystemExit as exc:
                return _skip(f"{name} import raised SystemExit ({exc!r}); launch guard territory")
            except Exception as exc:
                return _fail(f"{name} failed to import: {exc!r}")
        return _pass(f"{len(_JARVIS_MODULES)} Jarvis core modules import from {root}")
    finally:
        if added:
            sys.path.remove(str(root))


CHECKS: list[tuple[str, CheckFn]] = [
    ("python_version", _check_python_version),
    ("worker_imports", _check_worker_imports),
    ("loopback_bind", _check_loopback_bind),
    ("ring_roundtrip", _check_ring_roundtrip),
    ("disk_scan", _check_disk_scan),
    ("gguf_headers", _check_gguf_headers),
    ("local_servers", _check_local_servers),
    ("audio_devices", _check_audio_devices),
    ("camera", _check_camera),
    ("gpu", _check_gpu),
    ("display_session", _check_display_session),
    ("jarvis_tree", _check_jarvis_tree),
]


def _run_one(name: str, fn: CheckFn, ctx: dict) -> CheckResult:
    start = time.perf_counter()
    try:
        status, detail = fn(ctx)
    except Exception as exc:  # a check must report, never propagate
        status, detail = Status.FAIL, f"unexpected error: {exc!r}"
    elapsed = int(round((time.perf_counter() - start) * 1000))
    return CheckResult(name=name, status=status, detail=detail, duration_ms=elapsed)


def run_checks(
    *,
    root: Path | None = None,
    home: Path | None = None,
    fetcher=None,
    scan_fn=None,
) -> list[CheckResult]:
    """Run every predetermined check in fixed order; never raises."""
    ctx: dict = {"root": root, "home": home, "fetcher": fetcher, "scan_fn": scan_fn, "models": []}
    return [_run_one(name, fn, ctx) for name, fn in CHECKS]


def summary(results: list[CheckResult]) -> dict[str, int]:
    counts = {Status.PASS.value: 0, Status.FAIL.value: 0, Status.SKIP.value: 0}
    for result in results:
        counts[result.status.value] += 1
    counts["exit_code"] = 1 if counts[Status.FAIL.value] else 0
    return counts


def to_jsonable(results: list[CheckResult]) -> dict:
    return {
        "checks": [
            {
                "name": r.name,
                "status": r.status.value,
                "detail": r.detail,
                "duration_ms": r.duration_ms,
            }
            for r in results
        ],
        "summary": summary(results),
    }


def format_text(results: list[CheckResult]) -> str:
    counts = summary(results)
    lines = [
        f"Ultron health check: {counts['pass']} pass, {counts['fail']} fail, {counts['skip']} skip"
    ]
    for r in results:
        lines.append(f"[{r.status.value.upper()}] {r.name:<18} {r.detail} ({r.duration_ms} ms)")
    return "\n".join(lines)


def _detect_root(explicit: str | None) -> Path | None:
    if explicit:
        return Path(explicit)
    cwd = Path.cwd()
    if (cwd / "core").is_dir() and (cwd / "main.py").is_file():
        return cwd
    return None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Predetermined Ultron hardware/worker health checks.")
    parser.add_argument("--root", default=None, help="Jarvis checkout root (default: cwd if it looks like one)")
    parser.add_argument("--json", action="store_true", help="emit JSON instead of text")
    args = parser.parse_args(argv)
    results = run_checks(root=_detect_root(args.root))
    if args.json:
        print(json.dumps(to_jsonable(results), indent=2))
    else:
        print(format_text(results))
    return summary(results)["exit_code"]


if __name__ == "__main__":
    raise SystemExit(main())
