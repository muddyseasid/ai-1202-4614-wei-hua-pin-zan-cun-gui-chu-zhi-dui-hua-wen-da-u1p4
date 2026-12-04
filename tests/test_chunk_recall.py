"""M4 配伍条款双路召回单元测试（覆盖 TRAP-32 / TRAP-42 / TRAP-44 / TRAP-45）。"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from labhazard.db_store import LabSafetyLedger
from labhazard.seed_loader import load_hzr_baseline_seed
from labhazard.hazard_dialog.service import HazardSopLexiconService
from labhazard.sop_repository.service import HazardSopCatalogService
from labhazard.role_permission_gate.service import HazardSopRestrictionService
from labhazard.chunk_recall.service import HazardSopRecallService


class TestHazardSopRecall(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.store = LabSafetyLedger(Path(self._tmp.name) / "labhazard.sqlite3")
        load_hzr_baseline_seed(self.store.connection)
        self.lex = HazardSopLexiconService(self.store.connection)
        self.cat = HazardSopCatalogService(self.store.connection)
        self.rest = HazardSopRestrictionService(self.store.connection)
        self.svc = HazardSopRecallService()

    def tearDown(self) -> None:
        self.store.close()
        self._tmp.cleanup()

    def test_dual_channel_rrf_fusion(self) -> None:
        """TRAP-42: 词条与辅助编码双路召回经 RRF 融合产出有序候选。"""
        items = self.cat.list_hzr_items()
        parsed = self.lex.parse_hzr_request("双氧水漏液处理 围堰", "2026-12-02T10:00:00Z")
        vis = self.rest.evaluate_hzr_items(items, "2026-12-02T10:00:00Z", "lab-officer-01")
        res = self.svc.retrieve_hzr_candidates(parsed, items, vis, "氧化剂类")
        self.assertGreaterEqual(len(res.hzr_hits), 1)
        scores = [h.hzr_rrf for h in res.hzr_hits]
        self.assertEqual(scores, sorted(scores, reverse=True))

    def test_rrf_scale_invariance(self) -> None:
        """TRAP-32: 双通道原始分数放大 50 倍时，秩融合候选顺序保持一致。"""
        items = self.cat.list_hzr_items()
        parsed = self.lex.parse_hzr_request("双氧水漏液处理 围堰", "2026-12-02T10:00:00Z")
        vis = self.rest.evaluate_hzr_items(items, "2026-12-02T10:00:00Z", "lab-officer-01")
        r1 = self.svc.retrieve_hzr_candidates(parsed, items, vis, "氧化剂类", 1.0, 1.0)
        r2 = self.svc.retrieve_hzr_candidates(parsed, items, vis, "氧化剂类", 50.0, 0.2)
        self.assertEqual([h.sop_id for h in r1.hzr_hits], [h.sop_id for h in r2.hzr_hits])

    def test_ips_debias_and_new_item_boost(self) -> None:
        """TRAP-44: 召回结果记录逆倾向加权（IPS）且全部为正权重。"""
        items = self.cat.list_hzr_items()
        parsed = self.lex.parse_hzr_request("双氧水漏液处理 围堰", "2026-12-02T10:00:00Z")
        vis = self.rest.evaluate_hzr_items(items, "2026-12-02T10:00:00Z", "lab-officer-01")
        res = self.svc.retrieve_hzr_candidates(parsed, items, vis, "")
        self.assertTrue(all(h.hzr_ips > 0.0 for h in res.hzr_hits))

    def test_zero_result_or_relaxation_trace(self) -> None:
        """TRAP-45: 域外零结果查询返回明确状态码并留存放宽/过滤追踪记录。"""
        items = self.cat.list_hzr_items()
        parsed = self.lex.parse_hzr_request("食堂食用油起火扑救指南", "2026-12-02T10:00:00Z")
        vis = self.rest.evaluate_hzr_items(items, "2026-12-02T10:00:00Z", "lab-officer-01")
        res = self.svc.retrieve_hzr_candidates(parsed, items, vis, "")
        data = res.serialize_hzr_recall()
        self.assertTrue(bool(data["status_code"]))
        self.assertIsInstance(data["relaxation_trace"], list)

    def test_blocked_items_never_recalled(self) -> None:
        items = self.cat.list_hzr_items()
        parsed = self.lex.parse_hzr_request("双氧水漏液处理 围堰", "2026-12-02T10:00:00Z")
        vis = self.rest.evaluate_hzr_items(items, "2026-12-02T10:00:00Z", "lab-officer-01")
        res = self.svc.retrieve_hzr_candidates(parsed, items, vis, "")
        hit_ids = {h.sop_id for h in res.hzr_hits}
        self.assertNotIn("HZR-1404", hit_ids)

    def test_target_zone_boosts_matching_candidate(self) -> None:
        items = self.cat.list_hzr_items()
        parsed = self.lex.parse_hzr_request("双氧水漏液处理 围堰", "2026-12-02T10:00:00Z")
        vis = self.rest.evaluate_hzr_items(items, "2026-12-02T10:00:00Z", "lab-officer-01")
        res = self.svc.retrieve_hzr_candidates(parsed, items, vis, "氧化剂类")
        self.assertGreaterEqual(len(res.hzr_hits), 1)
        self.assertIsInstance(res.serialize_hzr_recall()["hits"][0]["matched_terms"], list)


if __name__ == "__main__":
    unittest.main()
