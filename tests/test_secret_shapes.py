"""Secret-shape regression corpus (fractal SYS3, batch D9).

Every high-confidence redaction pattern gets a synthetic specimen built by
concatenation (the file itself never contains a literal credential shape),
asserted detected *and* redacted. Boundary mutations prove each pattern's
minimum length is the real gate, and a coverage guard fails the suite if a
future pattern lands without a corpus specimen. Specimens include the
vendor shapes the key detector contract recognises (Groq, xAI, Anthropic),
so the commit gate and the setup detector cannot drift apart silently.
"""
from __future__ import annotations

import importlib.util
import random
import string
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from odp_core.redaction import HIGH_CONFIDENCE_LABELS, redact  # noqa: E402


def _body(charset: str, length: int, seed: int = 7) -> str:
    rng = random.Random(seed)
    return "".join(rng.choice(charset) for _ in range(length))


_ALNUM = string.ascii_letters + string.digits

# label -> (builder returning the specimen, secret substring that must vanish)
_CORPUS: dict[str, tuple[str, str]] = {
    "aws-access-key-id": ("AKIA" + _body("ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789", 16), "AKIA"),
    "github-token": ("ghp_" + _body(_ALNUM, 40), "ghp_"),
    "gitlab-token": ("glpat-" + _body(_ALNUM + "_-", 24), "glpat-"),
    "slack-token": ("xoxb-" + _body(_ALNUM + "-", 12), "xoxb-"),
    "openai-key": (_p := "sk-" + _body(_ALNUM + "_-", 36), _p),
    "anthropic-key": (_p := "sk-ant-" + _body(_ALNUM + "_-", 36), _p),
    "groq-key": (_p := "gsk_" + _body(_ALNUM, 52), _p),
    "xai-key": (_p := "xai-" + _body(_ALNUM, 48), _p),
    "google-api-key": ("AIza" + _body(_ALNUM + "_-", 35), "AIza"),
    "stripe-key": ("sk_live_" + _body(_ALNUM, 20), "sk_live_"),
    "jwt": ("eyJ" + _body(_ALNUM + "_-", 12) + "." + _body(_ALNUM + "_-", 12)
            + "." + _body(_ALNUM + "_-", 12), "eyJ"),
    "azure-storage-key": ("AccountKey=" + _body(_ALNUM + "+/=", 44), "AccountKey="),
    "npm-token": ("npm_" + _body(_ALNUM, 36), "npm_"),
    "huggingface-token": ("hf_" + _body(_ALNUM, 38), "hf_"),
    "twilio-key": ("SK" + _body("0123456789abcdef", 32), "SK"),
    "sendgrid-key": ("SG." + _body(_ALNUM + "_-", 22) + "." + _body(_ALNUM + "_-", 22), "SG."),
    "discord-bot-token": ("M" + _body(_ALNUM + "_-", 24) + "." + _body(_ALNUM, 6)
                          + "." + _body(_ALNUM, 28), "M"),
    "url-credentials": ("https://user:" + "passw0rd" + "@example.invalid/x", "passw0rd"),
    "bearer-token": ("Bearer " + _body(_ALNUM + "._~+/-", 32), "Bearer"),
    "private-key-block": ("-----BEGIN PRIVATE KEY-----\n" + _body(_ALNUM + "+/=", 64)
                          + "\n-----END PRIVATE KEY-----", "BEGIN PRIVATE KEY"),
    "private-key-unterminated": ("-----BEGIN PRIVATE KEY-----\n"
                                 + _body(_ALNUM + "+/=", 64, seed=21),
                                 _body(_ALNUM + "+/=", 64, seed=21)),
}


def _load_check_secrets():
    path = ROOT / "tools" / "check_secrets.py"
    spec = importlib.util.spec_from_file_location("check_secrets_tool", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["check_secrets_tool"] = module
    spec.loader.exec_module(module)
    return module


class SecretShapeCorpusTests(unittest.TestCase):
    def test_every_high_confidence_label_has_a_specimen(self) -> None:
        self.assertEqual(set(_CORPUS), set(HIGH_CONFIDENCE_LABELS))

    def test_each_specimen_detected_and_redacted(self) -> None:
        for label, (specimen, secret_part) in _CORPUS.items():
            with self.subTest(label=label):
                redacted, labels = redact(f"prefix {specimen} suffix")
                self.assertIn(label, labels)
                self.assertIn(label, HIGH_CONFIDENCE_LABELS)
                self.assertNotIn(secret_part, redacted)

    def test_length_boundaries_flip_detection(self) -> None:
        cases = [
            ("openai-key", "sk-", _ALNUM + "_-", 20),
            ("groq-key", "gsk_", _ALNUM, 20),
            ("xai-key", "xai-", _ALNUM, 20),
            ("huggingface-token", "hf_", _ALNUM, 34),
        ]
        for label, prefix, charset, minimum in cases:
            with self.subTest(label=label):
                below = prefix + _body(charset, minimum - 1, seed=11)
                at = prefix + _body(charset, minimum, seed=11)
                self.assertNotIn(label, redact(below)[1])
                self.assertIn(label, redact(at)[1])

    def test_prefix_mutation_defeats_detection(self) -> None:
        for label, prefix, charset, length in [
                ("groq-key", "gsk_", _ALNUM, 40),
                ("xai-key", "xai-", _ALNUM, 40),
                ("aws-access-key-id", "AKIA", "ABC123", 16)]:
            with self.subTest(label=label):
                mutated = "Z" + prefix[1:] + _body(charset, length, seed=13)
                self.assertNotIn(label, redact(mutated)[1])

    def test_seeded_random_bodies_all_detected(self) -> None:
        for label, prefix, charset, length in [
                ("openai-key", "sk-", _ALNUM + "_-", 40),
                ("groq-key", "gsk_", _ALNUM, 52),
                ("anthropic-key", "sk-ant-", _ALNUM + "_-", 40)]:
            for seed in range(8):
                specimen = prefix + _body(charset, length, seed=100 + seed)
                self.assertIn(label, redact(specimen)[1], f"{label} seed={seed}")

    def test_check_secrets_gate_catches_specimen_files(self) -> None:
        tool = _load_check_secrets()
        leaked = _CORPUS["groq-key"][0]
        with tempfile.TemporaryDirectory() as tmp:
            dirty = Path(tmp) / "leaked.py"
            dirty.write_text(f"KEY = '{leaked}'\n", encoding="utf-8")
            offenders = tool.scan([dirty])
            self.assertEqual(len(offenders), 1)
            self.assertIn("groq-key", offenders[0][1])
            clean = Path(tmp) / "clean.py"
            clean.write_text("KEY = 'not-a-secret-shape'\n", encoding="utf-8")
            self.assertEqual(tool.scan([clean]), [])


if __name__ == "__main__":
    unittest.main()
