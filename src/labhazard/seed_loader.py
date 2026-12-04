"""危化品暂存柜处置对话问答基线样例数据与脏场景数据装载器。"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any, Dict, Optional

DEFAULT_HZR_SEED_REL = Path("sample_data/baseline_seed.json")
DEFAULT_HZR_DIRTY_REL = Path("sample_data/dirty_scenario.json")


def locate_hzr_asset(rel_path: Path) -> Path:
    """从当前工作目录或包上级目录定位样例 JSON 文件。"""
    if rel_path.is_file():
        return rel_path
    pkg_root = Path(__file__).resolve().parents[2]
    candidate = pkg_root / rel_path
    if candidate.is_file():
        return candidate
    raise FileNotFoundError(f"HZR_ASSET_NOT_FOUND:{rel_path}")


def load_hzr_dirty_bundle(path: Optional[Path] = None) -> Dict[str, Any]:
    """读取脏数据演练包（含脏查询、零结果查询与含坏行的暂存批次）。"""
    target = Path(path) if path is not None else locate_hzr_asset(DEFAULT_HZR_DIRTY_REL)
    return json.loads(target.read_text(encoding="utf-8"))


def _seed_hzr_is_populated(conn: sqlite3.Connection) -> bool:
    row = conn.execute("SELECT COUNT(1) FROM hzr_active_sopdocs").fetchone()
    return bool(row and int(row[0]) > 0)


def load_hzr_baseline_seed(
    conn: sqlite3.Connection,
    seed_path: Optional[Path] = None,
    force: bool = False,
) -> Dict[str, Any]:
    """幂等装载危化品暂存柜处置对话问答基线词典、主目录、限制项、授权与遥测读数。"""
    if _seed_hzr_is_populated(conn) and not force:
        cat_cnt = int(conn.execute("SELECT COUNT(1) FROM hzr_active_sopdocs").fetchone()[0])
        return {"seeded": False, "reason": "already_populated", "sopdocs_count": cat_cnt}

    target = Path(seed_path) if seed_path is not None else locate_hzr_asset(DEFAULT_HZR_SEED_REL)
    payload = json.loads(target.read_text(encoding="utf-8"))
    init_at = str(payload.get("seeded_at", "2026-12-01T00:00:00Z"))

    with conn:
        if force:
            for tbl in (
                "hzr_lexicon_rules",
                "hzr_active_sopdocs",
                "hzr_staged_sopdocs",
                "hzr_catalog_snapshots",
                "hzr_restriction_rules",
                "hzr_telemetry_feed",
                "hzr_issued_receipts",
                "hzr_runtime_state",
            ):
                conn.execute(f"DELETE FROM {tbl}")
            for slot in ("lexicon", "catalog", "restriction", "telemetry"):
                conn.execute(
                    "INSERT OR REPLACE INTO hzr_edition_ledger (hzr_domain_slot, hzr_generation, hzr_updated_at) VALUES (?, ?, ?)",
                    (slot, 1, init_at),
                )

        for rule in payload.get("lexicon", []):
            conn.execute(
                "INSERT OR REPLACE INTO hzr_lexicon_rules "
                "(hzr_rule_id, hzr_alias_src, hzr_canon_dst, hzr_rule_prio, hzr_equiv_grp, hzr_eff_start, hzr_eff_end) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    str(rule["rule_id"]),
                    str(rule["source"]),
                    str(rule["canonical"]),
                    int(rule.get("priority", 10)),
                    str(rule.get("equiv_group", "")),
                    str(rule.get("eff_start", "2026-01-01T00:00:00Z")),
                    str(rule.get("eff_end", "2027-01-01T00:00:00Z")),
                ),
            )

        snapshot_items = []
        for row in payload.get("items", []):
            extra = dict(row.get("extra_meta", {}))
            tags = list(row.get("tags", []))
            # 保留正文章节、租户与岗位角色等非结构化元数据，供引文定位与岗位密级校验使用。
            for hzr_mk in ("passage", "tenant", "roles"):
                if hzr_mk in row and hzr_mk not in extra:
                    extra[hzr_mk] = row[hzr_mk]
            conn.execute(
                "INSERT OR REPLACE INTO hzr_active_sopdocs "
                "(sop_id, sopdoc_title, hazard_class, sopdoc_code, sopdoc_tags_json, review_confidence, "
                "hzr_base_score, sopdoc_exp_pos, sopdoc_is_new, hzr_win_start, hzr_win_end, sopdoc_meta_json) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    str(row["item_id"]),
                    str(row["title"]),
                    str(row["zone"]),
                    str(row["code"]),
                    json.dumps(tags, ensure_ascii=False),
                    float(row["base_metric"]),
                    float(row["base_score"]),
                    int(row.get("exposure_pos", 1)),
                    1 if row.get("is_new", False) else 0,
                    str(row.get("window_start", "2026-01-01T00:00:00Z")),
                    str(row.get("window_end", "2027-06-01T00:00:00Z")),
                    json.dumps(extra, ensure_ascii=False),
                ),
            )
            snapshot_items.append(
                {
                    "sop_id": str(row["item_id"]),
                    "title": str(row["title"]),
                    "hazard_class": str(row["zone"]),
                    "spec_code": str(row["code"]),
                    "tags": tags,
                    "review_confidence": float(row["base_metric"]),
                    "hzr_base_score": float(row["base_score"]),
                    "exposure_pos": int(row.get("exposure_pos", 1)),
                    "is_new": bool(row.get("is_new", False)),
                    "window_start": str(row.get("window_start", "2026-01-01T00:00:00Z")),
                    "window_end": str(row.get("window_end", "2027-06-01T00:00:00Z")),
                    "extra_meta": extra,
                }
            )

        conn.execute(
            "INSERT OR REPLACE INTO hzr_catalog_snapshots (hzr_generation, hzr_source_action, hzr_updated_at, hzr_snapshot_json) "
            "VALUES (?, ?, ?, ?)",
            (1, "seed_baseline", init_at, json.dumps(snapshot_items, ensure_ascii=False)),
        )

        for rest in payload.get("restrictions", []):
            conn.execute(
                "INSERT OR REPLACE INTO hzr_restriction_rules "
                "(sop_id, hzr_block_reason, hzr_win_start, hzr_win_end, hzr_is_blocked) "
                "VALUES (?, ?, ?, ?, ?)",
                (
                    str(rest["item_id"]),
                    str(rest.get("reason", "HZR_HOLD")),
                    str(rest.get("win_start", "2026-01-01T00:00:00Z")),
                    str(rest.get("win_end", "2027-01-01T00:00:00Z")),
                    1 if rest.get("suspended", True) else 0,
                ),
            )

        for grant in payload.get("grants", []):
            uid = str(grant["user_id"]).strip()
            if uid:
                conn.execute(
                    "INSERT OR REPLACE INTO hzr_runtime_state (hzr_state_key, hzr_state_json, hzr_updated_at) "
                    "VALUES (?, ?, ?)",
                    (f"hzr_grant:{uid}", json.dumps(grant, ensure_ascii=False), init_at),
                )

        for pt in payload.get("telemetry", []):
            conn.execute(
                "INSERT INTO hzr_telemetry_feed "
                "(sop_id, hzr_obs_val, hzr_obs_unit, hzr_schema_ver, hzr_sampled_at, hzr_arrived_at, "
                "hzr_exp_arm, hzr_arm_impr, hzr_arm_fail) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    str(pt["item_id"]),
                    float(pt["value"]),
                    str(pt.get("unit", "score")),
                    str(pt.get("schema_ver", "v2")),
                    str(pt.get("sampled_at", init_at)),
                    str(pt.get("ingested_at", init_at)),
                    str(pt.get("arm", "")),
                    int(pt.get("exposures", 0)),
                    int(pt.get("failures", 0)),
                ),
            )

        conn.execute(
            "INSERT OR REPLACE INTO hzr_runtime_state (hzr_state_key, hzr_state_json, hzr_updated_at) VALUES (?, ?, ?)",
            ("hzr_telemetry_schema", "v2", init_at),
        )

    return {
        "seeded": True,
        "lexicon_count": len(payload.get("lexicon", [])),
        "sopdocs_count": len(payload.get("items", [])),
        "restriction_count": len(payload.get("restrictions", [])),
        "telemetry_count": len(payload.get("telemetry", [])),
        "grant_count": len(payload.get("grants", [])),
    }
