use crate::frame::{FrameType, FRAME_PREFIX_SIZE, MAX_FRAME_SIZE};
use memmap2::{MmapMut, MmapOptions};
use std::fs::{File, OpenOptions};
use std::io;
use std::path::Path;
use std::sync::atomic::{AtomicU64, Ordering};

pub const CONTROL_SEGMENT_SIZE: usize = 4 * 1024;

const HEAD_OFFSET: usize = 0;
const TAIL_OFFSET: usize = 8;
const CAPACITY_OFFSET: usize = 16;
const PRODUCER_PID_OFFSET: usize = 24;
const CONSUMER_PID_OFFSET: usize = 28;
const EPOCH_OFFSET: usize = 32;
const MAGIC_OFFSET: usize = 40;
const MAGIC: &[u8; 8] = b"ULTRON01";

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum RingError {
    Io(String),
    InvalidCapacity(u64),
    FileTooSmall,
    FrameTooLong,
    Full,
    TornWrite,
    InvalidFrameType(u8),
}

impl std::fmt::Display for RingError {
    fn fmt(&self, formatter: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        write!(formatter, "{self:?}")
    }
}

impl std::error::Error for RingError {}

pub struct Ring {
    file: File,
    mmap: MmapMut,
}

impl Ring {
    pub fn create(path: impl AsRef<Path>, capacity_bytes: u64) -> Result<Self, RingError> {
        if capacity_bytes == 0
            || capacity_bytes > u64::MAX - CONTROL_SEGMENT_SIZE as u64
            || !capacity_bytes.is_power_of_two()
        {
            return Err(RingError::InvalidCapacity(capacity_bytes));
        }

        let file_size = CONTROL_SEGMENT_SIZE as u64 + capacity_bytes;
        let file = OpenOptions::new()
            .read(true)
            .write(true)
            .create(true)
            .truncate(true)
            .open(path)
            .map_err(|error| RingError::Io(error.to_string()))?;
        file.set_len(file_size)
            .map_err(|error| RingError::Io(error.to_string()))?;
        let mut mmap = unsafe {
            // Safety: MmapOptions::map_mut creates a mutable memory mapping of the
            // file, which was just created and truncated to `file_size` bytes.
            // The mapping length matches the file size, and the file is opened
            // read+write. The file remains open for the lifetime of the Ring.
            MmapOptions::new()
                .len(file_size as usize)
                .map_mut(&file)
                .map_err(|error| RingError::Io(error.to_string()))?
        };

        mmap[HEAD_OFFSET..HEAD_OFFSET + 8].fill(0);
        mmap[TAIL_OFFSET..TAIL_OFFSET + 8].fill(0);
        mmap[CAPACITY_OFFSET..CAPACITY_OFFSET + 8]
            .copy_from_slice(&capacity_bytes.to_le_bytes());
        mmap[PRODUCER_PID_OFFSET..PRODUCER_PID_OFFSET + 4].copy_from_slice(&0u32.to_le_bytes());
        mmap[CONSUMER_PID_OFFSET..CONSUMER_PID_OFFSET + 4].copy_from_slice(&0u32.to_le_bytes());
        mmap[EPOCH_OFFSET..EPOCH_OFFSET + 8].fill(0);
        mmap[MAGIC_OFFSET..MAGIC_OFFSET + MAGIC.len()].copy_from_slice(MAGIC);
        mmap.flush()
            .map_err(|error| RingError::Io(error.to_string()))?;

        Ok(Self { file, mmap })
    }

    pub fn create_mib(path: impl AsRef<Path>, mib: u64) -> Result<Self, RingError> {
        Self::create(path, mib.saturating_mul(1024 * 1024))
    }

    pub fn open(path: impl AsRef<Path>) -> Result<Self, RingError> {
        let file = OpenOptions::new()
            .read(true)
            .write(true)
            .open(path)
            .map_err(|error| RingError::Io(error.to_string()))?;
        let metadata = file
            .metadata()
            .map_err(|error| RingError::Io(error.to_string()))?;
        if metadata.len() < CONTROL_SEGMENT_SIZE as u64 {
            return Err(RingError::FileTooSmall);
        }
        let mut mmap = unsafe {
            // Safety: MmapOptions::map_mut creates a mutable memory mapping of the
            // existing file, whose size was validated to be at least
            // CONTROL_SEGMENT_SIZE. The file is opened read+write and remains
            // open for the lifetime of the Ring.
            MmapOptions::new()
                .map_mut(&file)
                .map_err(|error| RingError::Io(error.to_string()))?
        };
        let capacity = u64::from_le_bytes(
            mmap[CAPACITY_OFFSET..CAPACITY_OFFSET + 8]
                .try_into()
                .map_err(|_| RingError::InvalidCapacity(0))?,
        );
        if capacity == 0
            || !capacity.is_power_of_two()
            || metadata.len() != CONTROL_SEGMENT_SIZE as u64 + capacity
        {
            return Err(RingError::InvalidCapacity(capacity));
        }
        Ok(Self { file, mmap })
    }

    fn capacity(&self) -> u64 {
        u64::from_le_bytes(
            self.mmap[CAPACITY_OFFSET..CAPACITY_OFFSET + 8]
                .try_into()
                .expect("ring capacity field is always 8 bytes"),
        )
    }

    fn head(&self) -> &AtomicU64 {
        unsafe {
            // Safety: Constructs a reference to an AtomicU64 at HEAD_OFFSET within
            // the mmap. The mmap is at least CONTROL_SEGMENT_SIZE (4096) bytes,
            // and HEAD_OFFSET (0) through HEAD_OFFSET+7 is within bounds. The
            // memory is properly aligned for AtomicU64 (8-byte alignment) because
            // mmap returns page-aligned memory and HEAD_OFFSET is 0.
            &*(self.mmap.as_ptr().add(HEAD_OFFSET) as *const AtomicU64)
        }
    }

    fn tail(&self) -> &AtomicU64 {
        unsafe {
            // Safety: Constructs a reference to an AtomicU64 at TAIL_OFFSET within
            // the mmap. The mmap is at least CONTROL_SEGMENT_SIZE (4096) bytes,
            // and TAIL_OFFSET (8) through TAIL_OFFSET+7 (15) is within bounds. The
            // memory is properly aligned for AtomicU64 because mmap returns
            // page-aligned memory and TAIL_OFFSET is 8 (8-byte aligned).
            &*(self.mmap.as_ptr().add(TAIL_OFFSET) as *const AtomicU64)
        }
    }

    pub fn head_value(&self) -> u64 {
        self.head().load(Ordering::Acquire)
    }

    pub fn tail_value(&self) -> u64 {
        self.tail().load(Ordering::Acquire)
    }

    pub fn capacity_bytes(&self) -> u64 {
        self.capacity()
    }

    pub fn epoch(&self) -> u64 {
        u64::from_le_bytes(
            self.mmap[EPOCH_OFFSET..EPOCH_OFFSET + 8]
                .try_into()
                .expect("ring epoch field is always 8 bytes"),
        )
    }

    pub fn set_epoch(&mut self, epoch: u64) -> io::Result<()> {
        self.mmap[EPOCH_OFFSET..EPOCH_OFFSET + 8].copy_from_slice(&epoch.to_le_bytes());
        self.mmap.flush()
    }

    pub fn set_producer_pid(&mut self, pid: u32) -> io::Result<()> {
        self.mmap[PRODUCER_PID_OFFSET..PRODUCER_PID_OFFSET + 4]
            .copy_from_slice(&pid.to_le_bytes());
        self.mmap.flush()
    }

    pub fn set_consumer_pid(&mut self, pid: u32) -> io::Result<()> {
        self.mmap[CONSUMER_PID_OFFSET..CONSUMER_PID_OFFSET + 4]
            .copy_from_slice(&pid.to_le_bytes());
        self.mmap.flush()
    }

    pub fn fill_producer_pid(&mut self) {
        let pid = std::process::id();
        let _ = self.set_producer_pid(pid);
    }

    pub fn fill_consumer_pid(&mut self) {
        let pid = std::process::id();
        let _ = self.set_consumer_pid(pid);
    }

    fn read_u32(&self, offset: usize) -> u32 {
        u32::from_le_bytes(
            self.mmap[offset..offset + 4]
                .try_into()
                .expect("ring read offset is always within bounds"),
        )
    }

    fn read_u8(&self, offset: usize) -> u8 {
        self.mmap[offset]
    }

    fn copy_to_ring(&mut self, logical: u64, src: &[u8]) {
        let capacity = self.capacity() as usize;
        let mut offset = logical as usize & (capacity - 1);
        let mut copied = 0;
        while copied < src.len() {
            let chunk = (src.len() - copied).min(capacity - offset);
            let data_offset = CONTROL_SEGMENT_SIZE + offset;
            self.mmap[data_offset..data_offset + chunk]
                .copy_from_slice(&src[copied..copied + chunk]);
            copied += chunk;
            offset = (offset + chunk) & (capacity - 1);
        }
    }

    fn copy_from_ring(&self, logical: u64, dst: &mut [u8]) {
        let capacity = self.capacity() as usize;
        let mut offset = logical as usize & (capacity - 1);
        let mut copied = 0;
        while copied < dst.len() {
            let chunk = (dst.len() - copied).min(capacity - offset);
            let data_offset = CONTROL_SEGMENT_SIZE + offset;
            dst[copied..copied + chunk]
                .copy_from_slice(&self.mmap[data_offset..data_offset + chunk]);
            copied += chunk;
            offset = (offset + chunk) & (capacity - 1);
        }
    }

    pub fn try_push(
        &mut self,
        frame_type: FrameType,
        payload: &[u8],
    ) -> Result<(), RingError> {
        let frame_size = FRAME_PREFIX_SIZE
            .checked_add(payload.len())
            .ok_or(RingError::FrameTooLong)?;
        if frame_size > MAX_FRAME_SIZE || frame_size > self.capacity() as usize {
            return Err(RingError::FrameTooLong);
        }

        let head = self.head().load(Ordering::Acquire);
        let tail = self.tail().load(Ordering::Acquire);
        let used = head.wrapping_sub(tail);
        if used.saturating_add(frame_size as u64) > self.capacity() {
            return Err(RingError::Full);
        }

        let mut prefix = [0u8; FRAME_PREFIX_SIZE];
        prefix[0..4].copy_from_slice(&(payload.len() as u32).to_le_bytes());
        prefix[4] = frame_type as u8;
        self.copy_to_ring(head, &prefix);
        self.copy_to_ring(head + FRAME_PREFIX_SIZE as u64, payload);
        self.head().store(head + frame_size as u64, Ordering::Release);
        Ok(())
    }

    pub fn try_push_frame(&mut self, encoded: &[u8]) -> Result<(), RingError> {
        if encoded.len() < FRAME_PREFIX_SIZE {
            return Err(RingError::TornWrite);
        }
        let payload_len = u32::from_le_bytes(
            encoded[0..4]
                .try_into()
                .map_err(|_| RingError::TornWrite)?,
        ) as usize;
        let frame_size = FRAME_PREFIX_SIZE
            .checked_add(payload_len)
            .ok_or(RingError::FrameTooLong)?;
        if frame_size > MAX_FRAME_SIZE || frame_size > self.capacity() as usize {
            return Err(RingError::FrameTooLong);
        }
        if encoded.len() != frame_size {
            return Err(RingError::TornWrite);
        }
        let frame_type = FrameType::from_u8(encoded[4])
            .ok_or(RingError::InvalidFrameType(encoded[4]))?;
        self.try_push(frame_type, &encoded[5..])
    }

    pub fn try_pop_into(
        &self,
        payload_dst: &mut [u8],
    ) -> Result<Option<(FrameType, usize)>, RingError> {
        let head = self.head().load(Ordering::Acquire);
        let tail = self.tail().load(Ordering::Acquire);
        if head == tail {
            return Ok(None);
        }

        let mut prefix = [0u8; FRAME_PREFIX_SIZE];
        self.copy_from_ring(tail, &mut prefix);
        let payload_len = u32::from_le_bytes(
            prefix[0..4]
                .try_into()
                .map_err(|_| RingError::TornWrite)?,
        ) as usize;
        let frame_type = FrameType::from_u8(prefix[4])
            .ok_or(RingError::InvalidFrameType(prefix[4]))?;
        let frame_size = FRAME_PREFIX_SIZE
            .checked_add(payload_len)
            .ok_or(RingError::TornWrite)?;
        if frame_size > MAX_FRAME_SIZE || frame_size > self.capacity() as usize {
            return Err(RingError::TornWrite);
        }
        if head.wrapping_sub(tail) < frame_size as u64 {
            return Err(RingError::TornWrite);
        }
        let copied_len = payload_dst.len().min(payload_len);
        self.copy_from_ring(
            tail + FRAME_PREFIX_SIZE as u64,
            &mut payload_dst[..copied_len],
        );
        self.tail().store(tail + frame_size as u64, Ordering::Release);
        Ok(Some((frame_type, payload_len)))
    }

    pub fn try_pop(&mut self) -> Result<Option<(FrameType, Vec<u8>)>, RingError> {
        let (payload_len_hint, maybe_empty) = {
            let head = self.head().load(Ordering::Acquire);
            let tail = self.tail().load(Ordering::Acquire);
            if head == tail {
                (0usize, true)
            } else {
                let mut prefix = [0u8; FRAME_PREFIX_SIZE];
                self.copy_from_ring(tail, &mut prefix);
                let payload_len = u32::from_le_bytes(
                    prefix[0..4]
                        .try_into()
                        .map_err(|_| RingError::TornWrite)?,
                ) as usize;
                let frame_size = FRAME_PREFIX_SIZE
                    .checked_add(payload_len)
                    .ok_or(RingError::TornWrite)?;
                if frame_size > MAX_FRAME_SIZE || frame_size > self.capacity() as usize {
                    return Err(RingError::TornWrite);
                }
                if head.wrapping_sub(tail) < frame_size as u64 {
                    return Err(RingError::TornWrite);
                }
                FrameType::from_u8(prefix[4])
                    .ok_or(RingError::InvalidFrameType(prefix[4]))?;
                (payload_len, false)
            }
        };
        if maybe_empty {
            return Ok(None);
        }
        let mut payload = vec![0u8; payload_len_hint];
        match self.try_pop_into(&mut payload)? {
            Some((frame_type, payload_len)) => {
                payload.truncate(payload_len);
                Ok(Some((frame_type, payload)))
            }
            None => Ok(None),
        }
    }

    pub fn try_push_raw(&mut self, frame_type: FrameType, payload: &[u8]) -> Result<(), RingError> {
        self.try_push(frame_type, payload)
    }

    pub fn try_pop_raw(&mut self) -> Result<Option<(FrameType, Vec<u8>)>, RingError> {
        self.try_pop()
    }

    pub fn enqueue(&mut self, frame_type: FrameType, payload: &[u8]) -> Result<(), RingError> {
        self.try_push(frame_type, payload)
    }

    pub fn dequeue(&mut self) -> Result<Option<(FrameType, Vec<u8>)>, RingError> {
        self.try_pop()
    }

    pub fn push(&mut self, frame_type: FrameType, payload: &[u8]) -> Result<(), RingError> {
        self.try_push(frame_type, payload)
    }

    pub fn pop(&mut self) -> Result<Option<(FrameType, Vec<u8>)>, RingError> {
        self.try_pop()
    }
}

#[cfg(test)]
mod adversarial_ring {
    //! Adversarial fuzzer for the SPSC ring (§2.2).
    //!
    //! A manual LCG PRNG generates 10,000 random byte arrays of varying sizes,
    //! including frames whose headers claim 16 MiB+ payloads. The ring must:
    //!   * never panic on any input,
    //!   * reject frame headers claiming 16 MiB+ payloads cleanly (RingError::FrameTooLong),
    //!   * keep AtomicU64 head/tail consistent: head <= tail + capacity at all times.

    use super::*;

    /// Minimal LCG (Numerical Recipes): state = state * 1664525 + 1013904223 (mod 2^32).
    struct Lcg(u32);

    impl Lcg {
        fn new(seed: u32) -> Self {
            Self(seed)
        }

        fn next(&mut self) -> u32 {
            self.0 = self.0.wrapping_mul(1664525).wrapping_add(1013904223);
            self.0
        }

        /// Returns a value in [0, n).
        fn below(&mut self, n: u32) -> u32 {
            self.next() % n
        }
    }

    const FUZZ_ITERATIONS: usize = 10_000;
    const RING_CAPACITY: u64 = 64 * 1024; // 64 KiB ring

    #[test]
    fn ring_never_panics_on_adversarial_input() {
        let path = "/tmp/ultron_adversarial_ring.ring";
        let _ = std::fs::remove_file(path);
        let mut ring = Ring::create(path, RING_CAPACITY).expect("ring creates");

        let mut rng = Lcg::new(0xC0FFEE);

        for _ in 0..FUZZ_ITERATIONS {
            let size_class = rng.below(10);
            match size_class {
                0..=7 => {
                    // 70%: small payloads.
                    let payload_size = rng.below(256) as usize;
                    let mut payload = Vec::with_capacity(payload_size);
                    for _ in 0..payload_size {
                        payload.push(rng.next() as u8);
                    }
                    match ring.try_push(FrameType::ToolCall, &payload) {
                        Ok(()) => {
                            assert!(
                                ring.head_value() <= ring.tail_value() + RING_CAPACITY,
                                "head/tail invariant violated after push"
                            );
                        }
                        Err(RingError::Full) => {
                            while matches!(
                                ring.try_pop_into(&mut [0u8; 256]),
                                Ok(Some(_))
                            ) {
                                assert!(
                                    ring.head_value() <= ring.tail_value() + RING_CAPACITY,
                                    "head/tail invariant violated during drain"
                                );
                            }
                            let _ = ring.try_push(FrameType::ToolCall, &payload);
                            assert!(
                                ring.head_value() <= ring.tail_value() + RING_CAPACITY,
                                "head/tail invariant violated after retry push"
                            );
                        }
                        Err(_) => {}
                    }
                }
                8 => {
                    // 10%: medium payloads.
                    let payload_size = rng.below(4096) as usize;
                    let mut payload = Vec::with_capacity(payload_size);
                    for _ in 0..payload_size {
                        payload.push(rng.next() as u8);
                    }
                    let _ = ring.try_push(FrameType::ToolCall, &payload);
                    assert!(
                        ring.head_value() <= ring.tail_value() + RING_CAPACITY,
                        "head/tail invariant violated after medium push"
                    );
                }
                _ => {
                    // 20%: oversized headers claiming 16 MiB+ — must be rejected cleanly.
                    let claimed = (16 * 1024 * 1024) as u32 + rng.below(1_000_000);
                    let encoded = encode_oversized_header(claimed);
                    assert_eq!(
                        ring.try_push_frame(&encoded),
                        Err(RingError::FrameTooLong),
                        "oversized header was not rejected"
                    );
                }
            }

            // Occasionally pop.
            if rng.below(3) == 0 {
                let _ = ring.try_pop_into(&mut [0u8; 256]);
            }

            assert!(
                ring.head_value() <= ring.tail_value() + RING_CAPACITY,
                "head/tail invariant violated after iteration"
            );
        }

        // Drain everything.
        while matches!(
            ring.try_pop_into(&mut [0u8; 256]),
            Ok(Some(_))
        ) {
            assert!(
                ring.head_value() <= ring.tail_value() + RING_CAPACITY,
                "head/tail invariant violated during final drain"
            );
        }

        assert_eq!(
            ring.head_value(),
            ring.tail_value(),
            "head/tail drift after full drain"
        );
        let _ = std::fs::remove_file(path);
    }

    fn encode_oversized_header(claimed_payload_len: u32) -> Vec<u8> {
        let mut encoded = vec![0u8; FRAME_PREFIX_SIZE];
        encoded[0..4].copy_from_slice(&claimed_payload_len.to_le_bytes());
        encoded[4] = FrameType::ToolCall as u8;
        encoded
    }

    #[test]
    fn frame_header_claiming_16mb_plus_is_rejected() {
        let path = "/tmp/ultron_ring_16mb_reject.ring";
        let _ = std::fs::remove_file(path);
        let mut ring = Ring::create(path, RING_CAPACITY).expect("ring creates");

        let encoded = encode_oversized_header(16 * 1024 * 1024);
        assert_eq!(
            ring.try_push_frame(&encoded),
            Err(RingError::FrameTooLong),
            "16 MiB payload claim must be rejected"
        );

        let encoded = encode_oversized_header(16 * 1024 * 1024 + 1);
        assert_eq!(
            ring.try_push_frame(&encoded),
            Err(RingError::FrameTooLong),
            "16 MiB + 1 payload claim must be rejected"
        );

        let encoded = encode_oversized_header(u32::MAX);
        assert_eq!(
            ring.try_push_frame(&encoded),
            Err(RingError::FrameTooLong),
            "4 GiB payload claim must be rejected"
        );

        assert_eq!(ring.head_value(), 0, "head must not advance on rejected write");
        assert_eq!(ring.tail_value(), 0, "tail must not advance on rejected write");

        let _ = std::fs::remove_file(path);
    }

    #[test]
    fn head_tail_invariant_under_push_pop() {
        let path = "/tmp/ultron_ring_invariant.ring";
        let _ = std::fs::remove_file(path);
        let mut ring = Ring::create(path, RING_CAPACITY).expect("ring creates");

        let mut rng = Lcg::new(0xDEADBEEF);

        for _ in 0..FUZZ_ITERATIONS {
            if rng.below(2) == 0 {
                let size = rng.below(1000) as usize;
                let mut payload = Vec::with_capacity(size);
                for _ in 0..size {
                    payload.push(rng.next() as u8);
                }
                let _ = ring.try_push(FrameType::Heartbeat, &payload);
            } else {
                let _ = ring.try_pop_into(&mut [0u8; 1000]);
            }

            assert!(
                ring.head_value() <= ring.tail_value() + RING_CAPACITY,
                "head/tail invariant violated: head={} tail={} capacity={}",
                ring.head_value(),
                ring.tail_value(),
                RING_CAPACITY
            );
        }

        let _ = std::fs::remove_file(path);
    }}
