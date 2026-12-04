import json
import sqlite3
from typing import Any, Dict, List, Optional, Sequence

from labhazard.sop_repository.contracts import HazardSopCatalogItem
from labhazard.role_permission_gate.contracts import (
    HazardSopAccessGrant,
    HazardSopRestrictionRule,
    HazardSopVisibilitySnapshot,
)
from labhazard.role_permission_gate.lab_acl import hzr_evaluate_visibility


class HazardSopRestrictionService:
    def __init__(self, hzr_conn: sqlite3.Connection) -> None:
        self._hzr_conn = hzr_conn

    def current_hzr_rest_gen(self) -> int:
        hzr_row = self._hzr_conn.execute(
            "SELECT hzr_generation FROM hzr_edition_ledger WHERE hzr_domain_slot = ?",
            ("restriction",),
        ).fetchone()
        return int(hzr_row[0]) if hzr_row else 1

    def list_hzr_restrictions(self) -> List[HazardSopRestrictionRule]:
        hzr_rows = self._hzr_conn.execute(
            "SELECT sop_id, hzr_block_reason, hzr_win_start, hzr_win_end, hzr_is_blocked "
            "FROM hzr_restriction_rules ORDER BY sop_id ASC, hzr_win_start ASC"
        ).fetchall()
        return [
            HazardSopRestrictionRule(
                sop_id=r[0],
                hzr_block_reason=r[1],
                hzr_win_start=r[2],
                hzr_win_end=r[3],
                hzr_is_blocked=bool(r[4]),
            )
            for r in hzr_rows
        ]

    def set_hzr_restriction(self, hzr_payload: Dict[str, Any], hzr_at: str) -> Dict[str, Any]:
        hzr_tid = str(hzr_payload.get("sop_id", hzr_payload.get("item_id", ""))).strip()
        hzr_rc = str(hzr_payload.get("reason", hzr_payload.get("reason_code", "HZR_MANUAL_HOLD"))).strip()
        hzr_ws = str(hzr_payload.get("win_start", "2026-01-01T00:00:00Z")).strip()
        hzr_we = str(hzr_payload.get("win_end", "2027-01-01T00:00:00Z")).strip()
        hzr_sp = bool(hzr_payload.get("suspended", True))
        if not hzr_tid or hzr_we <= hzr_ws:
            raise ValueError("HZR_INVALID_RESTRICTION")
        with self._hzr_conn:
            self._hzr_conn.execute(
                "INSERT INTO hzr_restriction_rules (sop_id, hzr_block_reason, hzr_win_start, hzr_win_end, hzr_is_blocked) "
                "VALUES (?, ?, ?, ?, ?) "
                "ON CONFLICT(sop_id, hzr_win_start) DO UPDATE SET "
                "hzr_block_reason=excluded.hzr_block_reason, hzr_win_end=excluded.hzr_win_end, hzr_is_blocked=excluded.hzr_is_blocked",
                (hzr_tid, hzr_rc, hzr_ws, hzr_we, 1 if hzr_sp else 0),
            )
            self._hzr_conn.execute(
                "UPDATE hzr_edition_ledger SET hzr_generation = hzr_generation + 1, hzr_updated_at = ? WHERE hzr_domain_slot = ?",
                (hzr_at, "restriction"),
            )
        return {"sop_id": hzr_tid, "suspended": hzr_sp, "restriction_generation": self.current_hzr_rest_gen()}

    def upsert_hzr_grant(self, hzr_payload: Dict[str, Any], hzr_at: str) -> Dict[str, Any]:
        hzr_uid = str(hzr_payload.get("user_id", "")).strip()
        hzr_ten = str(hzr_payload.get("tenant", "")).strip()
        hzr_rol = str(hzr_payload.get("role", "")).strip()
        hzr_ws = str(hzr_payload.get("win_start", "2026-01-01T00:00:00Z")).strip()
        hzr_we = str(hzr_payload.get("win_end", "2027-01-01T00:00:00Z")).strip()
        hzr_rev = bool(hzr_payload.get("revoked", False))
        if not hzr_uid or hzr_we <= hzr_ws:
            raise ValueError("HZR_INVALID_GRANT")
        hzr_k = f"hzr_grant:{hzr_uid}"
        hzr_doc = json.dumps(
            {"user_id": hzr_uid, "tenant": hzr_ten, "role": hzr_rol, "win_start": hzr_ws, "win_end": hzr_we, "revoked": hzr_rev},
            ensure_ascii=False,
        )
        with self._hzr_conn:
            self._hzr_conn.execute(
                "INSERT INTO hzr_runtime_state (hzr_state_key, hzr_state_json, hzr_updated_at) VALUES (?, ?, ?) "
                "ON CONFLICT(hzr_state_key) DO UPDATE SET hzr_state_json=excluded.hzr_state_json, hzr_updated_at=excluded.hzr_updated_at",
                (hzr_k, hzr_doc, hzr_at),
            )
            self._hzr_conn.execute(
                "UPDATE hzr_edition_ledger SET hzr_generation = hzr_generation + 1, hzr_updated_at = ? WHERE hzr_domain_slot = ?",
                (hzr_at, "restriction"),
            )
        return {"user_id": hzr_uid, "revoked": hzr_rev, "restriction_generation": self.current_hzr_rest_gen()}

    def get_hzr_grant(self, hzr_uid: Optional[str]) -> Optional[HazardSopAccessGrant]:
        if not hzr_uid:
            return None
        hzr_row = self._hzr_conn.execute(
            "SELECT hzr_state_json FROM hzr_runtime_state WHERE hzr_state_key = ?",
            (f"hzr_grant:{hzr_uid}",),
        ).fetchone()
        if hzr_row is None:
            return None
        hzr_d = json.loads(hzr_row[0])
        return HazardSopAccessGrant(
            hzr_user_id=str(hzr_d["user_id"]),
            hzr_tenant=str(hzr_d["tenant"]),
            hzr_role=str(hzr_d["role"]),
            hzr_win_start=str(hzr_d["win_start"]),
            hzr_win_end=str(hzr_d["win_end"]),
            hzr_revoked=bool(hzr_d["revoked"]),
        )

    def evaluate_hzr_items(
        self,
        sop_chunks: Sequence[HazardSopCatalogItem],
        hzr_at: str,
        hzr_uid: Optional[str] = None,
    ) -> HazardSopVisibilitySnapshot:
        hzr_gr = self.get_hzr_grant(hzr_uid)
        hzr_vids, hzr_blk, hzr_am, hzr_mr = hzr_evaluate_visibility(
            sop_chunks, self.list_hzr_restrictions(), hzr_at, hzr_grant=hzr_gr
        )
        return HazardSopVisibilitySnapshot(
            hzr_rest_gen=self.current_hzr_rest_gen(),
            hzr_visible_ids=tuple(hzr_vids),
            hzr_blocked=tuple(hzr_blk),
            hzr_all_masked=hzr_am,
            hzr_mask_reason=hzr_mr,
        )
