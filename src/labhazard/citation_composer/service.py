import json
import sqlite3
from typing import Any, Dict, Optional, Sequence

from labhazard.sop_repository.contracts import HazardSopCatalogItem
from labhazard.chunk_recall.contracts import HazardSopRecallResult
from labhazard.revision_tracker.contracts import HazardSopSignalBundle
from labhazard.citation_composer.contracts import HazardSopRankingPlan
from labhazard.citation_composer.answer_grounding import hzr_select_entries


class HazardSopRankerService:
    def __init__(self, hzr_conn: Optional[sqlite3.Connection] = None) -> None:
        self._hzr_conn = hzr_conn

    def is_hzr_breaker_tripped(self) -> bool:
        if self._hzr_conn is None:
            return False
        hzr_row = self._hzr_conn.execute(
            "SELECT hzr_state_json FROM hzr_runtime_state WHERE hzr_state_key = ?",
            ("hzr_experiment_breaker",),
        ).fetchone()
        return bool(json.loads(hzr_row[0]).get("tripped", False)) if hzr_row else False

    def _read_hzr_breaker_state(self) -> Dict[str, Any]:
        if self._hzr_conn is None:
            return {"tripped": False, "reason": ""}
        hzr_row = self._hzr_conn.execute(
            "SELECT hzr_state_json FROM hzr_runtime_state WHERE hzr_state_key = ?",
            ("hzr_experiment_breaker",),
        ).fetchone()
        if hzr_row is None:
            return {"tripped": False, "reason": ""}
        hzr_doc = json.loads(hzr_row[0])
        return {"tripped": bool(hzr_doc.get("tripped", False)), "reason": str(hzr_doc.get("reason", ""))}

    def trip_hzr_breaker(self, hzr_rsn: str, hzr_at: str) -> Dict[str, Any]:
        if self._hzr_conn is None:
            return {"tripped": True, "reason": hzr_rsn}
        hzr_doc = json.dumps({"tripped": True, "reason": hzr_rsn}, ensure_ascii=False)
        with self._hzr_conn:
            self._hzr_conn.execute(
                "INSERT INTO hzr_runtime_state (hzr_state_key, hzr_state_json, hzr_updated_at) VALUES (?, ?, ?) "
                "ON CONFLICT(hzr_state_key) DO UPDATE SET hzr_state_json=excluded.hzr_state_json, hzr_updated_at=excluded.hzr_updated_at",
                ("hzr_experiment_breaker", hzr_doc, hzr_at),
            )
            self._hzr_conn.execute(
                "UPDATE hzr_edition_ledger SET hzr_generation = hzr_generation + 1, hzr_updated_at = ? WHERE hzr_domain_slot = ?",
                (hzr_at, "restriction"),
            )
        return {"tripped": True, "reason": hzr_rsn}

    def reset_hzr_breaker(self, hzr_at: str) -> Dict[str, Any]:
        if self._hzr_conn is None:
            return {"tripped": False}
        hzr_doc = json.dumps({"tripped": False, "reason": ""}, ensure_ascii=False)
        with self._hzr_conn:
            self._hzr_conn.execute(
                "INSERT INTO hzr_runtime_state (hzr_state_key, hzr_state_json, hzr_updated_at) VALUES (?, ?, ?) "
                "ON CONFLICT(hzr_state_key) DO UPDATE SET hzr_state_json=excluded.hzr_state_json, hzr_updated_at=excluded.hzr_updated_at",
                ("hzr_experiment_breaker", hzr_doc, hzr_at),
            )
        return {"tripped": False, "reason": ""}

    def rank_hzr_candidates(
        self,
        hzr_rec: HazardSopRecallResult,
        sop_chunks: Sequence[HazardSopCatalogItem],
        hzr_bundle: HazardSopSignalBundle,
        hzr_limit: int = 5,
        hzr_subj: str = "",
        hzr_layer: str = "",
        hzr_at: str = "2026-12-02T10:00:00Z",
    ) -> HazardSopRankingPlan:
        hzr_switch = self._read_hzr_breaker_state()
        hzr_guard = hzr_bundle.hzr_guardrail
        hzr_tripped = bool(hzr_switch["tripped"]) or bool(hzr_guard.hzr_breached)
        hzr_reasons = []
        if hzr_switch["tripped"] and hzr_switch["reason"]:
            hzr_reasons.append(str(hzr_switch["reason"]))
        if hzr_guard.hzr_breached and hzr_guard.hzr_breach_msg:
            hzr_reasons.append(str(hzr_guard.hzr_breach_msg))
        hzr_trip_msg = "|".join(hzr_reasons)

        if not hzr_rec.hzr_hits:
            hzr_ref = "HZR_REFUSED_NO_AUTHORIZED_EVIDENCE" if "dialog_rag" == "dialog_rag" else ""
            return HazardSopRankingPlan(
                hzr_outcome_code=hzr_rec.hzr_status,
                hzr_entries=(),
                hzr_answer=hzr_ref,
                hzr_tripped=hzr_tripped,
                hzr_trip_msg=hzr_trip_msg,
            )
        hzr_imap = {it.sop_id: it for it in sop_chunks}
        hzr_ents, hzr_ans = hzr_select_entries(hzr_rec.hzr_hits, hzr_imap, hzr_bundle.hzr_signals, hzr_limit=hzr_limit)
        hzr_adm = tuple(e.sop_id for e in hzr_ents if e.hzr_admissible)
        hzr_dbt = tuple(e.sop_id for e in hzr_ents if e.hzr_doubtful)

        # 熔断时不静默丢弃结果：保留全部召回条文与可信标记，仅在答复中明确哪些仍可采信、哪些存疑。
        hzr_answer = hzr_ans
        hzr_outcome = hzr_rec.hzr_status
        if hzr_tripped:
            hzr_outcome = "HZR_BREAKER_TRIPPED_PARTIAL_GUIDANCE"
            hzr_note = (
                f"熔断已触发（{hzr_trip_msg or 'HZR_BREAKER'}）：以下条文经复核仍可采信 "
                f"{list(hzr_adm)}；存疑条文 {list(hzr_dbt)} 不得单独作为处置依据。"
            )
            hzr_answer = (hzr_ans + " || " + hzr_note) if hzr_ans else hzr_note
        elif hzr_dbt:
            hzr_outcome = "HZR_OK_WITH_DOUBTFUL_CITATIONS"

        return HazardSopRankingPlan(
            hzr_outcome_code=hzr_outcome,
            hzr_entries=tuple(hzr_ents),
            hzr_answer=hzr_answer,
            hzr_tripped=hzr_tripped,
            hzr_trip_msg=hzr_trip_msg,
            hzr_admissible_ids=hzr_adm,
            hzr_doubtful_ids=hzr_dbt,
        )
