# ContextCon 提交前完备性自检报告

- 生成时间：2026-12-30T09:05:18+08:00（GMT+8）
- 判定：**PASS**（总 11 项：PASS 11 / WARN 0 / FAIL 0）
- 官方硬截止：**2027-01-18 01:30**（北京）｜公开仓：https://github.com/cqzyl/traceloom
- 验证边界：local/offline verification only; HackerEarth registration/submission, third-party coding agent connections, Demo Day and prize payout NOT verified

| 检查项 | 状态 | 细节 |
|---|---|---|
| `demo_video_duration` | PASS | exists=True duration=108.0s limit=300.0s bytes=528091 codec=h264 |
| `public_repo_and_setup` | PASS | repo_ref=True setup_section=True url=https://github.com/cqzyl/traceloom |
| `remote_repo_anonymous` | PASS | {"reachable": true, "private": false, "default_branch": "main", "pushed_at": "2026-12-29T15:11:30Z", "html_url": "https://github.com/cqzyl/traceloom"} |
| `official_deadline` | PASS | expected=2027-01-18 01:30 in_readme=True in_handoff=True |
| `host_handoff_pack` | PASS | english_description=True signup_fields=True |
| `meko_evidence_pack` | PASS | demo_cloud=True selflearning=True protocol_probe=True theme01_metrics=True |
| `selftest` | PASS | exit=0 tests=31 failures=0 errors=0 tail=OK |
| `credential_scan` | PASS | scanned_files=36 hits=0 |
| `gate_records` | PASS | required=5 missing=[] |
| `video_evidence_freshness` | PASS | video_mtime=2026-12-30 09:04 newest_evidence_mtime=2026-12-29 23:10 stale=False (video generated before later receipts; consider regenerating with make_demo_video.py) |
| `readme_commit_annotation` | PASS | no stale hardcoded commit pin; README says '以远端 main 当前 HEAD 为准' |

## 结论

P1 项全过＝Abu 侧提交物可交付宿主；P2 WARN 为建议改进项，不影响提交资格但影响材料一致性。未报名/未提交/未上传视频/未支出承诺。
