from dataclasses import dataclass, field
from typing import Any, Dict, Tuple


@dataclass(frozen=True)
class HazardSopRankedEntry:
    sop_id: str
    sopdoc_title: str
    hazard_class: str
    hzr_score: float
    hzr_prob: float
    hzr_sig_val: float
    hzr_sig_src: str
    hzr_fb_reason: str
    hzr_dec_reason: str
    hzr_ood: bool = False
    hzr_exp_arm: str = ""
    hzr_quote: str = ""
    hzr_qstart: int = -1
    hzr_qend: int = -1
    hzr_members: Tuple[str, ...] = field(default_factory=tuple)

    def serialize_hzr_entry(self) -> Dict[str, Any]:
        hzr_out: Dict[str, Any] = {
            "sop_id": self.sop_id,
            "title": self.sopdoc_title,
            "hazard_class": self.hazard_class,
            "final_score": round(self.hzr_score, 6),
            "calibrated_prob": round(self.hzr_prob, 6),
            "signal": {
                "value": round(self.hzr_sig_val, 6),
                "unit": "score",
                "source": self.hzr_sig_src,
                "fallback_reason": self.hzr_fb_reason,
            },
            "decision_reason": self.hzr_dec_reason,
            "ood_rejected": self.hzr_ood,
        }
        if self.hzr_exp_arm:
            hzr_out["assigned_arm"] = self.hzr_exp_arm
        if self.hzr_quote:
            hzr_out["citation"] = {
                "quote": self.hzr_quote,
                "start": self.hzr_qstart,
                "end": self.hzr_qend,
            }
        if self.hzr_members:
            hzr_out["cluster_members"] = list(self.hzr_members)
        return hzr_out


@dataclass(frozen=True)
class HazardSopRankingPlan:
    hzr_outcome_code: str
    hzr_entries: Tuple[HazardSopRankedEntry, ...] = field(default_factory=tuple)
    hzr_quotas: Dict[str, int] = field(default_factory=dict)
    hzr_exp_arm: str = ""
    hzr_tripped: bool = False
    hzr_trip_msg: str = ""
    hzr_answer: str = ""

    def serialize_hzr_plan(self) -> Dict[str, Any]:
        return {
            "outcome_code": self.hzr_outcome_code,
            "sop_citations": [e.serialize_hzr_entry() for e in self.hzr_entries],
            "quota_allocation": dict(self.hzr_quotas),
            "experiment_arm": self.hzr_exp_arm,
            "breaker_tripped": self.hzr_tripped,
            "breaker_reason": self.hzr_trip_msg,
            "grounded_answer": self.hzr_answer,
        }
