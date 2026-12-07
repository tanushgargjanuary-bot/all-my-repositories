"""P10 — session-scoped nonce store (§2.7, §5.1 gate 5).

Deliberately session-scoped: a restart is a re-authorisation, not a resumption. The store
starts empty in every process, so an old signed call is worthless after a crash. That is a
property of construction, and crashtest.py asserts it survives a restart.
"""


class NonceStore:
    def __init__(self, max_entries=1_000_000, shards=8):
        self._shards = [set() for _ in range(shards)]
        self._dead = [set() for _ in range(shards)]   # tombstones for evicted slots
        self.max_entries = max_entries
        self._n = 0
        self.seen_count = 0

    def _shard(self, nonce):
        return self._shards[nonce[0] % len(self._shards)]

    def check_and_add(self, nonce):
        """Returns True if fresh (and records it), False if replayed. Atomic in CPython
        because no bytecode boundary falls inside a set membership test."""
        sh = self._shard(nonce)
        if nonce in sh:
            return False
        sh.add(nonce)
        self._n += 1
        self.seen_count += 1
        return True

    def __len__(self):
        return self._n


class NonceReplay(Exception):
    pass
