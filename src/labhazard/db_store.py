"""危化品暂存柜处置对话问答 SQLite WAL 持久化存储层。"""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path
from typing import Dict, Optional, Tuple

DEFAULT_HZR_DB_REL = Path("data/labhazard_ledger.sqlite3")
HZR_EDITION_SLOTS: Tuple[str, ...] = ("lexicon", "catalog", "restriction", "telemetry")


def resolve_hzr_db_path(explicit_path: Optional[str] = None) -> Path:
    """按参数与环境变量 LABHAZARD_DB_PATH 解析 SQLite 数据库文件路径。"""
    raw_path = explicit_path or os.environ.get("LABHAZARD_DB_PATH", "").strip()
    if raw_path:
        return Path(raw_path).expanduser()
    return DEFAULT_HZR_DB_REL


def _build_hzr_schema_statements() -> Tuple[str, ...]:
    """构造危化品暂存柜处置对话问答所需的 9 张业务与版本台账表 DDL。"""
    return (
        """
        CREATE TABLE IF NOT EXISTS hzr_edition_ledger (
            hzr_domain_slot TEXT PRIMARY KEY,
            hzr_generation INTEGER NOT NULL,
            hzr_updated_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS hzr_lexicon_rules (
            hzr_rule_id TEXT PRIMARY KEY,
            hzr_alias_src TEXT NOT NULL,
            hzr_canon_dst TEXT NOT NULL,
            hzr_rule_prio INTEGER NOT NULL,
            hzr_equiv_grp TEXT NOT NULL,
            hzr_eff_start TEXT NOT NULL,
            hzr_eff_end TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS hzr_active_sopdocs (
            sop_id TEXT PRIMARY KEY,
            sopdoc_title TEXT NOT NULL,
            hazard_class TEXT NOT NULL,
            sopdoc_code TEXT NOT NULL,
            sopdoc_tags_json TEXT NOT NULL,
            review_confidence REAL NOT NULL,
            hzr_base_score REAL NOT NULL,
            sopdoc_exp_pos INTEGER NOT NULL,
            sopdoc_is_new INTEGER NOT NULL,
            hzr_win_start TEXT NOT NULL,
            hzr_win_end TEXT NOT NULL,
            sopdoc_meta_json TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS hzr_staged_sopdocs (
            hzr_batch_id TEXT NOT NULL,
            sop_id TEXT NOT NULL,
            hzr_snapshot_json TEXT NOT NULL,
            hzr_updated_at TEXT NOT NULL,
            PRIMARY KEY (hzr_batch_id, sop_id)
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS hzr_catalog_snapshots (
            hzr_generation INTEGER PRIMARY KEY,
            hzr_source_action TEXT NOT NULL,
            hzr_updated_at TEXT NOT NULL,
            hzr_snapshot_json TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS hzr_restriction_rules (
            sop_id TEXT NOT NULL,
            hzr_block_reason TEXT NOT NULL,
            hzr_win_start TEXT NOT NULL,
            hzr_win_end TEXT NOT NULL,
            hzr_is_blocked INTEGER NOT NULL,
            PRIMARY KEY (sop_id, hzr_win_start)
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS hzr_telemetry_feed (
            sop_id TEXT NOT NULL,
            hzr_obs_val REAL NOT NULL,
            hzr_obs_unit TEXT NOT NULL,
            hzr_schema_ver TEXT NOT NULL,
            hzr_sampled_at TEXT NOT NULL,
            hzr_arrived_at TEXT NOT NULL,
            hzr_exp_arm TEXT NOT NULL,
            hzr_arm_impr INTEGER NOT NULL,
            hzr_arm_fail INTEGER NOT NULL
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS hzr_issued_receipts (
            hzr_receipt_id TEXT PRIMARY KEY,
            hzr_issued_at TEXT NOT NULL,
            hzr_query_text TEXT NOT NULL,
            hzr_outcome_code TEXT NOT NULL,
            hzr_editions_json TEXT NOT NULL,
            hzr_edition_digest TEXT NOT NULL,
            hzr_result_ids_json TEXT NOT NULL,
            hzr_feedback_cnt INTEGER NOT NULL DEFAULT 0
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS hzr_runtime_state (
            hzr_state_key TEXT PRIMARY KEY,
            hzr_state_json TEXT NOT NULL,
            hzr_updated_at TEXT NOT NULL
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_hzr_tel_item ON hzr_telemetry_feed (sop_id, hzr_sampled_at)",
        "CREATE INDEX IF NOT EXISTS idx_hzr_rest_item ON hzr_restriction_rules (sop_id, hzr_is_blocked)",
    )


class LabSafetyLedger:
    """管理危化品暂存柜处置对话问答的 SQLite WAL 连接、表结构初始化与状态统计。"""

    def __init__(self, db_path: Path) -> None:
        self.hzr_db_path = Path(db_path)
        self.hzr_db_path.parent.mkdir(parents=True, exist_ok=True)
        self._hzr_conn: sqlite3.Connection = sqlite3.connect(
            str(self.hzr_db_path),
            check_same_thread=False,
            timeout=15.0,
        )
        self._hzr_conn.execute("PRAGMA journal_mode=WAL")
        self._hzr_conn.execute("PRAGMA synchronous=NORMAL")
        self._hzr_conn.execute("PRAGMA foreign_keys=ON")
        self._hzr_conn.execute("PRAGMA busy_timeout=5000")
        self.initialize_hzr_schema()

    @property
    def connection(self) -> sqlite3.Connection:
        return self._hzr_conn

    def initialize_hzr_schema(self, init_at: str = "2026-12-01T00:00:00Z") -> None:
        with self._hzr_conn:
            for ddl_sql in _build_hzr_schema_statements():
                self._hzr_conn.execute(ddl_sql)
            for slot_name in HZR_EDITION_SLOTS:
                self._hzr_conn.execute(
                    "INSERT OR IGNORE INTO hzr_edition_ledger (hzr_domain_slot, hzr_generation, hzr_updated_at) VALUES (?, ?, ?)",
                    (slot_name, 1, init_at),
                )

    def fetch_hzr_counts(self) -> Dict[str, int]:
        """返回关键表当前记录数，用于健康检查与运维巡检。"""
        table_map = {
            "lexicon_rules": "hzr_lexicon_rules",
            "sopdocs": "hzr_active_sopdocs",
            "staged_rows": "hzr_staged_sopdocs",
            "snapshots": "hzr_catalog_snapshots",
            "restrictions": "hzr_restriction_rules",
            "telemetry_points": "hzr_telemetry_feed",
            "receipts": "hzr_issued_receipts",
        }
        counts: Dict[str, int] = {}
        for label, tbl_name in table_map.items():
            row = self._hzr_conn.execute(f"SELECT COUNT(1) FROM {tbl_name}").fetchone()
            counts[label] = int(row[0]) if row else 0
        return counts

    def read_hzr_journal_mode(self) -> str:
        row = self._hzr_conn.execute("PRAGMA journal_mode").fetchone()
        return str(row[0]).lower() if row else "unknown"

    def close(self) -> None:
        if self._hzr_conn is not None:
            self._hzr_conn.close()
