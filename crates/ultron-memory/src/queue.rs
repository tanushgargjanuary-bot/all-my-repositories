use crate::{insert_batch, CommitReceipt, CommitRequest, MemoryError};
use rusqlite::Connection;
use tokio::sync::{mpsc, oneshot};

pub(crate) struct Command {
    pub requests: Vec<CommitRequest>,
    pub response: oneshot::Sender<Result<Vec<CommitReceipt>, MemoryError>>,
}

pub(crate) async fn run(
    mut connection: Connection,
    mut receiver: mpsc::Receiver<Command>,
    mut next_seq: i64,
) {
    while let Some(command) = receiver.recv().await {
        let result = insert_batch(&mut connection, command.requests, &mut next_seq);
        let _ = command.response.send(result);
    }
}
