"""危化品暂存柜处置对话问答后端服务包。"""

from labhazard.db_store import LabSafetyLedger, resolve_hzr_db_path
from labhazard.pipeline import HazardQaPipeline
from labhazard.seed_loader import load_hzr_baseline_seed, load_hzr_dirty_bundle

PACKAGE_NAME = "labhazard"
SERVICE_TITLE = "危化品暂存柜处置对话问答"
DEFAULT_PORT = 18253
DEFAULT_ENDPOINT = "/api/v1/guidance"
METRIC_FIELD = "review_confidence"
METRIC_UNIT = "score"
ALT_METRIC_UNIT = "pct"
ZONE_FIELD = "hazard_class"
ARCHETYPE_MODE = "dialog_rag"
RESULT_COLLECTION_KEY = "sop_citations"


def describe_hzr_package() -> dict[str, object]:
    """返回服务包元信息，便于自检与路由清单核对。"""
    return {
        "package": PACKAGE_NAME,
        "title": SERVICE_TITLE,
        "port": DEFAULT_PORT,
        "endpoint": DEFAULT_ENDPOINT,
        "metric": METRIC_FIELD,
        "unit": METRIC_UNIT,
        "zone_field": ZONE_FIELD,
        "mode": ARCHETYPE_MODE,
    }


__all__ = [
    "ARCHETYPE_MODE",
    "DEFAULT_ENDPOINT",
    "DEFAULT_PORT",
    "METRIC_FIELD",
    "METRIC_UNIT",
    "PACKAGE_NAME",
    "RESULT_COLLECTION_KEY",
    "SERVICE_TITLE",
    "ZONE_FIELD",
    "LabSafetyLedger",
    "HazardQaPipeline",
    "describe_hzr_package",
    "load_hzr_baseline_seed",
    "load_hzr_dirty_bundle",
    "resolve_hzr_db_path",
]
