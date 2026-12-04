import sqlite3
from typing import Any, Dict, List, Sequence

from labhazard.sop_repository.contracts import HazardSopCatalogItem
from labhazard.revision_tracker.contracts import HazardSopSignalBundle, HazardSopTelemetryPoint
from labhazard.revision_tracker.audit_signals import (
    hzr_compute_srm_guardrail,
    hzr_convert_to_canonical_unit,
    hzr_resolve_point_in_time_signals,
)


class HazardSopTelemetryService:
    def __init__(self, hzr_conn: sqlite3.Connection) -> None:
        self._hzr_conn = hzr_conn

    def current_hzr_tel_gen(self) -> int:
        hzr_row = self._hzr_conn.execute(
            "SELECT hzr_generation FROM hzr_edition_ledger WHERE hzr_domain_slot = ?",
            ("telemetry",),
        ).fetchone()
        return int(hzr_row[0]) if hzr_row else 1

    def active_hzr_schema(self) -> str:
        hzr_row = self._hzr_conn.execute(
            "SELECT hzr_state_json FROM hzr_runtime_state WHERE hzr_state_key = ?",
            ("hzr_telemetry_schema",),
        ).fetchone()
        return str(hzr_row[0]) if hzr_row else "v2"

    def list_hzr_points(self) -> List[HazardSopTelemetryPoint]:
        hzr_rows = self._hzr_conn.execute(
            "SELECT sop_id, hzr_obs_val, hzr_obs_unit, hzr_schema_ver, hzr_sampled_at, hzr_arrived_at, hzr_exp_arm, hzr_arm_impr, hzr_arm_fail "
            "FROM hzr_telemetry_feed ORDER BY hzr_sampled_at ASC, hzr_arrived_at ASC"
        ).fetchall()
        return [
            HazardSopTelemetryPoint(
                sop_id=r[0],
                hzr_obs_val=float(r[1]),
                hzr_obs_unit=r[2],
                hzr_schema_ver=r[3],
                hzr_sampled_at=r[4],
                hzr_arrived_at=r[5],
                hzr_exp_arm=r[6],
                hzr_arm_impr=int(r[7]),
                hzr_arm_fail=int(r[8]),
            )
            for r in hzr_rows
        ]

    def ingest_hzr_point(self, hzr_payload: Dict[str, Any], hzr_at: str) -> Dict[str, Any]:
        hzr_tid = str(hzr_payload.get("sop_id", hzr_payload.get("item_id", ""))).strip()
        hzr_u = str(hzr_payload.get("unit", "score")).strip()
        hzr_sv = str(hzr_payload.get("schema_ver", "v2")).strip()
        hzr_sa = str(hzr_payload.get("sampled_at", hzr_at)).strip()
        hzr_ia = str(hzr_payload.get("ingested_at", hzr_at)).strip()
        hzr_rv = float(hzr_payload.get("value", hzr_payload.get("raw_value", 0.0)))
        hzr_cv, hzr_cu = hzr_convert_to_canonical_unit(hzr_rv, hzr_u)
        hzr_arm = str(hzr_payload.get("arm", "")).strip()
        hzr_exp = int(hzr_payload.get("exposures", 0))
        hzr_fl = int(hzr_payload.get("failures", 0))
        if not hzr_tid:
            raise ValueError("HZR_MISSING_TELEMETRY_ID")
        with self._hzr_conn:
            self._hzr_conn.execute(
                "INSERT INTO hzr_telemetry_feed "
                "(sop_id, hzr_obs_val, hzr_obs_unit, hzr_schema_ver, hzr_sampled_at, hzr_arrived_at, hzr_exp_arm, hzr_arm_impr, hzr_arm_fail) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (hzr_tid, hzr_rv, hzr_u, hzr_sv, hzr_sa, hzr_ia, hzr_arm, hzr_exp, hzr_fl),
            )
            self._hzr_conn.execute(
                "INSERT INTO hzr_runtime_state (hzr_state_key, hzr_state_json, hzr_updated_at) VALUES (?, ?, ?) "
                "ON CONFLICT(hzr_state_key) DO UPDATE SET hzr_state_json=excluded.hzr_state_json, hzr_updated_at=excluded.hzr_updated_at",
                ("hzr_telemetry_schema", hzr_sv, hzr_at),
            )
            self._hzr_conn.execute(
                "UPDATE hzr_edition_ledger SET hzr_generation = hzr_generation + 1, hzr_updated_at = ? WHERE hzr_domain_slot = ?",
                (hzr_at, "telemetry"),
            )
        return {
            "sop_id": hzr_tid,
            "canonical_value": hzr_cv,
            "canonical_unit": hzr_cu,
            "schema_ver": hzr_sv,
            "telemetry_generation": self.current_hzr_tel_gen(),
        }

    def resolve_hzr_bundle(self, sop_chunks: Sequence[HazardSopCatalogItem], hzr_at: str) -> HazardSopSignalBundle:
        hzr_readings = self.list_hzr_points()
        hzr_res = hzr_resolve_point_in_time_signals(sop_chunks, hzr_readings, hzr_at)
        hzr_grd = hzr_compute_srm_guardrail(hzr_readings, hzr_at)
        return HazardSopSignalBundle(
            hzr_tel_gen=self.current_hzr_tel_gen(),
            hzr_active_schema=self.active_hzr_schema(),
            hzr_signals=hzr_res,
            hzr_guardrail=hzr_grd,
        )
