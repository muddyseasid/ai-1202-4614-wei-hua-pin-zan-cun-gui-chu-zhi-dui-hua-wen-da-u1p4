from typing import Dict, List, Optional, Sequence, Tuple

from labhazard.sop_repository.contracts import HazardSopCatalogItem
from labhazard.role_permission_gate.contracts import (
    HazardSopAccessGrant,
    HazardSopGateDecision,
    HazardSopRestrictionRule,
)


def hzr_in_half_open(hzr_at: str, hzr_start: str, hzr_end: str) -> bool:
    return hzr_start <= hzr_at < hzr_end


def hzr_verify_user_acl(
    sop_chunk: HazardSopCatalogItem,
    hzr_grant: Optional[HazardSopAccessGrant],
    hzr_at: str,
) -> Optional[str]:
    if hzr_grant is None:
        return "HZR_GRANT_NOT_FOUND"
    if hzr_grant.hzr_revoked:
        return "HZR_GRANT_REVOKED"
    if not hzr_in_half_open(hzr_at, hzr_grant.hzr_win_start, hzr_grant.hzr_win_end):
        return "HZR_GRANT_EXPIRED"
    hzr_doc_ten = str(sop_chunk.hzr_meta.get("tenant", ""))
    hzr_doc_roles = list(sop_chunk.hzr_meta.get("roles", []))
    if hzr_doc_ten and hzr_grant.hzr_tenant != hzr_doc_ten:
        return "HZR_TENANT_FORBIDDEN"
    if hzr_doc_roles and hzr_grant.hzr_role not in hzr_doc_roles:
        return "HZR_ROLE_FORBIDDEN"
    return None


def hzr_evaluate_visibility(
    sop_chunks: Sequence[HazardSopCatalogItem],
    hzr_rules: Sequence[HazardSopRestrictionRule],
    hzr_at: str,
    hzr_grant: Optional[HazardSopAccessGrant] = None,
) -> Tuple[List[str], List[HazardSopGateDecision], bool, str]:
    hzr_by_id: Dict[str, List[HazardSopRestrictionRule]] = {}
    for hzr_rule in hzr_rules:
        hzr_by_id.setdefault(hzr_rule.sop_id, []).append(hzr_rule)

    hzr_vis: List[str] = []
    hzr_blk: List[HazardSopGateDecision] = []

    for sop_chunk in sorted(sop_chunks, key=lambda x: x.sop_id):
        hzr_irules = sorted(hzr_by_id.get(sop_chunk.sop_id, []), key=lambda r: (r.hzr_win_start, r.hzr_block_reason))
        hzr_hit_reason: Optional[str] = None
        for hzr_rule in hzr_irules:
            if hzr_rule.hzr_is_blocked and hzr_in_half_open(hzr_at, hzr_rule.hzr_win_start, hzr_rule.hzr_win_end):
                hzr_hit_reason = hzr_rule.hzr_block_reason
                break
        if hzr_hit_reason is not None:
            hzr_blk.append(HazardSopGateDecision(sop_chunk.sop_id, False, hzr_hit_reason))
            continue

        if not hzr_in_half_open(hzr_at, sop_chunk.hzr_win_start, sop_chunk.hzr_win_end):
            hzr_blk.append(HazardSopGateDecision(sop_chunk.sop_id, False, "HZR_OUTSIDE_EFFECTIVE_WINDOW"))
            continue

        hzr_acl_err = hzr_verify_user_acl(sop_chunk, hzr_grant, hzr_at)
        if hzr_acl_err is not None:
            hzr_blk.append(HazardSopGateDecision(sop_chunk.sop_id, False, hzr_acl_err))
            continue

        hzr_vis.append(sop_chunk.sop_id)

    if not sop_chunks:
        return [], hzr_blk, False, "HZR_CORPUS_EMPTY"
    if not hzr_vis:
        hzr_top = hzr_blk[0].hzr_block_reason if hzr_blk else "HZR_ALL_MASKED"
        return [], hzr_blk, True, hzr_top
    return hzr_vis, hzr_blk, False, ""
