import os
import shutil
import struct
from pathlib import Path

import pytest

from ultron_workers.ring import (
    CONTROL_SEGMENT_SIZE,
    HEAD_OFFSET,
    MAGIC_OFFSET,
    TAIL_OFFSET,
    EpochMismatch,
    InvalidHeader,
    RingReader,
    TornFrame,
    decode_tool_result,
)

FIXTURE_PATH = Path("/dev/shm/ultron/test-ring")
EXPECTED_EPOCH = 7


def test_header_pid_and_tool_result_frame(tmp_path):
    assert FIXTURE_PATH.is_file(), (
        f"Rust fixture is missing at {FIXTURE_PATH}; run the fixture command first"
    )
    reader_path = tmp_path / "reader-ring"
    shutil.copyfile(FIXTURE_PATH, reader_path)
    with RingReader(reader_path, expected_epoch=EXPECTED_EPOCH) as ring:
        assert ring.capacity == 4096
        assert ring.epoch == EXPECTED_EPOCH
        assert ring.producer_pid == 0
        assert ring.consumer_pid == os.getpid()

        frame = ring.read_frame()
        assert frame is not None
        assert frame.frame_type == "TOOL_RESULT"
        result = decode_tool_result(frame.payload)
        assert result.dag_node_id == "fixture-node"
        assert result.nonce == bytes(range(16))
        assert result.outcome == 1
        assert result.actual_post_state_hash == bytes([0xAA]) * 32
        assert result.duration_ns == 1234
        assert result.result_payload_hash == bytes([0xBB]) * 32
        assert ring.read_frame() is None
        frame.payload.release()


def test_truncated_frame_is_rejected(tmp_path):
    assert FIXTURE_PATH.is_file(), (
        f"Rust fixture is missing at {FIXTURE_PATH}; run the fixture command first"
    )
    truncated_path = tmp_path / "truncated-ring"
    shutil.copyfile(FIXTURE_PATH, truncated_path)
    with truncated_path.open("r+b") as ring_file:
        ring_file.seek(HEAD_OFFSET)
        head = struct.unpack("<Q", ring_file.read(8))[0]
        ring_file.seek(TAIL_OFFSET)
        tail = struct.unpack("<Q", ring_file.read(8))[0]
        ring_file.seek(CONTROL_SEGMENT_SIZE + (tail & (4096 - 1)))
        payload_length = struct.unpack("<I", ring_file.read(4))[0]
        assert head - tail == 5 + payload_length
        ring_file.seek(HEAD_OFFSET)
        ring_file.write(struct.pack("<Q", head - 1))

    with RingReader(truncated_path, expected_epoch=EXPECTED_EPOCH) as ring:
        with pytest.raises(TornFrame):
            ring.read_frame()


def test_invalid_magic_and_epoch_are_rejected(tmp_path):
    assert FIXTURE_PATH.is_file(), (
        f"Rust fixture is missing at {FIXTURE_PATH}; run the fixture command first"
    )
    wrong_magic_path = tmp_path / "wrong-magic-ring"
    shutil.copyfile(FIXTURE_PATH, wrong_magic_path)
    with wrong_magic_path.open("r+b") as ring_file:
        ring_file.seek(MAGIC_OFFSET)
        ring_file.write(b"BADMAGIC")
    with pytest.raises(InvalidHeader):
        RingReader(wrong_magic_path, expected_epoch=EXPECTED_EPOCH)

    with pytest.raises(EpochMismatch, match="expected epoch"):
        RingReader(FIXTURE_PATH, expected_epoch=EXPECTED_EPOCH + 1)
