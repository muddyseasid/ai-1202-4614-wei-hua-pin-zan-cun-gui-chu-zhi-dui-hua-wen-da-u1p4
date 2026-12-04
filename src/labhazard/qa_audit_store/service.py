import json
import sqlite3
from pathlib import Path
from typing import Any, Dict, Optional

from labhazard.hazard_dialog.contracts import HazardSopParsedQuery
from labhazard.role_permission_gate.contracts import HazardSopVisibilitySnapshot
from labhazard.citation_composer.contracts import HazardSopRankingPlan
from labhazard.qa_audit_store.contracts import HazardSopEditionVector, HazardSopReceiptCheck, QaAuditReceipt
from labhazard.qa_audit_store.session_guard import (
    hzr_atomic_write_json,
    hzr_build_receipt_id,
    hzr_compare_editions,
    hzr_compute_edition_digest,
)


class HazardSopStaleReceiptError(RuntimeError):
    def __init__(self, hzr_chk: HazardSopReceiptCheck) -> None:
        super().__init__(hzr_chk.hzr_block_reason)
        self.hzr_check = hzr_chk


class HazardSopAuditService:
    def __init__(self, hzr_conn: sqlite3.Connection) -> None:
        self._hzr_conn = hzr_conn

    def read_hzr_editions(self) -> HazardSopEditionVector:
        hzr_rows = self._hzr_conn.execute("SELECT hzr_domain_slot, hzr_generation FROM hzr_edition_ledger").fetchall()
        hzr_vals = {str(sl): int(gn) for sl, gn in hzr_rows}
        return HazardSopEditionVector(
            hzr_lex_g=hzr_vals.get("lexicon", 1),
            hzr_cat_g=hzr_vals.get("catalog", 1),
            hzr_res_g=hzr_vals.get("restriction", 1),
            hzr_tel_g=hzr_vals.get("telemetry", 1),
        )

    def issue_hzr_receipt(
        self,
        hzr_parsed: HazardSopParsedQuery,
        hzr_vis: HazardSopVisibilitySnapshot,
        hzr_plan: HazardSopRankingPlan,
        hzr_cat_gen: int,
        hzr_tel_gen: int,
        hzr_at: str,
        hzr_export: Optional[Path] = None,
    ) -> QaAuditReceipt:
        hzr_editions = HazardSopEditionVector(
            hzr_lex_g=hzr_parsed.hzr_lex_gen,
            hzr_cat_g=hzr_cat_gen,
            hzr_res_g=hzr_vis.hzr_rest_gen,
            hzr_tel_g=hzr_tel_gen,
        )
        hzr_iids = tuple(e.sop_id for e in hzr_plan.hzr_entries)
        hzr_dig = hzr_compute_edition_digest(hzr_editions, hzr_iids, hzr_plan.hzr_outcome_code)
        hzr_rid = hzr_build_receipt_id(hzr_at, hzr_parsed.sopdoc_query, hzr_dig)
        with self._hzr_conn:
            self._hzr_conn.execute(
                "INSERT OR REPLACE INTO hzr_issued_receipts "
                "(hzr_receipt_id, hzr_issued_at, hzr_query_text, hzr_outcome_code, hzr_editions_json, hzr_edition_digest, hzr_result_ids_json, hzr_feedback_cnt) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, COALESCE((SELECT hzr_feedback_cnt FROM hzr_issued_receipts WHERE hzr_receipt_id = ?), 0))",
                (
                    hzr_rid,
                    hzr_at,
                    hzr_parsed.sopdoc_query,
                    hzr_plan.hzr_outcome_code,
                    json.dumps(hzr_editions.serialize_hzr_editions(), sort_keys=True),
                    hzr_dig,
                    json.dumps(list(hzr_iids), ensure_ascii=False),
                    hzr_rid,
                ),
            )
        hzr_slip = QaAuditReceipt(
            hzr_receipt_id=hzr_rid,
            hzr_issued_at=hzr_at,
            hzr_query_text=hzr_parsed.sopdoc_query,
            hzr_outcome_code=hzr_plan.hzr_outcome_code,
            hzr_editions=hzr_editions,
            hzr_edition_digest=hzr_dig,
            hzr_item_ids=hzr_iids,
            hzr_feedback_cnt=0,
        )
        if hzr_export is not None:
            hzr_atomic_write_json(hzr_export, hzr_slip.serialize_hzr_receipt())
        return hzr_slip

    def load_hzr_receipt(self, hzr_receipt_id: str) -> Optional[QaAuditReceipt]:
        hzr_row = self._hzr_conn.execute(
            "SELECT hzr_receipt_id, hzr_issued_at, hzr_query_text, hzr_outcome_code, hzr_editions_json, hzr_edition_digest, hzr_result_ids_json, hzr_feedback_cnt "
            "FROM hzr_issued_receipts WHERE hzr_receipt_id = ?",
            (hzr_receipt_id,),
        ).fetchone()
        if hzr_row is None:
            return None
        hzr_ed = json.loads(hzr_row[4])
        return QaAuditReceipt(
            hzr_receipt_id=hzr_row[0],
            hzr_issued_at=hzr_row[1],
            hzr_query_text=hzr_row[2],
            hzr_outcome_code=hzr_row[3],
            hzr_editions=HazardSopEditionVector(
                hzr_lex_g=int(hzr_ed["lexicon"]),
                hzr_cat_g=int(hzr_ed["catalog"]),
                hzr_res_g=int(hzr_ed["restriction"]),
                hzr_tel_g=int(hzr_ed["telemetry"]),
            ),
            hzr_edition_digest=hzr_row[5],
            hzr_item_ids=tuple(json.loads(hzr_row[6])),
            hzr_feedback_cnt=int(hzr_row[7]),
        )

    def verify_hzr_receipt(self, hzr_receipt_id: str) -> HazardSopReceiptCheck:
        hzr_slip = self.load_hzr_receipt(hzr_receipt_id)
        if hzr_slip is None:
            return HazardSopReceiptCheck(hzr_receipt_id=hzr_receipt_id, hzr_valid=False, hzr_block_reason="HZR_RECEIPT_NOT_FOUND")
        hzr_live = self.read_hzr_editions()
        return hzr_compare_editions(
            hzr_receipt_id,
            hzr_slip.hzr_editions,
            hzr_live,
            hzr_conn=self._hzr_conn,
            hzr_citation_ids=hzr_slip.hzr_item_ids,
            hzr_evaluated_at=hzr_slip.hzr_issued_at,
        )

    def submit_hzr_feedback(self, hzr_receipt_id: str, hzr_note: str, hzr_at: str) -> Dict[str, Any]:
        hzr_chk = self.verify_hzr_receipt(hzr_receipt_id)
        if not hzr_chk.hzr_valid:
            raise HazardSopStaleReceiptError(hzr_chk)
        with self._hzr_conn:
            self._hzr_conn.execute(
                "UPDATE hzr_issued_receipts SET hzr_feedback_cnt = hzr_feedback_cnt + 1 WHERE hzr_receipt_id = ?",
                (hzr_receipt_id,),
            )
            self._hzr_conn.execute(
                "INSERT INTO hzr_runtime_state (hzr_state_key, hzr_state_json, hzr_updated_at) VALUES (?, ?, ?) "
                "ON CONFLICT(hzr_state_key) DO UPDATE SET hzr_state_json=excluded.hzr_state_json, hzr_updated_at=excluded.hzr_updated_at",
                (f"hzr_fb:{hzr_receipt_id}", json.dumps({"note": hzr_note, "at": hzr_at}, ensure_ascii=False), hzr_at),
            )
        hzr_upd = self.load_hzr_receipt(hzr_receipt_id)
        return {
            "receipt_id": hzr_receipt_id,
            "accepted": True,
            "feedback_count": hzr_upd.hzr_feedback_cnt if hzr_upd else 1,
            "live_editions": hzr_chk.hzr_live_ed,
        }
