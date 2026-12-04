from dataclasses import dataclass, field
from typing import Any, Dict


@dataclass(frozen=True)
class HazardSopTelemetryPoint:
    sop_id: str
    hzr_obs_val: float
    hzr_obs_unit: str
    hzr_schema_ver: str
    hzr_sampled_at: str
    hzr_arrived_at: str
    hzr_exp_arm: str = ""
    hzr_arm_impr: int = 0
    hzr_arm_fail: int = 0

    def serialize_hzr_point(self) -> Dict[str, Any]:
        return {
            "sop_id": self.sop_id,
            "raw_value": self.hzr_obs_val,
            "unit": self.hzr_obs_unit,
            "schema_ver": self.hzr_schema_ver,
            "sampled_at": self.hzr_sampled_at,
            "ingested_at": self.hzr_arrived_at,
            "arm": self.hzr_exp_arm,
            "exposures": self.hzr_arm_impr,
            "failures": self.hzr_arm_fail,
        }


@dataclass(frozen=True)
class HazardSopResolvedSignal:
    sop_id: str
    hzr_canon_val: float
    hzr_obs_unit: str
    hzr_zscore: float
    hzr_src_kind: str
    hzr_schema_ver: str
    hzr_fb_reason: str = ""
    hzr_decay: float = 1.0
    hzr_review_conf: float = 0.0
    hzr_support: float = 0.0
    hzr_trust_band: str = "HZR_TRUST_OBSERVABLE"
    hzr_doubtful: bool = False

    def serialize_hzr_signal(self) -> Dict[str, Any]:
        return {
            "sop_id": self.sop_id,
            "canonical_value": round(self.hzr_canon_val, 6),
            "unit": self.hzr_obs_unit,
            "z_score": round(self.hzr_zscore, 6),
            "source_kind": self.hzr_src_kind,
            "schema_ver": self.hzr_schema_ver,
            "fallback_reason": self.hzr_fb_reason,
            "decay_factor": round(self.hzr_decay, 6),
            "review_confidence": round(self.hzr_review_conf, 6),
            "trust_support": round(self.hzr_support, 6),
            "trust_band": self.hzr_trust_band,
            "doubtful": self.hzr_doubtful,
        }


@dataclass(frozen=True)
class HazardSopGuardrailSummary:
    hzr_ctrl_n: int = 0
    hzr_trt_n: int = 0
    hzr_trt_fail: int = 0
    hzr_chi2: float = 0.0
    hzr_fail_rate: float = 0.0
    hzr_breached: bool = False
    hzr_breach_msg: str = ""

    def serialize_hzr_guardrail(self) -> Dict[str, Any]:
        return {
            "control_exposures": self.hzr_ctrl_n,
            "treatment_exposures": self.hzr_trt_n,
            "treatment_failures": self.hzr_trt_fail,
            "srm_chi2": round(self.hzr_chi2, 6),
            "failure_rate": round(self.hzr_fail_rate, 6),
            "breached": self.hzr_breached,
            "breach_reason": self.hzr_breach_msg,
        }


@dataclass(frozen=True)
class HazardSopSignalBundle:
    hzr_tel_gen: int
    hzr_active_schema: str
    hzr_signals: Dict[str, HazardSopResolvedSignal] = field(default_factory=dict)
    hzr_guardrail: HazardSopGuardrailSummary = field(default_factory=HazardSopGuardrailSummary)

    def serialize_hzr_bundle(self) -> Dict[str, Any]:
        return {
            "telemetry_generation": self.hzr_tel_gen,
            "active_schema": self.hzr_active_schema,
            "signals": {k: v.serialize_hzr_signal() for k, v in sorted(self.hzr_signals.items())},
            "guardrail": self.hzr_guardrail.serialize_hzr_guardrail(),
        }
