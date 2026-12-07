pub mod frame;
// Task 010b declares only `src/notify/*` and its test. The module cannot be reachable
// without one line here, so that line is the single deviation from the task's file list
// and is called out in the commit message.
pub mod notify;
pub mod ring;

pub use frame::{
    decode, encode, encode_into, Frame, FrameError, FrameType, FRAME_PREFIX_SIZE, MAX_FRAME_SIZE,
};
pub use ring::{Ring, RingError, CONTROL_SEGMENT_SIZE};

pub type SpscRing = Ring;
