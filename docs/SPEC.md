# 危化品暂存柜处置对话问答接口与数据契约规范

## 1. 服务定位

- **包名**：`labhazard`
- **使用角色**：高校化工楼安全巡检员
- **主业务对象**：实验室危化品配伍禁忌与应急处置规程
- **主业务结果**：核验岗位授权与修订版本后的带出处应急答复
- **核心指标字段**：`review_confidence`（标准单位 `score`，兼容辅助单位 `pct`，换算倍率 `0.01`）
- **业务分区字段**：`hazard_class`

## 2. SQLite WAL 数据表清单

| 表名 | 角色 | 主键 / 唯一约束 |
| --- | --- | --- |
| `hzr_edition_ledger` | 四维世代台账（lexicon/catalog/restriction/telemetry） | `PRIMARY KEY (hzr_domain_slot)` |
| `hzr_lexicon_rules` | 词典映射与生效时间窗规则 | `PRIMARY KEY (hzr_rule_id)` |
| `hzr_active_sopdocs` | 在线主目录记录 | `PRIMARY KEY (sop_id)` |
| `hzr_staged_sopdocs` | 暂存待发布批次（坏行已隔离） | `PRIMARY KEY (hzr_batch_id, sop_id)` |
| `hzr_catalog_snapshots` | 历史目录世代全量快照 | `PRIMARY KEY (hzr_generation)` |
| `hzr_restriction_rules` | 禁售/停权独立约束表（不随目录回滚覆盖） | `PRIMARY KEY (sop_id, hzr_win_start)` |
| `hzr_telemetry_feed` | 双时点（采样/到达）遥测与实验观测流水 | 索引 `(sop_id, hzr_sampled_at)` |
| `hzr_issued_receipts` | 已签发回执与四维世代摘要台账 | `PRIMARY KEY (hzr_receipt_id)` |
| `hzr_runtime_state` | 授权凭据、Schema 版本与熔断开关状态 | `PRIMARY KEY (hzr_state_key)` |

## 3. HTTP API 端点与状态码

- `GET /healthz` → `200 OK`：返回 WAL 模式、各表计数、四维世代与熔断状态。
- `GET /routes` → `200 OK`：返回全部已注册路由清单。
- `GET /api/v1/editions` → `200 OK`：返回当前四维世代号与有效 Schema。
- `GET|POST /api/v1/guidance` → `200 OK`：执行主查询，返回 `sop_citations`、词典解析、可见性决策、召回轨迹、遥测摘要及绑定世代的 `receipt`。每条引文含 `trust`（`support` 可信支撑分、`band` 档位、`doubtful` 存疑、`admissible` 可采信）；顶层另返回 `admissible_citation_ids` 与 `doubtful_citation_ids`，熔断时 `outcome_code=HZR_BREAKER_TRIPPED_PARTIAL_GUIDANCE` 并在 `grounded_answer` 注明可采信/存疑清单。
- `POST /api/v1/lexicon` → `200 OK` / `400 Bad Request`：写入或更新词典规则并递增 `lexicon` 世代。
- `POST /api/v1/catalog/stage` → `200 OK`：校验待发布批次，合法行写入暂存表，非法行原样返回至 `rejected`。
- `POST /api/v1/catalog/publish` → `200 OK` / `409 Conflict`：校验 `expected_generation` 乐观锁后签发新世代。
- `POST /api/v1/catalog/restore` → `200 OK` / `409 Conflict`：按历史快照恢复主目录并继续递增目录世代号，保留独立禁售约束。
- `POST /api/v1/restrictions` / `POST /api/v1/grants` / `POST /api/v1/telemetry` → `200 OK`：分别推进 `restriction` / `telemetry` 世代。
- `GET /api/v1/receipts/<receipt_id>` → `200 OK`（有效，含 `affected_citation_ids`/`intact_citation_ids`/`citation_reasons`） / `409 Conflict`（世代漂移且至少一条引文被撤回、出窗或失去复核支持） / `404 Not Found`。词典漂移全局失效；目录/限制/遥测漂移按引文级别判定，未受影响回执仍返回 200（`reason_code=HZR_RECEIPT_VALID_CITATIONS_INTACT`）。
- `POST /api/v1/receipts/<receipt_id>/feedback` → `200 OK` / `409 Conflict`（陈旧或引文失效回执拦截）。

## 4. CLI 子命令约定

- `python3 -m labhazard init-db [--force]`：建表并幂等装载 `sample_data/baseline_seed.json`。
- `python3 -m labhazard status`：打印当前数据库状态与四维世代。
- `python3 -m labhazard ask-hazard --query "..." [--at ...] [--zone ...]`：执行单次查询并输出结构化 JSON。
- `python3 -m labhazard demo-dirty`：一键演示脏查询退化、零结果轨迹与坏行隔离。
- `python3 -m labhazard stage / publish / restore / verify-receipt / feedback`：直接从终端验证目录发布、回滚与回执防漂移。
