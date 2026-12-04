import hashlib
import json
import os
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from labhazard.qa_audit_store.contracts import HazardSopEditionVector, HazardSopReceiptCheck


def hzr_compute_edition_digest(hzr_editions: HazardSopEditionVector, hzr_iids: Sequence[str], hzr_outc: str) -> str:
    hzr_body = json.dumps(
        {"editions": hzr_editions.serialize_hzr_editions(), "items": list(hzr_iids), "outcome": hzr_outc, "pkg": "labhazard"},
        sort_keys=True,
        ensure_ascii=False,
    )
    return hashlib.sha256(hzr_body.encode("utf-8")).hexdigest()[:24]


def hzr_build_receipt_id(hzr_at: str, sopdoc_query: str, hzr_dig: str) -> str:
    hzr_seed = f"{hzr_at}|{sopdoc_query}|{hzr_dig}|QAR"
    return "QAR-" + hashlib.sha256(hzr_seed.encode("utf-8")).hexdigest()[:12].upper()


def hzr_in_half_open(hzr_at: str, hzr_start: str, hzr_end: str) -> bool:
    return hzr_start <= hzr_at < hzr_end


def hzr_analyze_citation_impact(
    hzr_conn: Any,
    hzr_citation_ids: Sequence[str],
    hzr_evaluated_at: str,
    hzr_mismatched_slots: Sequence[str],
) -> Tuple[List[str], List[str], Dict[str, str]]:
    """逐条判定回执引文在当前在线状态下是否仍可采信。

    仅当引文本身受到撤回、目录移除/改版、生效窗外或失去复核支持时才计入受影响集合；
    与本次漂移无关的引文保持完好，回执仍可通过核验。
    """
    hzr_affected: List[str] = []
    hzr_intact: List[str] = []
    hzr_reasons: Dict[str, str] = {}
    hzr_slots = set(hzr_mismatched_slots)
    for hzr_iid in hzr_citation_ids:
        hzr_reason = ""
        hzr_row = hzr_conn.execute(
            "SELECT sop_id, review_confidence, hzr_win_start, hzr_win_end FROM hzr_active_sopdocs WHERE sop_id = ?",
            (hzr_iid,),
        ).fetchone()
        if hzr_row is None:
            # catalog 漂移且在线目录已无该条文：高危撤回或目录移除。
            if "catalog" in hzr_slots or "restriction" in hzr_slots:
                hzr_reason = "HZR_CITATION_WITHDRAWN_OR_REMOVED"
        else:
            _sid, hzr_conf, hzr_ws, hzr_we = hzr_row
            if "restriction" in hzr_slots:
                hzr_block = hzr_conn.execute(
                    "SELECT hzr_block_reason FROM hzr_restriction_rules "
                    "WHERE sop_id = ? AND hzr_is_blocked = 1 AND ? >= hzr_win_start AND ? < hzr_win_end",
                    (hzr_iid, hzr_evaluated_at, hzr_evaluated_at),
                ).fetchone()
                if hzr_block is not None:
                    hzr_reason = f"HZR_CITATION_SUSPENDED:{hzr_block[0]}"
            if not hzr_reason and not hzr_in_half_open(hzr_evaluated_at, hzr_ws, hzr_we):
                hzr_reason = "HZR_CITATION_OUTSIDE_EFFECTIVE_WINDOW"
            if not hzr_reason and "telemetry" in hzr_slots:
                # 失去复核支持：最新在线读数（采样与到达均不晚于查询时刻）置信度跌破存疑阈值。
                hzr_latest = hzr_conn.execute(
                    "SELECT hzr_obs_val, hzr_obs_unit FROM hzr_telemetry_feed "
                    "WHERE sop_id = ? AND hzr_sampled_at <= ? AND hzr_arrived_at <= ? "
                    "ORDER BY hzr_sampled_at DESC, hzr_arrived_at DESC LIMIT 1",
                    (hzr_iid, hzr_evaluated_at, hzr_evaluated_at),
                ).fetchone()
                if hzr_latest is not None:
                    hzr_val, hzr_unit = hzr_latest
                    hzr_cv = float(hzr_val) * 0.01 if str(hzr_unit).strip() == "pct" else float(hzr_val)
                    if hzr_cv < 0.45 or float(hzr_conf) < 0.45:
                        hzr_reason = "HZR_CITATION_REVIEW_SUPPORT_LOST"
        if hzr_reason:
            hzr_affected.append(hzr_iid)
            hzr_reasons[hzr_iid] = hzr_reason
        else:
            hzr_intact.append(hzr_iid)
    return hzr_affected, hzr_intact, hzr_reasons


def hzr_compare_editions(
    hzr_receipt_id: str,
    hzr_bound: HazardSopEditionVector,
    hzr_live: HazardSopEditionVector,
    hzr_conn: Optional[Any] = None,
    hzr_citation_ids: Sequence[str] = (),
    hzr_evaluated_at: str = "",
) -> HazardSopReceiptCheck:
    hzr_bm = hzr_bound.serialize_hzr_editions()
    hzr_lm = hzr_live.serialize_hzr_editions()
    hzr_diffs: List[str] = [sl for sl in ("lexicon", "catalog", "restriction", "telemetry") if hzr_bm[sl] != hzr_lm[sl]]
    if not hzr_diffs:
        return HazardSopReceiptCheck(
            hzr_receipt_id=hzr_receipt_id,
            hzr_valid=True,
            hzr_block_reason="HZR_RECEIPT_VALID",
            hzr_mismatched=(),
            hzr_bound_ed=hzr_bm,
            hzr_live_ed=hzr_lm,
            hzr_affected_ids=(),
            hzr_intact_ids=tuple(hzr_citation_ids),
        )

    # 词典漂移改变查询解析与召回集合，属全局失效，旧回执一律不可继续引用。
    if "lexicon" in hzr_diffs:
        return HazardSopReceiptCheck(
            hzr_receipt_id=hzr_receipt_id,
            hzr_valid=False,
            hzr_block_reason="HZR_STALE_EDITION_MISMATCH",
            hzr_mismatched=tuple(hzr_diffs),
            hzr_bound_ed=hzr_bm,
            hzr_live_ed=hzr_lm,
            hzr_affected_ids=tuple(hzr_citation_ids),
            hzr_intact_ids=(),
            hzr_item_reasons={iid: "HZR_LEXICON_DRIFT_GLOBAL_INVALIDATION" for iid in hzr_citation_ids},
        )

    # 目录/限制/遥测漂移下沉到引文级别：仅受影响引文使回执失效，未受影响回执照常通过核验。
    if hzr_conn is not None and hzr_citation_ids and hzr_evaluated_at:
        hzr_affected, hzr_intact, hzr_reasons = hzr_analyze_citation_impact(
            hzr_conn, hzr_citation_ids, hzr_evaluated_at, hzr_diffs
        )
        if not hzr_affected:
            return HazardSopReceiptCheck(
                hzr_receipt_id=hzr_receipt_id,
                hzr_valid=True,
                hzr_block_reason="HZR_RECEIPT_VALID_CITATIONS_INTACT",
                hzr_mismatched=tuple(hzr_diffs),
                hzr_bound_ed=hzr_bm,
                hzr_live_ed=hzr_lm,
                hzr_affected_ids=(),
                hzr_intact_ids=tuple(hzr_intact),
                hzr_item_reasons=hzr_reasons,
            )
        return HazardSopReceiptCheck(
            hzr_receipt_id=hzr_receipt_id,
            hzr_valid=False,
            hzr_block_reason="HZR_RECEIPT_CITATION_INVALIDATED",
            hzr_mismatched=tuple(hzr_diffs),
            hzr_bound_ed=hzr_bm,
            hzr_live_ed=hzr_lm,
            hzr_affected_ids=tuple(hzr_affected),
            hzr_intact_ids=tuple(hzr_intact),
            hzr_item_reasons=hzr_reasons,
        )

    return HazardSopReceiptCheck(
        hzr_receipt_id=hzr_receipt_id,
        hzr_valid=False,
        hzr_block_reason="HZR_STALE_EDITION_MISMATCH",
        hzr_mismatched=tuple(hzr_diffs),
        hzr_bound_ed=hzr_bm,
        hzr_live_ed=hzr_lm,
    )


def hzr_atomic_write_json(hzr_dst: Path, hzr_payload: Dict[str, object]) -> Path:
    hzr_dst.parent.mkdir(parents=True, exist_ok=True)
    hzr_tmp = hzr_dst.with_suffix(hzr_dst.suffix + ".tmp")
    hzr_tmp.write_text(json.dumps(hzr_payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(hzr_tmp, hzr_dst)
    return hzr_dst
