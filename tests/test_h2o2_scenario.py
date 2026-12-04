"""任务场景验收测试：双氧水泄漏规程检索、可信排序、熔断指引与回执分级失效。

覆盖用户提出的六条业务约束：
1. 暂存柜问答接口可检索双氧水泄漏规程并签发可核验回执；
2. 旧版复核置信度骤降时仍给出有依据的指引，召回条文按可信度区分；
3. 未生效修订稿与晚于查询时刻到达的复核读数不影响当次检索；
4. 复核置信度与读数衰减参与引用排序；
5. 熔断时明确说明哪些条文仍可采信；
6. 高危引文撤回/失去复核支持仅使相关回执失效，未受影响回执照常通过核验。
"""

from __future__ import annotations

import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Dict, Tuple

from labhazard.db_store import LabSafetyLedger
from labhazard.seed_loader import load_hzr_baseline_seed
from labhazard.pipeline import HazardQaPipeline
from labhazard.http_app import create_hzr_http_server
from labhazard.revision_tracker.audit_signals import (
    hzr_compute_srm_guardrail,
    hzr_confidence_support,
    hzr_time_decay,
)
from labhazard.revision_tracker.contracts import HazardSopTelemetryPoint


class TestH2O2LeakScenario(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "labhazard_scenario.sqlite3"
        self.store = LabSafetyLedger(self.db_path)
        load_hzr_baseline_seed(self.store.connection)
        self.pipe = HazardQaPipeline(self.store)
        self.server = create_hzr_http_server("127.0.0.1", 0, self.pipe)
        self.port = int(self.server.server_address[1])
        self._thread = threading.Thread(
            target=self.server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True
        )
        self._thread.start()

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self._thread.join(timeout=2.0)
        self.store.close()
        self._tmp.cleanup()

    def _http(self, method: str, path: str, body: Dict[str, Any] | None = None) -> Tuple[int, Dict[str, Any]]:
        url = f"http://127.0.0.1:{self.port}{path}"
        data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
        headers = {"Content-Type": "application/json"} if data is not None else {}
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=5.0) as resp:
                return int(resp.status), json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as err:
            return int(err.code), json.loads(err.read().decode("utf-8"))

    def _guidance(self, at: str = "2026-12-02T10:00:00Z", user_id: str = "lab-officer-01") -> Dict[str, Any]:
        st, body = self._http(
            "POST",
            "/api/v1/guidance",
            {
                "text": "双氧水漏液处理 围堰",
                "at": at,
                "zone": "氧化剂类",
                "user_id": user_id,
                "history": ["氧化剂暂存柜怎么防漏"],
            },
        )
        self.assertEqual(st, 200)
        return body

    # 1. 主查询可检索双氧水泄漏规程，撤回旧版不可见，回执可核验。
    def test_h2o2_query_returns_grounded_citations_and_receipt(self) -> None:
        qr = self._guidance()
        returned = {c["sop_id"] for c in qr["sop_citations"]}
        # 命中现行双氧水/过氧化氢规程条文。
        self.assertTrue(returned & {"HZR-1401", "HZR-1402"})
        # 已撤回的高危旧版 HZR-1404 不得出现在答复中。
        self.assertNotIn("HZR-1404", returned)
        blocked = {b["sop_id"]: b["reason_code"] for b in qr["visibility"]["blocked"]}
        self.assertEqual(blocked.get("HZR-1404"), "SOP_WITHDRAWN_HAZARDOUS")
        rid = qr["receipt"]["receipt_id"]
        self.assertTrue(rid.startswith("QAR-"))
        st_v, chk = self._http("GET", f"/api/v1/receipts/{rid}")
        self.assertEqual(st_v, 200)
        self.assertTrue(chk["valid"])

    # 2 & 4. 复核置信度骤降拉低可信支撑与排序，但条文仍随答复返回并标记存疑。
    def test_confidence_plunge_marks_doubtful_but_keeps_guidance(self) -> None:
        before = self._guidance()
        top_before = before["sop_citations"][0]["sop_id"]
        # 对 HZR-1401 注入一条在查询时刻前已到达的低复核读数（置信度骤降）。
        self._http(
            "POST",
            "/api/v1/telemetry",
            {
                "item_id": "HZR-1401",
                "value": 0.10,
                "unit": "score",
                "schema_ver": "v2",
                "sampled_at": "2026-12-02T09:30:00Z",
                "ingested_at": "2026-12-02T09:31:00Z",
                "at": "2026-12-02T09:31:00Z",
            },
        )
        after = self._guidance()
        ids = [c["sop_id"] for c in after["sop_citations"]]
        entry_1401 = next(c for c in after["sop_citations"] if c["sop_id"] == "HZR-1401")
        # 骤降条文被显式标记为存疑且不可单独采信。
        self.assertTrue(entry_1401["trust"]["doubtful"])
        self.assertFalse(entry_1401["trust"]["admissible"])
        self.assertEqual(entry_1401["decision_reason"], "HZR_DOUBTFUL_REVIEW_SUPPORT")
        self.assertIn("HZR-1401", after["doubtful_citation_ids"])
        # 存疑条文在排序中下沉：若其原本居首，则骤降后不再居首。
        if top_before == "HZR-1401" and len(ids) > 1:
            self.assertNotEqual(ids[0], "HZR-1401")
        # 现场仍拿到有依据的指引，答复非空且包含可信条文。
        self.assertTrue(bool(after["grounded_answer"]))
        self.assertTrue(after["admissible_citation_ids"])

    # 3a. 晚于查询时刻才到达的复核读数不影响当次检索（点时刻隔离）。
    def test_late_arriving_reading_does_not_leak_into_past_query(self) -> None:
        early = self._guidance(at="2026-12-02T10:00:00Z")
        early_1401 = next(c for c in early["sop_citations"] if c["sop_id"] == "HZR-1401")
        early_val = early_1401["signal"]["value"]
        # 注入采样/到达均晚于 10:00 的极端读数。
        self._http(
            "POST",
            "/api/v1/telemetry",
            {
                "item_id": "HZR-1401",
                "value": 0.05,
                "unit": "score",
                "schema_ver": "v2",
                "sampled_at": "2026-12-02T15:00:00Z",
                "ingested_at": "2026-12-02T15:05:00Z",
                "at": "2026-12-02T15:05:00Z",
            },
        )
        past = self._guidance(at="2026-12-02T10:00:00Z")
        past_1401 = next(c for c in past["sop_citations"] if c["sop_id"] == "HZR-1401")
        self.assertEqual(past_1401["signal"]["value"], early_val)
        # 更晚时刻的查询才会看到该读数。
        later = self._guidance(at="2026-12-02T16:00:00Z")
        later_1401 = next(c for c in later["sop_citations"] if c["sop_id"] == "HZR-1401")
        self.assertAlmostEqual(later_1401["signal"]["value"], 0.05, places=4)

    # 3b. 未生效（未来生效窗）修订稿不进入在线检索。
    def test_future_effective_revision_not_served_before_window(self) -> None:
        future_rows = [
            {
                "item_id": "HZR-1499",
                "title": "过氧化氢强氧化剂泄漏应急规程 未来修订版",
                "zone": "氧化剂类",
                "code": "SOP-OX-99",
                "tags": ["过氧化氢强氧化剂泄漏应急规程", "未来修订"],
                "base_metric": 0.99,
                "base_score": 0.99,
                "exposure_pos": 1,
                "is_new": True,
                "tenant": "chem_safety",
                "roles": ["inspector", "officer", "director"],
                "passage": "该修订稿尚未生效，禁止提前下发现场。",
                "window_start": "2027-03-01T00:00:00Z",
                "window_end": "2028-03-01T00:00:00Z",
            }
        ]
        stg, staged = self._http(
            "POST",
            "/api/v1/catalog/stage",
            {"batch_id": "future-rev", "rows": future_rows, "at": "2026-12-02T11:00:00Z"},
        )
        self.assertEqual(stg, 200)
        self.assertEqual(staged["accepted_count"], 1)
        pub, edition = self._http(
            "POST",
            "/api/v1/catalog/publish",
            {"batch_id": "future-rev", "expected_generation": 1, "at": "2026-12-02T11:01:00Z"},
        )
        self.assertEqual(pub, 200)
        qr = self._guidance()
        self.assertNotIn("HZR-1499", {c["sop_id"] for c in qr["sop_citations"]})
        blocked = {b["sop_id"]: b["reason_code"] for b in qr["visibility"]["blocked"]}
        self.assertEqual(blocked.get("HZR-1499"), "HZR_OUTSIDE_EFFECTIVE_WINDOW")

    # 4. 读数时间衰减越久支撑越弱（纯函数边界）。
    def test_decay_and_support_monotonic_with_age(self) -> None:
        fresh = hzr_time_decay("2026-12-02T09:00:00Z", "2026-12-02T10:00:00Z")
        stale = hzr_time_decay("2026-12-01T10:00:00Z", "2026-12-02T10:00:00Z")
        self.assertGreater(fresh, stale)
        sup_fresh, band_fresh, doubt_fresh = hzr_confidence_support(0.95, fresh, "telemetry_live")
        sup_stale, band_stale, doubt_stale = hzr_confidence_support(0.95, stale, "telemetry_live")
        self.assertGreater(sup_fresh, sup_stale)
        self.assertFalse(doubt_fresh)
        # 衰减足够深时跌入存疑档。
        self.assertTrue(doubt_stale or band_stale == "HZR_TRUST_OBSERVABLE")
        # 低复核置信度直接判存疑。
        _sup, _band, doubt_low = hzr_confidence_support(0.20, 1.0, "telemetry_live")
        self.assertTrue(doubt_low)

    # 5. 手动熔断后仍返回条文，并显式列出可采信与存疑清单。
    def test_breaker_reports_which_citations_remain_admissible(self) -> None:
        # 先制造一条存疑条文。
        self._http(
            "POST",
            "/api/v1/telemetry",
            {
                "item_id": "HZR-1401",
                "value": 0.12,
                "unit": "score",
                "schema_ver": "v2",
                "sampled_at": "2026-12-02T09:40:00Z",
                "ingested_at": "2026-12-02T09:41:00Z",
                "at": "2026-12-02T09:41:00Z",
            },
        )
        st_t, trip = self._http(
            "POST",
            "/api/v1/breaker/trip",
            {"reason": "HZR_SRM_GUARDRAIL_TRIP", "at": "2026-12-02T09:50:00Z"},
        )
        self.assertEqual(st_t, 200)
        qr = self._guidance()
        self.assertTrue(qr["breaker_tripped"])
        self.assertIn("HZR_SRM_GUARDRAIL_TRIP", qr["breaker_reason"])
        self.assertTrue(qr["sop_citations"], "熔断不应静默清空召回条文")
        self.assertTrue(qr["admissible_citation_ids"])
        self.assertIn("HZR-1401", qr["doubtful_citation_ids"])
        self.assertNotIn("HZR-1401", qr["admissible_citation_ids"])
        self.assertIn("可采信", qr["grounded_answer"])
        self.assertEqual(qr["outcome_code"], "HZR_BREAKER_TRIPPED_PARTIAL_GUIDANCE")

    # 5b. 护栏从读数流中自动检出 SRM/失败率熔断。
    def test_srm_guardrail_auto_breach_from_telemetry(self) -> None:
        readings = [
            HazardSopTelemetryPoint("A", 0.9, "score", "v2", "2026-12-02T08:00:00Z", "2026-12-02T08:01:00Z", "control", 40, 1),
            HazardSopTelemetryPoint("B", 0.9, "score", "v2", "2026-12-02T08:00:00Z", "2026-12-02T08:01:00Z", "treatment", 40, 20),
        ]
        guard = hzr_compute_srm_guardrail(readings, "2026-12-02T10:00:00Z")
        self.assertTrue(guard.hzr_breached)
        self.assertTrue(guard.hzr_breach_msg)
        # 未来读数不计入当次护栏。
        future = [
            HazardSopTelemetryPoint("A", 0.9, "score", "v2", "2026-12-02T11:00:00Z", "2026-12-02T11:05:00Z", "control", 40, 0),
        ]
        guard_future = hzr_compute_srm_guardrail(future, "2026-12-02T10:00:00Z")
        self.assertFalse(guard_future.hzr_breached)

    # 6a. 高危引文撤回仅使引用它的回执失效；未引用它的回执照常有效。
    def test_receipt_invalidated_only_for_withdrawn_citation(self) -> None:
        qr_a = self._guidance()
        # 第二张回执引用不含 HZR-1401 的查询（醚类条文，officer 可见 HZR-1405）。
        st_b, qr_b = self._http(
            "POST",
            "/api/v1/guidance",
            {
                "text": "乙醚挥发处置 通风 防爆",
                "at": "2026-12-02T10:00:00Z",
                "zone": "易燃液体",
                "user_id": "lab-officer-01",
            },
        )
        self.assertEqual(st_b, 200)
        rid_a = qr_a["receipt"]["receipt_id"]
        rid_b = qr_b["receipt"]["receipt_id"]
        self.assertIn("HZR-1401", qr_a["receipt"]["item_ids"])
        # 撤回 HZR-1401（高危引文撤回）。
        st_r, _ = self._http(
            "POST",
            "/api/v1/restrictions",
            {
                "item_id": "HZR-1401",
                "reason": "SOP_WITHDRAWN_HAZARDOUS",
                "win_start": "2026-01-01T00:00:00Z",
                "win_end": "2027-01-01T00:00:00Z",
                "suspended": True,
                "at": "2026-12-02T12:00:00Z",
            },
        )
        self.assertEqual(st_r, 200)
        st_va, chk_a = self._http("GET", f"/api/v1/receipts/{rid_a}")
        self.assertEqual(st_va, 409)
        self.assertFalse(chk_a["valid"])
        self.assertIn("HZR-1401", chk_a["affected_citation_ids"])
        self.assertTrue(chk_a["citation_reasons"].get("HZR-1401"))
        # 未引用被撤回条文的回执仍通过核验。
        st_vb, chk_b = self._http("GET", f"/api/v1/receipts/{rid_b}")
        self.assertEqual(st_vb, 200)
        self.assertTrue(chk_b["valid"])
        self.assertEqual(chk_b["affected_citation_ids"], [])
        # 失效回执的反馈提交被 409 拦截，有效回执反馈被接受。
        st_fa, _ = self._http("POST", f"/api/v1/receipts/{rid_a}/feedback", {"note": "x", "at": "2026-12-02T12:10:00Z"})
        self.assertEqual(st_fa, 409)
        st_fb, fb = self._http("POST", f"/api/v1/receipts/{rid_b}/feedback", {"note": "ok", "at": "2026-12-02T12:11:00Z"})
        self.assertEqual(st_fb, 200)
        self.assertTrue(fb["accepted"])

    # 6b. 遥测漂移若未动摇任一引文复核支持，回执仍然有效；失去支持才失效。
    def test_telemetry_drift_keeps_receipt_when_support_intact(self) -> None:
        qr = self._guidance()
        rid = qr["receipt"]["receipt_id"]
        cited = set(qr["receipt"]["item_ids"])
        # 向一条未被本次回执引用的条文写入读数，仅推进 telemetry 世代。
        other_id = next(i for i in ("HZR-1405", "HZR-1403", "HZR-1402", "HZR-1401") if i not in cited)
        st_t, _ = self._http(
            "POST",
            "/api/v1/telemetry",
            {
                "item_id": other_id,
                "value": 0.8,
                "unit": "score",
                "schema_ver": "v2",
                "sampled_at": "2026-12-02T09:55:00Z",
                "ingested_at": "2026-12-02T09:56:00Z",
                "at": "2026-12-02T09:56:00Z",
            },
        )
        self.assertEqual(st_t, 200)
        st_v, chk = self._http("GET", f"/api/v1/receipts/{rid}")
        self.assertEqual(st_v, 200)
        self.assertTrue(chk["valid"])
        self.assertEqual(chk["reason_code"], "HZR_RECEIPT_VALID_CITATIONS_INTACT")

        # 再对回执内某条文注入低复核读数，使其失去复核支持，回执随即失效。
        target = qr["receipt"]["item_ids"][0]
        self._http(
            "POST",
            "/api/v1/telemetry",
            {
                "item_id": target,
                "value": 0.08,
                "unit": "score",
                "schema_ver": "v2",
                "sampled_at": "2026-12-02T09:58:00Z",
                "ingested_at": "2026-12-02T09:59:00Z",
                "at": "2026-12-02T09:59:00Z",
            },
        )
        st_v2, chk2 = self._http("GET", f"/api/v1/receipts/{rid}")
        self.assertEqual(st_v2, 409)
        self.assertFalse(chk2["valid"])
        self.assertIn(target, chk2["affected_citation_ids"])
        self.assertEqual(chk2["citation_reasons"].get(target), "HZR_CITATION_REVIEW_SUPPORT_LOST")


if __name__ == "__main__":
    unittest.main()
