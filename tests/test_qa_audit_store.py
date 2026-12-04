"""M7 问答会话版本失效校验单元测试（覆盖 TRAP-26 / TRAP-35 / TRAP-53）。"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from labhazard.db_store import LabSafetyLedger
from labhazard.seed_loader import load_hzr_baseline_seed
from labhazard.hazard_dialog.service import HazardSopLexiconService
from labhazard.sop_repository.service import HazardSopCatalogService
from labhazard.role_permission_gate.service import HazardSopRestrictionService
from labhazard.chunk_recall.service import HazardSopRecallService
from labhazard.revision_tracker.service import HazardSopTelemetryService
from labhazard.citation_composer.service import HazardSopRankerService
from labhazard.qa_audit_store.service import HazardSopAuditService, HazardSopStaleReceiptError


class TestHazardSopAudit(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "labhazard.sqlite3"
        self.store = LabSafetyLedger(self.db_path)
        load_hzr_baseline_seed(self.store.connection)
        self.lex = HazardSopLexiconService(self.store.connection)
        self.cat = HazardSopCatalogService(self.store.connection)
        self.rest = HazardSopRestrictionService(self.store.connection)
        self.recall = HazardSopRecallService()
        self.tel = HazardSopTelemetryService(self.store.connection)
        self.ranker = HazardSopRankerService(self.store.connection)
        self.svc = HazardSopAuditService(self.store.connection)

    def tearDown(self) -> None:
        self.store.close()
        self._tmp.cleanup()

    def _issue_sample(self, export_path: Path | None = None):
        items = self.cat.list_hzr_items()
        parsed = self.lex.parse_hzr_request("双氧水漏液处理 围堰", "2026-12-02T10:00:00Z")
        vis = self.rest.evaluate_hzr_items(items, "2026-12-02T10:00:00Z", "lab-officer-01")
        rec = self.recall.retrieve_hzr_candidates(parsed, items, vis, "氧化剂类")
        bundle = self.tel.resolve_hzr_bundle(items, "2026-12-02T10:00:00Z")
        plan = self.ranker.rank_hzr_candidates(rec, items, bundle, 5, "subj-audit", "layer_a", "2026-12-02T10:00:00Z")
        return self.svc.issue_hzr_receipt(
            parsed, vis, plan, self.cat.current_hzr_cat_gen(), bundle.hzr_tel_gen, "2026-12-02T10:00:00Z", export_path
        )

    def test_atomic_receipt_export_and_reload(self) -> None:
        """TRAP-26: 原子 JSON 导出回执且重建数据库连接后可完整回读。"""
        out_file = Path(self._tmp.name) / "receipt_export.json"
        slip = self._issue_sample(export_path=out_file)
        self.assertTrue(out_file.is_file())
        exported = json.loads(out_file.read_text(encoding="utf-8"))
        self.assertEqual(exported["receipt_id"], slip.hzr_receipt_id)
        reopened = LabSafetyLedger(self.db_path)
        try:
            reloaded = HazardSopAuditService(reopened.connection).load_hzr_receipt(slip.hzr_receipt_id)
            self.assertIsNotNone(reloaded)
            self.assertEqual(reloaded.hzr_edition_digest, slip.hzr_edition_digest)
        finally:
            reopened.close()

    def test_stale_receipt_rejected_after_mutation(self) -> None:
        """TRAP-35: 上游词典变更推进世代后，沿用旧回执提交反馈立即触发陈旧异常。"""
        slip = self._issue_sample()
        self.lex.upsert_hzr_rule(
            {
                "rule_id": "L-MUT-01",
                "source": "变更验证词",
                "canonical": "新版标准词",
                "priority": 12,
                "equiv_group": "grp-mut",
                "eff_start": "2026-01-01T00:00:00Z",
                "eff_end": "2027-01-01T00:00:00Z",
            },
            "2026-12-02T10:30:00Z",
        )
        chk = self.svc.verify_hzr_receipt(slip.hzr_receipt_id)
        self.assertFalse(chk.hzr_valid)
        self.assertIn("lexicon", chk.hzr_mismatched)
        with self.assertRaises(HazardSopStaleReceiptError):
            self.svc.submit_hzr_feedback(slip.hzr_receipt_id, "stale-note", "2026-12-02T10:35:00Z")

    def test_edition_vector_propagation(self) -> None:
        """TRAP-53: 限制项更新推进 restriction 世代并反映在四维版本向量中。"""
        ed0 = self.svc.read_hzr_editions()
        self.rest.set_hzr_restriction(
            {
                "item_id": "HZR-1401",
                "reason": "HZR_PROP_TEST",
                "win_start": "2026-05-01T00:00:00Z",
                "win_end": "2026-12-31T00:00:00Z",
                "suspended": True,
            },
            "2026-12-02T10:20:00Z",
        )
        ed1 = self.svc.read_hzr_editions()
        self.assertEqual(ed1.hzr_res_g, ed0.hzr_res_g + 1)

    def test_feedback_accepted_on_live_receipt(self) -> None:
        slip = self._issue_sample()
        res = self.svc.submit_hzr_feedback(slip.hzr_receipt_id, "confirm_ok", "2026-12-02T10:05:00Z")
        self.assertTrue(res["accepted"])
        self.assertEqual(res["feedback_count"], 1)

    def test_missing_receipt_returns_not_found(self) -> None:
        chk = self.svc.verify_hzr_receipt("QAR-MISSING-000")
        self.assertFalse(chk.hzr_valid)
        self.assertEqual(chk.hzr_block_reason, "HZR_RECEIPT_NOT_FOUND")

    def test_receipt_digest_deterministic(self) -> None:
        s1 = self._issue_sample()
        s2 = self._issue_sample()
        self.assertEqual(s1.hzr_edition_digest, s2.hzr_edition_digest)
        self.assertEqual(s1.hzr_receipt_id, s2.hzr_receipt_id)


if __name__ == "__main__":
    unittest.main()
