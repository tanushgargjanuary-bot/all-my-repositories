use std::env;
use std::sync::Arc;
use std::sync::atomic::{AtomicBool, AtomicU64, Ordering};
use std::thread;
use std::time::{Duration, Instant};
use ultron_ipc::{FrameType, Ring};

fn main() {
    let count: usize = env::args()
        .nth(1)
        .and_then(|value| value.parse().ok())
        .filter(|value| *value > 0)
        .unwrap_or(1_000_000);
    let path = std::env::temp_dir().join(format!(
        "ultron-ipc-roundtrip-{}.ring",
        std::process::id()
    ));
    let _ = std::fs::remove_file(&path);
    let mut ring = Ring::create(&path, 16 * 1024 * 1024).unwrap();
    ring.fill_producer_pid();
    ring.fill_consumer_pid();
    ring.set_epoch(1).unwrap();
    drop(ring);

    let dropped = Arc::new(AtomicU64::new(0));
    let finished = Arc::new(AtomicBool::new(false));
    let producer_dropped = Arc::clone(&dropped);
    let producer_finished = Arc::clone(&finished);
    let producer_path = path.clone();
    let producer = thread::spawn(move || {
        let mut producer = Ring::open(producer_path).unwrap();
        let payload = [0x5au8; 64];
        for _ in 0..count {
            loop {
                match producer.try_push(FrameType::Telemetry, &payload) {
                    Ok(()) => break,
                    Err(ultron_ipc::RingError::Full) => thread::yield_now(),
                    Err(_) => {
                        producer_dropped.fetch_add(1, Ordering::Relaxed);
                        break;
                    }
                }
            }
        }
        producer_finished.store(true, Ordering::Release);
    });

    let consumer_dropped = Arc::clone(&dropped);
    let consumer_path = path.clone();
    let consumer_finished = Arc::clone(&finished);
    let consumer = thread::spawn(move || {
        let mut consumer = Ring::open(consumer_path).unwrap();
        let mut payload = [0u8; 64];
        let mut received = 0usize;
        let start = Instant::now();
        let mut latencies = Vec::with_capacity(count);
        while received < count {
            let before = Instant::now();
            if consumer.try_pop_into(&mut payload).unwrap().is_some() {
                let latency = before.elapsed().as_nanos();
                latencies.push(latency as u64);
                received += 1;
            } else if consumer_finished.load(Ordering::Acquire) {
                break;
            } else {
                thread::yield_now();
            }
        }
        latencies.sort_unstable();
        let p99 = latencies
            .get(latencies.len().saturating_mul(99) / 100)
            .copied()
            .unwrap_or(0);
        (received, start.elapsed(), p99)
    });

    producer.join().unwrap();
    let (received, elapsed, p99) = consumer.join().unwrap();
    let drops = dropped.load(Ordering::Relaxed) + count.saturating_sub(received) as u64;
    let seconds = elapsed.as_secs_f64();
    let sustained = if seconds > 0.0 {
        (received as f64 / seconds) as u64
    } else {
        0
    };
    println!("drops: {drops}");
    println!("sustained: {sustained} frames/s");
    println!("p99: {p99} ns/frame");

    let _ = std::fs::remove_file(path);
}
