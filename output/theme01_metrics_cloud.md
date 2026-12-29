# Theme 01 · Before vs After 度量（确定性代理口径）

> 数据源：`output/demo_cloud.json`（backend=`meko-cloud`，real Meko Cloud MCP receipts）
> 口径声明：token 为 `ceil(chars/4)` 代理值，非真实 tokenizer；P0 红线覆盖为「无共享 datapack → 0 条检索命中」与「Meko 共享记忆 → 真实命中」的对照，非真实生产违规事故统计；重复灌输次数按 4 角色 × 12 条约定确定性计算。

## 1. 重复约定灌输（repeated prompts 代理）

| 指标 | Before（无 Meko 共享 datapack） | After（Meko 单一 datapack） | 下降 |
|---|---:|---:|---:|
| 约定灌输次数（4 agents × 12 条约定） | 48 | 12 | 75.0% |

## 2. 逐变更对照（真实 MCP 回执派生）

| Change | Risk | Baseline tokens | Shared tokens | Token saving | P0 红线覆盖 Before→After | 命中约定数 | Quality | 跨 agent 记忆可见 |
|---|---|---:|---:|---:|---:|---:|---:|---|
| CHG-01 | BLOCK | 248 | 167 | 32.66% | 0→6 | 8 | 100/100 | True |
| CHG-02 | GO | 245 | 157 | 35.92% | 0→0 | 0 | 100/100 | True |

## 3. Meko 自学习闭环（官方 `Use of Meko 30%` · learning 维度，真实回执）

> 原始回执：`output/selflearning_cloud.json`（backend=`meko-cloud`，datapack `de2cd024-3ff7-4766-ba5d-9cbce02dffb5`）

- `selflearning_status` quality.pct：**9% → 9%**
- `selflearning_verify` 重放弱搜索：band **mid → mid**（band_upgraded=False）、best_score Δ=-0.0001、server_outcome=`worse`
- 上下文补丁仅从 `data/sample_project.json` 约定 CONV-06, CONV-10, CONV-02, CONV-03 派生；**不主张 band 升级或质量分提升**，服务端 outcome 与实测字段并列陈述。

## 4. 未验证/不可主张

- 未接入第三方真实编码工具（Claude Code / Cursor / Codex），故「≥2 个不同编码 agent 产出一致代码」仅以 4 个自研确定性角色 + 官方 `meko agent connect` 配置模板覆盖，见 `docs/07-多工具连接与主题01对齐.md`。
- 未测量真实生产违规数、真实 LLM tokenizer 计数、真机延迟与费用；无奖金到账（已验证营收 ¥0）。
