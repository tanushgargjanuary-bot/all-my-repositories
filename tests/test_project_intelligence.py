import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path

from odp_core.project_intelligence import (
    ClaimStatus,
    KnowledgeKind,
    ProjectIntelligenceStore,
    RelationshipKind,
    build_project_profile,
)

NOW = datetime(2026, 11, 10, 12, tzinfo=UTC)


def resource(**overrides):
    base = {
        "resource_id": "res_123",
        "provider": "github",
        "full_name": "owner/repo",
        "url": "https://github.com/owner/repo",
        "observed_at": NOW.isoformat(),
        "payload_hash": "a" * 64,
        "source_revision": None,
        "description": "A sample",
        "default_branch": "main",
        "archived": False,
        "visibility": "private",
        "classification": "confidential",
    }
    return {**base, **overrides}


class ProfileTests(unittest.TestCase):
    def test_current_facts_are_observed_and_link_evidence(self):
        p = build_project_profile(resource(), now=NOW)
        c = {x.key: x for x in p.claims}
        self.assertEqual(c["description"].status, ClaimStatus.OBSERVED)
        self.assertEqual(len(c["description"].evidence_ids), 1)
        self.assertEqual(p.freshness, "current")

    def test_missing_facts_remain_unknown(self):
        c = {x.key: x for x in build_project_profile(resource(description=None), now=NOW).claims}
        self.assertEqual(c["description"].status, ClaimStatus.UNKNOWN)
        self.assertEqual(c["project_purpose"].status, ClaimStatus.UNKNOWN)

    def test_stale_evidence_is_outdated(self):
        old = (NOW - timedelta(days=4)).isoformat()
        p = build_project_profile(resource(observed_at=old), now=NOW)
        self.assertEqual(p.freshness, "outdated")
        self.assertEqual(p.claims[0].status, ClaimStatus.OUTDATED)

    def test_future_evidence_is_not_current(self):
        future = (NOW + timedelta(minutes=1)).isoformat()
        self.assertEqual(
            build_project_profile(resource(observed_at=future), now=NOW).freshness, "outdated"
        )

    def test_invalid_freshness_and_naive_time_rejected(self):
        with self.assertRaises(ValueError):
            build_project_profile(resource(), now=NOW, freshness=timedelta(0))
        with self.assertRaises(ValueError):
            build_project_profile(resource(observed_at="2026-11-10T12:00:00"), now=NOW)


class KnowledgeStoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = ProjectIntelligenceStore(Path(self.tmp.name) / "intelligence.db")

    def tearDown(self):
        self.tmp.cleanup()

    def test_rejects_memory_database(self):
        with self.assertRaises(ValueError):
            ProjectIntelligenceStore(":memory:")

    def test_evidence_and_knowledge_provenance(self):
        p = build_project_profile(resource(), now=NOW)
        self.assertEqual(self.store.record_profile_evidence(p), 1)
        eid = p.evidence[0].evidence_id
        kid = self.store.add_knowledge(
            "res_123",
            KnowledgeKind.DECISION,
            "Use modular monolith",
            "Keep modules in one deployable app.",
            created_by="operator",
            evidence_ids=(eid,),
            created_at=NOW,
        )
        row = self.store.list_knowledge("res_123")[0]
        self.assertEqual(row["entry_id"], kid)
        self.assertEqual(row["evidence_ids"], [eid])

    def test_unknown_or_cross_resource_evidence_rejected(self):
        with self.assertRaises(ValueError):
            self.store.add_knowledge(
                "res_123",
                "lesson",
                "Title",
                "Body",
                created_by="operator",
                evidence_ids=("missing",),
            )

    def test_invalid_knowledge_rejected(self):
        with self.assertRaises(ValueError):
            self.store.add_knowledge("res", "guess", "Title", "Body", created_by="operator")
        with self.assertRaises(ValueError):
            self.store.add_knowledge("res", "lesson", "", "Body", created_by="operator")

    def test_typed_relationships_query_from_both_ends(self):
        rid = self.store.add_relationship(
            "res_a", "res_b", RelationshipKind.DEPENDS_ON, created_by="operator"
        )
        self.assertEqual(self.store.list_relationships("res_a")[0]["relationship_id"], rid)
        self.assertEqual(self.store.list_relationships("res_b")[0]["kind"], "depends_on")

    def test_self_and_duplicate_relationship_rejected(self):
        with self.assertRaises(ValueError):
            self.store.add_relationship("res_a", "res_a", "related_to", created_by="operator")
        self.store.add_relationship("res_a", "res_b", "related_to", created_by="operator")
        with self.assertRaises(Exception):
            self.store.add_relationship("res_a", "res_b", "related_to", created_by="operator")


if __name__ == "__main__":
    unittest.main()
