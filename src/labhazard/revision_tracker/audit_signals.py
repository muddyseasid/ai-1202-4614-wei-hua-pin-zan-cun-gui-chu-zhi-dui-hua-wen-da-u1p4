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


def hzr_confidence_support(
    hzr_catalog_conf: float,
    hzr_decay: float,
    hzr_src_kind: str,
    hzr_effective_conf: float | None = None,
    hzr_lo: float = 0.45,
    hzr_hi: float = 0.80,
) -> Tuple[float, str, bool]:
    """融合复核置信度与读数衰减，产出 0~1 的可信支撑分并给出可信档位。

    - 现场实测读数（telemetry_live）以最新读数作为“有效复核置信度”，并受时间衰减影响：
      复核证据随采样时刻远离查询时刻而减弱；目录基线置信度作为上限兜底，防止单条异常读数夸大可信度。
    - 目录回退值（catalog_fallback）无实时复核支撑，置信度按目录复核分折算。
    - 低于 ``hzr_lo`` 判为存疑（``suspect=True``），高于 ``hzr_hi`` 判为强支撑，其余为观察档。
    """
    hzr_base = max(0.0, min(1.0, float(hzr_catalog_conf)))
    hzr_dc = max(0.0, min(1.0, float(hzr_decay)))
    if hzr_src_kind == "telemetry_live":
        hzr_live = hzr_base if hzr_effective_conf is None else max(0.0, min(1.0, float(hzr_effective_conf)))
        # 有效复核置信度取实测与目录基线的较小者：骤降读数立即拉低支撑，虚高读数不得超过基线。
        hzr_eff = min(hzr_live, hzr_base)
        hzr_support = hzr_eff * (0.35 + 0.65 * hzr_dc)
    else:
        hzr_support = hzr_base * 0.85
    hzr_support = max(0.0, min(1.0, hzr_support))
    if hzr_support < hzr_lo:
        return hzr_support, "HZR_TRUST_DOUBTFUL", True
    if hzr_support >= hzr_hi:
        return hzr_support, "HZR_TRUST_STRONG", False
    return hzr_support, "HZR_TRUST_OBSERVABLE", False


def hzr_compute_srm_guardrail(
    hzr_readings: Sequence[HazardSopTelemetryPoint],
    hzr_at: str,
    hzr_fail_rate_cap: float = 0.20,
    hzr_min_impr: int = 8,
) -> HazardSopGuardrailSummary:
    """基于查询时刻已到达读数计算样本比例失衡（SRM）卡方与处理组失败率护栏。

    采样或到达晚于 ``hzr_at`` 的读数一律不计入当次护栏判定，避免未来信息泄漏。
    任一分组曝光量过低时不触发熔断（证据不足），仅返回可观测摘要。
    """
    hzr_arms: Dict[str, List[int]] = {}
    for hzr_obs in hzr_readings:
        if hzr_obs.hzr_sampled_at > hzr_at or hzr_obs.hzr_arrived_at > hzr_at:
            continue
        hzr_arm = hzr_obs.hzr_exp_arm.strip()
        if not hzr_arm:
            continue
        hzr_bucket = hzr_arms.setdefault(hzr_arm, [0, 0])
        hzr_bucket[0] += max(0, int(hzr_obs.hzr_arm_impr))
        hzr_bucket[1] += max(0, int(hzr_obs.hzr_arm_fail))

    if not hzr_arms:
        return HazardSopGuardrailSummary()

    hzr_sorted_arms = sorted(hzr_arms)
    hzr_ctrl_arm = "control" if "control" in hzr_arms else hzr_sorted_arms[0]
    hzr_trt_arm = "treatment" if "treatment" in hzr_arms else next(
        (a for a in hzr_sorted_arms if a != hzr_ctrl_arm), hzr_ctrl_arm
    )
    hzr_ctrl_n = hzr_arms.get(hzr_ctrl_arm, [0, 0])[0]
    hzr_trt_n, hzr_trt_fail = hzr_arms.get(hzr_trt_arm, [0, 0])
    hzr_total = hzr_ctrl_n + hzr_trt_n
    hzr_chi2 = 0.0
    hzr_msg = ""
    hzr_breached = False
    if hzr_total > 0 and hzr_ctrl_arm != hzr_trt_arm:
        hzr_exp = hzr_total / 2.0
        if hzr_exp > 0.0:
            hzr_chi2 = ((hzr_ctrl_n - hzr_exp) ** 2 + (hzr_trt_n - hzr_exp) ** 2) / hzr_exp
        if hzr_chi2 >= 3.841:
            hzr_breached = True
            hzr_msg = "HZR_SRM_SKEW_BREACH"
    hzr_fail_rate = (hzr_trt_fail / hzr_trt_n) if hzr_trt_n > 0 else 0.0
    if hzr_trt_n >= hzr_min_impr and hzr_fail_rate > hzr_fail_rate_cap:
        hzr_breached = True
        hzr_msg = f"{hzr_msg}|HZR_FAILURE_RATE_BREACH".strip("|")
    return HazardSopGuardrailSummary(
        hzr_ctrl_n=hzr_ctrl_n,
        hzr_trt_n=hzr_trt_n,
        hzr_trt_fail=hzr_trt_fail,
        hzr_chi2=hzr_chi2,
        hzr_fail_rate=hzr_fail_rate,
        hzr_breached=hzr_breached,
        hzr_breach_msg=hzr_msg,
    )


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
    hzr_st: Dict[str, Tuple[str, str, str, float, float]] = {}
    for sop_chunk in sorted(sop_chunks, key=lambda x: x.sop_id):
        hzr_obs = hzr_latest.get(sop_chunk.sop_id)
        if hzr_obs is not None:
            try:
                hzr_cv, _ = hzr_convert_to_canonical_unit(hzr_obs.hzr_obs_val, hzr_obs.hzr_obs_unit)
                hzr_dc = hzr_time_decay(hzr_obs.hzr_sampled_at, hzr_at)
                hzr_nums[sop_chunk.sop_id] = hzr_cv
                hzr_st[sop_chunk.sop_id] = (
                    "telemetry_live",
                    hzr_obs.hzr_schema_ver,
                    "",
                    hzr_dc,
                    float(sop_chunk.review_confidence),
                )
                continue
            except ValueError:
                pass
        hzr_fbr = "HZR_TELEMETRY_LATE_FALLBACK" if sop_chunk.sop_id in hzr_late else "HZR_CATALOG_NOMINAL_FALLBACK"
        hzr_nums[sop_chunk.sop_id] = float(sop_chunk.review_confidence)
        hzr_st[sop_chunk.sop_id] = (
            "catalog_fallback",
            "nominal",
            hzr_fbr,
            1.0,
            float(sop_chunk.review_confidence),
        )

    hzr_zmap = hzr_welford_standardize(hzr_nums)
    hzr_res: Dict[str, HazardSopResolvedSignal] = {}
    for hzr_iid in sorted(hzr_nums):
        hzr_sk, hzr_sv, hzr_fb, hzr_dc, hzr_rc = hzr_st[hzr_iid]
        hzr_eff = hzr_nums[hzr_iid] if hzr_sk == "telemetry_live" else None
        hzr_support, hzr_band, hzr_doubt = hzr_confidence_support(
            hzr_rc, hzr_dc, hzr_sk, hzr_effective_conf=hzr_eff
        )
        hzr_res[hzr_iid] = HazardSopResolvedSignal(
            sop_id=hzr_iid,
            hzr_canon_val=hzr_nums[hzr_iid],
            hzr_obs_unit=_HZR_PRI_UNIT,
            hzr_zscore=hzr_zmap.get(hzr_iid, 0.0),
            hzr_src_kind=hzr_sk,
            hzr_schema_ver=hzr_sv,
            hzr_fb_reason=hzr_fb,
            hzr_decay=hzr_dc,
            hzr_review_conf=hzr_rc,
            hzr_support=hzr_support,
            hzr_trust_band=hzr_band,
            hzr_doubtful=hzr_doubt,
        )
    return hzr_res
