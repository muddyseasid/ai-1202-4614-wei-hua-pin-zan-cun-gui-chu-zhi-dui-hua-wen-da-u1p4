import hashlib
import json
import os
from pathlib import Path
from typing import Dict, List, Sequence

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


def hzr_compare_editions(
    hzr_receipt_id: str,
    hzr_bound: HazardSopEditionVector,
    hzr_live: HazardSopEditionVector,
) -> HazardSopReceiptCheck:
    hzr_bm = hzr_bound.serialize_hzr_editions()
    hzr_lm = hzr_live.serialize_hzr_editions()
    hzr_diffs: List[str] = [sl for sl in ("lexicon", "catalog", "restriction", "telemetry") if hzr_bm[sl] != hzr_lm[sl]]
    if hzr_diffs:
        return HazardSopReceiptCheck(
            hzr_receipt_id=hzr_receipt_id,
            hzr_valid=False,
            hzr_block_reason="HZR_STALE_EDITION_MISMATCH",
            hzr_mismatched=tuple(hzr_diffs),
            hzr_bound_ed=hzr_bm,
            hzr_live_ed=hzr_lm,
        )
    return HazardSopReceiptCheck(
        hzr_receipt_id=hzr_receipt_id,
        hzr_valid=True,
        hzr_block_reason="HZR_RECEIPT_VALID",
        hzr_mismatched=(),
        hzr_bound_ed=hzr_bm,
        hzr_live_ed=hzr_lm,
    )


def hzr_atomic_write_json(hzr_dst: Path, hzr_payload: Dict[str, object]) -> Path:
    hzr_dst.parent.mkdir(parents=True, exist_ok=True)
    hzr_tmp = hzr_dst.with_suffix(hzr_dst.suffix + ".tmp")
    hzr_tmp.write_text(json.dumps(hzr_payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(hzr_tmp, hzr_dst)
    return hzr_dst
