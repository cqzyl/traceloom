# 2-Minute Audit · CHG-01

- **改动**：core/rules.py / symbol `load_conventions`
- **结论**：risk=BLOCK（impact=0.855）→ gate=REVIEWER + RELEASE SIGN-OFF
- **证据 artifact**：`1f11651ca8426b53de638a421373866e34adc5a47df1f8907ace9977381642da`

## 命中约定（为何如此行动）
- [P0] **零赛码红线**（CONV-01）：2027-01-29 23:00 北京前车仓维持零赛码；提前提交任何赛码会导致赛车停跑且后续 commit 删除仍算数。
- [P0] **零外来库硬约束**（CONV-02）：赛码不得引入外来库；CI 严格审计必须 blockers=0，违者一票否决。
- [P0] **凭据与身份硬禁**（CONV-03）：不接触任何密码/验证码/cookie/凭据，不代实名、不代收款；API key 仅可从环境变量读取且不打印不落盘。
- [P0] **两道前置评审门禁 + 终审**（CONV-04）：需求文档过门禁 A、细节文档过门禁 B 后才可开发；开发完全完成后门禁 C 终审，P1 全修复并复审通过才过关。
- [P0] **诚实区分本地与真机验证**（CONV-06）：不得把本地/代码测试通过写成真机验证通过，不得伪造实测数据或画面；未验证项须显式标注。
- [P0] **不碰 drops/CTF 人手禁区**（CONV-12）：实时赛页 drops 与 CTF 规则禁止脚本/代理读取或操作，仅限人手；策略不依赖它们。

## Agent 行动链（按 conversation trace 回放）
1. **planner** — Planner retrieved 4 shared context hits; match_quality=mid.
2. **implementer** — Implementer reused 3 shared memories and wrote one learned convention.
3. **reviewer** — Reviewer hit 8 conventions including 6 P0 redlines; risk=BLOCK, gate=REVIEWER + RELEASE SIGN-OFF.
4. **release** — Release replayed 3 turns and artifact 1f11651ca842.

## 确定性与成本
- 质量评分：100/100（checks={"evidence_attached": tru...
