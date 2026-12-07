use std::io::{self, BufRead};
use std::path::PathBuf;
use ultron_core::run_spine;

fn database_path() -> PathBuf {
    if let Some(path) = std::env::var_os("ULTRON_DB") {
        return PathBuf::from(path);
    }
    let home = std::env::var_os("HOME").unwrap_or_else(|| ".".into());
    PathBuf::from(home)
        .join(".local/state/ultron")
        .join("memory.sqlite3")
}

#[tokio::main]
async fn main() {
    tracing_subscriber::fmt()
        .json()
        .with_writer(io::stderr)
        .with_ansi(false)
        .init();

    let mut input = String::new();
    if let Err(error) = io::stdin().lock().read_line(&mut input) {
        tracing::error!(%error, "could not read stdin");
        std::process::exit(1);
    }
    match run_spine(&input, database_path()).await {
        Ok(result) => println!("{}", result.text),
        Err(error) => {
            tracing::error!(%error, "spine call failed");
            std::process::exit(1);
        }
    }
}
