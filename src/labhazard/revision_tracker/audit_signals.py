from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
import math
from typing import Dict, List, Sequence, Tuple

from labhazard.sop_repository.contracts import HazardSopCatalogItem
from labhazard.revision_tracker.contracts import (
    HazardSopGuardrailSummary,
    HazardSopResolvedSignal,
    HazardSopTelemetryPoint,
)

_HZR_PRI_UNIT = "score"
_HZR_ALT_UNIT = "pct"
_HZR_ALT_SCALE = Decimal("0.0100000000")


def hzr_convert_to_canonical_unit(hzr_val: float, hzr_unit: str) -> Tuple[float, str]:
    hzr_cu = hzr_unit.strip()
    hzr_dv = Decimal(str(hzr_val))
    if hzr_cu == _HZR_PRI_UNIT:
        hzr_q = hzr_dv.quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP)
        return float(hzr_q), _HZR_PRI_UNIT
    if hzr_cu == _HZR_ALT_UNIT:
        hzr_c = (hzr_dv * _HZR_ALT_SCALE).quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP)
        return float(hzr_c), _HZR_PRI_UNIT
    raise ValueError(f"HZR_UNSUPPORTED_UNIT: {hzr_cu}")


def hzr_welford_standardize(hzr_vals: Dict[str, float], hzr_eps: float = 1e-9) -> Dict[str, float]:
    if not hzr_vals:
        return {}
    hzr_keys = sorted(hzr_vals)
    hzr_n = 0
    hzr_mu = 0.0
    hzr_m2 = 0.0
    for hzr_k in hzr_keys:
        hzr_x = float(hzr_vals[hzr_k])
        hzr_n += 1
        hzr_d1 = hzr_x - hzr_mu
        hzr_mu += hzr_d1 / hzr_n
        hzr_d2 = hzr_x - hzr_mu
        hzr_m2 += hzr_d1 * hzr_d2
    hzr_var = max(0.0, hzr_m2 / hzr_n)
    hzr_den = math.sqrt(hzr_var + hzr_eps)
    return {hzr_k: (float(hzr_vals[hzr_k]) - hzr_mu) / hzr_den for hzr_k in hzr_keys}


def hzr_time_decay(hzr_samp_iso: str, hzr_at: str, hzr_hl_h: float = 24.0) -> float:
    hzr_t0 = datetime.fromisoformat(hzr_samp_iso.replace("Z", "+00:00"))
    hzr_t1 = datetime.fromisoformat(hzr_at.replace("Z", "+00:00"))
    hzr_age = max(0.0, (hzr_t1 - hzr_t0).total_seconds() / 3600.0)
    return math.exp(-math.log(2.0) * hzr_age / max(1.0, hzr_hl_h))


def hzr_compute_srm_guardrail(
    hzr_readings: Sequence[HazardSopTelemetryPoint],
    hzr_at: str,
) -> HazardSopGuardrailSummary:
    _ = (hzr_readings, hzr_at)
    return HazardSopGuardrailSummary()


def hzr_resolve_point_in_time_signals(
    sop_chunks: Sequence[HazardSopCatalogItem],
    hzr_readings: Sequence[HazardSopTelemetryPoint],
    hzr_at: str,
) -> Dict[str, HazardSopResolvedSignal]:
    hzr_latest: Dict[str, HazardSopTelemetryPoint] = {}
    hzr_late = set()
    for hzr_obs in hzr_readings:
        if hzr_obs.hzr_sampled_at <= hzr_at and hzr_obs.hzr_arrived_at <= hzr_at:
            hzr_prev = hzr_latest.get(hzr_obs.sop_id)
            if hzr_prev is None or (hzr_obs.hzr_sampled_at, hzr_obs.hzr_arrived_at) >= (hzr_prev.hzr_sampled_at, hzr_prev.hzr_arrived_at):
                hzr_latest[hzr_obs.sop_id] = hzr_obs
        else:
            hzr_late.add(hzr_obs.sop_id)

    hzr_nums: Dict[str, float] = {}
    hzr_st: Dict[str, Tuple[str, str, str, float]] = {}
    for sop_chunk in sorted(sop_chunks, key=lambda x: x.sop_id):
        hzr_obs = hzr_latest.get(sop_chunk.sop_id)
        if hzr_obs is not None:
            try:
                hzr_cv, _ = hzr_convert_to_canonical_unit(hzr_obs.hzr_obs_val, hzr_obs.hzr_obs_unit)
                hzr_dc = hzr_time_decay(hzr_obs.hzr_sampled_at, hzr_at)
                hzr_nums[sop_chunk.sop_id] = hzr_cv
                hzr_st[sop_chunk.sop_id] = ("telemetry_live", hzr_obs.hzr_schema_ver, "", hzr_dc)
                continue
            except ValueError:
                pass
        hzr_fbr = "HZR_TELEMETRY_LATE_FALLBACK" if sop_chunk.sop_id in hzr_late else "HZR_CATALOG_NOMINAL_FALLBACK"
        hzr_nums[sop_chunk.sop_id] = float(sop_chunk.review_confidence)
        hzr_st[sop_chunk.sop_id] = ("catalog_fallback", "nominal", hzr_fbr, 1.0)

    hzr_zmap = hzr_welford_standardize(hzr_nums)
    hzr_res: Dict[str, HazardSopResolvedSignal] = {}
    for hzr_iid in sorted(hzr_nums):
        hzr_sk, hzr_sv, hzr_fb, hzr_dc = hzr_st[hzr_iid]
        hzr_res[hzr_iid] = HazardSopResolvedSignal(
            sop_id=hzr_iid,
            hzr_canon_val=hzr_nums[hzr_iid],
            hzr_obs_unit=_HZR_PRI_UNIT,
            hzr_zscore=hzr_zmap.get(hzr_iid, 0.0),
            hzr_src_kind=hzr_sk,
            hzr_schema_ver=hzr_sv,
            hzr_fb_reason=hzr_fb,
            hzr_decay=hzr_dc,
        )
    return hzr_res
