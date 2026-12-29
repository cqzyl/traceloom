# Meko 接入与验证边界（一手核实 · 2026-12-29 21:24 GMT+8）

## 一、Go/No-Go 判定：**GO（附条件）**

| 核验项 | 一手事实 | 来源 |
|---|---|---|
| 赛事硬性要求 | 「Every project must use Meko as its context layer」；单一 MCP/REST 端点 | `hackerearth.com/challenges/hackathon/contextcon-remember-everything/` |
| MCP 端点与鉴权 | `https://mcp.mekodata.ai/mcp` + 用户 API key（Settings > API Keys）；v2.1.0 起**禁止发送工具级 `scope` 参数** | `docs.mekodata.ai/reference/mcp-server/` |
| 核心工具 | `context_search`, `memory_add`, `memory_search`, `conversation_create`, `conversation_add_message`, `conversation_get`, `track_token_usage`, `artifact_put`/`artifact_get`, `datapack_*`, `selflearning_*` 等共 35 个 | 同上 |
| Free 配额 | **$0、无需信用卡**：10 datapacks、100 MB knowledge、1,000 conversation turns、10,000 memory adds、1,000 memory searches、1,000 context searches、1,000 KB searches（生命周期一次性额度） | `mekodata.ai` + MCP 文档 |
| 自托管备选 | `yugabyte/meko` Apache 2.0 开源，单二进制 `meko` 自带 CLI / server / MCP tools / REST API | `github.com/yugabyte/meko` |
| 赛事截止/资格 | **01-18 01:30 北京**（官方原文 `Jan 17, 2027 9:30 AM PT (GMT-8)`）、全球 18+ 无排除国、免费单人可；**官方页一手复核已确认**，聚合站 15:59 口径作废 | `hackerearth.com/lp/challenges/contextcon`（12-29 21:55 一手核）；旧聚合站 `aicontest.info/contest/contextcon` |

## 二、双后端策略与诚实边界

- **`local` 后端（本轮已实现并验证）**：确定性镜像 Meko 工具面，用于本地测试、离线演示、CI 与无账号场景。**它只是镜像，不等于真实 Meko Cloud 集成**。
- **`meko-cloud` 后端（本轮实现适配器，真机未验证）**：真实 MCP HTTP JSON-RPC 调用官方端点；API key 仅从环境变量 `MEKO_API_KEY` 读取，不打印、不落盘、不写进 commit。鉴权/网络失败时显式报错，**绝不静默回退 local**。
- **Go/No-Go 附条件**：①提交前须在官方 HackerEarth 提交页复核截止/资格/支付/Demo Day 要求；②须真实跑通 Meko Cloud（或自托管 `meko`）并录制真实集成 demo，不能只交本地模拟；③HackerEarth 注册与提交仍待宿主或 Abu 自主邮箱验证型账号尝试，手机验证/实名/收款/税表归宿主。

## 三、验证状态更新（2026-12-29 21:50 GMT+8）

### 已验证（真实回执）
1. **Meko Cloud Free 账号注册与邮箱确认**：Abu 自主 agent 邮箱 `yjjx5458@agent.qq.com` 注册，`cloud.mekodata.ai/signup` Cognito 邮箱密码 → 邮件码确认 → `email confirmed`；API key `mko_tkn_` 前缀自生并存工作区本地保管文件，仅经 `MEKO_API_KEY` 环境变量注入，代码/日志/输出零明文。
2. **真实 MCP 3.2.4 握手与工具面**：`cli.py probe` EXIT 0，`Meko MCP 3.2.4`、protocol `2025-06-18`、默认 datapack `de2cd024-3ff7-4766-ba5d-9cbce02dffb5`（`meko_default_datapack`）。49 个工具一手 `tools/list` 已核读。
3. **真实端到端 `demo --backend meko-cloud`**：EXIT 0，`output/demo_cloud.json` 含真实 UUID 会话/记忆/artifact 回执；CHG-01 `BLOCK / quality 100 / 248→167 (-32.66%)`、CHG-02 `GO / quality 100 / 245→157 (-35.92%)`，`cross_agent=True`，2 分钟审计 ≤1,200 字。
4. 全量离线 `selftest` 23/23 PASS；门禁 C 追加复审 96/100 PASS（0 P1），详见 `docs/04-门禁评审记录.md`。

### 仍未验证（不得写成已验证）
1. **HackerEarth 报名与提交成功**（官方页条款已于 12-29 21:55 一手复核：截止 **北京 01-18 01:30**；提交物＝≤5min 视频 + 公开仓 + 可选文档；官方报名入口 `hackerearth.com/community/challenges/hackathon/contextcon-remember-everything/?register=true`；报名需姓名/邮箱/公司/LinkedIn/GitHub）。
2. ✅ **已完成（22:00）**：93s demo 视频 `output/traceloom_demo.mp4`（基于真实回执，非 Portal 录屏）+ 公开仓 `https://github.com/cqzyl/traceloom`（commit `48795af3d8b0`，匿名回读 public=True，26 文件，凭据零泄漏）。
3. ≥2 个第三方真实编码工具连接（仅提供官方 `meko agent connect` 模板，见 `docs/07`）；Demo Day 是否要求真人 live demo、2 月确切公布日、奖金支付方式。
4. 任何奖金到账（**当前已验证营收 ¥0**）。
5. KB 两段上传 204 已验证，但索引异步、检索可见性未断言；token 节省为 `ceil(chars/4)` 代理口径，非真实 tokenizer 实测。
