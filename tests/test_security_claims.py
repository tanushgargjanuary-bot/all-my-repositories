"""Adversarial regression tests for every security claim the project makes.

Principle: a documented guarantee without a test that fails when the guarantee breaks
is not a guarantee. Each class below corresponds to a claim in the documentation, and
each test was written to fail against the pre-fix code.

These tests never touch the network and never execute repository code.
"""

from __future__ import annotations

import json
import os
import tempfile
import threading
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import UTC, datetime, timedelta
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from odp_core.cli import main
from odp_core.github_discovery import GitHubReadOnlyClient
from odp_core.portfolio_workflows import (
    PortfolioWorkflowStore,
    ScopeDenied,
    WorkflowError,
    WorkspaceManager,
    build_context_packet,
    inspect_repository_tree,
)
from odp_core.provider_registry import ProviderRegistry, RegistryError
from odp_core.redaction import REDACTED, contains_secret, redact

SHA = "0123456789abcdef0123456789abcdef01234567"
NOW = datetime(2026, 11, 11, 12, 0, tzinfo=UTC)


def blob(path, sha="b0", size=10, mode="100644"):
    return {"path": path, "type": "blob", "mode": mode, "sha": sha, "size": size}


def run_cli(argv):
    out, err = StringIO(), StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = main(argv)
    return code, out.getvalue(), err.getvalue()


class ImmutableRevisionClaimTests(unittest.TestCase):
    """CLAIM: a snapshot is pinned to one immutable commit SHA."""

    def test_only_a_full_lowercase_commit_sha_is_accepted(self):
        accepted = [SHA]
        rejected = [
            "main",
            "HEAD",
            "refs/heads/main",
            "v1.2.3",
            "abc123",
            SHA.upper(),
            SHA[:39],
            SHA + "0",
            " " + SHA,
            SHA + " ",
            "g" * 40,
            "",
            None,
            12345,
            b"x" * 40,
            [SHA],
        ]
        for value in accepted:
            self.assertTrue(GitHubReadOnlyClient.is_commit_sha(value), value)
        for value in rejected:
            self.assertFalse(GitHubReadOnlyClient.is_commit_sha(value), repr(value))

    def test_inspect_repository_refuses_any_non_sha_revision(self):
        client = GitHubReadOnlyClient("t", transport=lambda *a: (200, {}, b"{}"))
        for revision in ("main", "HEAD", "v1.0.0", "abc123", SHA[:7]):
            with self.subTest(revision=revision), self.assertRaises(ValueError):
                client.inspect_repository("o/r", revision)

    def test_snapshot_revision_equals_requested_revision(self):
        snapshot = inspect_repository_tree([blob("README.md")], lambda _: "x", revision=SHA)
        self.assertEqual(snapshot["source_revision"], SHA)


class AuditChainClaimTests(unittest.TestCase):
    """CLAIM: the audit chain detects tampering and stays valid under concurrency."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = PortfolioWorkflowStore(Path(self.tmp.name) / "w.sqlite3")

    def tearDown(self):
        self.tmp.cleanup()

    def grant(self, agent="a", resource="r"):
        return self.store.grant_access(
            agent_id=agent,
            resource_id=resource,
            actions=("read_source",),
            data_classes=("internal",),
            expires_at=NOW + timedelta(hours=1),
            owner_id="owner",
            now=NOW,
        )

    def test_audit_write_outside_transaction_is_refused(self):
        """The fork-inviting pattern is impossible: the invariant is asserted."""
        with self.store._connect() as db, self.assertRaises(WorkflowError):
            self.store._audit(db, {"type": "x"}, NOW)

    def test_concurrent_writers_do_not_fork_the_chain(self):
        errors = []

        def worker(index):
            try:
                for _ in range(20):
                    self.grant(agent=f"a{index}", resource=f"r{index}")
            except Exception as exc:
                errors.append(exc)

        threads = [threading.Thread(target=worker, args=(i,)) for i in range(6)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()

        self.assertEqual(errors, [])
        self.assertTrue(self.store.audit_valid(), "audit chain forked under concurrency")
        with self.store._connect() as db:
            rows = db.execute("SELECT COUNT(*) AS c FROM workflow_audit").fetchone()["c"]
            forks = db.execute(
                "SELECT COUNT(*) AS c FROM (SELECT previous_hash FROM workflow_audit "
                "GROUP BY previous_hash HAVING COUNT(*) > 1)"
            ).fetchone()["c"]
        self.assertEqual(rows, 120)
        self.assertEqual(forks, 0)

    def test_tampering_is_detected(self):
        self.grant()
        self.assertTrue(self.store.audit_valid())
        with self.store._connect() as db:
            db.execute("UPDATE workflow_audit SET event_hash='deadbeef'")
        self.assertFalse(self.store.audit_valid())


class SecretRedactionClaimTests(unittest.TestCase):
    """CLAIM: the hub never persists a secret-shaped value from a target repository."""

    SECRETS = {
        "aws-key-id": "AKIAIOSFODNN7EXAMPLE",
        # A bare high-entropy blob has no reliable secret shape. It is caught when it
        # appears as a value (see env-assignment/yaml-assignment below), which is how
        # credentials actually appear in files. See the documented limitation.
        "aws-secret-as-value": "AWS_SECRET_ACCESS_KEY=wJalrXUtnFEMIK7MDENGbPxRfiCYEXAMPLEKEY",
        "github-pat": "ghp_" + "A1b2C3d4" * 5,
        "github-fine-grained": "github_pat_" + "A1b2C3d4e5" * 3,
        "openai": "sk-" + "A1b2C3d4" * 4,
        "slack": "xoxb-123456789012-abcdefghijkl",
        "google": "AIza" + "A1b2C3d4" * 4 + "A1b",
        "stripe": "sk_live_" + "A1b2C3d4" * 3,
        "jwt": "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.dozjgNryP4J3jVmNHl0w5N_XgL0n3I9PlFUP0THsR8U",
        "url-creds": "postgres://user:p4ssw0rd@db.internal:5432/app",
        "assignment": 'password = "hunter2hunter2"',
        "yaml-assignment": "  DATABASE_PASSWORD: s3cr3t-value-here",
        "quoted-with-spaces": 'client_secret = "two words here"',
        "single-quoted": "api_key: 'more than one word'",
        "gitlab": "glpat-" + "A1b2C3d4e5" * 3,
        "azure-storage": "AccountKey=" + "A1b2C3d4e5" * 6 + "==",
        "npm": "npm_" + "A1b2C3d4e5" * 4,
        "huggingface": "hf_" + "A1b2C3d4e5" * 4,
        "sendgrid": "SG." + "A1b2C3d4e5" * 2 + "." + "A1b2C3d4e5" * 4,
        "twilio": "SK" + "ab12cd34" * 4,
        "private-key-unterminated": (
            "-----BEGIN RSA PRIVATE KEY-----\nMIIEowIBAAKCAQEA\n(truncated before END)"
        ),
    }

    def test_every_secret_shape_is_redacted(self):
        for label, secret in self.SECRETS.items():
            with self.subTest(label=label):
                text = f"prefix\n{secret}\nsuffix"
                with self.assertRaises(AssertionError):
                    # Guard: the raw secret must actually be present before redaction.
                    assert secret not in text, "fixture error"
                redacted, labels = redact(secret)
                self.assertTrue(labels, f"{label} was not detected")
                self.assertIn(REDACTED, redacted)
                self.assertNotIn(secret, redacted)

    def test_benign_configuration_is_not_altered(self):
        benign = [
            "timeout: 30",
            "max_retries = 5",
            "The token budget is 4096 per request.",
            "description: A tool that counts tokens in a string",
            "tokens_per_second: 1000",
            "password_reset_enabled: true",
            "# rotate the password quarterly",
            "name: not-a-real-key",
            "SELECT * FROM users WHERE id = 42",
        ]
        for text in benign:
            with self.subTest(text=text):
                redacted, labels = redact(text)
                self.assertEqual(labels, ())
                self.assertEqual(redacted, text)

    def test_secret_never_reaches_the_snapshot_or_packet(self):
        secret_body = "env:\n  AWS_SECRET_ACCESS_KEY: wJalrXUtnFEMIK7MDENGbPxRfiCYEXAMPLEKEY\n"
        snapshot = inspect_repository_tree(
            [blob(".github/workflows/deploy.yml", size=len(secret_body))],
            lambda _: secret_body,
            revision=SHA,
        )
        packet = build_context_packet(repository="o/r", revision=SHA, snapshot=snapshot)
        payload = json.dumps({"s": snapshot, "p": packet})
        self.assertNotIn("wJalrXUtnFEMIK7MDENGbPxRfiCYEXAMPLEKEY", payload)
        self.assertIn(REDACTED, payload)
        self.assertEqual(snapshot["redacted_files"], [".github/workflows/deploy.yml"])
        self.assertIn("removed before storage", packet["redaction_note"])

    def test_content_hash_still_refers_to_original_bytes(self):
        """Redaction must not break the evidence chain back to the source revision."""
        import hashlib

        body = 'password = "hunter2hunter2"\n'
        snapshot = inspect_repository_tree(
            [blob("config.py", size=len(body))], lambda _: body, revision=SHA
        )
        stored = snapshot["files"]["config.py"]
        self.assertEqual(
            stored["content_hash"],
            hashlib.sha256(body.encode("utf-8")).hexdigest(),
            "hash must cover the original bytes, not the redacted text",
        )
        self.assertNotIn("hunter2hunter2", json.dumps(snapshot))

    def test_bare_high_entropy_blob_is_a_documented_limitation(self):
        """Redaction is a shape filter, not an entropy scanner.

        A naked 40-character blob is indistinguishable from a commit SHA or a content
        hash, so it is deliberately not redacted. This test pins the limitation so it
        cannot silently become an undocumented gap.
        """
        bare = "wJalrXUtnFEMIK7MDENGbPxRfiCYEXAMPLEKEY"
        redacted, labels = redact(bare)
        self.assertEqual(labels, ())
        self.assertEqual(redacted, bare)
        # But the same value assigned to a key IS caught, which is the realistic case.
        self.assertTrue(contains_secret("AWS_SECRET_ACCESS_KEY=" + bare))

    def test_unterminated_private_key_is_redacted_to_the_end_of_the_document(self):
        """A truncated key file must not leak because the END marker was cut off."""
        text = "notes\n-----BEGIN OPENSSH PRIVATE KEY-----\nb3BlbnNzaC1rZXktdjEA\n"
        redacted, labels = redact(text)
        self.assertIn("private-key-unterminated", labels)
        self.assertNotIn("b3BlbnNzaC1rZXktdjEA", redacted)
        self.assertIn("notes", redacted, "content before the header stays readable")

    def test_quoted_assignment_keeps_its_quoting_style(self):
        redacted, labels = redact('password = "two words"')
        self.assertEqual(labels, ("generic-assignment",))
        self.assertEqual(redacted, 'password = "[REDACTED]"')
        redacted, labels = redact("api_key: 'two words'")
        self.assertEqual(redacted, "api_key: '[REDACTED]'")

    def test_workspace_writes_are_durable_before_the_rename(self):
        """The packet index must never reference evidence that a crash left empty."""
        writes = []
        real_fsync = os.fsync

        def tracking_fsync(descriptor):
            writes.append(descriptor)
            return real_fsync(descriptor)

        with tempfile.TemporaryDirectory() as tmp:
            with patch("odp_core.portfolio_workflows.os.fsync", tracking_fsync):
                workspace = WorkspaceManager(Path(tmp) / "ws").materialise(
                    "task-1", "proposal-1", {"packets/a.json": '{"ok": true}'}
                )
            self.assertTrue(writes, "workspace writes must fsync before the rename")
            self.assertEqual((workspace / "packets" / "a.json").read_text(), '{"ok": true}')
            self.assertEqual(sorted(p.name for p in workspace.iterdir()), ["packets"])
            self.assertEqual(sorted(p.name for p in (workspace / "packets").iterdir()), ["a.json"])

    def test_undecodable_selected_file_is_skipped_without_losing_the_repository(self):
        """One binary file in a tree must not discard the whole inspection."""
        readme = "env:\n  TOKEN: placeholder-value\n"

        def read_file(path):
            if path == "values.yaml":
                raise UnicodeDecodeError("utf-8", b"\xff", 0, 1, "invalid start byte")
            return readme

        snapshot = inspect_repository_tree(
            [
                blob("README.md", size=len(readme)),
                blob("values.yaml", size=10),
            ],
            read_file,
            revision=SHA,
        )
        self.assertIn("README.md", snapshot["files"])
        self.assertNotIn("values.yaml", snapshot["files"])
        self.assertTrue(snapshot["content_incomplete"])
        self.assertTrue(
            any("unreadable file" in reason for reason in snapshot["skipped_reasons"]),
            snapshot["skipped_reasons"],
        )

    def test_contains_secret_helper(self):
        self.assertTrue(contains_secret("AKIAIOSFODNN7EXAMPLE"))
        self.assertFalse(contains_secret("nothing sensitive here"))


class ReadOnlyCommandClaimTests(unittest.TestCase):
    """CLAIM: read commands never create or modify a database."""

    READ_COMMANDS = [
        ["repos-list"],
        ["repos-export"],
        ["repos-show", "owner/repo"],
        ["context", "owner/repo", "--output", "OUT"],
    ]

    def test_read_commands_refuse_a_missing_database(self):
        with tempfile.TemporaryDirectory() as tmp:
            for argv in self.READ_COMMANDS:
                with self.subTest(argv=argv[0]):
                    missing = Path(tmp) / f"{argv[0]}.sqlite3"
                    args = [argv[0], *argv[1:], "--db", str(missing)]
                    args = [a.replace("OUT", str(Path(tmp) / "out.md")) for a in args]
                    code, _, err = run_cli(args)
                    self.assertEqual(code, 2)
                    self.assertIn("does not exist", err)
                    self.assertFalse(missing.exists(), f"{argv[0]} created a database")

    def test_read_only_registry_refuses_writes(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "r.sqlite3"
            ProviderRegistry(path)
            read_only = ProviderRegistry(path, create=False)
            with self.assertRaises(RegistryError):
                read_only.record_batch_atomic(())
            self.assertTrue(path.exists())


class StoreIdentityClaimTests(unittest.TestCase):
    """CLAIM: pointing one store at another store's file fails immediately."""

    def test_cross_store_opening_is_rejected_both_ways(self):
        with tempfile.TemporaryDirectory() as tmp:
            registry_path = Path(tmp) / "registry.sqlite3"
            workflow_path = Path(tmp) / "workflow.sqlite3"
            ProviderRegistry(registry_path)
            PortfolioWorkflowStore(workflow_path)

            with self.assertRaises(WorkflowError):
                PortfolioWorkflowStore(registry_path)
            with self.assertRaises(RegistryError):
                ProviderRegistry(workflow_path)

    def test_same_file_for_both_flags_is_a_usage_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            same = Path(tmp) / "both.sqlite3"
            with patch.dict(os.environ, {"ODP_GITHUB_TOKEN": "t"}):
                code, _, err = run_cli(
                    ["discover-github", "--db", str(same), "--workflow-db", str(same)]
                )
            self.assertEqual(code, 2)
            self.assertIn("must be different files", err)
            self.assertFalse(same.exists())

    def test_unrelated_sqlite_file_is_rejected(self):
        import sqlite3

        with tempfile.TemporaryDirectory() as tmp:
            other = Path(tmp) / "unrelated.sqlite3"
            conn = sqlite3.connect(other)
            conn.execute("CREATE TABLE something(x INTEGER)")
            conn.commit()
            conn.close()
            with self.assertRaises(RegistryError):
                ProviderRegistry(other)
            with self.assertRaises(WorkflowError):
                PortfolioWorkflowStore(other)


class ScopeClaimTests(unittest.TestCase):
    """CLAIM: an agent cannot exceed its grant, and denial is not silent."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = PortfolioWorkflowStore(Path(self.tmp.name) / "w.sqlite3")

    def tearDown(self):
        self.tmp.cleanup()

    def test_grant_is_bounded_by_resource_action_class_and_expiry(self):
        self.store.grant_access(
            agent_id="agent",
            resource_id="res-1",
            actions=("read_source",),
            data_classes=("internal",),
            expires_at=NOW + timedelta(hours=1),
            owner_id="owner",
            now=NOW,
        )
        allowed = {
            "agent_id": "agent",
            "resource_id": "res-1",
            "action": "read_source",
            "data_class": "internal",
            "now": NOW,
        }
        self.assertTrue(self.store.check_access(**allowed))
        for override in (
            {"resource_id": "res-2"},
            {"action": "modify_external"},
            {"data_class": "restricted"},
            {"now": NOW + timedelta(hours=2)},
            {"agent_id": "other"},
        ):
            with self.subTest(override=override):
                self.assertFalse(self.store.check_access(**{**allowed, **override}))

    def test_task_creation_requires_a_grant_for_every_target(self):
        with self.assertRaises(ScopeDenied):
            self.store.create_task(
                owner_id="owner",
                agent_id="agent",
                objective="x",
                targets={"res-1": SHA},
                acceptance_criteria=("done",),
                budget=1,
                deadline=NOW + timedelta(hours=1),
                now=NOW,
            )

    def test_revocation_takes_effect_immediately(self):
        grant_id = self.store.grant_access(
            agent_id="agent",
            resource_id="res-1",
            actions=("read_source",),
            data_classes=("internal",),
            expires_at=NOW + timedelta(hours=1),
            owner_id="owner",
            now=NOW,
        )
        self.assertTrue(
            self.store.check_access(
                agent_id="agent",
                resource_id="res-1",
                action="read_source",
                data_class="internal",
                now=NOW,
            )
        )
        self.store.revoke_access(grant_id, "owner", NOW)
        self.assertFalse(
            self.store.check_access(
                agent_id="agent",
                resource_id="res-1",
                action="read_source",
                data_class="internal",
                now=NOW,
            )
        )


class WorkspaceEscapeClaimTests(unittest.TestCase):
    """CLAIM: a proposal path cannot escape its workspace."""

    def test_unsafe_paths_are_rejected(self):
        from odp_core.portfolio_workflows import WorkspaceManager

        with tempfile.TemporaryDirectory() as tmp:
            manager = WorkspaceManager(Path(tmp) / "ws")
            for path in (
                "../escape.py",
                "/etc/passwd",
                "a/../../b.py",
                "a\\b.py",
                "a/x\x00.py",
                "",
            ):
                with (
                    self.subTest(path=path),
                    self.assertRaises((ValueError, WorkflowError)),
                ):
                    manager.materialise("t1", "p1", {path: "x"})

    def test_valid_path_is_written_inside_the_root(self):
        from odp_core.portfolio_workflows import WorkspaceManager

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "ws"
            workspace = WorkspaceManager(root).materialise("t1", "p1", {"a/b.py": "x = 1\n"})
            self.assertTrue(workspace.resolve().is_relative_to(root.resolve()))
            self.assertEqual((workspace / "a" / "b.py").read_text(), "x = 1\n")


class InspectionBudgetClaimTests(unittest.TestCase):
    """CLAIM: inspection is bounded and refuses to persist partial evidence."""

    def test_truncated_tree_is_refused(self):
        payload = json.dumps({"tree": [], "truncated": True}).encode()
        client = GitHubReadOnlyClient("t", transport=lambda *a: (200, {}, payload), max_pages=1)
        with self.assertRaises(Exception) as caught:
            client.inspect_repository("o/r", SHA)
        self.assertIn("truncated", str(caught.exception).lower())

    def test_entry_limit_is_enforced(self):
        snapshot = inspect_repository_tree(
            [blob(f"f{i}.txt") for i in range(3)], lambda _: "x", revision=SHA
        )
        self.assertEqual(snapshot["tree_entry_count"], 3)
        with self.assertRaises(WorkflowError):
            inspect_repository_tree(
                [blob(f"f{i}.txt") for i in range(10)],
                lambda _: "x",
                revision=SHA,
                max_entries=5,
            )

    def test_symlink_and_submodule_entries_are_excluded(self):
        tree = [
            blob("README.md", sha="a"),
            blob("link", sha="b", mode="120000"),
            blob("sub", sha="c", mode="160000"),
            {"path": "../escape", "type": "blob", "mode": "100644", "size": 1, "sha": "d"},
        ]
        read = []
        snapshot = inspect_repository_tree(tree, lambda p: read.append(p) or "x", revision=SHA)
        self.assertEqual(read, ["README.md"])
        self.assertEqual(snapshot["files"].keys(), {"README.md"})
        self.assertGreaterEqual(snapshot["skipped_count"], 3)

    def test_oversized_file_is_skipped_and_marks_incompleteness(self):
        snapshot = inspect_repository_tree(
            [blob("README.md", size=5000)],
            lambda _: "x" * 5000,
            revision=SHA,
            max_file_bytes=100,
        )
        self.assertEqual(snapshot["files"], {})
        self.assertTrue(snapshot["content_incomplete"])
        self.assertTrue(any("budget" in reason for reason in snapshot["skipped_reasons"]))


if __name__ == "__main__":
    unittest.main()
