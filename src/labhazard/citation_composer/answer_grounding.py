import hashlib
import math
from typing import Dict, List, Sequence, Tuple

from labhazard.sop_repository.contracts import HazardSopCatalogItem
from labhazard.chunk_recall.contracts import HazardSopRecallHit
from labhazard.revision_tracker.contracts import HazardSopResolvedSignal
from labhazard.citation_composer.contracts import HazardSopRankedEntry


def hzr_stable_softmax(hzr_logits: Sequence[float], hzr_temp: float = 1.0) -> List[float]:
    if not hzr_logits:
        return []
    hzr_t = max(1e-6, float(hzr_temp))
    hzr_sc = [float(x) / hzr_t for x in hzr_logits]
    hzr_pk = max(hzr_sc)
    hzr_ex = [math.exp(x - hzr_pk) for x in hzr_sc]
    hzr_dn = sum(hzr_ex)
    if hzr_dn <= 0.0:
        return [1.0 / len(hzr_logits) for _ in hzr_logits]
    return [v / hzr_dn for v in hzr_ex]


def hzr_extract_verbatim_quote(hzr_pass: str, hzr_qterms: Sequence[str]) -> Tuple[str, int, int]:
    if not hzr_pass:
        return "", -1, -1
    hzr_lp = hzr_pass.lower()
    hzr_bp = -1
    for hzr_t in hzr_qterms:
        if hzr_t and hzr_t.lower() in hzr_lp:
            hzr_bp = hzr_lp.find(hzr_t.lower())
            break
    if hzr_bp < 0:
        hzr_ep = min(len(hzr_pass), 48)
        return hzr_pass[0:hzr_ep], 0, hzr_ep
    hzr_sp = max(0, hzr_bp - 10)
    hzr_ep = min(len(hzr_pass), hzr_bp + 42)
    return hzr_pass[hzr_sp:hzr_ep], hzr_sp, hzr_ep


def hzr_select_entries(
    hzr_hits: Sequence[HazardSopRecallHit],
    hzr_imap: Dict[str, HazardSopCatalogItem],
    hzr_smap: Dict[str, HazardSopResolvedSignal],
    hzr_limit: int,
) -> Tuple[List[HazardSopRankedEntry], str]:
    hzr_lgs = [(h.hzr_rrf * 30.0) + hzr_imap[h.sop_id].hzr_base_score for h in hzr_hits]
    hzr_prs = hzr_stable_softmax(hzr_lgs, hzr_temp=1.0)
    hzr_res: List[HazardSopRankedEntry] = []
    hzr_ans: List[str] = []
    for hzr_idx, hzr_hit in enumerate(hzr_hits[:hzr_limit]):
        sop_chunk = hzr_imap[hzr_hit.sop_id]
        hzr_sig = hzr_smap[hzr_hit.sop_id]
        hzr_pass = str(sop_chunk.hzr_meta.get("passage", sop_chunk.sopdoc_title))
        hzr_qt, hzr_qs, hzr_qe = hzr_extract_verbatim_quote(hzr_pass, hzr_hit.hzr_matched)
        if hzr_qt and hzr_pass[hzr_qs:hzr_qe] == hzr_qt:
            hzr_ans.append(f"[{sop_chunk.sop_id}] {hzr_qt}")
        hzr_res.append(
            HazardSopRankedEntry(
                sop_id=sop_chunk.sop_id,
                sopdoc_title=sop_chunk.sopdoc_title,
                hazard_class=sop_chunk.hazard_class,
                hzr_score=hzr_lgs[hzr_idx],
                hzr_prob=hzr_prs[hzr_idx],
                hzr_sig_val=hzr_sig.hzr_canon_val,
                hzr_sig_src=hzr_sig.hzr_src_kind,
                hzr_fb_reason=hzr_sig.hzr_fb_reason,
                hzr_dec_reason="HZR_GROUNDED_CITATION",
                hzr_quote=hzr_qt,
                hzr_qstart=hzr_qs,
                hzr_qend=hzr_qe,
            )
        )
    return hzr_res, " ; ".join(hzr_ans)

