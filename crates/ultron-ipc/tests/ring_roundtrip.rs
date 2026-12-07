use std::time::{SystemTime, UNIX_EPOCH};
use ultron_ipc::{FrameType, Ring, RingError, FRAME_PREFIX_SIZE, MAX_FRAME_SIZE};

fn temp_ring(name: &str) -> std::path::PathBuf {
    let nonce = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .unwrap()
        .as_nanos();
    std::env::temp_dir().join(format!("ultron-ipc-{name}-{}-{nonce}", std::process::id()))
}

#[test]
fn frame_encode_decode_round_trip() {
    let encoded = ultron_ipc::encode(FrameType::ToolResult, b"round trip").unwrap();
    let decoded = ultron_ipc::decode(&encoded).unwrap();
    assert_eq!(decoded.frame_type, FrameType::ToolResult);
    assert_eq!(decoded.payload, b"round trip");
}

#[test]
fn wrap_around_at_segment_boundary() {
    let path = temp_ring("wrap");
    let mut ring = Ring::create(&path, 1024).unwrap();
    let payload = [0xabu8; 700];

    ring.try_push(FrameType::Heartbeat, &payload).unwrap();
    let mut dst = [0u8; 700];
    assert_eq!(
        ring.try_pop_into(&mut dst).unwrap(),
        Some((FrameType::Heartbeat, 700))
    );
    assert_eq!(&dst[..], &payload[..]);

    ring.try_push(FrameType::Log, &[1u8; 900]).unwrap();
    let mut dst = vec![0u8; 900];
    assert_eq!(
        ring.try_pop_into(&mut dst).unwrap(),
        Some((FrameType::Log, 900))
    );
    assert_eq!(&dst[..], &[1u8; 900][..]);
    let _ = std::fs::remove_file(path);
}

#[test]
fn full_buffer_back_pressure() {
    let path = temp_ring("full");
    let mut ring = Ring::create(&path, 1024).unwrap();
    ring.try_push(FrameType::Tensor, &[0u8; 520]).unwrap();
    let result = ring.try_push(FrameType::Tensor, &[0u8; 520]);
    assert_eq!(result, Err(RingError::Full));
    let _ = std::fs::remove_file(path);
}

#[test]
fn torn_write_is_rejected() {
    let path = temp_ring("torn");
    let mut ring = Ring::create(&path, 4096).unwrap();
    ring.try_push(FrameType::Log, b"valid").unwrap();

    let corrupted = ultron_ipc::encode(FrameType::Log, b"bad").unwrap();
    assert!(ultron_ipc::decode(&corrupted[0..FRAME_PREFIX_SIZE - 1]).is_err());

    let mut huge = vec![0u8; FRAME_PREFIX_SIZE];
    huge[0..4].copy_from_slice(&(MAX_FRAME_SIZE as u32 + 1).to_le_bytes());
    huge[4] = FrameType::Control as u8;
    assert!(ultron_ipc::decode(&huge).is_err());
    let _ = std::fs::remove_file(path);
}
