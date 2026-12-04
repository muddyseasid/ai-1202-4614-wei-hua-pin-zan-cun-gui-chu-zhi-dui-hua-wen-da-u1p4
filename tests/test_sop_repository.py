"""M2 应急规程增量与撤回单元测试（覆盖 TRAP-05 / TRAP-23）。"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from labhazard.db_store import LabSafetyLedger
from labhazard.seed_loader import load_hzr_baseline_seed
from labhazard.sop_repository.service import HazardSopCatalogConflictError, HazardSopCatalogService


class TestHazardSopCatalog(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.store = LabSafetyLedger(Path(self._tmp.name) / "labhazard.sqlite3")
        load_hzr_baseline_seed(self.store.connection)
        self.svc = HazardSopCatalogService(self.store.connection)

    def tearDown(self) -> None:
        self.store.close()
        self._tmp.cleanup()

    def test_stage_isolates_dirty_rows(self) -> None:
        """TRAP-05: 暂存批次自动隔离缺编号或非法坏行，同时保留合法行且不改在线目录。"""
        before_ids = {it.sop_id for it in self.svc.list_hzr_items()}
        rows = [{'item_id': 'HZR-1406', 'title': '过氧化氢强氧化剂泄漏应急规程 废液中和接收', 'zone': '氧化剂类', 'code': 'SOP-OX-06', 'tags': ['过氧化氢强氧化剂泄漏应急规程', '废液', '中和'], 'base_metric': 0.95, 'base_score': 0.9, 'exposure_pos': 2, 'is_new': True, 'tenant': 'chem_safety', 'roles': ['inspector', 'officer', 'director'], 'passage': '稀释后的过氧化氢冲洗液须导入专用还原中和槽，确认过氧化物试纸阴性后方可转运。', 'window_start': '2026-01-01T00:00:00Z', 'window_end': '2027-06-01T00:00:00Z'}, {'item_id': 'HZR-BAD', 'title': '', 'zone': '', 'code': '', 'tags': [], 'base_metric': -2.0, 'base_score': 0.2}]
        summary = self.svc.stage_hzr_batch("batch-dirty-01", rows, "2026-12-02T11:00:00Z")
        self.assertEqual(summary.hzr_accepted_n, 1)
        self.assertEqual(len(summary.hzr_rejected_rows), 1)
        after_ids = {it.sop_id for it in self.svc.list_hzr_items()}
        self.assertEqual(before_ids, after_ids)

    def test_optimistic_lock_and_monotonic_restore(self) -> None:
        """TRAP-23: 发布与回滚强制校验预期世代，回滚后目录世代继续单调递增。"""
        valid_rows = [{'item_id': 'HZR-1406', 'title': '过氧化氢强氧化剂泄漏应急规程 废液中和接收', 'zone': '氧化剂类', 'code': 'SOP-OX-06', 'tags': ['过氧化氢强氧化剂泄漏应急规程', '废液', '中和'], 'base_metric': 0.95, 'base_score': 0.9, 'exposure_pos': 2, 'is_new': True, 'tenant': 'chem_safety', 'roles': ['inspector', 'officer', 'director'], 'passage': '稀释后的过氧化氢冲洗液须导入专用还原中和槽，确认过氧化物试纸阴性后方可转运。', 'window_start': '2026-01-01T00:00:00Z', 'window_end': '2027-06-01T00:00:00Z'}]
        self.svc.stage_hzr_batch("batch-v2", valid_rows, "2026-12-02T11:00:00Z")
        with self.assertRaises(HazardSopCatalogConflictError):
            self.svc.publish_hzr_batch("batch-v2", expected_gen := 99, "2026-12-02T11:01:00Z")
        pub = self.svc.publish_hzr_batch("batch-v2", 1, "2026-12-02T11:02:00Z")
        self.assertEqual(pub.hzr_generation, 2)
        with self.assertRaises(HazardSopCatalogConflictError):
            self.svc.restore_hzr_generation(1, 1, "2026-12-02T11:03:00Z")
        rest = self.svc.restore_hzr_generation(1, 2, "2026-12-02T11:04:00Z")
        self.assertEqual(rest.hzr_generation, 3)
        self.assertEqual(self.svc.current_hzr_cat_gen(), 3)

    def test_publish_updates_active_catalog_and_snapshot(self) -> None:
        valid_rows = [{'item_id': 'HZR-1406', 'title': '过氧化氢强氧化剂泄漏应急规程 废液中和接收', 'zone': '氧化剂类', 'code': 'SOP-OX-06', 'tags': ['过氧化氢强氧化剂泄漏应急规程', '废液', '中和'], 'base_metric': 0.95, 'base_score': 0.9, 'exposure_pos': 2, 'is_new': True, 'tenant': 'chem_safety', 'roles': ['inspector', 'officer', 'director'], 'passage': '稀释后的过氧化氢冲洗液须导入专用还原中和槽，确认过氧化物试纸阴性后方可转运。', 'window_start': '2026-01-01T00:00:00Z', 'window_end': '2027-06-01T00:00:00Z'}]
        new_id = valid_rows[0]["item_id"]
        self.svc.stage_hzr_batch("batch-live", valid_rows, "2026-12-02T11:00:00Z")
        ed = self.svc.publish_hzr_batch("batch-live", 1, "2026-12-02T11:05:00Z")
        self.assertEqual(ed.hzr_generation, 2)
        ids = {it.sop_id for it in self.svc.list_hzr_items()}
        self.assertIn(new_id, ids)

    def test_publish_empty_batch_rejected(self) -> None:
        with self.assertRaises(ValueError):
            self.svc.publish_hzr_batch("non-existent-batch", 1, "2026-12-02T11:05:00Z")

    def test_restore_missing_generation_rejected(self) -> None:
        with self.assertRaises(ValueError):
            self.svc.restore_hzr_generation(999, 1, "2026-12-02T11:05:00Z")

    def test_stage_empty_batch_id_rejected(self) -> None:
        with self.assertRaises(ValueError):
            self.svc.stage_hzr_batch("   ", [], "2026-12-02T11:05:00Z")


if __name__ == "__main__":
    unittest.main()
