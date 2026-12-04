from dataclasses import dataclass, field
from typing import Any, Dict, Tuple


@dataclass(frozen=True)
class HazardSopEditionVector:
    hzr_lex_g: int
    hzr_cat_g: int
    hzr_res_g: int
    hzr_tel_g: int

    def serialize_hzr_editions(self) -> Dict[str, int]:
        return {
            "lexicon": self.hzr_lex_g,
            "catalog": self.hzr_cat_g,
            "restriction": self.hzr_res_g,
            "telemetry": self.hzr_tel_g,
        }


@dataclass(frozen=True)
class QaAuditReceipt:
    hzr_receipt_id: str
    hzr_issued_at: str
    hzr_query_text: str
    hzr_outcome_code: str
    hzr_editions: HazardSopEditionVector
    hzr_edition_digest: str
    hzr_item_ids: Tuple[str, ...] = field(default_factory=tuple)
    hzr_feedback_cnt: int = 0

    def serialize_hzr_receipt(self) -> Dict[str, Any]:
        return {
            "receipt_id": self.hzr_receipt_id,
            "issued_at": self.hzr_issued_at,
            "query_text": self.hzr_query_text,
            "outcome_code": self.hzr_outcome_code,
            "editions": self.hzr_editions.serialize_hzr_editions(),
            "edition_digest": self.hzr_edition_digest,
            "item_ids": list(self.hzr_item_ids),
            "feedback_count": self.hzr_feedback_cnt,
        }


@dataclass(frozen=True)
class HazardSopReceiptCheck:
    hzr_receipt_id: str
    hzr_valid: bool
    hzr_block_reason: str
    hzr_mismatched: Tuple[str, ...] = field(default_factory=tuple)
    hzr_bound_ed: Dict[str, int] = field(default_factory=dict)
    hzr_live_ed: Dict[str, int] = field(default_factory=dict)
    hzr_affected_ids: Tuple[str, ...] = field(default_factory=tuple)
    hzr_intact_ids: Tuple[str, ...] = field(default_factory=tuple)
    hzr_item_reasons: Dict[str, str] = field(default_factory=dict)

    def serialize_hzr_check(self) -> Dict[str, Any]:
        return {
            "receipt_id": self.hzr_receipt_id,
            "valid": self.hzr_valid,
            "reason_code": self.hzr_block_reason,
            "mismatched_slots": list(self.hzr_mismatched),
            "bound_editions": dict(self.hzr_bound_ed),
            "live_editions": dict(self.hzr_live_ed),
            "affected_citation_ids": list(self.hzr_affected_ids),
            "intact_citation_ids": list(self.hzr_intact_ids),
            "citation_reasons": dict(self.hzr_item_reasons),
        }
