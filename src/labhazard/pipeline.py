"""危化品暂存柜处置对话问答主业务编排管道：串联 7 个独立子包并维护四维版本同步。"""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from labhazard.db_store import LabSafetyLedger
from labhazard.hazard_dialog.service import HazardSopLexiconService
from labhazard.sop_repository.service import HazardSopCatalogConflictError, HazardSopCatalogService
from labhazard.role_permission_gate.service import HazardSopRestrictionService
from labhazard.chunk_recall.service import HazardSopRecallService
from labhazard.revision_tracker.service import HazardSopTelemetryService
from labhazard.citation_composer.service import HazardSopRankerService
from labhazard.qa_audit_store.service import HazardSopAuditService, HazardSopStaleReceiptError


class HazardQaPipeline:
    """负责危化品暂存柜处置对话问答的在线检索、暂存发布、回滚、禁售更新与回执核验。"""

    def __init__(self, store: LabSafetyLedger) -> None:
        self.hzr_store = store
        self.hzr_lock = threading.RLock()
        conn = store.connection
        self.hzr_lexicon = HazardSopLexiconService(conn)
        self.hzr_catalog = HazardSopCatalogService(conn)
        self.hzr_restriction = HazardSopRestrictionService(conn)
        self.hzr_recall = HazardSopRecallService()
        self.hzr_telemetry = HazardSopTelemetryService(conn)
        self.hzr_ranker = HazardSopRankerService(conn)
        self.hzr_audit = HazardSopAuditService(conn)

    def read_hzr_status(self) -> Dict[str, Any]:
        """汇总数据库模式、表记录数、四维世代与熔断状态。"""
        with self.hzr_lock:
            editions = self.hzr_audit.read_hzr_editions()
            return {
                "service": "labhazard",
                "title": "危化品暂存柜处置对话问答",
                "mode": "dialog_rag",
                "db_path": str(self.hzr_store.hzr_db_path),
                "journal_mode": self.hzr_store.read_hzr_journal_mode(),
                "editions": editions.serialize_hzr_editions(),
                "active_schema": self.hzr_telemetry.active_hzr_schema(),
                "breaker_tripped": self.hzr_ranker.is_hzr_breaker_tripped(),
                "counts": self.hzr_store.fetch_hzr_counts(),
            }

    def execute_hzr_query(
        self,
        query_text: str,
        at: str = "2026-12-02T10:00:00Z",
        zone: str = "",
        limit: int = 5,
        user_id: Optional[str] = None,
        subject_id: str = "",
        layer: str = "",
        history: Optional[Sequence[str]] = None,
        export_receipt_path: Optional[Path] = None,
    ) -> Dict[str, Any]:
        """执行从词典解析、禁售过滤、双路召回、双时点遥测到重排与回执签发的完整链路。"""
        with self.hzr_lock:
            parsed = self.hzr_lexicon.parse_hzr_request(
                query_text,
                at,
                history,
            )
            items = self.hzr_catalog.list_hzr_items()
            cat_gen = self.hzr_catalog.current_hzr_cat_gen()
            visibility = self.hzr_restriction.evaluate_hzr_items(
                items,
                at,
                user_id,
            )
            recall_res = self.hzr_recall.retrieve_hzr_candidates(
                parsed,
                items,
                visibility,
                zone,
            )
            bundle = self.hzr_telemetry.resolve_hzr_bundle(items, at)
            plan = self.hzr_ranker.rank_hzr_candidates(
                recall_res,
                items,
                bundle,
                limit,
                subject_id,
                layer,
                at,
            )
            slip = self.hzr_audit.issue_hzr_receipt(
                parsed,
                visibility,
                plan,
                cat_gen,
                bundle.hzr_tel_gen,
                at,
                export_receipt_path,
            )
            plan_data = plan.serialize_hzr_plan()
            return {
                "service": "labhazard",
                "evaluated_at": at,
                "outcome_code": plan_data["outcome_code"],
                "sop_citations": plan_data["sop_citations"],
                "quota_allocation": plan_data["quota_allocation"],
                "experiment_arm": plan_data["experiment_arm"],
                "breaker_tripped": plan_data["breaker_tripped"],
                "breaker_reason": plan_data["breaker_reason"],
                "admissible_citation_ids": plan_data["admissible_citation_ids"],
                "doubtful_citation_ids": plan_data["doubtful_citation_ids"],
                "grounded_answer": plan_data["grounded_answer"],
                "query_analysis": parsed.serialize_hzr_query(),
                "visibility": visibility.serialize_hzr_visibility(),
                "recall": recall_res.serialize_hzr_recall(),
                "telemetry": bundle.serialize_hzr_bundle(),
                "receipt": slip.serialize_hzr_receipt(),
            }

    def upsert_hzr_lexicon_rule(self, payload: Dict[str, Any], at: str) -> Dict[str, Any]:
        with self.hzr_lock:
            return self.hzr_lexicon.upsert_hzr_rule(payload, at)

    def list_hzr_lexicon_rules(self) -> List[Dict[str, Any]]:
        with self.hzr_lock:
            return [r.serialize_hzr_rule() for r in self.hzr_lexicon.list_hzr_rules()]

    def stage_hzr_catalog_batch(
        self,
        batch_id: str,
        rows: Sequence[Dict[str, Any]],
        at: str,
    ) -> Dict[str, Any]:
        with self.hzr_lock:
            summary = self.hzr_catalog.stage_hzr_batch(batch_id, rows, at)
            return summary.serialize_hzr_stage()

    def publish_hzr_catalog_batch(
        self,
        batch_id: str,
        expected_generation: int,
        at: str,
    ) -> Dict[str, Any]:
        with self.hzr_lock:
            edition = self.hzr_catalog.publish_hzr_batch(batch_id, expected_generation, at)
            return edition.serialize_hzr_edition()

    def restore_hzr_catalog_generation(
        self,
        target_generation: int,
        expected_generation: int,
        at: str,
    ) -> Dict[str, Any]:
        with self.hzr_lock:
            edition = self.hzr_catalog.restore_hzr_generation(target_generation, expected_generation, at)
            return edition.serialize_hzr_edition()

    def list_hzr_catalog_items(self) -> List[Dict[str, Any]]:
        with self.hzr_lock:
            return [it.serialize_hzr_item() for it in self.hzr_catalog.list_hzr_items()]

    def set_hzr_restriction(self, payload: Dict[str, Any], at: str) -> Dict[str, Any]:
        with self.hzr_lock:
            return self.hzr_restriction.set_hzr_restriction(payload, at)

    def upsert_hzr_grant(self, payload: Dict[str, Any], at: str) -> Dict[str, Any]:
        with self.hzr_lock:
            return self.hzr_restriction.upsert_hzr_grant(payload, at)

    def ingest_hzr_telemetry(self, payload: Dict[str, Any], at: str) -> Dict[str, Any]:
        with self.hzr_lock:
            return self.hzr_telemetry.ingest_hzr_point(payload, at)

    def trip_hzr_breaker(self, reason: str, at: str) -> Dict[str, Any]:
        with self.hzr_lock:
            return self.hzr_ranker.trip_hzr_breaker(reason, at)

    def reset_hzr_breaker(self, at: str) -> Dict[str, Any]:
        with self.hzr_lock:
            return self.hzr_ranker.reset_hzr_breaker(at)

    def verify_hzr_receipt(self, receipt_id: str) -> Dict[str, Any]:
        with self.hzr_lock:
            chk = self.hzr_audit.verify_hzr_receipt(receipt_id)
            return chk.serialize_hzr_check()

    def submit_hzr_feedback(self, receipt_id: str, note: str, at: str) -> Dict[str, Any]:
        with self.hzr_lock:
            return self.hzr_audit.submit_hzr_feedback(receipt_id, note, at)


HazardSopPipelineConflictError = HazardSopCatalogConflictError
HazardSopPipelineStaleReceiptError = HazardSopStaleReceiptError
