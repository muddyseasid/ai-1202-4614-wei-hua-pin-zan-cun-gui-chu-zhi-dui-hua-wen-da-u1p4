from dataclasses import dataclass, field
from typing import Any, Dict, Tuple


@dataclass(frozen=True)
class HazardSopRestrictionRule:
    sop_id: str
    hzr_block_reason: str
    hzr_win_start: str
    hzr_win_end: str
    hzr_is_blocked: bool

    def serialize_hzr_restriction(self) -> Dict[str, Any]:
        return {
            "sop_id": self.sop_id,
            "reason_code": self.hzr_block_reason,
            "win_start": self.hzr_win_start,
            "win_end": self.hzr_win_end,
            "suspended": self.hzr_is_blocked,
        }


@dataclass(frozen=True)
class HazardSopAccessGrant:
    hzr_user_id: str
    hzr_tenant: str
    hzr_role: str
    hzr_win_start: str
    hzr_win_end: str
    hzr_revoked: bool

    def serialize_hzr_grant(self) -> Dict[str, Any]:
        return {
            "user_id": self.hzr_user_id,
            "tenant": self.hzr_tenant,
            "role": self.hzr_role,
            "win_start": self.hzr_win_start,
            "win_end": self.hzr_win_end,
            "revoked": self.hzr_revoked,
        }


@dataclass(frozen=True)
class HazardSopGateDecision:
    sop_id: str
    hzr_allowed: bool
    hzr_block_reason: str

    def serialize_hzr_decision(self) -> Dict[str, Any]:
        return {
            "sop_id": self.sop_id,
            "allowed": self.hzr_allowed,
            "reason_code": self.hzr_block_reason,
        }


@dataclass(frozen=True)
class HazardSopVisibilitySnapshot:
    hzr_rest_gen: int
    hzr_visible_ids: Tuple[str, ...] = field(default_factory=tuple)
    hzr_blocked: Tuple[HazardSopGateDecision, ...] = field(default_factory=tuple)
    hzr_all_masked: bool = False
    hzr_mask_reason: str = ""

    def serialize_hzr_visibility(self) -> Dict[str, Any]:
        return {
            "restriction_generation": self.hzr_rest_gen,
            "visible_ids": list(self.hzr_visible_ids),
            "blocked": [b.serialize_hzr_decision() for b in self.hzr_blocked],
            "all_masked": self.hzr_all_masked,
            "mask_reason": self.hzr_mask_reason,
        }
