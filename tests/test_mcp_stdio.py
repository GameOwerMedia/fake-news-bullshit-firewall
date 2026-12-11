"""The MCP server starts and lists its tools, from the plugin's own configuration (audit W1).

`.mcp.json` is read the way Claude Code reads it: ${VAR} and ${VAR:-default} expanded, ${CLAUDE_PLUGIN_ROOT} set to the
plugin folder, and the server started from a DIFFERENT working directory (the user's project). A plugin install runs
no pip, so the built-in stdio server is the one that must work without any package; the SDK path is tested too when
the SDK is installed.
"""
import importlib.util
import json
import os
import queue
import re
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path

from helpers import ROOT, SCRIPTS

EXPECTED = {"extract_claims", "validate_report", "render_report", "crossexam_judges", "crossexam_prompt", "crossexam_merge",
            "research_init", "research_plan", "research_results", "research_fetch", "research_read", "research_evidence",
            "research_gaps", "research_status", "research_next_round", "gate_check", "read_public", "find_quote", "check_screenshot",
            "analyze_trend", "analyze_guru", "analyze_deepfake"}
HAS_SDK = importlib.util.find_spec("mcp") is not None


def expand(value: str, env: dict) -> str:
    """${VAR} and ${VAR:-default}, the two forms Claude Code documents for .mcp.json."""
    def sub(m):
        name, default = m.group(1), m.group(3)
        got = env.get(name)
        if got is not None:
            return got
        return default if default is not None else m.group(0)
    return re.sub(r"\$\{([A-Za-z_][A-Za-z0-9_]*)(:-([^}]*))?\}", sub, value)


class Session:
    """A stdio MCP client: line-delimited JSON-RPC, replies read on a thread so a hang fails the test instead of blocking it."""

    def __init__(self, argv, cwd, env):
        self.p = subprocess.Popen(argv, cwd=cwd, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.out: queue.Queue = queue.Queue()
        self.err = b""
        self.threads = [threading.Thread(target=self._read, daemon=True), threading.Thread(target=self._read_err, daemon=True)]
        for t in self.threads:
            t.start()
        self.n = 0

    def _read(self):
        for line in self.p.stdout:
            self.out.put(line)
        self.out.put(None)

    def _read_err(self):
        self.err = self.p.stderr.read()

    def send(self, obj) -> None:
        raw = obj if isinstance(obj, bytes) else json.dumps(obj).encode("utf-8")
        self.p.stdin.write(raw + b"\n")
        self.p.stdin.flush()

    def recv(self, timeout=60):
        line = self.out.get(timeout=timeout)
        if line is None:
            raise AssertionError("server closed stdout; stderr: " + self.err.decode("utf-8", "replace"))
        return json.loads(line)

    def request(self, method, params=None):
        self.n += 1
        self.send({"jsonrpc": "2.0", "id": self.n, "method": method, "params": params or {}})
        reply = self.recv()
        assert reply.get("id") == self.n, reply
        return reply

    def close(self) -> int:
        self.p.stdin.close()
        try:
            code = self.p.wait(timeout=30)
        except subprocess.TimeoutExpired:
            self.p.terminate()
            raise
        for t in self.threads:
            t.join(10)
        self.p.stdout.close()
        self.p.stderr.close()
        return code


def plugin_command(extra_env=None):
    """argv and env for the server, built from .mcp.json exactly as the plugin loader would."""
    cfg = json.loads((ROOT / ".mcp.json").read_text(encoding="utf-8"))["mcpServers"]["fnbf"]
    env = dict(os.environ, CLAUDE_PLUGIN_ROOT=str(ROOT), FNBF_PYTHON=sys.executable, PYTHONIOENCODING="utf-8")
    env.pop("FNBF_MCP_BUILTIN", None)
    env.update(extra_env or {})
    argv = [expand(cfg["command"], env)] + [expand(a, env) for a in cfg.get("args", [])]
    return argv, env


class PluginConfigTests(unittest.TestCase):
    def test_config_uses_the_plugin_root_and_a_configurable_interpreter(self):
        cfg = json.loads((ROOT / ".mcp.json").read_text(encoding="utf-8"))["mcpServers"]["fnbf"]
        self.assertTrue(cfg["command"].startswith("${FNBF_PYTHON:-"), cfg["command"])      # one override for any OS
        self.assertTrue(cfg["args"][0].startswith("${CLAUDE_PLUGIN_ROOT}/"), cfg["args"])    # never relative to the cwd
        argv, _env = plugin_command()
        self.assertEqual(argv[0], sys.executable)
        self.assertTrue(Path(argv[1]).is_file(), argv)
        self.assertEqual(argv[-1], "mcp")

    def test_the_manifest_does_not_declare_a_second_copy_of_the_server(self):
        manifest = json.loads((ROOT / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
        self.assertNotIn("mcpServers", manifest)   # .mcp.json at the plugin root is loaded by default


class BuiltinServerTests(unittest.TestCase):
    """No SDK, no packages: what a plugin install has."""

    def start(self, **extra):
        argv, env = plugin_command(dict(extra, FNBF_HOME=self.home.name))
        return Session(argv, cwd=self.cwd.name, env=env)   # started from another folder, like a user's project

    def setUp(self):
        self.home, self.cwd = tempfile.TemporaryDirectory(), tempfile.TemporaryDirectory()
        self.addCleanup(self.home.cleanup)
        self.addCleanup(self.cwd.cleanup)

    def test_starts_and_lists_the_tools_without_the_sdk(self):
        s = self.start(FNBF_MCP_BUILTIN="1")
        try:
            init = s.request("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "test", "version": "0"}})
            self.assertEqual(init["result"]["serverInfo"]["name"], "fnbf")
            self.assertEqual(init["result"]["protocolVersion"], "2025-06-18")
            self.assertIn("tools", init["result"]["capabilities"])
            s.send({"jsonrpc": "2.0", "method": "notifications/initialized"})
            tools = s.request("tools/list")["result"]["tools"]
            self.assertEqual({t["name"] for t in tools}, EXPECTED)
            for t in tools:
                self.assertEqual(t["inputSchema"]["type"], "object")
                self.assertTrue(t["description"])
            self.assertEqual(s.request("ping")["result"], {})
        finally:
            self.assertEqual(s.close(), 0, s.err.decode("utf-8", "replace"))

    def test_tool_calls_work_and_bad_calls_do_not_kill_the_server(self):
        s = self.start(FNBF_MCP_BUILTIN="1")
        try:
            s.request("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "0"}})
            ok = s.request("tools/call", {"name": "extract_claims", "arguments": {"text": "The town spent 4.2 million on the bridge in 2026."}})["result"]
            self.assertFalse(ok["isError"])
            self.assertIn("candidates", json.loads(ok["content"][0]["text"]))
            rendered = s.request("tools/call", {"name": "validate_report", "arguments": {"report": {"claims": "x"}}})["result"]
            self.assertFalse(json.loads(rendered["content"][0]["text"])["valid"])
            self.assertEqual(s.request("tools/call", {"name": "no_such_tool", "arguments": {}})["error"]["code"], -32602)
            self.assertEqual(s.request("tools/call", {"name": "extract_claims", "arguments": {}})["error"]["code"], -32602)
            self.assertEqual(s.request("nope")["error"]["code"], -32601)
            s.send(b"this is not json")
            self.assertEqual(s.recv()["error"]["code"], -32700)
            self.assertEqual(s.request("ping")["result"], {}, "still alive after the bad input")
        finally:
            self.assertEqual(s.close(), 0, s.err.decode("utf-8", "replace"))

    def test_stdout_carries_only_protocol_messages(self):
        s = self.start(FNBF_MCP_BUILTIN="1")
        try:
            s.request("initialize", {"protocolVersion": "2024-11-05", "capabilities": {}, "clientInfo": {"name": "t", "version": "0"}})
            s.send({"jsonrpc": "2.0", "method": "notifications/initialized"})
            s.request("tools/list")
            self.assertTrue(s.out.empty())
        finally:
            s.close()

    def test_default_start_falls_back_to_the_builtin_server_when_the_sdk_is_missing(self):
        # Hide the SDK from the child by shadowing it with a module that cannot import.
        shadow = Path(self.cwd.name) / "shadow"
        (shadow / "mcp").mkdir(parents=True)
        (shadow / "mcp" / "__init__.py").write_text("raise ImportError('hidden for this test')\n", encoding="utf-8")
        s = self.start(PYTHONPATH=str(shadow))
        try:
            init = s.request("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "0"}})
            self.assertEqual(init["result"]["serverInfo"]["name"], "fnbf")
            self.assertEqual({t["name"] for t in s.request("tools/list")["result"]["tools"]}, EXPECTED)
        finally:
            s.close()
        self.assertIn("built-in", s.err.decode("utf-8", "replace"))


@unittest.skipUnless(HAS_SDK, "the optional MCP SDK is not installed; the built-in server is tested above")
class SdkServerTests(unittest.TestCase):
    def test_starts_and_lists_the_tools_with_the_sdk(self):
        with tempfile.TemporaryDirectory() as home, tempfile.TemporaryDirectory() as cwd:
            argv, env = plugin_command({"FNBF_HOME": home})
            s = Session(argv, cwd=cwd, env=env)
            try:
                init = s.request("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "0"}})
                self.assertEqual(init["result"]["serverInfo"]["name"], "fnbf")
                s.send({"jsonrpc": "2.0", "method": "notifications/initialized"})
                tools = s.request("tools/list")["result"]["tools"]
                self.assertEqual({t["name"] for t in tools}, EXPECTED)
                out = s.request("tools/call", {"name": "extract_claims", "arguments": {"text": "The town spent 4.2 million on the bridge in 2026."}})
                self.assertNotIn("error", out, out)
            finally:
                s.close()


if __name__ == "__main__":
    unittest.main()
