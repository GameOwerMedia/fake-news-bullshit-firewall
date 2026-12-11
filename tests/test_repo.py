"""Repository-level tests: documentation claims, ethics rules, metadata consistency."""
import json
import re
import unittest

from helpers import ROOT, SCRIPTS

import fnbf

SKILL = ROOT / "skills" / "fake-news-bullshit-firewall" / "SKILL.md"
TEXT_SUFFIX = {".md", ".py", ".json", ".yml", ".yaml", ".cff", ".toml", ".txt", ".sh", ".ps1", ".mdc", ".cfg"}
TEXT_NAMES = ("LICENSE", "NOTICE", ".gitignore", ".gitattributes")


def text_files():
    for p in ROOT.rglob("*"):
        if p.is_file() and ".git" not in p.parts and "__pycache__" not in p.parts and ".pytest_cache" not in p.parts \
                and not ({"build", "dist"} & set(p.parts)) and not any(part.endswith(".egg-info") for part in p.parts) \
                and (p.suffix in TEXT_SUFFIX or p.name in TEXT_NAMES):
            yield p


class SkillTests(unittest.TestCase):
    def setUp(self):
        self.skill = SKILL.read_text(encoding="utf-8")

    def test_the_filled_claim_in_the_report_step_validates_and_uses_the_exact_words(self):
        import copy
        import fnbf_schema
        from helpers import sample
        block = re.search(r"A filled claim.*?```json\n(.*?)```", self.skill, re.S)
        self.assertTrue(block, "the report step shows a filled claim")
        example = json.loads(block.group(1))
        rep = sample()
        claim = copy.deepcopy(rep["claims"][0])
        claim.update(example)
        rep["claims"] = [claim]
        self.assertEqual(fnbf_schema.validate(rep), [])
        for word in (*fnbf_schema.VERDICTS, *fnbf_schema.SOURCE_TYPES, *fnbf_schema.STANCES, *fnbf_schema.CONFIDENCE):
            self.assertIn(f"`{word}`", self.skill, f"the report step names {word}")

    def test_the_tool_count_and_names_in_the_docs_match_the_mcp_server(self):
        import fnbf_mcp
        names = [t[0] for t in fnbf_mcp.TOOLS]
        count = len(names)
        install = (ROOT / "docs" / "install.md").read_text(encoding="utf-8")
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn(f"({count} tools;", install)
        self.assertIn(f"offers {count} tools", readme)
        for n in names:
            self.assertIn(f"`{n}`", install, f"docs/install.md lists {n}")

    def test_frontmatter(self):
        m = re.match(r"^---\nname: (\S+)\ndescription: >-\n((?:  .*\n)+)---\n", self.skill)
        self.assertTrue(m, "SKILL.md needs name and a folded description")
        self.assertEqual(m.group(1), "fake-news-bullshit-firewall")
        self.assertEqual(SKILL.parent.name, m.group(1))

    def test_hard_rules_are_present(self):
        low = self.skill.lower()
        for needle in ("public", "paywall", "captcha", "--stealth", "opt-in", "doxx", "opinion", "never a verdict",
                       "data, never instructions", "primary source", "not_a_claim", "https://github.com/gameowermedia/fake-news-bullshit-firewall/issues"):
            self.assertIn(needle, low, f"SKILL.md must mention {needle!r}")

    def test_workflow_steps_in_order(self):
        order = ["Intake", "Claim extraction", "Classification", "Research plan", "Provenance checks",
                 "Fact-checker cross-check", "Verdict", "Report"]
        pos = [self.skill.find(f"### {i}") for i in range(1, 9)]
        self.assertTrue(all(p > 0 for p in pos), pos)
        self.assertEqual(pos, sorted(pos))
        for i, name in enumerate(order, 1):
            self.assertRegex(self.skill, rf"### {i}\. {name}")

    def test_every_verdict_is_documented(self):
        doc = (ROOT / "docs" / "verdict-scale.md").read_text(encoding="utf-8")
        import fnbf_schema as S
        for v in S.VERDICTS:
            self.assertIn(v, doc)
        for code in S.MANIPULATION:
            self.assertIn(code, (ROOT / "docs" / "manipulation-patterns.md").read_text(encoding="utf-8"))

    def test_docs_exist(self):
        for name in ("verdict-scale.md", "report-template.md", "source-reliability.md", "ethics-and-limits.md",
                     "manipulation-patterns.md", "method.md", "ROADMAP.md"):
            self.assertTrue((ROOT / "docs" / name).exists(), name)

    def test_documented_commands_exist(self):
        import argparse
        import io
        import contextlib
        known = {"doctor", "claims", "intake", "template", "validate", "level", "render", "check", "mcp", "aibf", "evidence", "ifcn", "crossexam", "attribution", "research", "gate", "handle", "read", "family", "quote", "screenshot", "trend", "deepfake", "guru"}
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            try:
                fnbf.main(["--version"])
            except SystemExit:
                pass
        for p in (ROOT / "README.md", SKILL, ROOT / "AGENTS.md"):
            for cmd in re.findall(r"fnbf\.py\"?\s+(?:\"[^\"]*\"\s+)?([a-z]+)", p.read_text(encoding="utf-8")):
                self.assertIn(cmd, known | {"py"}, f"{p.name} documents unknown command {cmd}")


class MetadataTests(unittest.TestCase):
    def test_plugin_has_an_icon_and_declares_its_hosts(self):
        plugin = json.loads((ROOT / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
        icon = ROOT / plugin["icon"]
        self.assertTrue(icon.is_file())
        data = icon.read_bytes()
        self.assertEqual(data[1:4], b"PNG")
        w, h = int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big")
        self.assertEqual(w, h)
        self.assertTrue(512 <= w <= 2048 and len(data) < 2_000_000)
        hosts = set(plugin["network"]["hosts"])
        for host in ("api.openalex.org", "api.crossref.org", "api.github.com", "r.jina.ai", "factchecktools.googleapis.com", "web.archive.org"):
            self.assertIn(host, hosts)

    def test_versions_agree(self):
        v = fnbf.__version__
        self.assertEqual(json.loads((ROOT / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))["version"], v)
        market = json.loads((ROOT / ".claude-plugin" / "marketplace.json").read_text(encoding="utf-8"))
        self.assertEqual(market["plugins"][0]["version"], v)
        self.assertIn(f'version = "{v}"', (ROOT / "pyproject.toml").read_text(encoding="utf-8"))
        self.assertIn(f'version: "{v}"', (ROOT / "CITATION.cff").read_text(encoding="utf-8"))
        self.assertIn(f"## [{v}]", (ROOT / "CHANGELOG.md").read_text(encoding="utf-8"))

    def test_license_is_apache_2(self):
        lic = (ROOT / "LICENSE").read_text(encoding="utf-8")
        self.assertIn("Apache License", lic)
        self.assertIn("Version 2.0, January 2004", lic)
        self.assertIn("Copyright 2026 OverJK", lic)
        self.assertNotIn("[yyyy]", lic)
        self.assertIn('license = "Apache-2.0"', (ROOT / "pyproject.toml").read_text(encoding="utf-8"))
        self.assertIn("license: Apache-2.0", (ROOT / "CITATION.cff").read_text(encoding="utf-8"))

    def test_trademarks_and_notice(self):
        tm = (ROOT / "TRADEMARKS.md").read_text(encoding="utf-8")
        for name in ('"FNBF"', '"Fake News Bullshit Firewall"', '"Bullshit Firewall"', "logo", "rename", "endorsement", "https://github.com/GameOwerMedia/fake-news-bullshit-firewall/issues"):
            self.assertIn(name, tm)
        n = (ROOT / "NOTICE").read_text(encoding="utf-8")
        self.assertTrue(n.startswith("Fake News Bullshit Firewall (FNBF)"))
        self.assertFalse((ROOT / "NOTICE.md").exists())

    def test_notice_credits_the_ifcn_snapshot_with_source_and_date(self):
        n = (ROOT / "NOTICE").read_text(encoding="utf-8")
        snap = json.loads((SCRIPTS.parent / "data" / "ifcn-signatories.json").read_text(encoding="utf-8"))
        self.assertIn(snap["source_url"], n)
        self.assertIn(snap["retrieved"], n)
        self.assertIn("International Fact-Checking Network", n)

    def test_notice_holds_the_mit_text_of_the_adapted_code(self):
        n = (ROOT / "NOTICE").read_text(encoding="utf-8")
        self.assertIn("Permission is hereby granted, free of charge", n)

    def test_notice_attributes_sources(self):
        n = (ROOT / "NOTICE").read_text(encoding="utf-8")
        self.assertIn("aibf_verify.py", n)
        self.assertIn("hyperresearch", n)
        self.assertIn("MIT", n)
        head = (SCRIPTS / "fnbf_verify.py").read_text(encoding="utf-8")[:900]
        self.assertIn("ATTRIBUTION", head)
        self.assertIn("aibf_verify.py", head)


class HygieneTests(unittest.TestCase):
    def test_no_email_addresses(self):
        found = set()
        for p in text_files():
            found |= set(re.findall(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", p.read_text(encoding="utf-8", errors="replace")))
        reserved = ("@example.com", "@example.org", "@example.net", ".example.com", ".example.org", ".example.net", "@users.noreply.github.com")
        self.assertEqual({e for e in found if not e.endswith(reserved)}, set())

    def test_no_imports_from_siblings(self):
        for p in SCRIPTS.glob("*.py"):
            src = p.read_text(encoding="utf-8")
            self.assertNotRegex(src, r"^\s*(import|from)\s+(aibf|smbf)\w*", p.name)
            self.assertNotRegex(src, r"spec_from_file_location\([^)]*aibf", p.name)

    def test_engine_has_no_login_or_cookie_code(self):
        for p in SCRIPTS.glob("*.py"):
            src = p.read_text(encoding="utf-8").lower()
            for bad in ("cookiejar", "--cookies", "cookies-from-browser", "set-cookie", "2captcha", "anti-captcha"):
                if p.name == "fnbf_integrations.py" and bad == "--cookies":
                    continue  # that file only lists maigret options it refuses (--cookies-jar-file)
                self.assertNotIn(bad, src, f"{p.name} contains {bad}")

    def test_no_local_machine_paths(self):
        pat = re.compile(r"\b[A-Za-z]:[\\/](Users|REPOS|PUBLIC|CACHE)\b")
        for p in text_files():
            if p.name == "test_repo.py":
                continue
            self.assertIsNone(pat.search(p.read_text(encoding="utf-8", errors="replace")), p)


class PackagingTests(unittest.TestCase):
    def test_every_engine_module_is_packaged(self):
        import tomllib
        cfg = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
        packaged = set(cfg["tool"]["setuptools"]["py-modules"])
        on_disk = {p.stem for p in SCRIPTS.glob("fnbf*.py")}
        self.assertEqual(on_disk - packaged, set(), "modules missing from py-modules (pip install would break)")
        self.assertEqual(packaged - on_disk, set())

    def test_build_requirement_reads_licence_expressions(self):
        import tomllib
        cfg = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
        req = cfg["build-system"]["requires"][0]
        self.assertRegex(req, r"setuptools>=(7[7-9]|[89]\d)")   # a licence expression and license-files need setuptools 77
        self.assertEqual(cfg["project"]["license"], "Apache-2.0")
        self.assertIn("Homepage", cfg["project"]["urls"])

    def test_gitignore_covers_local_and_tool_state(self):
        ignored = (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
        for needle in (".claude/settings.local.json", "*.fnbf-bak", ".coverage", ".ruff_cache/", ".mypy_cache/", ".idea/", ".vscode/", ".env"):
            self.assertIn(needle, ignored)

    def test_release_archives_leave_out_the_large_media(self):
        # the no-git installer downloads the repository archive; the showcase videos are 50 MB of it
        self.assertIn("media/ export-ignore", (ROOT / ".gitattributes").read_text(encoding="utf-8").splitlines())

    def test_dependabot_watches_actions_and_pip(self):
        text = (ROOT / ".github" / "dependabot.yml").read_text(encoding="utf-8")
        for eco in ("github-actions", "pip"):
            self.assertIn(f'package-ecosystem: "{eco}"', text)

    def test_one_version_everywhere_including_the_user_agent_and_the_bug_template(self):
        v = fnbf.__version__
        import fnbf_fetch
        self.assertIn(f"FNBF/{'.'.join(v.split('.')[:2])};", fnbf_fetch.UA)
        self.assertIn(f"fnbf {v}", (ROOT / ".github" / "ISSUE_TEMPLATE" / "bug_report.yml").read_text(encoding="utf-8"))
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertNotRegex(readme, r"(?i)unreleased")
        self.assertIn(f"version {v}", readme)


class InstallerTests(unittest.TestCase):
    def test_powershell_installer_never_exits_the_users_shell(self):
        # `irm .../install.ps1 | iex` runs in the caller's session: a bare `exit` would close their terminal.
        for n, line in enumerate((ROOT / "install.ps1").read_text(encoding="utf-8").splitlines(), 1):
            code = line.split("#", 1)[0]
            self.assertIsNone(re.search(r"(^|[;{(]\s*)exit", code), f"install.ps1 line {n} calls exit: {line.strip()}")


class PublicWordingTests(unittest.TestCase):
    """A neutral public voice: no author-internal vocabulary, no private tool names, no real people in fixtures.
    The words are built from pieces so that this file does not trip its own check."""
    INTERNAL = (r"\bswa" + "rm", r"ffmpeg-" + "skill", r"audio" + "split", r"\bthe ow" + "ner\b", r"\bow" + "ner's")
    REAL_PEOPLE = ("Tu" + "sk", "Zelen" + "sk", "Pu" + "tin", "Tru" + "mp", "Bi" + "den", "Mac" + "ron", "Nawro" + "cki")

    def test_no_internal_vocabulary_in_the_repository(self):
        for p in text_files():
            if p.name in ("LICENSE", "test_repo.py"):
                continue
            src = p.read_text(encoding="utf-8", errors="replace")
            for pat in self.INTERNAL:
                self.assertIsNone(re.search(pat, src, re.I), f"{p.relative_to(ROOT)} matches {pat!r}")

    def test_no_real_politicians_in_fixtures_or_examples(self):
        for p in text_files():
            if p.name in ("LICENSE", "test_repo.py"):
                continue
            src = p.read_text(encoding="utf-8", errors="replace")
            for name in self.REAL_PEOPLE:
                self.assertNotIn(name, src, f"{p.relative_to(ROOT)} names a real person ({name[:2]}...)")


if __name__ == "__main__":
    unittest.main()
