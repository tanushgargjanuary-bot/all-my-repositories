pub mod frame;
pub mod ring;

pub use frame::{
    decode, encode, encode_into, Frame, FrameError, FrameType, FRAME_PREFIX_SIZE, MAX_FRAME_SIZE,
};
pub use ring::{Ring, RingError, CONTROL_SEGMENT_SIZE};

pub type SpscRing = Ring;
