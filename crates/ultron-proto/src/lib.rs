pub mod ultron {
    pub mod v1 {
        include!(concat!(env!("OUT_DIR"), "/ultron.v1.rs"));
    }
}
