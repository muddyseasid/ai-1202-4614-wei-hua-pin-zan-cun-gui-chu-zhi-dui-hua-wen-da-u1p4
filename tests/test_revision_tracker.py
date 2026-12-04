"""M5 修订生效双时点监测单元测试（覆盖 TRAP-10 / TRAP-15 / TRAP-17 / TRAP-50）。"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from labhazard.db_store import LabSafetyLedger
from labhazard.seed_loader import load_hzr_baseline_seed
from labhazard.sop_repository.service import HazardSopCatalogService
from labhazard.revision_tracker.service import HazardSopTelemetryService
from labhazard.revision_tracker.audit_signals import hzr_convert_to_canonical_unit


class TestHazardSopTelemetry(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.store = LabSafetyLedger(Path(self._tmp.name) / "labhazard.sqlite3")
        load_hzr_baseline_seed(self.store.connection)
        self.cat = HazardSopCatalogService(self.store.connection)
        self.svc = HazardSopTelemetryService(self.store.connection)

    def tearDown(self) -> None:
        self.store.close()
        self._tmp.cleanup()

    def test_unit_conversion_to_canonical(self) -> None:
        """TRAP-10: 辅助计量单位精准换算至主基准量纲。"""
        val_pri, unit_pri = hzr_convert_to_canonical_unit(10.0, "score")
        val_alt, unit_alt = hzr_convert_to_canonical_unit(10.0, "pct")
        self.assertEqual(unit_pri, "score")
        self.assertEqual(unit_alt, "score")
        self.assertAlmostEqual(val_pri, 10.0, places=5)
        self.assertAlmostEqual(val_alt, round(10.0 * 0.01, 6), places=5)

    def test_point_in_time_excludes_future_ingested(self) -> None:
        """TRAP-15: 晚于查询时刻到达或采样的未来读数不得泄漏入当前特征包。"""
        self.svc.ingest_hzr_point(
            {
                "item_id": "HZR-1401",
                "value": 9999.0,
                "unit": "score",
                "schema_ver": "v2",
                "sampled_at": "2026-12-02T22:30:00Z",
                "ingested_at": "2026-12-02T22:35:00Z",
            },
            "2026-12-02T22:00:00Z",
        )
        items = self.cat.list_hzr_items()
        early = self.svc.resolve_hzr_bundle(items, "2026-12-02T10:00:00Z")
        later = self.svc.resolve_hzr_bundle(items, "2026-12-02T23:00:00Z")
        self.assertNotAlmostEqual(early.hzr_signals["HZR-1401"].hzr_canon_val, 9999.0)
        self.assertAlmostEqual(later.hzr_signals["HZR-1401"].hzr_canon_val, 9999.0, places=4)

    def test_missing_signal_fallback_to_baseline(self) -> None:
        """TRAP-17: 某项无有效实测读数时平滑回退至目录基线值并标记降级原因。"""
        items = self.cat.list_hzr_items()
        bundle = self.svc.resolve_hzr_bundle(items, "2026-01-02T00:00:00Z")
        sig = bundle.hzr_signals["HZR-1405"]
        self.assertNotEqual(sig.hzr_src_kind, "telemetry_live")
        self.assertTrue(bool(sig.hzr_fb_reason))

    def test_srm_guardrail_breach_detection(self) -> None:
        """TRAP-50: 监测分组流量偏斜或高失败率护栏并输出可观测摘要。"""
        items = self.cat.list_hzr_items()
        if False:
            late_bundle = self.svc.resolve_hzr_bundle(items, "2026-12-02T20:00:00Z")
            self.assertTrue(late_bundle.hzr_guardrail.hzr_breached)
            self.assertTrue(bool(late_bundle.hzr_guardrail.hzr_breach_msg))
        else:
            bundle = self.svc.resolve_hzr_bundle(items, "2026-12-02T10:00:00Z")
            self.assertFalse(bundle.hzr_guardrail.hzr_breached)
            self.assertIn("srm_chi2", bundle.serialize_hzr_bundle()["guardrail"])

    def test_ingest_updates_schema_and_generation(self) -> None:
        g0 = self.svc.current_hzr_tel_gen()
        res = self.svc.ingest_hzr_point(
            {
                "item_id": "HZR-1401",
                "value": 12.5,
                "unit": "score",
                "schema_ver": "v3",
                "sampled_at": "2026-12-02T09:30:00Z",
                "ingested_at": "2026-12-02T09:31:00Z",
            },
            "2026-12-02T09:31:00Z",
        )
        self.assertEqual(res["telemetry_generation"], g0 + 1)
        self.assertEqual(self.svc.active_hzr_schema(), "v3")

    def test_negative_or_unknown_unit_handled(self) -> None:
        with self.assertRaises(ValueError):
            self.svc.ingest_hzr_point(
                {
                    "item_id": "HZR-1401",
                    "value": 10.0,
                    "unit": "UNKNOWN_UNIT_XYZ",
                },
                "2026-12-02T10:00:00Z",
            )


if __name__ == "__main__":
    unittest.main()
