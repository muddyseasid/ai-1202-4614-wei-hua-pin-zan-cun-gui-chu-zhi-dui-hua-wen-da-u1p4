"""M3 岗位密级与有效期校验单元测试（覆盖 TRAP-19 / TRAP-43）。"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from labhazard.db_store import LabSafetyLedger
from labhazard.seed_loader import load_hzr_baseline_seed
from labhazard.sop_repository.service import HazardSopCatalogService
from labhazard.role_permission_gate.service import HazardSopRestrictionService


class TestHazardSopRestriction(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.store = LabSafetyLedger(Path(self._tmp.name) / "labhazard.sqlite3")
        load_hzr_baseline_seed(self.store.connection)
        self.cat = HazardSopCatalogService(self.store.connection)
        self.svc = HazardSopRestrictionService(self.store.connection)

    def tearDown(self) -> None:
        self.store.close()
        self._tmp.cleanup()

    def test_half_open_window_boundary(self) -> None:
        """TRAP-19: 左闭右开有效窗 [start, end) 在起点生效、终点精确释放。"""
        self.svc.set_hzr_restriction(
            {
                "item_id": "HZR-1401",
                "reason": "HZR_WINDOW_TEST",
                "win_start": "2026-12-02T11:00:00Z",
                "win_end": "2026-12-02T12:00:00Z",
                "suspended": True,
            },
            "2026-12-02T11:50:00Z",
        )
        items = self.cat.list_hzr_items()
        vis_start = self.svc.evaluate_hzr_items(items, "2026-12-02T11:00:00Z", 'lab-officer-01')
        vis_end = self.svc.evaluate_hzr_items(items, "2026-12-02T12:00:00Z", 'lab-officer-01')
        self.assertNotIn("HZR-1401", vis_start.hzr_visible_ids)
        self.assertIn("HZR-1401", vis_end.hzr_visible_ids)

    def test_restriction_survives_catalog_restore(self) -> None:
        """TRAP-43: 独立禁售约束不随目录回滚至旧世代而复活已禁售项。"""
        valid_rows = [{'item_id': 'HZR-1406', 'title': '过氧化氢强氧化剂泄漏应急规程 废液中和接收', 'zone': '氧化剂类', 'code': 'SOP-OX-06', 'tags': ['过氧化氢强氧化剂泄漏应急规程', '废液', '中和'], 'base_metric': 0.95, 'base_score': 0.9, 'exposure_pos': 2, 'is_new': True, 'tenant': 'chem_safety', 'roles': ['inspector', 'officer', 'director'], 'passage': '稀释后的过氧化氢冲洗液须导入专用还原中和槽，确认过氧化物试纸阴性后方可转运。', 'window_start': '2026-01-01T00:00:00Z', 'window_end': '2027-06-01T00:00:00Z'}]
        self.cat.stage_hzr_batch("b-r1", valid_rows, "2026-12-02T11:00:00Z")
        self.cat.publish_hzr_batch("b-r1", 1, "2026-12-02T11:05:00Z")
        self.svc.set_hzr_restriction(
            {
                "item_id": "HZR-1401",
                "reason": "HZR_PERSISTENT_HOLD",
                "win_start": "2026-01-01T00:00:00Z",
                "win_end": "2027-01-01T00:00:00Z",
                "suspended": True,
            },
            "2026-12-02T11:06:00Z",
        )
        self.cat.restore_hzr_generation(1, 2, "2026-12-02T11:07:00Z")
        vis = self.svc.evaluate_hzr_items(self.cat.list_hzr_items(), "2026-12-02T11:08:00Z", 'lab-officer-01')
        self.assertNotIn("HZR-1401", vis.hzr_visible_ids)
        self.assertNotIn("HZR-1404", vis.hzr_visible_ids)

    def test_set_restriction_increments_generation(self) -> None:
        g0 = self.svc.current_hzr_rest_gen()
        res = self.svc.set_hzr_restriction(
            {
                "item_id": "HZR-1401",
                "reason": "HZR_TEMP_BLOCK",
                "win_start": "2026-02-01T00:00:00Z",
                "win_end": "2026-12-31T00:00:00Z",
                "suspended": True,
            },
            "2026-12-02T10:00:00Z",
        )
        self.assertEqual(res["restriction_generation"], g0 + 1)

    def test_release_restriction_restores_visibility(self) -> None:
        self.svc.set_hzr_restriction(
            {
                "item_id": "HZR-1404",
                "reason": "HZR_RELEASED",
                "win_start": "2026-01-01T00:00:00Z",
                "win_end": "2027-01-01T00:00:00Z",
                "suspended": False,
            },
            "2026-12-02T10:00:00Z",
        )
        vis = self.svc.evaluate_hzr_items(self.cat.list_hzr_items(), "2026-12-02T10:10:00Z", 'lab-officer-01')
        self.assertIn("HZR-1404", vis.hzr_visible_ids)

    def test_grant_expiry_and_revocation(self) -> None:
        self.svc.upsert_hzr_grant(
            {
                "user_id": "auditor-temp",
                "tenant": "default",
                "role": "reviewer",
                "win_start": "2026-01-01T00:00:00Z",
                "win_end": "2026-12-31T00:00:00Z",
                "revoked": True,
            },
            "2026-12-02T10:00:00Z",
        )
        grant = self.svc.get_hzr_grant("auditor-temp")
        self.assertIsNotNone(grant)
        vis = self.svc.evaluate_hzr_items(self.cat.list_hzr_items(), "2026-12-02T10:05:00Z", "auditor-temp")
        self.assertTrue(vis.hzr_all_masked)
        self.assertEqual(len(vis.hzr_visible_ids), 0)

    def test_invalid_restriction_window_rejected(self) -> None:
        with self.assertRaises(ValueError):
            self.svc.set_hzr_restriction(
                {
                    "item_id": "HZR-1401",
                    "win_start": "2026-12-10T00:00:00Z",
                    "win_end": "2026-12-01T00:00:00Z",
                },
                "2026-12-02T10:00:00Z",
            )


if __name__ == "__main__":
    unittest.main()
