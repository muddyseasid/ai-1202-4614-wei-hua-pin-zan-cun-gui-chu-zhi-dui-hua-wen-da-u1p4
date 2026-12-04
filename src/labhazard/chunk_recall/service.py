from typing import Sequence

from labhazard.hazard_dialog.contracts import HazardSopParsedQuery
from labhazard.sop_repository.contracts import HazardSopCatalogItem
from labhazard.role_permission_gate.contracts import HazardSopVisibilitySnapshot
from labhazard.chunk_recall.contracts import HazardSopRecallResult
from labhazard.chunk_recall.sop_matcher import hzr_execute_recall


class HazardSopRecallService:
    def retrieve_hzr_candidates(
        self,
        hzr_parsed: HazardSopParsedQuery,
        sop_chunks: Sequence[HazardSopCatalogItem],
        hzr_vis: HazardSopVisibilitySnapshot,
        hzr_tzone: str = "",
        hzr_bscale: float = 1.0,
        hzr_sscale: float = 1.0,
    ) -> HazardSopRecallResult:
        hzr_vset = set(hzr_vis.hzr_visible_ids)
        hzr_vitems = [it for it in sop_chunks if it.sop_id in hzr_vset]
        return hzr_execute_recall(
            hzr_vis_items=hzr_vitems,
            hzr_qterms=hzr_parsed.hzr_terms,
            hzr_tzone=hzr_tzone,
            hzr_all_masked=hzr_vis.hzr_all_masked,
            hzr_mreason=hzr_vis.hzr_mask_reason,
            hzr_bscale=hzr_bscale,
            hzr_sscale=hzr_sscale,
        )
