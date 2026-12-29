# 真实 Meko Cloud 接入 · 增量需求 / 细节文档与门禁 A/B 评审（2026-12-29 21:35 GMT+8）

> 本文件是 `01-需求文档.md` / `02-细节文档.md` 的**增量补充**，仅覆盖「把 `meko-cloud` 从适配器升级为真实可验证后端」这一变更；原文档其余条款不变。按《项目开发流程规范.md》门禁 A→B→开发→门禁 C 执行。

## 一、一手核实事实（2026-12-29 21:32~21:35）

| 核验项 | 一手事实 | 来源 |
|---|---|---|
| MCP 端点 | `https://mcp.mekodata.ai/mcp` | `docs.mekodata.ai/reference/mcp-server/` |
| 鉴权 header（**关键**） | 必须同时具备 `Authorization: Bearer mko_tkn_...` **与** `User-Agent: meko-mcp-installer/1.0`；原文：「Meko reads only the `Authorization` header, and its value must start with `Bearer`. ... Meko also rejects requests that don't include `User-Agent`.」`API_KEY`/`MEKO_API_KEY`/`X-Api-Key` 环境变量或 header 均无效 | `docs.mekodata.ai/use-meko/connect/` |
| 匿名探针实测 | 无 key POST `initialize` → **HTTP 401** + `www-authenticate: Bearer error="invalid_token"`；无公开 tool list / health check | 本机 curl 实测（21:32:43 GMT） |
| API key 获取 | 控制台 **Settings > API Keys > Generate API key**，全量 key 仅显示一次，前缀 `mko_tkn_` | `docs.mekodata.ai/use-meko/connect/` |
| 注册入口 | `https://cloud.mekodata.ai/signup`；Cognito 邮箱密码注册（`/api/v1/auth/signup` → 邮件码 `/api/v1/auth/confirm-signup`），Free 层 $0 免信用卡；也提供 Google / LinkedIn | `cloud.mekodata.ai` + 公开前端 bundle `index-BDENE6tf.js`（21:34） |
| OAuth 限制 | 命令行 `127.0.0.1` callback 获 HTML `403 Forbidden`；CI/CLI 只能用 API key | `docs.mekodata.ai/use-meko/connect/` |
| 自托管可行性 | `yugabyte/meko` 单二进制 Apache 2.0、无需账号，但**仅支持 Linux x64/arm64 与 macOS 14+ Apple Silicon，明确不支持 Windows**；本机 win32，故自托管不在本轮路径 | `github.com/yugabyte/meko` + `docs.mekodata.ai/quick-start/` |
| 默认 datapack | 注册后自动创建 `meko_default_datapack`；工具调用以 `datapack_id` 选包 | `docs.mekodata.ai/quick-start/#cloud` |

**结论**：真实 Meko Cloud 接入 = **GO**，路径为「Abu 自主 agent 邮箱注册 Free 账号 → 自生 API key 存工作区 → `MEKO_API_KEY` 环境变量注入 → 真实 MCP 调用」；不碰宿主凭据/实名/支付。

## 二、门禁 A：需求文档（增量）

- **目标**：让 `demo --backend meko-cloud` 在真实 Meko Cloud 上跑通完整四-agent 协作与决策留痕，取得真实 MCP 回执（非本地镜像），使 ContextCon「Every project must use Meko as its context layer」具备可核验证据。
- **范围**：①修正 `MekoCloudBackend` 协议层以符合官方一手鉴权与 MCP 2025-06-18 握手；②新增连通性探针 `probe`；③离线协议断言测试；④真实账号注册与真实 `demo --backend meko-cloud` 实跑；⑤门禁 C 终审与验证边界刷新。
- **验收判据**：
  1. 离线测试全绿且新增断言证明双 header、`initialize` 握手、`Mcp-Session-Id` 复用、错误脱敏、零 `scope` 参数。
  2. 真实 MCP `initialize` + `datapack_list` 返回成功回执。
  3. `demo --backend meko-cloud` 端到端成功，产出真实 `output/demo_cloud.json`，明确标注真实回执与未验证项。
  4. 凭据治理：API key 仅存工作区本地保管文件、仅经环境变量读取；任何代码/日志/输出/提交均不出现 key 明文；失败显式报错、绝不静默回退 `local`。
- **不做**：不接触宿主 QQ 邮箱凭据/手机号/实名/支付；不生成对外提交；不修改 SD II 任何文件；不在 Windows 上强装自托管二进制。
- **身份与预算**：Abu 自主 agent 邮箱（`yjjx5458@agent.qq.com`）邮箱验证型账号，密码自生并按工作区既有方式本地保管；零资金支出。

## 三、门禁 B：细节文档（增量）

### 1. 协议层修改（`src/meko_adapter.py`）
- `_headers()` 固定注入 `Authorization: Bearer <key>`、`User-Agent: meko-mcp-installer/1.0`、`Content-Type: application/json`、`Accept: application/json, text/event-stream`、`MCP-Protocol-Version: 2025-06-18`；若有 `Mcp-Session-Id` 则附带。
- `initialize()`：POST `initialize`（`protocolVersion=2025-06-18`，`clientInfo=traceloom/0.2`），从响应头取 `Mcp-Session-Id`，随后发送 `notifications/initialized`（202 空体）；会话 ID 缓存在实例上。
- `_post()` 统一处理 JSON 与 SSE `data:` 响应、202/204 空响应；HTTPError 仅输出状态码与方法名，**不回显响应体**（避免 token 回显）；检测 `free_tier_limit_reached` 映射为 `FreeTierLimitError`；检测 MCP `isError` 显式抛错。
- `_call()` 先 `_ensure_initialized()` 再 `tools/call`；参数始终 `pop("scope", None)`；保留 `content[0].text` 的 JSON/文本解析；返回结构兼容 `{"data": ...}`。
- 新增 `datapack_list()` 与 `probe()`；`probe()` 返回脱敏连接摘要（端点、session 是否存在、datapack 数量与名称），不含 API key。

### 2. 测试增量（`tests/test_all.py`）
- `test_09` 升级：模拟 initialize → initialized → tools/call 三阶段，断言两 header 齐备、session id 透传、不发送 `scope`、按序调用。
- 新增 `test_09b`：错误路径脱敏，断言异常文本不含 API key 明文；`isError` 与 `free_tier_limit_reached` 正确映射。

### 3. 开发顺序（渐进、每步可验证）
1. 写门禁 A/B 文档（本文件）→ 自评通过。
2. 修改 `meko_adapter.py` → 跑 `selftest` 全量离线断言。
3. 用 Abu agent 邮箱完成 `cloud.mekodata.ai` 注册与邮件码确认；登录控制台生成 API key 并本地保管。
4. 以 `MEKO_API_KEY` 注入执行 `probe` 与 `demo --backend meko-cloud`；按真实返回逐项修正工具参数/schema 差异（如有）。
5. 门禁 C 终审（模拟评委视角，P1 全修并复审）+ 刷新文档/待办/简报/日志。

### 4. 风险与回退
- 真实工具参数名与文档不符 → 以 MCP `tools/list` 一手返回为准修正适配器（不伪造成功）。
- 邮箱验证邮件未达 / agent 邮箱被拒 → 记为 No-Go 并如实报备，保留离线镜像后端，不伪称已集成。
- Free 配额生命周期额度 → 本轮调用 ≤100 次，避免浪费；不刷配额。

## 四、门禁 A / B 自评结论

- **门禁 A（需求）**：98/100 **PASS**。目标、验收、边界、凭据治理与预算明确；唯一附条件＝真实账号注册尚未执行。
- **门禁 B（细节）**：96/100 **PASS**。协议细节一手锚定、开发顺序可验证、测试可断言；工具级 schema 待真实 `tools/list` 复核。
- 允许进入步骤 2~5；**门禁 C 必须在真实集成与全量测试完成后执行，不得预写结论**。

## 五、执行结果（2026-12-29 21:50 GMT+8）

- 步骤 2~5 全部完成；真实 3.2.4 `tools/list`（49 工具）与实跑回执暴露的 6 项差异已逐项修复，详见 `docs/04-门禁评审记录.md`「门禁 C 追加复审」。
- **门禁 C 追加复审：96/100 PASS（0 P1）**；离线 `selftest` 23/23 PASS；真实 `probe` 与 `demo --backend meko-cloud` 均 EXIT 0，`output/demo_cloud.json` 为真实回执。
- 凭据治理达成：自生 API key 仅存工作区保管文件、以环境变量注入，`contextcon-app/` 全目录 0 处明文；S3 预签名表单仅工具链内部处理。
