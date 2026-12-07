use crate::MemoryError;
use rusqlite::Connection;

const SCHEMA_VERSION: i64 = 1;
const INITIAL_SCHEMA: &str = include_str!("../../../migrations/001_init.sql");

pub fn configure(connection: &Connection) -> Result<(), MemoryError> {
    connection
        .execute_batch(
            "PRAGMA journal_mode = WAL;
             PRAGMA synchronous = FULL;
             PRAGMA foreign_keys = ON;
             PRAGMA busy_timeout = 5000;
             PRAGMA secure_delete = ON;",
        )
        .map_err(crate::storage_error)
}

pub fn apply(connection: &Connection) -> Result<(), MemoryError> {
    let version = connection
        .query_row("PRAGMA user_version", [], |row| row.get::<_, i64>(0))
        .map_err(crate::storage_error)?;
    if version == SCHEMA_VERSION {
        return Ok(());
    }
    if version != 0 {
        return Err(MemoryError::Storage(format!(
            "unsupported schema version {version}"
        )));
    }

    connection
        .execute_batch("BEGIN IMMEDIATE;")
        .map_err(crate::storage_error)?;
    let result = connection.execute_batch(INITIAL_SCHEMA).and_then(|()| {
        connection.pragma_update(None, "user_version", SCHEMA_VERSION)
    });
    match result {
        Ok(()) => connection.execute_batch("COMMIT;").map_err(crate::storage_error),
        Err(error) => {
            let _ = connection.execute_batch("ROLLBACK;");
            Err(crate::storage_error(error))
        }
    }
}
