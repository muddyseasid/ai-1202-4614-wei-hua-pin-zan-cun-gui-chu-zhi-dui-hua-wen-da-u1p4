import re
import unicodedata
from typing import Dict, List, Sequence, Tuple

from labhazard.hazard_dialog.contracts import (
    HazardSopOverlapWarning,
    HazardSopTermRule,
    HazardSopTokenSpan,
)

_HZR_TOKEN_RE = re.compile(r"[0-9a-zA-Z\u4e00-\u9fff][0-9a-zA-Z\u4e00-\u9fff._/-]*")


def hzr_project_nfkc_offsets(sopdoc_query: str) -> Tuple[List[Tuple[int, int]], str, List[str]]:
    hzr_spans: List[Tuple[int, int]] = []
    hzr_chars: List[str] = []
    hzr_pos = 0
    hzr_len = len(sopdoc_query)
    while hzr_pos < hzr_len:
        hzr_end = hzr_pos + 1
        while hzr_end < hzr_len and unicodedata.combining(sopdoc_query[hzr_end]):
            hzr_end += 1
        hzr_cluster = sopdoc_query[hzr_pos:hzr_end]
        hzr_nfkc = unicodedata.normalize("NFKC", hzr_cluster)
        hzr_bare = "".join(ch for ch in hzr_nfkc if not unicodedata.combining(ch))
        hzr_low = hzr_bare.lower()
        for hzr_ch in hzr_low:
            hzr_chars.append(hzr_ch)
            hzr_spans.append((hzr_pos, hzr_end))
        hzr_pos = hzr_end
    return hzr_spans, "".join(hzr_chars), hzr_chars


def hzr_detect_rule_overlaps(hzr_rules: Sequence[HazardSopTermRule]) -> List[HazardSopOverlapWarning]:
    hzr_grouped: Dict[str, List[HazardSopTermRule]] = {}
    for hzr_rule in hzr_rules:
        _, hzr_k, _ = hzr_project_nfkc_offsets(hzr_rule.hzr_alias_src)
        hzr_grouped.setdefault(hzr_k.strip(), []).append(hzr_rule)
    hzr_warns: List[HazardSopOverlapWarning] = []
    for hzr_src in sorted(hzr_grouped):
        hzr_ord = sorted(hzr_grouped[hzr_src], key=lambda r: (r.hzr_eff_start, r.hzr_eff_end, r.hzr_rule_id))
        for hzr_i in range(len(hzr_ord)):
            hzr_l = hzr_ord[hzr_i]
            for hzr_j in range(hzr_i + 1, len(hzr_ord)):
                hzr_r = hzr_ord[hzr_j]
                if hzr_r.hzr_eff_start < hzr_l.hzr_eff_end and hzr_l.hzr_eff_start < hzr_r.hzr_eff_end:
                    if hzr_l.hzr_canon_dst != hzr_r.hzr_canon_dst:
                        hzr_warns.append(
                            HazardSopOverlapWarning(
                                hzr_alias_src=hzr_src,
                                hzr_first_rule=hzr_l.hzr_rule_id,
                                hzr_second_rule=hzr_r.hzr_rule_id,
                                hzr_ov_start=max(hzr_l.hzr_eff_start, hzr_r.hzr_eff_start),
                                hzr_ov_end=min(hzr_l.hzr_eff_end, hzr_r.hzr_eff_end),
                            )
                        )
    return hzr_warns


def hzr_build_equivalence_classes(hzr_rules: Sequence[HazardSopTermRule]) -> Dict[str, Tuple[str, ...]]:
    hzr_parent: Dict[str, str] = {}

    def hzr_find(hzr_node: str) -> str:
        while hzr_parent[hzr_node] != hzr_node:
            hzr_parent[hzr_node] = hzr_parent[hzr_parent[hzr_node]]
            hzr_node = hzr_parent[hzr_node]
        return hzr_node

    def hzr_unite(hzr_a: str, hzr_b: str) -> None:
        hzr_parent.setdefault(hzr_a, hzr_a)
        hzr_parent.setdefault(hzr_b, hzr_b)
        hzr_ra, hzr_rb = hzr_find(hzr_a), hzr_find(hzr_b)
        if hzr_ra != hzr_rb:
            if hzr_ra < hzr_rb:
                hzr_parent[hzr_rb] = hzr_ra
            else:
                hzr_parent[hzr_ra] = hzr_rb

    for hzr_rule in sorted(hzr_rules, key=lambda r: r.hzr_rule_id):
        _, hzr_sn, _ = hzr_project_nfkc_offsets(hzr_rule.hzr_alias_src)
        _, hzr_cn, _ = hzr_project_nfkc_offsets(hzr_rule.hzr_canon_dst)
        hzr_sc, hzr_cc = hzr_sn.strip(), hzr_cn.strip()
        if hzr_sc and hzr_cc:
            hzr_unite(hzr_sc, hzr_cc)
            if hzr_rule.hzr_equiv_grp:
                hzr_unite(hzr_rule.hzr_equiv_grp.lower(), hzr_cc)

    hzr_buckets: Dict[str, List[str]] = {}
    for hzr_node in sorted(hzr_parent):
        hzr_buckets.setdefault(hzr_find(hzr_node), []).append(hzr_node)
    hzr_classes: Dict[str, Tuple[str, ...]] = {}
    for hzr_members in hzr_buckets.values():
        hzr_sorted_m = tuple(sorted(set(hzr_members)))
        hzr_classes[hzr_sorted_m[0]] = hzr_sorted_m
    return hzr_classes


def hzr_select_best_rules(hzr_rules: Sequence[HazardSopTermRule], hzr_at: str) -> Dict[str, HazardSopTermRule]:
    hzr_active: Dict[str, List[HazardSopTermRule]] = {}
    for hzr_rule in hzr_rules:
        if hzr_rule.hzr_eff_start <= hzr_at < hzr_rule.hzr_eff_end:
            _, hzr_ns, _ = hzr_project_nfkc_offsets(hzr_rule.hzr_alias_src)
            hzr_key = hzr_ns.strip()
            if hzr_key:
                hzr_active.setdefault(hzr_key, []).append(hzr_rule)
    hzr_chosen: Dict[str, HazardSopTermRule] = {}
    for hzr_key, hzr_cands in hzr_active.items():
        hzr_ranked = sorted(hzr_cands, key=lambda r: (-r.hzr_rule_prio, r.hzr_rule_id))
        hzr_chosen[hzr_key] = hzr_ranked[0]
    return hzr_chosen


def hzr_rewrite_with_spans(
    sopdoc_query: str,
    hzr_active_map: Dict[str, HazardSopTermRule],
) -> Tuple[str, str, List[HazardSopTokenSpan], List[str]]:
    hzr_cspans, hzr_norm_txt, _ = hzr_project_nfkc_offsets(sopdoc_query)
    hzr_tok_spans: List[HazardSopTokenSpan] = []
    hzr_parts: List[str] = []
    hzr_exp: List[str] = []
    hzr_seen = set()

    for hzr_m in _HZR_TOKEN_RE.finditer(hzr_norm_txt):
        hzr_ns, hzr_ne = hzr_m.start(), hzr_m.end()
        if hzr_ns >= len(hzr_cspans) or hzr_ne - 1 >= len(hzr_cspans):
            continue
        hzr_os = hzr_cspans[hzr_ns][0]
        hzr_oe = hzr_cspans[hzr_ne - 1][1]
        hzr_surf = sopdoc_query[hzr_os:hzr_oe]
        hzr_tn = hzr_m.group(0)
        hzr_hit_rule = hzr_active_map.get(hzr_tn)
        if hzr_hit_rule is None:
            for hzr_sk in sorted(hzr_active_map, key=lambda k: (-len(k), k)):
                if hzr_sk in hzr_tn:
                    hzr_hit_rule = hzr_active_map[hzr_sk]
                    break
        if hzr_hit_rule is not None:
            _, hzr_cn, _ = hzr_project_nfkc_offsets(hzr_hit_rule.hzr_canon_dst)
            hzr_rw = hzr_cn.strip()
            hzr_rid = hzr_hit_rule.hzr_rule_id
        else:
            hzr_rw = hzr_tn
            hzr_rid = ""
        hzr_tok_spans.append(
            HazardSopTokenSpan(
                hzr_surface=hzr_surf,
                hzr_normalized=hzr_tn,
                hzr_orig_start=hzr_os,
                hzr_orig_end=hzr_oe,
                hzr_rewritten=hzr_rw,
                hzr_rule_id=hzr_rid,
            )
        )
        hzr_parts.append(hzr_rw)
        for hzr_w in hzr_rw.split():
            if hzr_w and hzr_w not in hzr_seen:
                hzr_seen.add(hzr_w)
                hzr_exp.append(hzr_w)
        if hzr_tn and hzr_tn not in hzr_seen:
            hzr_seen.add(hzr_tn)
            hzr_exp.append(hzr_tn)

    return hzr_norm_txt, " ".join(hzr_parts), hzr_tok_spans, hzr_exp


def hzr_merge_dialog_context(hzr_cur_terms: List[str], hzr_history: List[str]) -> Tuple[str, ...]:
    hzr_seen = set(hzr_cur_terms)
    hzr_carried: List[str] = []
    for hzr_prev in reversed(hzr_history[-3:]):
        _, hzr_norm_prev, _ = hzr_project_nfkc_offsets(hzr_prev)
        for hzr_piece in hzr_norm_prev.split():
            hzr_tok = hzr_piece.strip()
            if len(hzr_tok) >= 2 and hzr_tok not in hzr_seen:
                hzr_seen.add(hzr_tok)
                hzr_carried.append(hzr_tok)
            if len(hzr_carried) >= 4:
                return tuple(hzr_carried)
    return tuple(hzr_carried)

