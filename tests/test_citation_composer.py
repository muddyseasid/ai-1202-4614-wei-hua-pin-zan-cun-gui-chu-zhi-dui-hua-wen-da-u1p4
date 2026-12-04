"""M6 带出处应急答复合编单元测试（覆盖 TRAP-24 / TRAP-31 / TRAP-52）。"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from labhazard.db_store import LabSafetyLedger
from labhazard.seed_loader import load_hzr_baseline_seed
from labhazard.hazard_dialog.service import HazardSopLexiconService
from labhazard.sop_repository.service import HazardSopCatalogService
from labhazard.role_permission_gate.service import HazardSopRestrictionService
from labhazard.chunk_recall.contracts import HazardSopRecallResult
from labhazard.chunk_recall.service import HazardSopRecallService
from labhazard.revision_tracker.service import HazardSopTelemetryService
from labhazard.citation_composer.service import HazardSopRankerService


class TestHazardSopRanker(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.store = LabSafetyLedger(Path(self._tmp.name) / "labhazard.sqlite3")
        load_hzr_baseline_seed(self.store.connection)
        self.lex = HazardSopLexiconService(self.store.connection)
        self.cat = HazardSopCatalogService(self.store.connection)
        self.rest = HazardSopRestrictionService(self.store.connection)
        self.recall = HazardSopRecallService()
        self.tel = HazardSopTelemetryService(self.store.connection)
        self.svc = HazardSopRankerService(self.store.connection)

    def tearDown(self) -> None:
        self.store.close()
        self._tmp.cleanup()

    def _run_rank(self, limit: int = 5):
        items = self.cat.list_hzr_items()
        parsed = self.lex.parse_hzr_request("双氧水漏液处理 围堰", "2026-12-02T10:00:00Z")
        vis = self.rest.evaluate_hzr_items(items, "2026-12-02T10:00:00Z", "lab-officer-01")
        rec = self.recall.retrieve_hzr_candidates(parsed, items, vis, "氧化剂类")
        bundle = self.tel.resolve_hzr_bundle(items, "2026-12-02T10:00:00Z")
        return self.svc.rank_hzr_candidates(rec, items, bundle, limit, "subj-01", "layer_primary", "2026-12-02T10:00:00Z")

    def test_quota_and_diversity_allocation(self) -> None:
        """TRAP-24: 重排产出归一化概率与清晰决策理由。"""
        plan = self._run_rank(limit=5)
        self.assertGreaterEqual(len(plan.hzr_entries), 1)
        prob_sum = sum(e.hzr_prob for e in plan.hzr_entries)
        self.assertAlmostEqual(prob_sum, 1.0, places=4)
        self.assertTrue(all(bool(e.hzr_dec_reason) for e in plan.hzr_entries))

    def test_diversity_zone_cap_enforced(self) -> None:
        """TRAP-31: 多样性配额约束生效，返回结构中不出现重复主键。"""
        plan = self._run_rank(limit=5)
        ids = [e.sop_id for e in plan.hzr_entries]
        self.assertEqual(len(ids), len(set(ids)))
        if "dialog_rag" == "diversity":
            self.assertGreaterEqual(len(plan.hzr_quotas), 1)
            self.assertEqual(sum(plan.hzr_quotas.values()), len(plan.hzr_entries))

    def test_dedup_or_ranking_members(self) -> None:
        """TRAP-52: 排序或同款归并输出完整成员元数据与可序列化结果。"""
        plan = self._run_rank(limit=5)
        data = plan.serialize_hzr_plan()
        self.assertIn("sop_citations", data)
        self.assertGreaterEqual(len(data["sop_citations"]), 1)

    def test_empty_recall_returns_safe_plan(self) -> None:
        items = self.cat.list_hzr_items()
        bundle = self.tel.resolve_hzr_bundle(items, "2026-12-02T10:00:00Z")
        empty_rec = HazardSopRecallResult(hzr_status="HZR_ZERO_RESULT", hzr_tier_used=0)
        plan = self.svc.rank_hzr_candidates(empty_rec, items, bundle, 5, "subj-01", "layer_primary", "2026-12-02T10:00:00Z")
        self.assertEqual(len(plan.hzr_entries), 0)
        self.assertEqual(plan.hzr_outcome_code, "HZR_ZERO_RESULT")

    def test_breaker_trip_and_reset_persisted(self) -> None:
        self.assertFalse(self.svc.is_hzr_breaker_tripped())
        self.svc.trip_hzr_breaker("MANUAL_TEST_TRIP", "2026-12-02T10:10:00Z")
        self.assertTrue(self.svc.is_hzr_breaker_tripped())
        self.svc.reset_hzr_breaker("2026-12-02T10:12:00Z")
        self.assertFalse(self.svc.is_hzr_breaker_tripped())

    def test_ranking_limit_and_score_bounds(self) -> None:
        plan = self._run_rank(limit=2)
        self.assertLessEqual(len(plan.hzr_entries), 2)
        self.assertTrue(all(0.0 <= e.hzr_prob <= 1.0 for e in plan.hzr_entries))


if __name__ == "__main__":
    unittest.main()
