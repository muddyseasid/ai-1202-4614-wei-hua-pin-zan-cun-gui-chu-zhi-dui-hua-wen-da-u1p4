import json
import sqlite3
from typing import Any, Dict, List, Sequence

from labhazard.sop_repository.contracts import HazardSopCatalogItem, HazardSopEditionRecord, HazardSopStageSummary
from labhazard.sop_repository.sop_revisions import (
    hzr_deserialize_catalog,
    hzr_serialize_catalog,
    hzr_validate_stage_rows,
)


class HazardSopCatalogConflictError(RuntimeError):
    pass


class HazardSopCatalogService:
    def __init__(self, hzr_conn: sqlite3.Connection) -> None:
        self._hzr_conn = hzr_conn

    def current_hzr_cat_gen(self) -> int:
        hzr_row = self._hzr_conn.execute(
            "SELECT hzr_generation FROM hzr_edition_ledger WHERE hzr_domain_slot = ?",
            ("catalog",),
        ).fetchone()
        return int(hzr_row[0]) if hzr_row else 1

    def list_hzr_items(self) -> List[HazardSopCatalogItem]:
        hzr_rows = self._hzr_conn.execute(
            "SELECT sop_id, sopdoc_title, hazard_class, sopdoc_code, sopdoc_tags_json, review_confidence, "
            "hzr_base_score, sopdoc_exp_pos, sopdoc_is_new, hzr_win_start, hzr_win_end, sopdoc_meta_json "
            "FROM hzr_active_sopdocs ORDER BY sop_id ASC"
        ).fetchall()
        return [
            HazardSopCatalogItem(
                sop_id=r[0],
                sopdoc_title=r[1],
                hazard_class=r[2],
                sopdoc_code=r[3],
                hzr_tags=tuple(json.loads(r[4])),
                review_confidence=float(r[5]),
                hzr_base_score=float(r[6]),
                sopdoc_exp_pos=int(r[7]),
                sopdoc_is_new=bool(r[8]),
                hzr_win_start=r[9],
                hzr_win_end=r[10],
                hzr_meta=json.loads(r[11]),
            )
            for r in hzr_rows
        ]

    def stage_hzr_batch(self, hzr_batch_id: str, hzr_rows: Sequence[Dict[str, Any]], hzr_at: str) -> HazardSopStageSummary:
        hzr_bid = hzr_batch_id.strip()
        if not hzr_bid:
            raise ValueError("HZR_EMPTY_BATCH_ID")
        hzr_ok, hzr_bad = hzr_validate_stage_rows(hzr_rows)
        with self._hzr_conn:
            self._hzr_conn.execute("DELETE FROM hzr_staged_sopdocs WHERE hzr_batch_id = ?", (hzr_bid,))
            for sop_chunk in hzr_ok:
                self._hzr_conn.execute(
                    "INSERT INTO hzr_staged_sopdocs (hzr_batch_id, sop_id, hzr_snapshot_json, hzr_updated_at) "
                    "VALUES (?, ?, ?, ?)",
                    (hzr_bid, sop_chunk.sop_id, json.dumps(sop_chunk.serialize_hzr_item(), ensure_ascii=False), hzr_at),
                )
        return HazardSopStageSummary(hzr_batch_id=hzr_bid, hzr_accepted_n=len(hzr_ok), hzr_rejected_rows=tuple(hzr_bad))

    def _save_hzr_snapshot(self, hzr_gen: int, hzr_act: str, hzr_at: str) -> HazardSopEditionRecord:
        hzr_cur = self.list_hzr_items()
        hzr_blob = hzr_serialize_catalog(hzr_cur)
        self._hzr_conn.execute(
            "INSERT OR REPLACE INTO hzr_catalog_snapshots (hzr_generation, hzr_source_action, hzr_updated_at, hzr_snapshot_json) "
            "VALUES (?, ?, ?, ?)",
            (hzr_gen, hzr_act, hzr_at, hzr_blob),
        )
        return HazardSopEditionRecord(hzr_generation=hzr_gen, hzr_item_n=len(hzr_cur), hzr_source_action=hzr_act, hzr_pub_at=hzr_at)

    def _upsert_hzr_row(self, sop_chunk: HazardSopCatalogItem) -> None:
        self._hzr_conn.execute(
            "INSERT INTO hzr_active_sopdocs "
            "(sop_id, sopdoc_title, hazard_class, sopdoc_code, sopdoc_tags_json, review_confidence, "
            "hzr_base_score, sopdoc_exp_pos, sopdoc_is_new, hzr_win_start, hzr_win_end, sopdoc_meta_json) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(sop_id) DO UPDATE SET "
            "sopdoc_title=excluded.sopdoc_title, hazard_class=excluded.hazard_class, sopdoc_code=excluded.sopdoc_code, "
            "sopdoc_tags_json=excluded.sopdoc_tags_json, review_confidence=excluded.review_confidence, "
            "hzr_base_score=excluded.hzr_base_score, sopdoc_exp_pos=excluded.sopdoc_exp_pos, "
            "sopdoc_is_new=excluded.sopdoc_is_new, hzr_win_start=excluded.hzr_win_start, "
            "hzr_win_end=excluded.hzr_win_end, sopdoc_meta_json=excluded.sopdoc_meta_json",
            (
                sop_chunk.sop_id,
                sop_chunk.sopdoc_title,
                sop_chunk.hazard_class,
                sop_chunk.sopdoc_code,
                json.dumps(list(sop_chunk.hzr_tags), ensure_ascii=False),
                sop_chunk.review_confidence,
                sop_chunk.hzr_base_score,
                sop_chunk.sopdoc_exp_pos,
                1 if sop_chunk.sopdoc_is_new else 0,
                sop_chunk.hzr_win_start,
                sop_chunk.hzr_win_end,
                json.dumps(sop_chunk.hzr_meta, ensure_ascii=False),
            ),
        )

    def publish_hzr_batch(self, hzr_batch_id: str, hzr_exp_gen: int, hzr_at: str) -> HazardSopEditionRecord:
        hzr_live = self.current_hzr_cat_gen()
        if int(hzr_exp_gen) != hzr_live:
            raise HazardSopCatalogConflictError(f"HZR_STALE_GENERATION: expected={hzr_exp_gen} live={hzr_live}")
        hzr_staged = self._hzr_conn.execute(
            "SELECT hzr_snapshot_json FROM hzr_staged_sopdocs WHERE hzr_batch_id = ? ORDER BY sop_id ASC",
            (hzr_batch_id,),
        ).fetchall()
        if not hzr_staged:
            raise ValueError(f"HZR_EMPTY_STAGE_BATCH: {hzr_batch_id}")
        with self._hzr_conn:
            hzr_has = self._hzr_conn.execute("SELECT 1 FROM hzr_catalog_snapshots WHERE hzr_generation = ?", (hzr_live,)).fetchone()
            if hzr_has is None:
                self._save_hzr_snapshot(hzr_live, "baseline", hzr_at)
            for (hzr_pstr,) in hzr_staged:
                sop_chunk = hzr_deserialize_catalog("[" + hzr_pstr + "]")[0]
                self._upsert_hzr_row(sop_chunk)
            self._hzr_conn.execute("DELETE FROM hzr_staged_sopdocs WHERE hzr_batch_id = ?", (hzr_batch_id,))
            hzr_next = hzr_live + 1
            self._hzr_conn.execute(
                "UPDATE hzr_edition_ledger SET hzr_generation = ?, hzr_updated_at = ? WHERE hzr_domain_slot = ?",
                (hzr_next, hzr_at, "catalog"),
            )
            return self._save_hzr_snapshot(hzr_next, f"publish:{hzr_batch_id}", hzr_at)

    def restore_hzr_generation(self, hzr_target_gen: int, hzr_exp_gen: int, hzr_at: str) -> HazardSopEditionRecord:
        hzr_live = self.current_hzr_cat_gen()
        if int(hzr_exp_gen) != hzr_live:
            raise HazardSopCatalogConflictError(f"HZR_STALE_GENERATION: expected={hzr_exp_gen} live={hzr_live}")
        hzr_snap = self._hzr_conn.execute(
            "SELECT hzr_snapshot_json FROM hzr_catalog_snapshots WHERE hzr_generation = ?",
            (int(hzr_target_gen),),
        ).fetchone()
        if hzr_snap is None:
            raise ValueError(f"HZR_UNKNOWN_SNAPSHOT: {hzr_target_gen}")
        sop_chunks = hzr_deserialize_catalog(hzr_snap[0])
        with self._hzr_conn:
            self._hzr_conn.execute("DELETE FROM hzr_active_sopdocs")
            for sop_chunk in sop_chunks:
                self._upsert_hzr_row(sop_chunk)
            hzr_next = hzr_live + 1
            self._hzr_conn.execute(
                "UPDATE hzr_edition_ledger SET hzr_generation = ?, hzr_updated_at = ? WHERE hzr_domain_slot = ?",
                (hzr_next, hzr_at, "catalog"),
            )
            return self._save_hzr_snapshot(hzr_next, f"restore:{hzr_target_gen}", hzr_at)
