import sqlite3
from typing import Any, Dict, List, Optional, Sequence

from labhazard.hazard_dialog.contracts import HazardSopParsedQuery, HazardSopTermRule
from labhazard.hazard_dialog.chemical_alias import (
    hzr_build_equivalence_classes,
    hzr_detect_rule_overlaps,
    hzr_merge_dialog_context,
    hzr_rewrite_with_spans,
    hzr_select_best_rules,
)


class HazardSopLexiconService:
    def __init__(self, hzr_conn: sqlite3.Connection) -> None:
        self._hzr_conn = hzr_conn

    def current_hzr_lex_gen(self) -> int:
        hzr_row = self._hzr_conn.execute(
            "SELECT hzr_generation FROM hzr_edition_ledger WHERE hzr_domain_slot = ?",
            ("lexicon",),
        ).fetchone()
        return int(hzr_row[0]) if hzr_row else 1

    def list_hzr_rules(self) -> List[HazardSopTermRule]:
        hzr_rows = self._hzr_conn.execute(
            "SELECT hzr_rule_id, hzr_alias_src, hzr_canon_dst, hzr_rule_prio, hzr_equiv_grp, hzr_eff_start, hzr_eff_end "
            "FROM hzr_lexicon_rules ORDER BY hzr_rule_prio DESC, hzr_rule_id ASC"
        ).fetchall()
        return [
            HazardSopTermRule(
                hzr_rule_id=r[0],
                hzr_alias_src=r[1],
                hzr_canon_dst=r[2],
                hzr_rule_prio=int(r[3]),
                hzr_equiv_grp=r[4],
                hzr_eff_start=r[5],
                hzr_eff_end=r[6],
            )
            for r in hzr_rows
        ]

    def upsert_hzr_rule(self, hzr_payload: Dict[str, Any], hzr_at: str) -> Dict[str, Any]:
        hzr_rid = str(hzr_payload.get("rule_id", "")).strip()
        hzr_src = str(hzr_payload.get("source", hzr_payload.get("source_phrase", ""))).strip()
        hzr_dst = str(hzr_payload.get("canonical", hzr_payload.get("canonical_phrase", ""))).strip()
        if not hzr_rid or not hzr_src or not hzr_dst:
            raise ValueError("HZR_INVALID_LEXICON_RULE")
        hzr_prio = int(hzr_payload.get("priority", 10))
        hzr_grp = str(hzr_payload.get("equiv_group", "")).strip()
        hzr_es = str(hzr_payload.get("eff_start", "2026-01-01T00:00:00Z")).strip()
        hzr_ee = str(hzr_payload.get("eff_end", "2027-01-01T00:00:00Z")).strip()
        if hzr_ee <= hzr_es:
            raise ValueError("HZR_INVALID_EFFECTIVE_WINDOW")
        with self._hzr_conn:
            self._hzr_conn.execute(
                "INSERT INTO hzr_lexicon_rules "
                "(hzr_rule_id, hzr_alias_src, hzr_canon_dst, hzr_rule_prio, hzr_equiv_grp, hzr_eff_start, hzr_eff_end) "
                "VALUES (?, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(hzr_rule_id) DO UPDATE SET "
                "hzr_alias_src=excluded.hzr_alias_src, hzr_canon_dst=excluded.hzr_canon_dst, "
                "hzr_rule_prio=excluded.hzr_rule_prio, hzr_equiv_grp=excluded.hzr_equiv_grp, "
                "hzr_eff_start=excluded.hzr_eff_start, hzr_eff_end=excluded.hzr_eff_end",
                (hzr_rid, hzr_src, hzr_dst, hzr_prio, hzr_grp, hzr_es, hzr_ee),
            )
            self._hzr_conn.execute(
                "UPDATE hzr_edition_ledger SET hzr_generation = hzr_generation + 1, hzr_updated_at = ? WHERE hzr_domain_slot = ?",
                (hzr_at, "lexicon"),
            )
        hzr_gen = self.current_hzr_lex_gen()
        hzr_ovs = hzr_detect_rule_overlaps(self.list_hzr_rules())
        return {
            "rule_id": hzr_rid,
            "lexicon_generation": hzr_gen,
            "overlap_count": len(hzr_ovs),
            "overlaps": [o.serialize_hzr_overlap() for o in hzr_ovs],
        }

    def parse_hzr_request(
        self,
        sopdoc_query: str,
        hzr_at: str,
        hzr_history: Optional[Sequence[str]] = None,
    ) -> HazardSopParsedQuery:
        hzr_rules = self.list_hzr_rules()
        hzr_amap = hzr_select_best_rules(hzr_rules, hzr_at)
        hzr_ntxt, hzr_rtxt, hzr_sp, hzr_exp = hzr_rewrite_with_spans(sopdoc_query, hzr_amap)
        hzr_carry = hzr_merge_dialog_context(hzr_exp, list(hzr_history or ()))
        for hzr_ct in hzr_carry:
            if hzr_ct not in hzr_exp:
                hzr_exp.append(hzr_ct)
        hzr_eq = hzr_build_equivalence_classes(hzr_rules)
        hzr_ovs = hzr_detect_rule_overlaps(hzr_rules)
        return HazardSopParsedQuery(
            sopdoc_query=sopdoc_query,
            hzr_norm_query=hzr_ntxt,
            hzr_rewritten_query=hzr_rtxt,
            hzr_lex_gen=self.current_hzr_lex_gen(),
            hzr_spans=tuple(hzr_sp),
            hzr_terms=tuple(hzr_exp),
            hzr_equiv_map=hzr_eq,
            hzr_overlaps=tuple(hzr_ovs),
            hzr_carryover=hzr_carry,
        )
