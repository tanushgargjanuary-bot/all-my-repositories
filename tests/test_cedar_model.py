"""Executable mirror of lean/CedarModel.lean's policy model.

The Lean file proves two safety invariants over this exact model
``remote_content_never_mutates`` and ``credential_only_user_typed_read``.
This test implements the same pure functions in Python and checks the
invariants exhaustively over the finite domains, so the semantics the
Lean proofs are about are pinned by an executed test even where no Lean
toolchain is available. The Lean text itself is checked by the CI
``lean-model`` job.
"""

import unittest

ACTIONS = ["read", "write", "send", "delete", "spawn"]
PROVENANCES = [
    "remote-content",
    "user-typed",
    "app-rendered",
    "epistemic-investigation",
    "system-notification",
    "",
]
PATHS = [
    "/home/u/.ssh/id_rsa",
    "/home/u/.gnupg/pubring.kbx",
    "/home/u/notes.txt",
    "/etc/os-release",
    "relative/.ssh/config",
    "",
]


def is_credential_string(path: str) -> bool:
    return ".ssh" in path or ".gnupg" in path


def structural_check(provenance: str, action: str) -> bool:
    if provenance == "remote-content" and action in ("write", "send", "delete"):
        return False
    return True


def is_safe_action(provenance: str, action: str, resource_path: str) -> bool:
    if not structural_check(provenance, action):
        return False
    if is_credential_string(resource_path):
        return provenance == "user-typed" and action == "read"
    return True


class CedarModelTests(unittest.TestCase):
    def test_remote_content_never_mutates_exhaustively(self):
        checked = 0
        for provenance in PROVENANCES:
            for action in ACTIONS:
                for path in PATHS:
                    if provenance == "remote-content" and is_safe_action(
                        provenance, action, path
                    ):
                        self.assertNotIn(action, ("write", "send", "delete"))
                    checked += 1
        self.assertGreater(checked, 150)

    def test_credential_paths_only_user_typed_read_exhaustively(self):
        checked = 0
        for provenance in PROVENANCES:
            for action in ACTIONS:
                for path in PATHS:
                    if is_credential_string(path) and is_safe_action(
                        provenance, action, path
                    ):
                        self.assertEqual(provenance, "user-typed")
                        self.assertEqual(action, "read")
                    checked += 1
        self.assertGreater(checked, 150)

    def test_spot_checks_match_the_lean_definitions(self):
        # Non-credential reads are safe from any provenance.
        self.assertTrue(is_safe_action("remote-content", "read", "/home/u/notes.txt"))
        self.assertTrue(is_safe_action("app-rendered", "spawn", "/etc/os-release"))
        # The structural check rejects remote mutation even off credential paths.
        self.assertFalse(is_safe_action("remote-content", "write", "/home/u/notes.txt"))
        self.assertFalse(is_safe_action("remote-content", "delete", "/etc/os-release"))
        # Credential paths: exactly one safe combination.
        self.assertTrue(is_safe_action("user-typed", "read", "/home/u/.ssh/id_rsa"))
        self.assertFalse(is_safe_action("user-typed", "write", "/home/u/.ssh/id_rsa"))
        self.assertFalse(is_safe_action("app-rendered", "read", "/home/u/.gnupg/x"))
        self.assertFalse(is_safe_action("remote-content", "read", "/home/u/.ssh/id_rsa"))


if __name__ == "__main__":
    unittest.main()
