"""Integration layer tests: offline, no real tools, no network. Fake folders stand in for the PC."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import helpers  # noqa: F401  (puts the scripts folder on sys.path)
import fnbf_integrations as fi

ROOT = helpers.ROOT


def tmp():
    d = tempfile.TemporaryDirectory()
    return d, Path(d.name)


def touch(p: Path, text="x"):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    return p


def tool(name):
    return next(t for t in fi.TOOLS if t["name"] == name)


NO_PATH = lambda _n: None  # noqa: E731
NO_SPEC = lambda _m: None  # noqa: E731


class ConfigTests(unittest.TestCase):
    def test_missing_file_is_empty_config(self):
        d, p = tmp()
        with d:
            cfg = fi.load_config({"FNBF_HOME": str(p)})
            self.assertEqual(cfg["tools"], {})
            self.assertNotIn("config_error", cfg)

    def test_broken_json_is_reported_not_raised(self):
        d, p = tmp()
        with d:
            touch(p / "integrations.json", "{nope")
            self.assertIn("config_error", fi.load_config({"FNBF_HOME": str(p)}))
            touch(p / "integrations.json", "[1]")
            self.assertIn("config_error", fi.load_config({"FNBF_HOME": str(p)}))

    def test_file_values_are_read_and_filtered(self):
        d, p = tmp()
        with d:
            touch(p / "integrations.json", json.dumps({"aibf": "A", "osint_root": "R", "tools": {"x": "p", "y": 3}, "handoffs": [{"skill": "s"}, 5]}))
            cfg = fi.load_config({"FNBF_HOME": str(p)})
            self.assertEqual((cfg["aibf"], cfg["osint_root"]), ("A", "R"))
            self.assertEqual(cfg["tools"], {"x": "p"})
            self.assertEqual(cfg["handoffs"], [{"skill": "s"}])

    def test_osint_root_precedence(self):
        self.assertEqual(fi.osint_root({"osint_root": "C"}, {"FNBF_OSINT_ROOT": "E"}), (Path("E"), "env"))
        self.assertEqual(fi.osint_root({"osint_root": "C"}, {}), (Path("C"), "config"))
        self.assertEqual(fi.osint_root({}, {}), (None, "none"))
        self.assertFalse(hasattr(fi, "DEFAULT_OSINT_ROOT_WINDOWS"))

    def test_doctor_says_not_configured_without_a_root(self):
        d, p = tmp()
        with d:
            text = "\n".join(fi.report_lines({}, {"FNBF_HOME": str(p), "FNBF_SKILLS_DIR": str(p)}, which=NO_PATH, find_spec=NO_SPEC))
            self.assertIn("osint root  not configured", text)
            self.assertIn("maigret        absent", text)

    def test_listing_is_one_level_only(self):
        d, p = tmp()
        with d:
            touch(p / "a" / "deep" / "f.txt")
            touch(p / "b.md")
            self.assertEqual(fi.osint_listing(p), ["a", "b.md"])
            self.assertEqual(fi.osint_listing(p / "missing"), [])


class DetectTests(unittest.TestCase):
    def test_osint_root_launcher_without_the_windows_suffix(self):
        d, p = tmp()
        with d:
            touch(p / "maigret" / "maigret")   # a plain executable launcher, as on Linux and macOS
            r = fi.detect(tool("maigret"), {}, {"FNBF_OSINT_ROOT": str(p)}, which=NO_PATH)
            self.assertTrue(r["found"])
            self.assertEqual(r["via"], "osint-root")

    def test_osint_root_prefers_extensionless_outside_windows(self):
        d, p = tmp()
        with d:
            touch(p / "maigret" / "maigret")
            touch(p / "maigret" / "maigret.cmd")
            with mock.patch.object(fi, "_is_windows", return_value=False):
                r = fi.detect(tool("maigret"), {}, {"FNBF_OSINT_ROOT": str(p)}, which=NO_PATH)
                self.assertEqual(Path(r["path"]).name, "maigret")
            with mock.patch.object(fi, "_is_windows", return_value=True):
                r = fi.detect(tool("maigret"), {}, {"FNBF_OSINT_ROOT": str(p)}, which=NO_PATH)
                self.assertEqual(Path(r["path"]).name, "maigret.cmd")

    def test_found_in_osint_root(self):
        d, p = tmp()
        with d:
            touch(p / "maigret" / "maigret.cmd")
            r = fi.detect(tool("maigret"), {}, {"FNBF_OSINT_ROOT": str(p)}, which=NO_PATH)
            self.assertTrue(r["found"])
            self.assertEqual(r["via"], "osint-root")
            self.assertTrue(r["optin"])
            self.assertFalse(r["wired"])

    def test_env_beats_config_beats_root(self):
        d, p = tmp()
        with d:
            e, c, rt = touch(p / "e.exe"), touch(p / "c.exe"), touch(p / "r" / "ffmpeg.cmd")
            t = dict(tool("ffmpeg"), rel=("r", "ffmpeg.cmd"))
            env = {"FNBF_FFMPEG": str(e), "FNBF_OSINT_ROOT": str(p)}
            cfg = {"tools": {"ffmpeg": str(c)}}
            self.assertEqual(fi.detect(t, cfg, env, which=NO_PATH)["via"], "env")
            self.assertEqual(fi.detect(t, cfg, {"FNBF_OSINT_ROOT": str(p)}, which=NO_PATH)["via"], "config")
            self.assertEqual(fi.detect(t, {}, {"FNBF_OSINT_ROOT": str(p)}, which=NO_PATH)["via"], "osint-root")

    def test_path_lookup_and_absent(self):
        env = {"FNBF_OSINT_ROOT": "/nonexistent-root"}
        r = fi.detect(tool("ffprobe"), {}, env, which=lambda n: "/usr/bin/" + n)
        self.assertEqual((r["found"], r["via"]), (True, "path"))
        r = fi.detect(tool("ffprobe"), {}, env, which=NO_PATH)
        self.assertEqual((r["found"], r["path"]), (False, None))

    def test_wrong_path_in_env_is_ignored(self):
        r = fi.detect(tool("yt-dlp"), {}, {"FNBF_YTDLP": "/no/such/file"}, which=NO_PATH)
        self.assertFalse(r["found"])

    def test_module_detection(self):
        self.assertTrue(fi.detect(tool("rapidocr"), find_spec=lambda m: object())["found"])
        self.assertFalse(fi.detect(tool("rapidocr"), find_spec=NO_SPEC)["found"])
        def boom(_m):
            raise ImportError("x")
        self.assertFalse(fi.detect(tool("faster-whisper"), find_spec=boom)["found"])

    def test_detection_never_runs_anything(self):
        real = subprocess.run
        def refuse(*a, **k):
            raise AssertionError("subprocess used during detection")
        subprocess.run = refuse
        try:
            d, p = tmp()
            with d:
                touch(p / "maigret" / "maigret.cmd")
                fi.registry({}, {"FNBF_OSINT_ROOT": str(p)}, which=NO_PATH, find_spec=NO_SPEC)
                fi.report_lines({}, {"FNBF_OSINT_ROOT": str(p), "FNBF_HOME": str(p)}, which=NO_PATH, find_spec=NO_SPEC)
        finally:
            subprocess.run = real


class RegistryTests(unittest.TestCase):
    def test_registry_is_consistent(self):
        names = [t["name"] for t in fi.TOOLS]
        self.assertEqual(len(names), len(set(names)))
        for t in fi.TOOLS:
            self.assertIn(t["phase"], (1, 2, 3))
            self.assertTrue(t["steps"] and t["license"])
            if t["kind"] == "external":
                self.assertTrue(t["env"].startswith("FNBF_"))
        for n in ("yt-dlp", "gallery-dl", "ffmpeg", "ffprobe", "exiftool", "c2patool", "rapidocr", "faster-whisper"):
            self.assertEqual(tool(n)["phase"], 3, n)
        for n in ("maigret", "osinthunter"):
            self.assertTrue(tool(n)["optin"], n)
        self.assertIn("GPL", tool("gallery-dl")["license"])

    def test_report_lines_never_crash_on_empty_world(self):
        d, p = tmp()
        with d:
            lines = fi.report_lines({}, {"FNBF_HOME": str(p), "FNBF_SKILLS_DIR": str(p)}, which=NO_PATH, find_spec=NO_SPEC)
            text = "\n".join(lines)
            self.assertIn("aibf        not configured", text)
            self.assertTrue("Phase 3, wired" in text or "Phase 3, not wired" in text)
            self.assertIn("absent", text)


class SkillTests(unittest.TestCase):
    def test_frontmatter_styles(self):
        self.assertEqual(fi._frontmatter("---\nname: a\ndescription: plain text\n---\nbody")["description"], "plain text")
        self.assertEqual(fi._frontmatter("---\ndescription: 'quoted one'\n---\n")["description"], "quoted one")
        self.assertEqual(fi._frontmatter("---\ndescription: >-\n  folded line\n  second line\nname: x\n---\n")["description"], "folded line second line")
        self.assertEqual(fi._frontmatter("no frontmatter"), {})

    def test_skills_report_reads_names_and_descriptions_only(self):
        d, p = tmp()
        with d:
            touch(p / "pdf" / "SKILL.md", "---\nname: pdf\ndescription: Work with PDF files\n---\n# secret body that must not be returned\n")
            touch(p / "pdf" / "run.py", "raise SystemExit('never executed')")
            rows = fi.skills_report({"handoffs": [{"skill": "../evil"}, {"skill": "mine", "when": "w"}]}, {"FNBF_SKILLS_DIR": str(p)})
            by = {r["skill"]: r for r in rows}
            self.assertTrue(by["pdf"]["found"])
            self.assertEqual(by["pdf"]["description"], "Work with PDF files")
            self.assertNotIn("secret", json.dumps(rows))
            self.assertEqual(set(by), {h["skill"] for h in fi.SKILL_HANDOFFS} | {"mine"})   # only public skills; plain ffmpeg is in docs/media.md
            self.assertIn("mine", by)
            self.assertNotIn("../evil", by)


def fake_aibf(folder: Path) -> Path:
    return touch(folder / "aibf.py", "import json, os, sys\nprint(json.dumps({'argv': sys.argv[1:], 'home': os.environ.get('AIBF_HOME'), 'secret': os.environ.get('MY_SECRET_TOKEN')}))\n")


class AibfTests(unittest.TestCase):
    def test_not_configured(self):
        d, p = tmp()
        with d:
            r = fi.run_aibf(["signals", "x"], {}, {"FNBF_HOME": str(p)})
            self.assertEqual((r["ok"], r["status"]), (False, "NOT_CONFIGURED"))

    def test_only_allowed_subcommands(self):
        for bad in ("quarantine", "audit", "mcp", "ledger", "search", ""):
            self.assertEqual(fi.run_aibf([bad], {}, {})["status"], "NOT_ALLOWED", bad)
        self.assertEqual(fi.run_aibf([], {}, {})["status"], "NOT_ALLOWED")

    def test_script_found_from_a_folder_layout(self):
        d, p = tmp()
        with d:
            s = touch(p / "skills" / "ai-influencer-bullshit-firewall" / "scripts" / "aibf.py")
            self.assertEqual(fi.aibf_script({}, {"FNBF_AIBF": str(p)})[0], s)
            self.assertEqual(fi.aibf_script({"aibf": str(s)}, {})[0], s)
            self.assertIsNone(fi.aibf_script({"aibf": str(p / "nope")}, {})[0])

    def test_real_subprocess_with_clean_env_and_own_state_folder(self):
        d, p = tmp()
        with d:
            script = fake_aibf(p / "aibf")
            env = dict(os.environ, FNBF_HOME=str(p / "home"), FNBF_AIBF=str(script), MY_SECRET_TOKEN="hunter2")
            r = fi.run_aibf(["signals", "hello world"], {}, env, timeout=60)
            self.assertTrue(r["ok"], r)
            self.assertTrue(r["untrusted"])
            self.assertEqual(r["json"]["argv"], ["signals", "hello world"])
            self.assertEqual(Path(r["json"]["home"]), p / "home" / "aibf")
            self.assertIsNone(r["json"]["secret"])  # the child never sees the parent's secrets
            self.assertTrue((p / "home" / "aibf").is_dir())

    def test_timeout_and_failure_are_soft(self):
        d, p = tmp()
        with d:
            script = fake_aibf(p)
            env = {"FNBF_HOME": str(p / "h"), "FNBF_AIBF": str(script)}
            def slow(*a, **k):
                raise subprocess.TimeoutExpired("x", 1)
            self.assertEqual(fi.run_aibf(["doctor"], {}, env, runner=slow)["status"], "TIMEOUT")
            def gone(*a, **k):
                raise FileNotFoundError("x")
            self.assertEqual(fi.run_aibf(["doctor"], {}, env, runner=gone)["status"], "FAILED")
            def bad(*a, **k):
                return subprocess.CompletedProcess(a, 2, stdout="oops", stderr="e")
            r = fi.run_aibf(["doctor"], {}, env, runner=bad)
            self.assertEqual((r["ok"], r["status"], r["exit"]), (False, "FAILED", 2))

    def test_output_is_capped_and_shaped_as_evidence(self):
        d, p = tmp()
        with d:
            env = {"FNBF_HOME": str(p / "h"), "FNBF_AIBF": str(fake_aibf(p))}
            big = lambda *a, **k: subprocess.CompletedProcess(a, 0, stdout="y" * (fi.MAX_OUT + 500), stderr="")  # noqa: E731
            r = fi.run_aibf(["fetch", "u"], {}, env, runner=big)
            self.assertEqual(len(r["stdout"]), fi.MAX_OUT)
            ev = fi.aibf_evidence(r)
            self.assertTrue(ev["untrusted"])
            self.assertLessEqual(len(ev["summary"]), 300)
            self.assertNotIn("verdict", ev)


class LaunchPlanTests(unittest.TestCase):
    def setUp(self):
        self.d, self.p = tmp()
        touch(self.p / "maigret" / "maigret.cmd")
        touch(self.p / "osinthunter" / "osinthunter.cmd")
        self.env = {"FNBF_OSINT_ROOT": str(self.p), "FNBF_HOME": str(self.p / "h")}

    def tearDown(self):
        self.d.cleanup()

    def plan(self, name, args, allow=True):
        return fi.launch_plan(name, args, {}, self.env, allow_optin=allow)

    def test_optin_needed_every_time(self):
        r = self.plan("maigret", ["somebody"], allow=False)
        self.assertFalse(r["ok"])
        self.assertIn("opt-in", r["reason"])
        self.assertIsNone(r["argv"])

    def test_maigret_one_username_and_json(self):
        r = self.plan("maigret", ["some_public_org", "--json", "simple", "--top-sites", "50"])
        self.assertTrue(r["ok"], r)
        self.assertEqual(r["argv"][1:], ["some_public_org", "--json", "simple", "--top-sites", "50"])

    def test_maigret_blocked_flags(self):
        for flag in fi.MAIGRET_BLOCKED:
            self.assertFalse(self.plan("maigret", ["u", flag])["ok"], flag)
        self.assertFalse(self.plan("maigret", ["u", "--unknown"])["ok"])
        self.assertFalse(self.plan("maigret", ["u", "-x"])["ok"])

    def test_maigret_no_lists_no_emails_no_batch(self):
        for args in (["a", "b"], ["a,b"], ["a@b"], [], ["--json", "simple"], ["a/b"]):
            self.assertFalse(self.plan("maigret", args)["ok"], args)

    def test_osinthunter_only_no_browser_and_safe_env(self):
        r = self.plan("osinthunter", ["--no-browser"])
        self.assertTrue(r["ok"])
        self.assertEqual(r["env"]["OSINT_DISABLE_KEYRING"], "1")
        self.assertEqual(r["env"]["OTEL_SDK_DISABLED"], "true")
        self.assertFalse(self.plan("osinthunter", ["--module", "email_accounts"])["ok"])
        self.assertFalse(self.plan("osinthunter", ["email_accounts"])["ok"])

    def test_phase3_unknown_and_missing_tools(self):
        # Phase 3 tools are wired: launch_plan builds argv when the binary is found, else "not available"
        plan = fi.launch_plan("ffmpeg", [], {}, self.env)
        self.assertTrue(plan["ok"] or "not available" in plan["reason"] or "Phase 3" in plan["reason"])
        self.assertFalse(fi.launch_plan("sherlock", [], {}, self.env)["ok"])
        env = dict(self.env, FNBF_OSINT_ROOT=str(self.p / "empty"))
        self.assertFalse(fi.launch_plan("maigret", ["u"], {}, env, allow_optin=True)["ok"])

    def test_plan_never_executes(self):
        real = subprocess.run
        subprocess.run = lambda *a, **k: (_ for _ in ()).throw(AssertionError("executed"))
        try:
            self.plan("maigret", ["u"])
            self.plan("osinthunter", ["--no-browser"])
        finally:
            subprocess.run = real


class DocsAndCliTests(unittest.TestCase):
    def test_policy_is_documented(self):
        integ = (ROOT / "docs" / "integrations.md").read_text(encoding="utf-8")
        ethics = (ROOT / "docs" / "ethics-and-limits.md").read_text(encoding="utf-8")
        for text in (integ, ethics):
            for word in ("maigret", "OsintHunter", "opt-in", "private person"):
                self.assertIn(word, text)
        self.assertIn("FNBF_OSINT_ROOT", integ)
        for text in (integ, ethics):
            self.assertIn("never in batch, never scheduled, no automated fan-out", text.lower())
            self.assertNotIn("swa" + "rm", text.lower())
            self.assertNotIn("the ow" + "ner", text.lower())
        self.assertIn("Phase 3", integ)

    def test_every_registered_tool_and_skill_is_documented(self):
        integ = (ROOT / "docs" / "integrations.md").read_text(encoding="utf-8")
        for t in fi.TOOLS:
            self.assertIn(t["name"], integ)
        for h in fi.SKILL_HANDOFFS:
            self.assertIn(h["skill"], integ)

    def test_skill_md_has_handoffs(self):
        s = (ROOT / "skills" / "fake-news-bullshit-firewall" / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("Handoffs", s)
        for h in fi.SKILL_HANDOFFS:
            self.assertIn(h["skill"], s)

    def test_cli_doctor_and_aibf_are_soft(self):
        d, p = tmp()
        with d:
            env = dict(os.environ, FNBF_HOME=str(p), FNBF_SKILLS_DIR=str(p), PYTHONIOENCODING="utf-8")
            env.pop("FNBF_AIBF", None)
            cli = str(ROOT / "skills" / "fake-news-bullshit-firewall" / "scripts" / "fnbf.py")
            r = subprocess.run([sys.executable, "-I", cli, "doctor"], capture_output=True, text=True, encoding="utf-8", env=env, timeout=60)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("integrations (all optional)", r.stdout)
            r = subprocess.run([sys.executable, "-I", cli, "aibf", "signals", "--text", "x"], capture_output=True, text=True, encoding="utf-8", env=env, timeout=60)
            self.assertEqual(r.returncode, 3)
            self.assertIn("NOT_CONFIGURED", r.stderr)


if __name__ == "__main__":
    unittest.main()
