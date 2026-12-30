# TraceLoom — One Memory, Every Coding Agent

> ContextCon: Remember Everything · Theme 01 **Coding agents and ADLC**
> 构建于 **Meko by YugabyteDB** 之上：四个编码 agent（Planner / Implementer / Reviewer / Release）共享同一 datapack 的工程约定、决策记录与 token 用量，避免每个 agent 每次会话从零重学。
>
> - **公开仓**：https://github.com/cqzyl/traceloom （以远端 `main` 当前 HEAD 为准）
> - **≤5min Demo 视频**：`output/traceloom_demo.mp4`（108 秒，基于真实 Meko Cloud 回执生成的数据演示，非 Portal 录屏）
> - **官方截止**：2027-01-18 01:30 北京（`Jan 17, 2027 9:30 AM PT (GMT-8)`，官方页一手复核）

## 快速开始（零第三方依赖，Python 3.12）

```bash
D:/development/python/python.exe src/cli.py selftest
D:/development/python/python.exe src/cli.py demo
```

`selftest` 应输出 `TRACELOOM_SELFTEST PASS tests=31 failures=0 errors=0`。
`learning` 子命令可复跑 Meko 自学习闭环（真实云端需 `MEKO_API_KEY`）：

```bash
D:/development/python/python.exe src/cli.py learning --backend local
D:/development/python/python.exe src/cli.py learning --backend meko-cloud
```
`demo` 在 `output/` 生成 `demo.json`、`demo.md`、`audit_CHG-01.md`、`audit_CHG-02.md`。

## Meko 接入（真实 MCP 3.2.4 已验证）

官方 MCP 端点 `https://mcp.mekodata.ai/mcp`，Free 计划 **$0、无需信用卡**（10 datapacks / 100 MB knowledge / 1,000 context searches / 10,000 memory adds 等生命周期额度），完整工具参考见 `docs/05-Meko接入与验证边界.md`。

真实云端调用须同时发送 `Authorization: Bearer mko_tkn_...` 与 `User-Agent: meko-mcp-installer/1.0`，并完成 `initialize` / `notifications/initialized` 握手；适配器已强制该协议并自动解析真实 UUID datapack。

1. 在 `https://cloud.mekodata.ai` 注册免费账号并创建 datapack（例如 `traceloom-datapack`）。
2. 在 `Settings > API Keys` 创建 API key，导出为环境变量 `MEKO_API_KEY`（**不要写入代码、日志或仓库**）。
3. 运行真实云端集成：

```bash
export MEKO_API_KEY=...   # 仅本地环境变量，绝不提交
D:/development/python/python.exe src/cli.py demo --backend meko-cloud
```

`meko-cloud` 后端通过 MCP HTTP JSON-RPC 调用真实 3.2.4 的 49 工具面中的核心工具，遵守 v2.1.0「不发送工具级 `scope` 参数」。鉴权或网络失败时**显式报错，绝不静默回退 local**。Meko 亦为 Apache 2.0 开源（`github.com/yugabyte/meko`），可自托管单二进制运行。

## 架构与工具面映射

| 模块 | 职责 |
|---|---|
| `src/meko_adapter.py` | `LocalBackend`（确定性镜像）+ `MekoCloudBackend`（真实 MCP），统一工具面：`context_search`, `memory_add`, `memory_search`, `conversation_create`, `conversation_add_message`, `conversation_get`, `track_token_usage`, `artifact_put`, `artifact_get` |
| `src/conventions.py` | 把 12 条真实来源工程约定 codify 进共享 datapack |
| `src/blast_engine.py` | 依赖图正向传播 + 爆炸半径评分 + 风险分级（BLOCK/CAUTION/GO）+ 门禁建议 + 约定命中 |
| `src/agents.py` | 四 agent 协作、跨 agent 共享记忆验证、token 对照（baseline vs shared） |
| `src/trace.py` | 2 分钟决策审计报告与 demo 报告渲染 |
| `data/sample_project.json` | 合成样例工程（10 节点 / 11 边 / 2 变更 / 12 条约定），无真实客户数据与凭据 |

## 本轮实测结果

### 本地后端（`demo`，确定性镜像）
| Change | Risk | Impact | Baseline tokens | Shared tokens | Saving | Quality | Retrieved memories | Cross-agent memory |
|---|---|---:|---:|---:|---:|---:|---:|---|
| CHG-01 | BLOCK | 0.855 | 248 | 117 | 52.82% | 100/100 | 3 | True |
| CHG-02 | GO | 0.000 | 245 | 105 | 57.14% | 100/100 | 3 | True |

### 真实 Meko Cloud 3.2.4（`demo --backend meko-cloud`，真实 MCP 回执）
| Change | Risk | Impact | Baseline tokens | Shared tokens | Saving | Quality | Retrieved memories | Cross-agent memory |
|---|---|---:|---:|---:|---:|---:|---:|---|
| CHG-01 | BLOCK | 0.855 | 248 | 167 | 32.66% | 100/100 | 3 | True |
| CHG-02 | GO | 0.000 | 245 | 157 | 35.92% | 100/100 | 3 | True |

> Token 数量为确定性代理口径 `ceil(chars/4)`，**不是**真实 tokenizer 实测；真实云端对照较小是因为服务端按语义相似度返回相关切片，口径仍公平（同格式正文对照）。

### Meko 自学习闭环（Use of Meko 30% · learning 维度，真实回执）
- `output/selflearning_cloud.json` / `output/selflearning_cloud.md`：`selflearning_status` → `selflearning_query_log` → `selflearning_shortfalls` → `memory_add`（仅从 `data/sample_project.json` 约定派生）→ `selflearning_verify` → 再读 status。
- 真实结果：`quality.pct 9% → 9%`、`band mid → mid`（`band_upgraded=False`）、`best_score Δ=-0.0001`、`server_outcome=worse`。**如实记录无 band 升级与质量分提升**，服务端 outcome 与实测字段并列，不虚构改善。

## 验证边界（诚实声明）

- **已验证**：Python 3.12 本地零依赖运行、**31/31 测试**、确定性输出、双后端工具面、无 `scope` 参数、无凭据落盘、2 分钟审计 ≤1,200 字；**真实 Meko Cloud MCP 3.2.4 握手、memory/context_search/conversation/artifact/token_usage/knowledgebase 两段上传端到端真回执**（`output/demo_cloud.json`）；**真实自学习闭环回执**（`output/selflearning_cloud.json`，如实记录无 band 升级）；**标准 MCP 客户端协议层连通性回执**（`output/mcp_protocol_probe.json`，双 header/49 工具/datapack_list，**不代表第三方编码工具已连接**）；**Theme 01 before/after 确定性代理指标**（`output/theme01_metrics_cloud.md`）；**93s demo 视频**（`output/traceloom_demo.mp4`）；**公开仓 `cqzyl/traceloom`**（匿名回读 public=True）。
- **官方一手截止（2026-12-29 复核，已订正）**：`Jan 17, 2027, 9:30 AM PT (GMT-8)` ＝ **北京 2027-01-18 01:30**；聚合站 `11:59 PM PT / 北京 15:59` 口径作废。详见工作区《ContextCon_官方提交页一手复核与缺口清单_20261229.md》。
- **未验证**：HackerEarth 报名/提交、≥2 个第三方 coding agent 真实连接（仅提供官方 `meko agent connect` 模板，见 `docs/07`）、Demo Day 是否要求真人 live demo、2 月确切公布日、奖金支付与到账（当前已验证营收 ¥0）；KB 索引异步可见性未断言。

## 文档

- `docs/01-需求文档.md`（门禁 A）
- `docs/02-细节文档.md`（门禁 B）
- `docs/04-门禁评审记录.md`（门禁 A/B/C 记录）
- `docs/05-Meko接入与验证边界.md`（一手核验与验证状态）
- `docs/06-真实MekoCloud接入_需求与细节评审.md`（真实接入增量门禁 A/B）
- `docs/07-多工具连接与主题01对齐.md`（官方 `meko agent connect` 模板、before/after 度量与门禁 C 追加复审）
- `docs/08-宿主报名与提交交接清单.md`（官方字段、可复制英文 Description 与提交前检查）
- `docs/09-自学习闭环_需求与细节评审.md`（门禁 A/B + 自学习真实闭环设计）
- `src/selflearning_loop.py`（Meko 自学习闭环，真回执不臆造提升）
- `tools/mcp_protocol_probe.py`（标准 MCP 客户端协议层自检，边界仅限协议层）
- `docs/10-协议层连通性自检_门禁记录.md`
- `tools/make_demo_video.py`（从真实回执生成 ≤5min 视频的本地 ffmpeg 脚本）
- `tools/submission_preflight.py`（提交前完备性自检：视频时长/公开仓/官方截止/证据包/31 测试/凭据零泄漏/门禁记录/视频新鲜度，输出 `output/submission_preflight.md`）
- `src/theme01_metrics.py`（从真实回执派生 before/after 指标）
