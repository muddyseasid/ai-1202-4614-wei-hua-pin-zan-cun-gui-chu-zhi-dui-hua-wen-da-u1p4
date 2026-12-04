# 危化品暂存柜处置对话问答架构与工程深度登记

- **所属领域**：AI/ML — 搜索与推荐（对话检索 RAG 与文档权限-版本失效）
- **服务角色**：面向高校化工楼安全巡检员，承接实验室危化品配伍禁忌与应急处置规程并输出核验岗位授权与修订版本后的带出处应急答复
- **运行依赖**：Python 3.11 纯标准库（零第三方依赖），持久化基于 SQLite WAL 与原子 JSON 导出
- **跨模块版本传播**：词典（lexicon）、目录（catalog）、限制/授权（restriction）、遥测（telemetry）四维世代号经 SQLite 台账单调推进，并在回执核验与反馈提交时严格校对

## 功能模块

| 编号 | 模块名称 | 职责摘要 | 核心文件 | 验证测试 |
| --- | --- | --- | --- | --- |
| M1 | 试剂别称与对话补全 | 解析试剂俗名、CAS 简写与多轮追问并保持字符偏移准确。 | `src/labhazard/hazard_dialog/contracts.py`, `src/labhazard/hazard_dialog/chemical_alias.py`, `src/labhazard/hazard_dialog/service.py` | `tests/test_hazard_dialog.py` |
| M2 | 应急规程增量与撤回 | 隔离缺安全等级的规程草稿并按世代乐观锁发布或回滚。 | `src/labhazard/sop_repository/contracts.py`, `src/labhazard/sop_repository/sop_revisions.py`, `src/labhazard/sop_repository/service.py` | `tests/test_sop_repository.py` |
| M3 | 岗位密级与有效期校验 | 按实验楼岗位权限与半开授权期拦截高危未授权规程。 | `src/labhazard/role_permission_gate/contracts.py`, `src/labhazard/role_permission_gate/lab_acl.py`, `src/labhazard/role_permission_gate/service.py` | `tests/test_role_permission_gate.py` |
| M4 | 配伍条款双路召回 | 融合化学名称倒排与危险类别索引的秩融合召回。 | `src/labhazard/chunk_recall/contracts.py`, `src/labhazard/chunk_recall/sop_matcher.py`, `src/labhazard/chunk_recall/service.py` | `tests/test_chunk_recall.py` |
| M5 | 修订生效双时点监测 | 校验规程审批与下发双时点，阻断未来生效条文提前泄露。 | `src/labhazard/revision_tracker/contracts.py`, `src/labhazard/revision_tracker/audit_signals.py`, `src/labhazard/revision_tracker/service.py` | `tests/test_revision_tracker.py` |
| M6 | 带出处应急答复合编 | 输出附原文起止位次的处置步骤并在无授权证据时显式拒答。 | `src/labhazard/citation_composer/contracts.py`, `src/labhazard/citation_composer/answer_grounding.py`, `src/labhazard/citation_composer/service.py` | `tests/test_citation_composer.py` |
| M7 | 问答会话版本失效校验 | 绑定 SOP 世代与岗位授权版本，撤权或改版即失效旧会话。 | `src/labhazard/qa_audit_store/contracts.py`, `src/labhazard/qa_audit_store/session_guard.py`, `src/labhazard/qa_audit_store/service.py` | `tests/test_qa_audit_store.py` |

## 深度陷阱登记表

| 陷阱编号 | 业务边界与故障场景 | 处理位置 | 验证测试 |
| --- | --- | --- | --- |
| TRAP-19 | 禁售与授权有效窗口严格按左闭右开 [start, end) 判定，起止边界不误放也不误杀 | `src/labhazard/role_permission_gate/lab_acl.py` | `tests/test_role_permission_gate.py::TestHazardSopRestriction::test_half_open_window_boundary` |
| TRAP-23 | 目录发布与回滚校验预期世代号（乐观锁），冲突返回冲突异常，回滚时世代继续单调递增 | `src/labhazard/sop_repository/service.py` | `tests/test_sop_repository.py::TestHazardSopCatalog::test_optimistic_lock_and_monotonic_restore` |
| TRAP-25 | 输入含全角字符或 Unicode 组合音标时先做规范化匹配，并精确回溯原始字符偏移区间 | `src/labhazard/hazard_dialog/chemical_alias.py` | `tests/test_hazard_dialog.py::TestHazardSopLexicon::test_unicode_nfkc_preserves_char_spans` |
| TRAP-26 | 回执与审计快照经临时文件刷盘后原子替换写入，服务重启后可完整回读状态 | `src/labhazard/qa_audit_store/session_guard.py` | `tests/test_qa_audit_store.py::TestHazardSopAudit::test_atomic_receipt_export_and_reload` |
| TRAP-35 | 回执绑定词典/目录/限制/遥测四维世代摘要，任一上游变更后沿用旧回执立即拦截 | `src/labhazard/qa_audit_store/service.py` | `tests/test_qa_audit_store.py::TestHazardSopAudit::test_stale_receipt_rejected_after_mutation` |
| TRAP-42 | 结合词条倒排与代码编码双路召回并采用倒数秩融合（RRF）生成稳定候选集 | `src/labhazard/chunk_recall/sop_matcher.py` | `tests/test_chunk_recall.py::TestHazardSopRecall::test_dual_channel_rrf_fusion` |
| TRAP-43 | 禁售/停权规则独立于目录快照持久化，目录回滚至旧世代后不会复活已禁售项 | `src/labhazard/role_permission_gate/service.py` | `tests/test_role_permission_gate.py::TestHazardSopRestriction::test_restriction_survives_catalog_restore` |
| TRAP-45 | 严格匹配无命中时按预设层级记录放宽轨迹或返回明确零结果/拒答状态码 | `src/labhazard/chunk_recall/sop_matcher.py` | `tests/test_chunk_recall.py::TestHazardSopRecall::test_zero_result_or_relaxation_trace` |
| TRAP-50 | 监测实验分组流量配比偏斜（SRM）及异常失败率，超阈值立即触发护栏告警与熔断 | `src/labhazard/revision_tracker/audit_signals.py` | `tests/test_revision_tracker.py::TestHazardSopTelemetry::test_srm_guardrail_breach_detection` |
| TRAP-53 | 上游词典、目录、禁售或遥测任一变更均推进对应世代位并向回执与审计模块实时传播 | `src/labhazard/qa_audit_store/service.py` | `tests/test_qa_audit_store.py::TestHazardSopAudit::test_edition_vector_propagation` |
| TRAP-54 | 脏查询、空白字符或过期凭据进入请求链时优雅退化并返回清晰可观测状态，不崩溃 | `src/labhazard/hazard_dialog/service.py` | `tests/test_hazard_dialog.py::TestHazardSopLexicon::test_dirty_query_graceful_degradation` |
| TRAP-61 | 复核置信度随实测读数骤降并按时间半衰期衰减，融合为可信支撑分参与引用排序，存疑条文下沉但仍随答复返回 | `src/labhazard/revision_tracker/audit_signals.py`, `src/labhazard/citation_composer/answer_grounding.py` | `tests/test_h2o2_scenario.py::TestH2O2LeakScenario::test_confidence_plunge_marks_doubtful_but_keeps_guidance` |
| TRAP-62 | 采样或到达晚于查询时刻的读数、以及未进入生效窗的修订稿一律不进入当次检索（点时刻隔离） | `src/labhazard/revision_tracker/audit_signals.py`, `src/labhazard/role_permission_gate/lab_acl.py` | `tests/test_h2o2_scenario.py::TestH2O2LeakScenario::test_late_arriving_reading_does_not_leak_into_past_query` |
| TRAP-63 | 熔断（手动开关或 SRM/失败率护栏）不清空召回，答复显式列出仍可采信与存疑引文清单 | `src/labhazard/citation_composer/service.py` | `tests/test_h2o2_scenario.py::TestH2O2LeakScenario::test_breaker_reports_which_citations_remain_admissible` |
| TRAP-64 | 回执核验下沉到引文级别：高危撤回或失去复核支持仅失效引用该条文的回执，未受影响回执照常通过 | `src/labhazard/qa_audit_store/session_guard.py` | `tests/test_h2o2_scenario.py::TestH2O2LeakScenario::test_receipt_invalidated_only_for_withdrawn_citation` |
