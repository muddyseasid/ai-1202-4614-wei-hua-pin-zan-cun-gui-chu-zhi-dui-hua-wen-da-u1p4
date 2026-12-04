import json
from typing import Any, Dict, List, Sequence, Tuple

from labhazard.sop_repository.contracts import HazardSopCatalogItem, HazardSopRejectedRow

_HZR_EMPTY_SENTINELS = {"", "-", "n/a", "null", "none", "未知"}


def hzr_validate_stage_rows(
    hzr_raw_batch: Sequence[Dict[str, Any]],
) -> Tuple[List[HazardSopCatalogItem], List[HazardSopRejectedRow]]:
    hzr_ok: List[HazardSopCatalogItem] = []
    hzr_bad: List[HazardSopRejectedRow] = []
    hzr_seen_keys = set()

    for hzr_idx, hzr_rec in enumerate(hzr_raw_batch):
        if not isinstance(hzr_rec, dict):
            hzr_bad.append(HazardSopRejectedRow(hzr_idx, "", "HZR_MALFORMED_ROW", "sopdoc row must be dict"))
            continue
        hzr_iid = str(hzr_rec.get("sop_id", hzr_rec.get("item_id", ""))).strip()
        hzr_ttl = str(hzr_rec.get("title", hzr_rec.get("sopdoc_title", ""))).strip()
        hzr_zn = str(hzr_rec.get("hazard_class", hzr_rec.get("zone", ""))).strip()
        hzr_cd = str(hzr_rec.get("spec_code", hzr_rec.get("code", ""))).strip()

        if hzr_iid.lower() in _HZR_EMPTY_SENTINELS:
            hzr_bad.append(HazardSopRejectedRow(hzr_idx, hzr_iid, "HZR_MISSING_ID", "missing sop_id"))
            continue
        if hzr_iid in hzr_seen_keys:
            hzr_bad.append(HazardSopRejectedRow(hzr_idx, hzr_iid, "HZR_DUPLICATE_BATCH_ID", "duplicate sop_id"))
            continue
        if hzr_ttl.lower() in _HZR_EMPTY_SENTINELS or hzr_zn.lower() in _HZR_EMPTY_SENTINELS or hzr_cd.lower() in _HZR_EMPTY_SENTINELS:
            hzr_bad.append(HazardSopRejectedRow(hzr_idx, hzr_iid, "HZR_MISSING_REQUIRED_FIELD", "sopdoc title/zone/code missing"))
            continue

        hzr_rtags = hzr_rec.get("tags", [])
        if not isinstance(hzr_rtags, list) or not [t for t in hzr_rtags if str(t).strip()]:
            hzr_bad.append(HazardSopRejectedRow(hzr_idx, hzr_iid, "HZR_EMPTY_TAGS", "sopdoc tags empty"))
            continue
        hzr_tags = tuple(str(t).strip() for t in hzr_rtags if str(t).strip())

        try:
            hzr_mv = float(hzr_rec.get("review_confidence", hzr_rec.get("base_metric", -1.0)))
            hzr_sv = float(hzr_rec.get("hzr_base_score", hzr_rec.get("base_score", -1.0)))
            hzr_ep = max(1, int(hzr_rec.get("exposure_pos", 1)))
        except (TypeError, ValueError):
            hzr_bad.append(HazardSopRejectedRow(hzr_idx, hzr_iid, "HZR_INVALID_NUMERIC", "invalid review_confidence or score"))
            continue

        if hzr_mv < 0.0:
            hzr_bad.append(HazardSopRejectedRow(hzr_idx, hzr_iid, "HZR_NEGATIVE_METRIC", f"review_confidence {hzr_mv} < 0"))
            continue
        if not (0.0 <= hzr_sv <= 1.0):
            hzr_bad.append(HazardSopRejectedRow(hzr_idx, hzr_iid, "HZR_SCORE_OUT_OF_RANGE", f"hzr_base_score {hzr_sv} out of range"))
            continue

        hzr_ws = str(hzr_rec.get("window_start", "2026-01-01T00:00:00Z")).strip()
        hzr_we = str(hzr_rec.get("window_end", "2027-06-01T00:00:00Z")).strip()
        if hzr_we <= hzr_ws:
            hzr_bad.append(HazardSopRejectedRow(hzr_idx, hzr_iid, "HZR_INVALID_WINDOW", "hzr_win_end <= hzr_win_start"))
            continue

        hzr_std_keys = {
            "sop_id", "item_id", "title", "sopdoc_title", "hazard_class", "zone",
            "spec_code", "code", "tags", "review_confidence", "base_metric",
            "hzr_base_score", "base_score", "exposure_pos", "is_new",
            "window_start", "window_end", "extra_meta",
        }
        hzr_meta = dict(hzr_rec.get("extra_meta", {})) if isinstance(hzr_rec.get("extra_meta"), dict) else {}
        for hzr_mk, hzr_mv2 in hzr_rec.items():
            if hzr_mk not in hzr_std_keys:
                hzr_meta[hzr_mk] = hzr_mv2

        hzr_seen_keys.add(hzr_iid)
        hzr_ok.append(
            HazardSopCatalogItem(
                sop_id=hzr_iid,
                sopdoc_title=hzr_ttl,
                hazard_class=hzr_zn,
                sopdoc_code=hzr_cd,
                hzr_tags=hzr_tags,
                review_confidence=hzr_mv,
                hzr_base_score=hzr_sv,
                sopdoc_exp_pos=hzr_ep,
                sopdoc_is_new=bool(hzr_rec.get("is_new", False)),
                hzr_win_start=hzr_ws,
                hzr_win_end=hzr_we,
                hzr_meta=hzr_meta,
            )
        )
    return hzr_ok, hzr_bad


def hzr_serialize_catalog(sop_chunks: Sequence[HazardSopCatalogItem]) -> str:
    hzr_ord = sorted(sop_chunks, key=lambda x: x.sop_id)
    return json.dumps([it.serialize_hzr_item() for it in hzr_ord], ensure_ascii=False, sort_keys=True)


def hzr_deserialize_catalog(hzr_blob: str) -> List[HazardSopCatalogItem]:
    hzr_raw = json.loads(hzr_blob)
    hzr_out: List[HazardSopCatalogItem] = []
    for hzr_e in hzr_raw:
        hzr_out.append(
            HazardSopCatalogItem(
                sop_id=str(hzr_e["sop_id"]),
                sopdoc_title=str(hzr_e["title"]),
                hazard_class=str(hzr_e["hazard_class"]),
                sopdoc_code=str(hzr_e["spec_code"]),
                hzr_tags=tuple(hzr_e["tags"]),
                review_confidence=float(hzr_e["review_confidence"]),
                hzr_base_score=float(hzr_e["hzr_base_score"]),
                sopdoc_exp_pos=int(hzr_e.get("exposure_pos", 1)),
                sopdoc_is_new=bool(hzr_e.get("is_new", False)),
                hzr_win_start=str(hzr_e["window_start"]),
                hzr_win_end=str(hzr_e["window_end"]),
                hzr_meta=dict(hzr_e.get("extra_meta", {})),
            )
        )
    return hzr_out
