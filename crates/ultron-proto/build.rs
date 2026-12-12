use std::env;
use std::path::PathBuf;

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let crate_dir = PathBuf::from(env::var("CARGO_MANIFEST_DIR")?);
    let proto_root = crate_dir.join("../../proto");
    let schema = proto_root.join("ultron/v1/tool_call.proto");

    println!("cargo:rerun-if-changed={}", schema.display());
    let protoc = protoc_bin_vendored::protoc_bin_path()?;
    env::set_var("PROTOC", protoc);
    prost_build::Config::new().compile_protos(&[schema], &[proto_root])?;
    Ok(())
}
