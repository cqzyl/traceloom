#!/usr/bin/env python3
"""TraceLoom 全量本地测试（Python 3.12 unittest，零第三方依赖）。"""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src"
sys.path.insert(0, str(SRC))

import blast_engine
import conventions
import meko_adapter
import trace
from agents import run_collaborative_task
from cli import run_demo
from meko_adapter import (FreeTierLimitError, LocalBackend, MekoBackend,
                          MekoBackendError, MekoCloudBackend, score_relevance)
from trace import two_minute_audit


class TestMekoAdapter(unittest.TestCase):
    def setUp(self):
        self.b = LocalBackend()
        self.project = conventions.load_sample()

    def test_01_tool_surface(self):
        for name in ("context_search", "memory_add", "memory_search", "conversation_create",
                     "conversation_add_message", "conversation_get", "track_token_usage",
                     "artifact_put", "artifact_get"):
            self.assertTrue(callable(getattr(MekoBackend, name)))
            self.assertTrue(callable(getattr(self.b, name)))

    def test_02_memory_add_search(self):
        self.b.memory_add("零赛码红线 2027-01-29 23:00", agent_id="planner",
                          metadata={"priority": "P0"})
        hits = self.b.memory_search("零赛码红线", agent_id="reviewer")
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0]["score"], 1.0)

    def test_03_context_search_three_buckets(self):
        conventions.codify(self.b, self.project)
        res = self.b.context_search("零外来库 blockers", limit=3)
        self.assertEqual(set(res["buckets"]), {"memory", "knowledge_base", "conversation"})
        self.assertIn(res["match_quality"], {"high", "mid", "low"})
        self.assertIsInstance(res["agent_hint"], str)

    def test_04_conversation_create_idempotent(self):
        a = self.b.conversation_create("s1", title="t")
        c = self.b.conversation_create("s1", title="t")
        self.assertEqual(a["conversation_id"], c["conversation_id"])
        self.assertFalse(c["reused"])

    def test_05_conversation_message_deterministic_seed(self):
        cid = self.b.conversation_create("s2")["conversation_id"]
        m1 = self.b.conversation_add_message(cid, "q", "a", seed="fixed")
        m2 = self.b.conversation_add_message(cid, "q", "a", seed="fixed")
        self.assertEqual(m1["message_id"], m2["message_id"])

    def test_06_token_usage_attribution(self):
        cid = self.b.conversation_create("s3")["conversation_id"]
        e = self.b.track_token_usage(cid, "planner", 100, 32)
        self.assertEqual(e["total_tokens"], 132)
        self.assertEqual(len(self.b.conversation_get(cid)["token_usage"]), 1)

    def test_07_artifact_content_addressed(self):
        a = self.b.artifact_put("r.json", b'{"a":1}')
        b = self.b.artifact_put("r2.json", b'{"a":1}')
        self.assertEqual(a["content_hash"], b["content_hash"])
        self.assertEqual(self.b.artifact_get(a["content_hash"])["content"], '{"a":1}')

    def test_08_free_tier_quota_error(self):
        self.b.usage["memory_adds"] = meko_adapter.FREE_QUOTA["memory_adds"]
        with self.assertRaises(FreeTierLimitError) as ctx:
            self.b.memory_add("overflow")
        self.assertEqual(ctx.exception.metric_name, "memory_adds")

    def test_09_cloud_protocol_headers_handshake_and_no_scope(self):
        calls = []

        class FakeResp:
            def __init__(self, body, headers=None):
                self._body = body
                self.headers = headers or {}
            def read(self):
                return self._body
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return False

        orig = meko_adapter.urllib.request.urlopen

        def fake_urlopen(req, timeout=30):
            body = req.data.decode("utf-8")
            calls.append((json.loads(body), dict(req.header_items())))
            method = calls[-1][0].get("method")
            if method == "initialize":
                return FakeResp(b'{"jsonrpc":"2.0","id":1,"result":{"serverInfo":{"name":"meko"}}}',
                                {"Mcp-Session-Id": "sess-abc"})
            if method == "notifications/initialized":
                return FakeResp(b"")
            tool = calls[-1][0]["params"]["name"]
            if tool == "conversation_create":
                return FakeResp(b'{"jsonrpc":"2.0","id":2,"result":{"content":[{"type":"text","text":"{\\"id\\":\\"conv-fake\\"}"}]}}')
            return FakeResp(b'{"jsonrpc":"2.0","id":3,"result":{"content":[{"type":"text","text":"{}"}]}}')

        meko_adapter.urllib.request.urlopen = fake_urlopen
        try:
            client = MekoCloudBackend(api_key="dummy-key-for-payload-inspection")
            client._call("context_search", {"query": "q", "scope": "read",
                                            "datapack_id": "de2cd024-3ff7-4766-ba5d-9cbce02dffb5"})
        finally:
            meko_adapter.urllib.request.urlopen = orig
        self.assertEqual(len(calls), 4)
        self.assertEqual(calls[0][0]["method"], "initialize")
        self.assertEqual(calls[1][0]["method"], "notifications/initialized")
        self.assertEqual(calls[2][0]["params"]["name"], "conversation_create")
        self.assertEqual(calls[3][0]["method"], "tools/call")
        self.assertNotIn("scope", calls[3][0]["params"]["arguments"])
        self.assertEqual(calls[3][0]["params"]["name"], "context_search")
        self.assertEqual(calls[3][0]["params"]["arguments"]["conversation_id"], "conv-fake")
        headers = dict(calls[3][1])
        self.assertEqual(headers.get("Authorization"), "Bearer dummy-key-for-payload-inspection")
        self.assertEqual(headers.get("User-agent"), "meko-mcp-installer/1.0")
        self.assertEqual(headers.get("Mcp-session-id"), "sess-abc")

    def test_09b_cloud_error_redaction_and_tier_mapping(self):
        class FakeResp:
            def __init__(self, body):
                self._body = body
                self.headers = {}
            def read(self):
                return self._body
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return False

        secret = "mko_tkn_SECRET_SHOULD_NEVER_LEAK"
        orig = meko_adapter.urllib.request.urlopen

        def fake_http_error(req, timeout=30):
            raise meko_adapter.urllib.error.HTTPError(
                req.full_url, 401, "Unauthorized", {},
                __import__("io").BytesIO(f"echo {secret}".encode("utf-8")))

        meko_adapter.urllib.request.urlopen = fake_http_error
        try:
            with self.assertRaises(MekoBackendError) as ctx:
                MekoCloudBackend(api_key=secret).initialize()
            self.assertNotIn(secret, str(ctx.exception))
            self.assertIn("401", str(ctx.exception))
        finally:
            meko_adapter.urllib.request.urlopen = orig

        def fake_tier_error(req, timeout=30):
            body = json.dumps({"jsonrpc": "2.0", "id": 1, "result": {
                "isError": True,
                "content": [{"type": "text", "text": "free_tier_limit_reached memory_adds"}]}})
            return FakeResp(body.encode("utf-8"))

        meko_adapter.urllib.request.urlopen = fake_tier_error
        try:
            client = MekoCloudBackend(api_key="dummy")
            client._initialized = True
            client._active_conversation_id = "conv-fake"
            client._datapack_uuid = "dp-fake"
            with self.assertRaises(FreeTierLimitError):
                client.memory_add("x")
        finally:
            meko_adapter.urllib.request.urlopen = orig

    def test_10_cloud_no_key_no_fallback(self):
        import os
        old = os.environ.pop("MEKO_API_KEY", None)
        try:
            with self.assertRaises(MekoBackendError):
                MekoCloudBackend()
        finally:
            if old is not None:
                os.environ["MEKO_API_KEY"] = old

    def test_11_scoring_deterministic_and_priority(self):
        self.assertEqual(score_relevance("零赛码红线", "零赛码红线"), 1.0)
        p0 = score_relevance("零赛码红线", "零赛码红线", {"priority": "P0"})
        p2 = score_relevance("零赛码红线", "零赛码红线", {"priority": "P2"})
        self.assertGreater(p0, p2)


class TestBlastEngine(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.project = conventions.load_sample()

    def test_12_blast_deterministic_sha(self):
        ch = self.project["changes"][0]
        a = blast_engine.blast_radius(self.project, ch["files"], ch["symbol"])
        b = blast_engine.blast_radius(self.project, ch["files"], ch["symbol"])
        self.assertEqual(a["sha256"], b["sha256"])

    def test_13_block_risk(self):
        ch = self.project["changes"][0]
        res = blast_engine.blast_radius(self.project, ch["files"], ch["symbol"])
        self.assertEqual(res["risk"], ch["expected_risk"])
        self.assertEqual(res["gate"], "REVIEWER + RELEASE SIGN-OFF")

    def test_14_go_risk(self):
        ch = self.project["changes"][1]
        res = blast_engine.blast_radius(self.project, ch["files"], ch["symbol"])
        self.assertEqual(res["risk"], ch["expected_risk"])
        self.assertEqual(res["gate"], "AUTO")

    def test_15_conventions_hit_includes_p0(self):
        ch = self.project["changes"][0]
        blast = blast_engine.blast_radius(self.project, ch["files"], ch["symbol"])
        hits = blast_engine.conventions_hit(self.project["conventions"], blast)
        self.assertTrue(any(h["priority"] == "P0" for h in hits))

    def test_16_quality_score_full(self):
        ch = self.project["changes"][0]
        blast = blast_engine.blast_radius(self.project, ch["files"], ch["symbol"])
        hits = blast_engine.conventions_hit(self.project["conventions"], blast)
        q = blast_engine.quality_score(blast, hits, ch["expected_risk"])
        self.assertEqual(q["score"], 100)


class TestCollaboration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.project = conventions.load_sample()
        cls.backend = LocalBackend()
        cls.memory_ids = conventions.codify(cls.backend, cls.project)
        cls.tasks = [run_collaborative_task(cls.backend, cls.project, ch) for ch in cls.project["changes"]]

    def test_17_codify_twelve_conventions(self):
        self.assertEqual(len(self.memory_ids), 12)
        self.assertEqual(len(set(self.memory_ids)), 12)

    def test_18_cross_agent_memory_visible(self):
        for t in self.tasks:
            self.assertTrue(t["learned_visible_to_reviewer"])

    def test_19_token_saving_quality_not_degraded(self):
        for t in self.tasks:
            cmp = t["release"]["token_comparison"]
            self.assertGreater(t["retrieved_memory_hits"], 0, "shared context must actually retrieve memories")
            self.assertLess(cmp["shared_tokens"], cmp["baseline_tokens"])
            self.assertEqual(t["quality"]["score"], 100)

    def test_20_two_minute_audit_budget(self):
        for t in self.tasks:
            text = two_minute_audit(self.backend, t, self.project)
            self.assertLessEqual(len(text), 1200)
            self.assertIn("2-Minute Audit", text)
            self.assertIn(t["artifact_hash"], text)

    def test_21_demo_outputs_json_md(self):
        payload = run_demo("local")
        self.assertEqual(len(payload["tasks"]), 2)
        out = SRC.parents[0] / "output"
        self.assertTrue((out / "demo.json").exists())
        self.assertTrue((out / "demo.md").exists())
        self.assertTrue((out / "audit_CHG-01.md").exists())

    def test_22_no_credentials_in_artifacts(self):
        blob = json.dumps(self.project, ensure_ascii=False) + (SRC.parents[0] / "output" / "demo.json").read_text(encoding="utf-8")
        for forbidden in ("MEKO_API_KEY=", "ghp_", "Bearer ", "Authorization: Bearer"):
            self.assertNotIn(forbidden, blob)

    def test_23_theme01_before_after_metrics(self):
        import theme01_metrics
        m = theme01_metrics.load_metrics(cloud=False)
        self.assertEqual(m["conventions_total"], 12)
        self.assertEqual(m["conventions_p0"], 6)
        self.assertEqual(m["baseline_convention_injections"], 48)
        self.assertEqual(m["shared_convention_injections"], 12)
        self.assertEqual(m["injection_saving_pct"], 75.0)
        self.assertEqual(len(m["tasks"]), 2)
        for r in m["tasks"]:
            self.assertEqual(r["p0_hits_before"], 0)
            self.assertLess(r["shared_tokens"], r["baseline_tokens"])
            self.assertEqual(r["quality_after"], 100)
        md = theme01_metrics.render_markdown(m)
        self.assertIn("确定性代理口径", md)

    def test_24_cloud_receipt_metrics_if_present(self):
        import theme01_metrics
        path = SRC.parents[0] / "output" / "demo_cloud.json"
        if not path.exists():
            self.skipTest("cloud receipt not present in checkout")
        m = theme01_metrics.load_metrics(cloud=True)
        self.assertEqual(m["backend"], "meko-cloud")
        self.assertEqual(m["verification_boundary"], "real Meko Cloud MCP receipts")
        for r in m["tasks"]:
            self.assertGreater(r["retrieved_memory_hits"], 0)
            self.assertTrue(r["cross_agent_visible"])

    def test_25_selflearning_local_mirror(self):
        from meko_adapter import LocalBackend
        b = LocalBackend()
        b.context_search("nonexistent topic alpha beta")
        st = b.selflearning_status(last="7d")
        self.assertEqual(st["quality"]["searches"], 1)
        self.assertEqual(st["todos"][0]["id"], "add_context")
        log = b.selflearning_query_log(band="all", last="7d")
        self.assertEqual(log["total"], 1)
        self.assertEqual(len(log["rows"]), 1)
        self.assertEqual(b.selflearning_shortfalls("add_context")["total"], 1)
        b.memory_add("nonexistent topic alpha beta: grounded rule text", agent_id="planner", datapack_id="default")
        v = b.selflearning_verify(log_id=log["rows"][0]["id"])
        self.assertEqual(v["band_before"], "low")
        self.assertEqual(v["band_after"], "high")
        self.assertTrue(v["improved"])

    def test_26_selflearning_grounded_context(self):
        import json
        import selflearning_loop
        project = json.loads((SRC.parents[0] / "data" / "sample_project.json").read_text(encoding="utf-8"))
        text, ids = selflearning_loop.build_grounded_context("CHG-01 红线 约定 安全 门禁", project)
        self.assertTrue(ids)
        valid = {c["id"] for c in project["conventions"]}
        self.assertTrue(set(ids).issubset(valid))
        self.assertIn("[TraceLoom self-learning context patch]", text)
        self.assertNotIn("mko_tkn_", text)

    def test_27_selflearning_verify_requires_one_id(self):
        from meko_adapter import LocalBackend, MekoBackendError
        b = LocalBackend()
        with self.assertRaises(MekoBackendError):
            b.selflearning_verify()
        with self.assertRaises(MekoBackendError):
            b.selflearning_verify(log_id="a", test_prompt_id="b")

    def test_28_selflearning_receipt_no_credentials_if_present(self):
        path = SRC.parents[0] / "output" / "selflearning_cloud.json"
        if not path.exists():
            self.skipTest("selflearning cloud receipt not present in checkout")
        text = path.read_text(encoding="utf-8")
        self.assertNotIn("mko_tkn_", text)
        data = json.loads(text)
        self.assertEqual(data["backend"], "meko-cloud")
        self.assertIn("status_before", data)
        self.assertIn("status_after", data)
        self.assertIn("verify", data)

    def test_29_mcp_protocol_probe_headers_and_redaction(self):
        sys.path.insert(0, str(SRC.parents[0] / "tools"))
        import mcp_protocol_probe as p
        headers = p.build_headers("mko_tkn_SECRET_SHOULD_NEVER_LEAK")
        self.assertEqual(headers["User-Agent"], "meko-mcp-installer/1.0")
        self.assertTrue(headers["Authorization"].startswith("Bearer mko_tkn_"))
        redacted = p.redact("token=mko_tkn_SECRET_SHOULD_NEVER_LEAK", "mko_tkn_SECRET_SHOULD_NEVER_LEAK")
        self.assertNotIn("mko_tkn_SECRET_SHOULD_NEVER_LEAK", redacted)
        self.assertIn("<REDACTED>", redacted)
        with self.assertRaises(p.ProtocolProbeError):
            p.build_headers("")

    def test_30_mcp_protocol_probe_evaluate(self):
        sys.path.insert(0, str(SRC.parents[0] / "tools"))
        import mcp_protocol_probe as p
        init = {"result": {"protocolVersion": p.PROTOCOL_VERSION, "serverInfo": {"name": "meko", "version": "3.2.4"}}}
        tools = {"result": {"protocolVersion": p.PROTOCOL_VERSION, "tools": [{"name": f"t{i}"} for i in range(49)]}}
        packs = {"result": {"datapacks": [{"datapack_id": "uuid", "datapack_name": "dp"}]}}
        r = p.evaluate(init, tools, packs, None, conversation_created=True)
        self.assertTrue(r["all_pass"])
        self.assertEqual(r["tool_count"], 49)
        self.assertIn("NO third-party coding agent", r["verification_boundary"])
        self.assertFalse(p.evaluate(init, {"result": {"tools": []}}, packs, None, False)["all_pass"])


def run_all() -> bool:
    suite = unittest.defaultTestLoader.loadTestsFromModule(sys.modules[__name__])
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    print(f"TRACELOOM_SELFTEST {'PASS' if result.wasSuccessful() else 'FAIL'} "
          f"tests={result.testsRun} failures={len(result.failures)} errors={len(result.errors)}")
    return result.wasSuccessful()


if __name__ == "__main__":
    raise SystemExit(0 if run_all() else 1)
