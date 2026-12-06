use crate::frame::{FrameError, FrameType, FRAME_PREFIX_SIZE, MAX_FRAME_SIZE};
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
            MmapOptions::new()
                .map_mut(&file)
                .map_err(|error| RingError::Io(error.to_string()))?
        };
        let capacity = u64::from_le_bytes(
            mmap[CAPACITY_OFFSET..CAPACITY_OFFSET + 8]
                .try_into()
                .unwrap(),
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
                .unwrap(),
        )
    }

    fn head(&self) -> &AtomicU64 {
        unsafe { &*(self.mmap.as_ptr().add(HEAD_OFFSET) as *const AtomicU64) }
    }

    fn tail(&self) -> &AtomicU64 {
        unsafe { &*(self.mmap.as_ptr().add(TAIL_OFFSET) as *const AtomicU64) }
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
                .unwrap(),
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
        u32::from_le_bytes(self.mmap[offset..offset + 4].try_into().unwrap())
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
        let payload_len = u32::from_le_bytes(encoded[0..4].try_into().unwrap()) as usize;
        if encoded.len() != FRAME_PREFIX_SIZE + payload_len {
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
        let payload_len = u32::from_le_bytes(prefix[0..4].try_into().unwrap()) as usize;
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
        if payload_dst.len() < payload_len {
            return Err(RingError::TornWrite);
        }

        self.copy_from_ring(tail + FRAME_PREFIX_SIZE as u64, &mut payload_dst[..payload_len]);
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
                let payload_len = u32::from_le_bytes(prefix[0..4].try_into().unwrap()) as usize;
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
