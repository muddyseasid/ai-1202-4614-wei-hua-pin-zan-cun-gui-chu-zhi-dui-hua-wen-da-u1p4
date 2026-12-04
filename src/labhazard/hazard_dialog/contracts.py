from dataclasses import dataclass, field
from typing import Any, Dict, Tuple


@dataclass(frozen=True)
class HazardSopTermRule:
    hzr_rule_id: str
    hzr_alias_src: str
    hzr_canon_dst: str
    hzr_rule_prio: int
    hzr_equiv_grp: str
    hzr_eff_start: str
    hzr_eff_end: str

    def serialize_hzr_rule(self) -> Dict[str, Any]:
        return {
            "rule_id": self.hzr_rule_id,
            "source_phrase": self.hzr_alias_src,
            "canonical_phrase": self.hzr_canon_dst,
            "priority": self.hzr_rule_prio,
            "equiv_group": self.hzr_equiv_grp,
            "eff_start": self.hzr_eff_start,
            "eff_end": self.hzr_eff_end,
        }


@dataclass(frozen=True)
class HazardSopTokenSpan:
    hzr_surface: str
    hzr_normalized: str
    hzr_orig_start: int
    hzr_orig_end: int
    hzr_rewritten: str
    hzr_rule_id: str = ""

    def serialize_hzr_span(self) -> Dict[str, Any]:
        return {
            "surface": self.hzr_surface,
            "normalized": self.hzr_normalized,
            "orig_start": self.hzr_orig_start,
            "orig_end": self.hzr_orig_end,
            "rewritten": self.hzr_rewritten,
            "rule_id": self.hzr_rule_id,
        }


@dataclass(frozen=True)
class HazardSopOverlapWarning:
    hzr_alias_src: str
    hzr_first_rule: str
    hzr_second_rule: str
    hzr_ov_start: str
    hzr_ov_end: str

    def serialize_hzr_overlap(self) -> Dict[str, Any]:
        return {
            "source_phrase": self.hzr_alias_src,
            "first_rule_id": self.hzr_first_rule,
            "second_rule_id": self.hzr_second_rule,
            "overlap_start": self.hzr_ov_start,
            "overlap_end": self.hzr_ov_end,
        }


@dataclass(frozen=True)
class HazardSopParsedQuery:
    sopdoc_query: str
    hzr_norm_query: str
    hzr_rewritten_query: str
    hzr_lex_gen: int
    hzr_spans: Tuple[HazardSopTokenSpan, ...] = field(default_factory=tuple)
    hzr_terms: Tuple[str, ...] = field(default_factory=tuple)
    hzr_equiv_map: Dict[str, Tuple[str, ...]] = field(default_factory=dict)
    hzr_overlaps: Tuple[HazardSopOverlapWarning, ...] = field(default_factory=tuple)
    hzr_carryover: Tuple[str, ...] = field(default_factory=tuple)

    def serialize_hzr_query(self) -> Dict[str, Any]:
        return {
            "raw_text": self.sopdoc_query,
            "normalized_text": self.hzr_norm_query,
            "rewritten_text": self.hzr_rewritten_query,
            "lexicon_generation": self.hzr_lex_gen,
            "spans": [sp.serialize_hzr_span() for sp in self.hzr_spans],
            "expanded_terms": list(self.hzr_terms),
            "equivalence_classes": {k: list(v) for k, v in self.hzr_equiv_map.items()},
            "overlaps": [ow.serialize_hzr_overlap() for ow in self.hzr_overlaps],
            "context_carryover": list(self.hzr_carryover),
        }
