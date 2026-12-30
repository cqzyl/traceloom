#!/usr/bin/env python3
"""ContextCon submission preflight verifier (offline-first, optional --remote).

Checks official submission requirements and local evidence for TraceLoom.
Read-only with respect to host identity, credentials, and external submissions.
Usage:
    D:/development/python/python.exe tools/submission_preflight.py [--remote]
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUTPUT = ROOT / "output"
FFPROBE = Path("D:/ffmpeg/bin/ffprobe.exe")
PYTHON = Path(sys.executable)
REPO_URL = "https://github.com/cqzyl/traceloom"
OFFICIAL_DEADLINE_BJ = "2027-01-18 01:30"
VIDEO_LIMIT_S = 300.0

SECRET_PATTERNS = [
    (r"mko_tkn_[A-Za-z0-9_\-]{8,}", "Meko API key"),
    (r"MEKO_API_KEY\s*=\s*[A-Za-z0-9_\-]{8,}", "inline MEKO_API_KEY"),
    (r"sk-[A-Za-z0-9_\-]{16,}", "sk- token"),
    (r"gh[pousr]_[A-Za-z0-9]{20,}", "GitHub token"),
]
SKIP_DIRS = {".git", "__pycache__", ".venv", "node_modules"}


def check(name: str, ok: bool, detail: str, level: str = "P1") -> dict:
    return {"name": name, "status": "PASS" if ok else ("WARN" if level == "P2" else "FAIL"), "level": level, "detail": detail}


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace") if path.is_file() else ""


def probe_video(path: Path) -> dict:
    info = {"exists": path.is_file()}
    if not info["exists"]:
        return info
    info["bytes"] = path.stat().st_size
    if FFPROBE.is_file():
        try:
            cp = subprocess.run(
                [str(FFPROBE), "-v", "error", "-show_entries",
                 "format=duration:stream=width,height,codec_name", "-of", "json", str(path)],
                capture_output=True, text=True, timeout=30, check=True,
            )
            data = json.loads(cp.stdout)
            info["duration_s"] = float(data.get("format", {}).get("duration", 0) or 0)
            for st in data.get("streams", []):
                if st.get("width"):
                    info["width"] = st.get("width")
                    info["height"] = st.get("height")
                    info["codec"] = st.get("codec_name")
                    break
        except Exception as exc:  # noqa: BLE001
            info["probe_error"] = str(exc)
    return info


def scan_secrets() -> dict:
    hits = []
    scanned = 0
    for path in sorted(ROOT.rglob("*")):
        if not path.is_file() or any(part in SKIP_DIRS for part in path.relative_to(ROOT).parts):
            continue
        if path.suffix.lower() in {".mp4", ".png", ".jpg", ".zip", ".pyc"}:
            continue
        scanned += 1
        text = read_text(path)
        for pattern, label in SECRET_PATTERNS:
            for m in re.finditer(pattern, text):
                rel = str(path.relative_to(ROOT)).replace("\\", "/")
                if rel == "tools/submission_preflight.py":
                    continue  # scanner's own pattern table
                if "_SECRET_SHOULD_NEVER_LEAK" in m.group(0) or "REDACTED" in m.group(0):
                    continue  # explicit test fixture sentinel, not a real credential
                hits.append({"file": rel, "line": text.count("\n", 0, m.start()) + 1, "kind": label})
    return {"scanned_files": scanned, "hits": hits}


def run_selftest() -> dict:
    try:
        cp = subprocess.run(
            [str(PYTHON), str(ROOT / "src" / "cli.py"), "selftest"],
            capture_output=True, text=True, timeout=120, cwd=str(ROOT),
        )
        out = (cp.stdout + "\n" + cp.stderr).strip()
        m = re.search(r"tests=(\d+)\s+failures=(\d+)\s+errors=(\d+)", out)
        return {
            "exit_code": cp.returncode,
            "tests": int(m.group(1)) if m else None,
            "failures": int(m.group(2)) if m else None,
            "errors": int(m.group(3)) if m else None,
            "pass_line": "TRACELOOM_SELFTEST PASS" in out,
            "tail": out.splitlines()[-1] if out else "",
        }
    except Exception as exc:  # noqa: BLE001
        return {"exit_code": -1, "error": str(exc)}


def remote_repo_check() -> dict:
    import urllib.request
    url = "https://api.github.com/repos/cqzyl/traceloom"
    req = urllib.request.Request(url, headers={"Accept": "application/vnd.github+json", "User-Agent": "traceloom-preflight/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return {"reachable": True, "private": data.get("private"), "default_branch": data.get("default_branch"),
                "pushed_at": data.get("pushed_at"), "html_url": data.get("html_url")}
    except Exception as exc:  # noqa: BLE001
        return {"reachable": False, "error": str(exc)}


VIDEO_HOSTS = ("youtube.com", "youtu.be", "vimeo.com", "bilibili.com", "b23.tv", "streamable.com")


def public_video_link_check(url: str) -> dict:
    """匿名校验宿主提供的公开视频链接；不代持账号、不接触凭据、不下载视频。

    oEmbed 仅证明视频存在且元数据可匿名读取，不区分 public / unlisted；
    若评委需要可访问链接，仍以宿主浏览器无痕窗口实测为准。
    """
    import urllib.parse
    import urllib.request
    if not url:
        return {"provided": False}
    try:
        p = urllib.parse.urlparse(url.strip())
    except Exception as exc:  # noqa: BLE001
        return {"provided": True, "ok": False, "error": f"invalid_url: {exc}"}
    host = (p.hostname or "").lower()
    ok_host = p.scheme in ("http", "https") and any(host == h or host.endswith("." + h) for h in VIDEO_HOSTS)
    if not ok_host:
        return {"provided": True, "ok": False, "host": host, "error": "unsupported_or_nonpublic_host"}
    req = urllib.request.Request(url.strip(), method="GET",
                                 headers={"User-Agent": "traceloom-preflight/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            status = resp.status
            final_url = resp.geturl()
    except urllib.error.HTTPError as exc:
        return {"provided": True, "ok": False, "host": host, "http_status": exc.code,
                "network_blocked": False, "error": f"HTTP {exc.code}"}
    except Exception as exc:  # noqa: BLE001
        # 网络阻断/超时 ≠ 视频链接无效；降级为 WARN，不误导宿主
        return {"provided": True, "ok": False, "host": host, "network_blocked": True,
                "error": str(exc), "advice": "本环境无法匿名访问该托管站，请在浏览器无痕窗口人工确认评委可见性"}
    out = {"provided": True, "ok": status == 200, "host": host,
           "status": status, "final_url": final_url, "network_blocked": False,
           "boundary": "anonymous HTTP 200 + oEmbed only; public vs unlisted NOT distinguished"}
    if "youtube.com" in host or host == "youtu.be":
        oembed = "https://www.youtube.com/oembed?url=" + urllib.parse.quote(url.strip(), safe="") + "&format=json"
        try:
            oreq = urllib.request.Request(oembed, headers={"User-Agent": "traceloom-preflight/1.0"})
            with urllib.request.urlopen(oreq, timeout=20) as r:
                d = json.loads(r.read().decode("utf-8"))
            out["oembed"] = {"ok": True, "title": d.get("title"), "author": d.get("author_name")}
        except urllib.error.HTTPError as exc:
            out["oembed"] = {"ok": False, "http_status": exc.code}
            out["ok"] = False
            out["network_blocked"] = False
        except Exception as exc:  # noqa: BLE001
            out["oembed"] = {"ok": False, "error": str(exc)}
            out["ok"] = False
            out["network_blocked"] = True
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--remote", action="store_true", help="also check public GitHub repo anonymously")
    ap.add_argument("--video-url", default="", help="hosted demo video URL to verify anonymously (optional)")
    args = ap.parse_args()

    results = []
    readme = read_text(ROOT / "README.md")
    handoff = read_text(ROOT / "docs" / "08-宿主报名与提交交接清单.md")
    handoff_path = ROOT / "docs" / "08-宿主报名与提交交接清单.md"

    # 1. Official submission artefact: demo video
    v = probe_video(OUTPUT / "traceloom_demo.mp4")
    dur = v.get("duration_s", 0)
    results.append(check(
        "demo_video_duration", v.get("exists", False) and 0 < dur < VIDEO_LIMIT_S,
        f"exists={v.get('exists')} duration={dur}s limit={VIDEO_LIMIT_S}s bytes={v.get('bytes')} codec={v.get('codec')}",
    ))

    # 2. Public repo + setup instructions
    has_repo = REPO_URL in readme and REPO_URL in handoff
    has_setup = "快速开始" in readme and "selftest" in readme and "demo" in readme
    results.append(check("public_repo_and_setup", has_repo and has_setup,
                         f"repo_ref={has_repo} setup_section={has_setup} url={REPO_URL}"))
    if args.remote:
        rem = remote_repo_check()
        results.append(check("remote_repo_anonymous", rem.get("reachable") and rem.get("private") is False,
                             json.dumps(rem, ensure_ascii=False)))

    # 2b. Optional hosted demo video link (provided after host uploads)
    if args.video_url:
        vlink = public_video_link_check(args.video_url)
        results.append(check("hosted_demo_video_link", vlink.get("ok") is True,
                             json.dumps(vlink, ensure_ascii=False),
                             level="P2" if vlink.get("network_blocked") else "P1"))

    # 3. Official deadline consistency
    dl_ok = OFFICIAL_DEADLINE_BJ in readme and OFFICIAL_DEADLINE_BJ in handoff and "15:59" not in handoff.split("聚合站")[0]
    results.append(check("official_deadline", dl_ok,
                         f"expected={OFFICIAL_DEADLINE_BJ} in_readme={OFFICIAL_DEADLINE_BJ in readme} in_handoff={OFFICIAL_DEADLINE_BJ in handoff}"))

    # 4. Host handoff pack
    desc_ok = "英文 Description" in handoff and "TraceLoom gives four coding agents" in handoff
    fields_ok = "First Name" in handoff and "Create Password" in handoff and "1027869582@qq.com" in handoff
    results.append(check("host_handoff_pack", desc_ok and fields_ok,
                         f"english_description={desc_ok} signup_fields={fields_ok}"))

    # 5. Evidence pack (Meko 30% + Theme 01)
    cloud = OUTPUT / "demo_cloud.json"
    learn = OUTPUT / "selflearning_cloud.json"
    proto = OUTPUT / "mcp_protocol_probe.json"
    metrics = OUTPUT / "theme01_metrics_cloud.md"
    try:
        cj = json.loads(read_text(cloud))
        cloud_ok = bool(cj) and ("CHG-01" in read_text(cloud)) and ("CHG-02" in read_text(cloud))
    except Exception:  # noqa: BLE001
        cloud_ok = False
    try:
        lj = json.loads(read_text(learn))
        vs = lj.get("verify_summary", {}) if isinstance(lj, dict) else {}
        learn_ok = bool(lj) and ("band_upgraded" in json.dumps(vs)) and (vs.get("band_upgraded") is False)
    except Exception:  # noqa: BLE001
        learn_ok = False
    try:
        pj = json.loads(read_text(proto))
        proto_ok = pj.get("all_pass") is True and (pj.get("tool_count") or 0) > 0
    except Exception:  # noqa: BLE001
        proto_ok = False
    results.append(check("meko_evidence_pack", cloud_ok and learn_ok and proto_ok and metrics.is_file(),
                         f"demo_cloud={cloud_ok} selflearning={learn_ok} protocol_probe={proto_ok} theme01_metrics={metrics.is_file()}"))

    # 6. Self-test
    st = run_selftest()
    results.append(check("selftest", st.get("exit_code") == 0 and (st.get("tests") or 0) > 0
                         and st.get("failures") == 0 and st.get("errors") == 0,
                         f"exit={st.get('exit_code')} tests={st.get('tests')} failures={st.get('failures')} errors={st.get('errors')} tail={st.get('tail', '')}"))

    # 7. Credential hygiene
    sec = scan_secrets()
    results.append(check("credential_scan", len(sec["hits"]) == 0,
                         f"scanned_files={sec['scanned_files']} hits={len(sec['hits'])}"))

    # 8. Gate records
    gates = ["docs/01-需求文档.md", "docs/02-细节文档.md", "docs/04-门禁评审记录.md",
             "docs/09-自学习闭环_需求与细节评审.md", "docs/10-协议层连通性自检_门禁记录.md"]
    missing = [p for p in gates if not (ROOT / p).is_file()]
    results.append(check("gate_records", not missing, f"required={len(gates)} missing={missing}"))

    # 9. Advisory: video freshness vs latest evidence & README commit freshness
    if v.get("exists"):
        v_mtime = (OUTPUT / "traceloom_demo.mp4").stat().st_mtime
        newest = max((p.stat().st_mtime for p in [cloud, learn, proto, metrics] if p.is_file()), default=v_mtime)
        stale = newest > v_mtime + 60
        results.append(check(
            "video_evidence_freshness", not stale,
            f"video_mtime={dt.datetime.fromtimestamp(v_mtime).strftime('%Y-%m-%d %H:%M')} "
            f"newest_evidence_mtime={dt.datetime.fromtimestamp(newest).strftime('%Y-%m-%d %H:%M')} "
            f"stale={stale} (video generated before later receipts; consider regenerating with make_demo_video.py)",
            level="P2",
        ))

    m = re.search(r"commit\s+`([0-9a-f]{12})`", readme)
    results.append(check(
        "readme_commit_annotation", m is None,
        "no stale hardcoded commit pin; README says '以远端 main 当前 HEAD 为准'" if m is None
        else f"README pins stale commit `{m.group(1)}`; replace with '以远端 main 当前 HEAD 为准'",
        level="P2",
    ))

    fails = [r for r in results if r["status"] == "FAIL"]
    warns = [r for r in results if r["status"] == "WARN"]
    report = {
        "generated_at": dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).isoformat(timespec="seconds"),
        "app": "TraceLoom", "repo": REPO_URL, "official_deadline_bj": OFFICIAL_DEADLINE_BJ,
        "checks_total": len(results), "pass": len(results) - len(fails) - len(warns),
        "warn": len(warns), "fail": len(fails),
        "verdict": "PASS" if not fails and not warns else ("PASS_WITH_WARNINGS" if not fails else "FAIL"),
        "boundary": "local/offline verification only; HackerEarth registration/submission, third-party coding agent connections, Demo Day and prize payout NOT verified",
        "checks": results,
    }
    OUTPUT.mkdir(parents=True, exist_ok=True)
    (OUTPUT / "submission_preflight.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    lines = [
        "# ContextCon 提交前完备性自检报告", "",
        f"- 生成时间：{report['generated_at']}（GMT+8）",
        f"- 判定：**{report['verdict']}**（总 {report['checks_total']} 项：PASS {report['pass']} / WARN {report['warn']} / FAIL {report['fail']}）",
        f"- 官方硬截止：**{OFFICIAL_DEADLINE_BJ}**（北京）｜公开仓：{REPO_URL}",
        f"- 验证边界：{report['boundary']}", "",
        "| 检查项 | 状态 | 细节 |", "|---|---|---|",
    ]
    for r in results:
        lines.append(f"| `{r['name']}` | {r['status']} | {r['detail']} |")
    lines += ["", "## 结论", "", "P1 项全过＝Abu 侧提交物可交付宿主；P2 WARN 为建议改进项，不影响提交资格但影响材料一致性。未报名/未提交/未上传视频/未支出承诺。"]
    (OUTPUT / "submission_preflight.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    print(f"SUBMISSION_PREFLIGHT {report['verdict']} checks={report['checks_total']} pass={report['pass']} warn={report['warn']} fail={report['fail']}")
    for r in results:
        print(f"  [{r['status']}] {r['name']}: {r['detail']}")
    return 0 if not fails else 1


if __name__ == "__main__":
    raise SystemExit(main())
