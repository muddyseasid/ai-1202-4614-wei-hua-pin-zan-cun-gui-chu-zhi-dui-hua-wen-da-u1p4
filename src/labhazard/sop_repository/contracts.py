from dataclasses import dataclass, field
from typing import Any, Dict, Tuple


@dataclass(frozen=True)
class HazardSopCatalogItem:
    sop_id: str
    sopdoc_title: str
    hazard_class: str
    sopdoc_code: str
    hzr_tags: Tuple[str, ...]
    review_confidence: float
    hzr_base_score: float
    sopdoc_exp_pos: int
    sopdoc_is_new: bool
    hzr_win_start: str
    hzr_win_end: str
    hzr_meta: Dict[str, Any] = field(default_factory=dict)

    def serialize_hzr_item(self) -> Dict[str, Any]:
        return {
            "sop_id": self.sop_id,
            "title": self.sopdoc_title,
            "hazard_class": self.hazard_class,
            "spec_code": self.sopdoc_code,
            "tags": list(self.hzr_tags),
            "review_confidence": self.review_confidence,
            "hzr_base_score": self.hzr_base_score,
            "exposure_pos": self.sopdoc_exp_pos,
            "is_new": self.sopdoc_is_new,
            "window_start": self.hzr_win_start,
            "window_end": self.hzr_win_end,
            "extra_meta": dict(self.hzr_meta),
        }


@dataclass(frozen=True)
class HazardSopRejectedRow:
    hzr_row_idx: int
    hzr_cand_id: str
    hzr_block_reason: str
    hzr_detail: str

    def serialize_hzr_rejected(self) -> Dict[str, Any]:
        return {
            "row_index": self.hzr_row_idx,
            "candidate_id": self.hzr_cand_id,
            "reason_code": self.hzr_block_reason,
            "detail": self.hzr_detail,
        }


@dataclass(frozen=True)
class HazardSopStageSummary:
    hzr_batch_id: str
    hzr_accepted_n: int
    hzr_rejected_rows: Tuple[HazardSopRejectedRow, ...]

    def serialize_hzr_stage(self) -> Dict[str, Any]:
        return {
            "batch_id": self.hzr_batch_id,
            "accepted_count": self.hzr_accepted_n,
            "rejected": [r.serialize_hzr_rejected() for r in self.hzr_rejected_rows],
        }


@dataclass(frozen=True)
class HazardSopEditionRecord:
    hzr_generation: int
    hzr_item_n: int
    hzr_source_action: str
    hzr_pub_at: str

    def serialize_hzr_edition(self) -> Dict[str, Any]:
        return {
            "generation": self.hzr_generation,
            "item_count": self.hzr_item_n,
            "source_action": self.hzr_source_action,
            "published_at": self.hzr_pub_at,
        }
