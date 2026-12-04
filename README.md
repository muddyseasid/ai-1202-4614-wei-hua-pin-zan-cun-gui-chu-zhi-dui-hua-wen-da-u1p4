> 本地环境准备见 [RUNNING.md](RUNNING.md)。当前执行环境不提供 Docker，不要先尝试 `docker compose`。

# 危化品暂存柜处置对话问答（`labhazard`）

面向**高校化工楼安全巡检员**的纯 Python 3.11 标准库后端服务，围绕**实验室危化品配伍禁忌与应急处置规程**提供在线检索、目录暂存发布与回滚、禁售与窗口校验、双时点遥测兼容及回执审计能力，最终输出**核验岗位授权与修订版本后的带出处应急答复**。

## 核心特性

- **零第三方依赖**：全程仅使用 Python 3.11 标准库（`sqlite3`、`http.server.ThreadingHTTPServer`、`dataclasses`、`argparse`、`unittest`），无需联网装包。
- **持久化状态与版本传播**：内置 SQLite WAL 账本与原子 JSON 回执导出，维护 `lexicon`、`catalog`、`restriction`、`telemetry` 四维世代号。
- **双形态交互**：提供结构化 CLI 子命令与 JSON HTTP API，内置 `sample_data/baseline_seed.json` 与 `sample_data/dirty_scenario.json`。

## 模块结构

- **M1 `hazard_dialog`（试剂别称与对话补全）**：解析试剂俗名、CAS 简写与多轮追问并保持字符偏移准确。
- **M2 `sop_repository`（应急规程增量与撤回）**：隔离缺安全等级的规程草稿并按世代乐观锁发布或回滚。
- **M3 `role_permission_gate`（岗位密级与有效期校验）**：按实验楼岗位权限与半开授权期拦截高危未授权规程。
- **M4 `chunk_recall`（配伍条款双路召回）**：融合化学名称倒排与危险类别索引的秩融合召回。
- **M5 `revision_tracker`（修订生效双时点监测）**：校验规程审批与下发双时点，阻断未来生效条文提前泄露。
- **M6 `citation_composer`（带出处应急答复合编）**：输出附原文起止位次的处置步骤并在无授权证据时显式拒答。
- **M7 `qa_audit_store`（问答会话版本失效校验）**：绑定 SOP 世代与岗位授权版本，撤权或改版即失效旧会话。

## 快速开始

```bash
# 1. 初始化数据并检查状态
PYTHONPATH=src python3 -m labhazard init-db
PYTHONPATH=src python3 -m labhazard status

# 2. 执行常规查询与脏数据退化演示
PYTHONPATH=src python3 -m labhazard ask-hazard --query "双氧水漏液处理 围堰" --at "2026-12-02T10:00:00Z"
PYTHONPATH=src python3 -m labhazard demo-dirty

# 3. 启动 HTTP 服务（默认端口 18253）
PYTHONPATH=src python3 -m labhazard serve --host 0.0.0.0 --port 18253
```

## 运行测试

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -p "test_*.py" -v
pytest -q
```

## Docker Compose 部署

```bash
docker compose up -d --build
curl -s http://127.0.0.1:18253/healthz
```

更多契约与运维细节请参阅 `docs/SPEC.md`、`docs/DEPTH.md` 与 `docs/RUNBOOK.md`。
