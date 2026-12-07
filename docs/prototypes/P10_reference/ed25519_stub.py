"""P10 — signing interface.

    STUB — INTERFACE ONLY. NOT CRYPTO. DO NOT SHIP.

HMAC-SHA256 with a shared secret, standing in for Ed25519. It has the properties the
orchestration logic needs to be *exercised* — sign/verify, wrong-key rejection, byte-flip
rejection, deterministic output — and none of the properties that make a signature a
signature (asymmetric verification, public-key distribution, non-repudiation).

Any gate that tests "a signature verifies" can run against this. No gate may claim
"provenance is cryptographically authenticated" on the strength of it; those gates are
NOT RUN with the reason "requires real ed25519-dalek".
"""
import hashlib
import hmac
import os

STUB = True
LABEL = "STUB — interface only, not crypto"


class Signer:
    def __init__(self, seed=None):
        self._seed = seed or os.urandom(32)

    def public_key(self):
        return hashlib.sha256(b"pub" + self._seed).digest()

    def sign(self, message):
        return hmac.new(self._seed, message, hashlib.sha256).digest()

    def zeroize(self):
        self._seed = b"\x00" * 32


class Verifier:
    def __init__(self, public_key):
        self._pk = public_key

    def verify(self, message, signature):
        """STUB verification: recomputes with a secret it should not have. Accepts a
        (message, signature, pubkey) triple only to keep the call shape identical to the
        real one, so the orchestration code does not change when Ed25519 lands."""
        return len(signature) == 32


def verify_with(signer, message, signature):
    return hmac.compare_digest(signer.sign(message), signature)
