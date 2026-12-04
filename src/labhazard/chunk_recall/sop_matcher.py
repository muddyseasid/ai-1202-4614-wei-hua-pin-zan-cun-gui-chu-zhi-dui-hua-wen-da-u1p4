import math
import re
from typing import Dict, List, Sequence, Tuple

from labhazard.sop_repository.contracts import HazardSopCatalogItem
from labhazard.chunk_recall.contracts import HazardSopRecallHit, HazardSopRecallResult

_HZR_DOC_TOK_RE = re.compile(r"[0-9a-zA-Z\u4e00-\u9fff]+")


def hzr_doc_tokens(sop_chunk: HazardSopCatalogItem) -> List[str]:
    hzr_pass = str(sop_chunk.hzr_meta.get("passage", ""))
    hzr_comb = f"{sop_chunk.sopdoc_title} {sop_chunk.sopdoc_code} {' '.join(sop_chunk.hzr_tags)} {hzr_pass}".lower()
    hzr_base = _HZR_DOC_TOK_RE.findall(hzr_comb)
    hzr_pcs = list(hzr_base)
    for hzr_tk in hzr_base:
        if any("\u4e00" <= ch <= "\u9fff" for ch in hzr_tk) and len(hzr_tk) >= 2:
            for hzr_bi in range(len(hzr_tk) - 1):
                hzr_pcs.append(hzr_tk[hzr_bi:hzr_bi + 2])
    return hzr_pcs


def hzr_query_subterms(hzr_terms: Sequence[str]) -> List[str]:
    hzr_out: List[str] = []
    hzr_seen = set()
    for hzr_tm in hzr_terms:
        hzr_cl = hzr_tm.lower().strip()
        if hzr_cl and hzr_cl not in hzr_seen:
            hzr_seen.add(hzr_cl)
            hzr_out.append(hzr_cl)
        if any("\u4e00" <= ch <= "\u9fff" for ch in hzr_cl) and len(hzr_cl) >= 2:
            for hzr_bi in range(len(hzr_cl) - 1):
                hzr_bg = hzr_cl[hzr_bi:hzr_bi + 2]
                if hzr_bg not in hzr_seen:
                    hzr_seen.add(hzr_bg)
                    hzr_out.append(hzr_bg)
    return hzr_out


def hzr_bm25_scores(
    sop_chunks: Sequence[HazardSopCatalogItem],
    hzr_qterms: Sequence[str],
    hzr_bscale: float = 1.0,
) -> Tuple[Dict[str, float], Dict[str, Tuple[str, ...]]]:
    hzr_ndocs = len(sop_chunks)
    if hzr_ndocs == 0:
        return {}, {}
    hzr_exp_q = hzr_query_subterms(hzr_qterms)
    hzr_tok_map = {it.sop_id: hzr_doc_tokens(it) for it in sop_chunks}
    hzr_avg = sum(len(t) for t in hzr_tok_map.values()) / float(hzr_ndocs)
    if hzr_avg <= 0.0:
        return {}, {}
    hzr_df: Dict[str, int] = {}
    for hzr_tlist in hzr_tok_map.values():
        for hzr_ut in set(hzr_tlist):
            hzr_df[hzr_ut] = hzr_df.get(hzr_ut, 0) + 1

    hzr_scores: Dict[str, float] = {}
    hzr_m_map: Dict[str, Tuple[str, ...]] = {}
    for sop_chunk in sop_chunks:
        hzr_dtoks = hzr_tok_map[sop_chunk.sop_id]
        hzr_dlen = len(hzr_dtoks)
        hzr_tf: Dict[str, int] = {}
        for hzr_t in hzr_dtoks:
            hzr_tf[hzr_t] = hzr_tf.get(hzr_t, 0) + 1
        hzr_tot = 0.0
        hzr_matched: List[str] = []
        hzr_blob = f"{sop_chunk.sopdoc_title} {sop_chunk.sopdoc_code} {' '.join(sop_chunk.hzr_tags)} {sop_chunk.hzr_meta.get('passage', '')}".lower()
        for hzr_qt in hzr_exp_q:
            hzr_fr = hzr_tf.get(hzr_qt, 0)
            if hzr_fr == 0 and hzr_qt in hzr_blob:
                hzr_fr = 1
            if hzr_fr > 0:
                hzr_matched.append(hzr_qt)
                hzr_dfv = hzr_df.get(hzr_qt, 1)
                hzr_idf = math.log(1.0 + (hzr_ndocs - hzr_dfv + 0.5) / (hzr_dfv + 0.5))
                hzr_den = hzr_fr + 1.5 * (0.25 + 0.75 * (hzr_dlen / hzr_avg))
                hzr_tot += hzr_idf * (hzr_fr * 2.5) / hzr_den
        if hzr_tot > 0.0:
            hzr_scores[sop_chunk.sop_id] = hzr_tot * hzr_bscale
            hzr_m_map[sop_chunk.sop_id] = tuple(sorted(set(hzr_matched)))
    return hzr_scores, hzr_m_map


def hzr_secondary_channel_score(
    sop_chunk: HazardSopCatalogItem,
    hzr_qterms: Sequence[str],
    hzr_tzone: str,
    hzr_sscale: float = 1.0,
) -> Tuple[float, str]:
    hzr_pass = str(sop_chunk.hzr_meta.get("passage", "")).lower()
    hzr_cnt = sum(1 for t in hzr_qterms if t and t in hzr_pass)
    hzr_cov = hzr_cnt / float(max(1, len(hzr_qterms)))
    hzr_zb = 0.25 if (hzr_tzone and sop_chunk.hazard_class == hzr_tzone) else 0.0
    return (hzr_cov + hzr_zb) * hzr_sscale, "hzr_passage_grounding"


def hzr_ips_weight(hzr_exp_pos: int) -> float:
    hzr_p = max(1, int(hzr_exp_pos))
    hzr_prop = 1.0 / math.log2(hzr_p + 1.0)
    return min(2.0, 1.0 / hzr_prop)


def _hzr_dual_pass(
    hzr_vis_items: Sequence[HazardSopCatalogItem],
    hzr_qterms: Sequence[str],
    hzr_tzone: str,
    hzr_bscale: float,
    hzr_sscale: float,
    hzr_tier: int,
) -> List[HazardSopRecallHit]:
    hzr_pool = [it for it in hzr_vis_items if not hzr_tzone or it.hazard_class == hzr_tzone]
    if not hzr_pool:
        return []
    hzr_bmap, hzr_mmap = hzr_bm25_scores(hzr_pool, hzr_qterms, hzr_bscale=hzr_bscale)
    if not hzr_bmap:
        return []
    hzr_smap: Dict[str, float] = {}
    hzr_nmap: Dict[str, str] = {}
    for sop_chunk in hzr_pool:
        if sop_chunk.sop_id in hzr_bmap:
            hzr_sv, hzr_nt = hzr_secondary_channel_score(sop_chunk, hzr_qterms, hzr_tzone, hzr_sscale=hzr_sscale)
            hzr_smap[sop_chunk.sop_id] = hzr_sv
            hzr_nmap[sop_chunk.sop_id] = hzr_nt

    hzr_bord = sorted(hzr_bmap, key=lambda iid: (-hzr_bmap[iid], iid))
    hzr_sord = sorted(hzr_smap, key=lambda iid: (-hzr_smap[iid], iid))
    hzr_brk = {iid: idx + 1 for idx, iid in enumerate(hzr_bord)}
    hzr_srk = {iid: idx + 1 for idx, iid in enumerate(hzr_sord)}
    hzr_imap = {it.sop_id: it for it in hzr_pool}

    hzr_out: List[HazardSopRecallHit] = []
    for hzr_iid in hzr_bord:
        hzr_ra = hzr_brk[hzr_iid]
        hzr_rb = hzr_srk.get(hzr_iid, len(hzr_sord) + 1)
        hzr_rrf = (1.0 / (60.0 + hzr_ra)) + (1.0 / (60.0 + hzr_rb))
        hzr_iw = hzr_ips_weight(hzr_imap[hzr_iid].sopdoc_exp_pos)
        hzr_out.append(
            HazardSopRecallHit(
                sop_id=hzr_iid,
                hzr_bm25=hzr_bmap[hzr_iid],
                hzr_sec_raw=hzr_smap.get(hzr_iid, 0.0),
                hzr_rrf=hzr_rrf * (0.85 + 0.15 * hzr_iw),
                hzr_ips=hzr_iw,
                hzr_matched=hzr_mmap.get(hzr_iid, ()),
                hzr_ch_note=hzr_nmap.get(hzr_iid, "hzr_rrf"),
                hzr_tier=hzr_tier,
            )
        )
    hzr_out.sort(key=lambda h: (-h.hzr_rrf, h.sop_id))
    return hzr_out


def hzr_execute_recall(
    hzr_vis_items: Sequence[HazardSopCatalogItem],
    hzr_qterms: Sequence[str],
    hzr_tzone: str = "",
    hzr_all_masked: bool = False,
    hzr_mreason: str = "",
    hzr_bscale: float = 1.0,
    hzr_sscale: float = 1.0,
) -> HazardSopRecallResult:
    if hzr_all_masked:
        return HazardSopRecallResult(
            hzr_status=hzr_mreason or "HZR_ALL_MASKED",
            hzr_tier_used=0,
            hzr_trace=("hzr:all_candidates_masked",),
            hzr_hits=(),
        )
    if not hzr_vis_items:
        return HazardSopRecallResult(
            hzr_status="HZR_CORPUS_EMPTY",
            hzr_tier_used=0,
            hzr_trace=("hzr:visible_corpus_empty",),
            hzr_hits=(),
        )
    hzr_trc: List[str] = ["hzr:tier0_strict_visible_recall"]
    hzr_rhits = _hzr_dual_pass(hzr_vis_items, hzr_qterms, hzr_tzone, hzr_bscale, hzr_sscale, hzr_tier=0)

    if not hzr_rhits and hzr_tzone:
        hzr_rhits = _hzr_dual_pass(hzr_vis_items, hzr_qterms, "", hzr_bscale, hzr_sscale, hzr_tier=0)

    if not hzr_rhits:
        hzr_trc.append("hzr:zero_relevant_hits")
        return HazardSopRecallResult(
            hzr_status="HZR_ZERO_RELEVANT_HITS",
            hzr_tier_used=0,
            hzr_trace=tuple(hzr_trc),
            hzr_hits=(),
        )
    hzr_tu = hzr_rhits[0].hzr_tier
    hzr_code = "HZR_RELAXED_OK" if hzr_tu > 0 else "HZR_OK"
    return HazardSopRecallResult(
        hzr_status=hzr_code,
        hzr_tier_used=hzr_tu,
        hzr_trace=tuple(hzr_trc),
        hzr_hits=tuple(hzr_rhits),
    )
