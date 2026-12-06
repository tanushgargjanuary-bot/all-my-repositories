use std::convert::TryFrom;

pub const FRAME_PREFIX_SIZE: usize = 5;
pub const MAX_FRAME_SIZE: usize = 16 * 1024 * 1024 - 64;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
#[repr(u8)]
pub enum FrameType {
    Control = 0x01,
    ToolCall = 0x02,
    ToolResult = 0x03,
    Heartbeat = 0x04,
    Log = 0x05,
    Tensor = 0x06,
    Shutdown = 0x07,
    Telemetry = 0x08,
}

impl TryFrom<u8> for FrameType {
    type Error = FrameError;

    fn try_from(value: u8) -> Result<Self, Self::Error> {
        match value {
            0x01 => Ok(Self::Control),
            0x02 => Ok(Self::ToolCall),
            0x03 => Ok(Self::ToolResult),
            0x04 => Ok(Self::Heartbeat),
            0x05 => Ok(Self::Log),
            0x06 => Ok(Self::Tensor),
            0x07 => Ok(Self::Shutdown),
            0x08 => Ok(Self::Telemetry),
            _ => Err(FrameError::InvalidType(value)),
        }
    }
}

impl FrameType {
    pub fn from_u8(value: u8) -> Option<Self> {
        Self::try_from(value).ok()
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Frame {
    pub frame_type: FrameType,
    pub payload: Vec<u8>,
}

impl Frame {
    pub fn new(frame_type: FrameType, payload: Vec<u8>) -> Self {
        Self {
            frame_type,
            payload,
        }
    }

    pub fn encode(&self) -> Result<Vec<u8>, FrameError> {
        encode(self.frame_type, &self.payload)
    }

    pub fn decode(encoded: &[u8]) -> Result<Self, FrameError> {
        decode(encoded)
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum FrameError {
    PayloadTooLong,
    FrameTooLong,
    Truncated,
    InvalidType(u8),
    InvalidLength(u32),
}

impl std::fmt::Display for FrameError {
    fn fmt(&self, formatter: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        write!(formatter, "{self:?}")
    }
}

impl std::error::Error for FrameError {}

pub fn encode(frame_type: FrameType, payload: &[u8]) -> Result<Vec<u8>, FrameError> {
    if payload.len() > u32::MAX as usize {
        return Err(FrameError::PayloadTooLong);
    }
    let frame_size = FRAME_PREFIX_SIZE + payload.len();
    if frame_size > MAX_FRAME_SIZE {
        return Err(FrameError::FrameTooLong);
    }

    let mut encoded = vec![0u8; frame_size];
    encode_into(&mut encoded, frame_type, payload)?;
    Ok(encoded)
}

pub fn encode_into(
    dst: &mut [u8],
    frame_type: FrameType,
    payload: &[u8],
) -> Result<usize, FrameError> {
    if payload.len() > u32::MAX as usize {
        return Err(FrameError::PayloadTooLong);
    }
    let frame_size = FRAME_PREFIX_SIZE + payload.len();
    if frame_size > MAX_FRAME_SIZE {
        return Err(FrameError::FrameTooLong);
    }
    if dst.len() < frame_size {
        return Err(FrameError::Truncated);
    }

    dst[0..4].copy_from_slice(&(payload.len() as u32).to_le_bytes());
    dst[4] = frame_type as u8;
    dst[5..frame_size].copy_from_slice(payload);
    Ok(frame_size)
}

pub fn decode(encoded: &[u8]) -> Result<Frame, FrameError> {
    if encoded.len() < FRAME_PREFIX_SIZE {
        return Err(FrameError::Truncated);
    }
    let payload_len = u32::from_le_bytes(
        encoded[0..4]
            .try_into()
            .map_err(|_| FrameError::Truncated)?,
    ) as usize;
    let frame_size = FRAME_PREFIX_SIZE
        .checked_add(payload_len)
        .ok_or(FrameError::InvalidLength(payload_len as u32))?;
    if frame_size > MAX_FRAME_SIZE {
        return Err(FrameError::InvalidLength(payload_len as u32));
    }
    if encoded.len() != frame_size {
        return Err(FrameError::Truncated);
    }
    let frame_type = FrameType::try_from(encoded[4])?;
    Ok(Frame {
        frame_type,
        payload: encoded[5..frame_size].to_vec(),
    })
}
