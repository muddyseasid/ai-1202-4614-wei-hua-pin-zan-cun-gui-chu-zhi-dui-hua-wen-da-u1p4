from dataclasses import dataclass, field
from typing import Any, Dict, Tuple


@dataclass(frozen=True)
class HazardSopRecallHit:
    sop_id: str
    hzr_bm25: float
    hzr_sec_raw: float
    hzr_rrf: float
    hzr_ips: float
    hzr_matched: Tuple[str, ...]
    hzr_ch_note: str
    hzr_tier: int = 0

    def serialize_hzr_hit(self) -> Dict[str, Any]:
        return {
            "sop_id": self.sop_id,
            "bm25_raw": round(self.hzr_bm25, 6),
            "secondary_raw": round(self.hzr_sec_raw, 6),
            "rrf_score": round(self.hzr_rrf, 6),
            "ips_weight": round(self.hzr_ips, 6),
            "matched_terms": list(self.hzr_matched),
            "channel_note": self.hzr_ch_note,
            "relaxation_tier": self.hzr_tier,
        }


@dataclass(frozen=True)
class HazardSopRecallResult:
    hzr_status: str
    hzr_tier_used: int
    hzr_trace: Tuple[str, ...] = field(default_factory=tuple)
    hzr_hits: Tuple[HazardSopRecallHit, ...] = field(default_factory=tuple)

    def serialize_hzr_recall(self) -> Dict[str, Any]:
        return {
            "status_code": self.hzr_status,
            "relaxation_tier": self.hzr_tier_used,
            "relaxation_trace": list(self.hzr_trace),
            "hits": [h.serialize_hzr_hit() for h in self.hzr_hits],
        }
