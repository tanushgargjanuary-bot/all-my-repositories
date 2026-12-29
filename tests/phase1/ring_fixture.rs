use std::env;
use std::fs::{self, File};
use std::io::{self, Write};
use std::path::Path;

const CONTROL_SIZE: usize = 4096;
const CAPACITY: usize = 4096;
const EPOCH: u64 = 7;
const MAGIC_OFFSET: usize = 40;
const MAGIC: &[u8; 8] = b"ULTRON01";

fn put_varint(mut value: u64, output: &mut Vec<u8>) {
    while value >= 0x80 {
        output.push((value as u8) | 0x80);
        value >>= 7;
    }
    output.push(value as u8);
}

fn put_bytes(field_number: u8, value: &[u8], output: &mut Vec<u8>) {
    put_varint(((field_number as u64) << 3) | 2, output);
    put_varint(value.len() as u64, output);
    output.extend_from_slice(value);
}

fn tool_result_payload() -> Vec<u8> {
    let mut payload = Vec::new();
    put_bytes(1, b"fixture-node", &mut payload);
    put_bytes(2, &(0u8..16).collect::<Vec<_>>(), &mut payload);
    put_varint((3u64 << 3), &mut payload);
    put_varint(1, &mut payload);
    put_bytes(4, &[0xAA; 32], &mut payload);
    put_varint((6u64 << 3), &mut payload);
    put_varint(1234, &mut payload);
    put_bytes(7, &[0xBB; 32], &mut payload);
    payload
}

fn write_fixture(path: &Path) -> io::Result<()> {
    if let Some(parent) = path.parent() {
        fs::create_dir_all(parent)?;
    }
    let mut bytes = vec![0u8; CONTROL_SIZE + CAPACITY];
    bytes[MAGIC_OFFSET..MAGIC_OFFSET + MAGIC.len()].copy_from_slice(MAGIC);
    bytes[16..24].copy_from_slice(&(CAPACITY as u64).to_le_bytes());
    bytes[32..40].copy_from_slice(&EPOCH.to_le_bytes());

    let payload = tool_result_payload();
    let frame_length = payload.len() as u32;
    bytes[CONTROL_SIZE..CONTROL_SIZE + 4].copy_from_slice(&frame_length.to_le_bytes());
    bytes[CONTROL_SIZE + 4] = 0x03;
    bytes[CONTROL_SIZE + 5..CONTROL_SIZE + 5 + payload.len()].copy_from_slice(&payload);
    let head = 5 + payload.len() as u64;
    bytes[0..8].copy_from_slice(&head.to_le_bytes());

    let mut file = File::create(path)?;
    file.write_all(&bytes)?;
    file.sync_all()
}

fn main() -> io::Result<()> {
    let path = env::args()
        .nth(1)
        .unwrap_or_else(|| "/dev/shm/ultron/test-ring".to_owned());
    write_fixture(Path::new(&path))?;
    println!("wrote ring fixture: {path}");
    Ok(())
}
