"""The copies of the shared modules (guru, trend, deepfake): hash table, no network or login code, and the comparison with the shared source when it is at hand.

Offline. unittest and pytest. The table is docs/shared-rules.md. Set BF_SHARED_MODULES_DIR to the shared `modules` folder to compare with the source too.
"""
import ast
import hashlib
import json
import os
import re
import sys
import unittest
from pathlib import Path

from helpers import ROOT, SCRIPTS

DOC = ROOT / "docs" / "shared-rules.md"
ROW = re.compile(r"^\| `([^`]+)` \| (\w+) \| (\w+) \| ([^|]+?) \| `([0-9a-f]{64})` \| `([0-9a-f]{64})` \|$", re.M)
SOURCE = Path(os.environ["BF_SHARED_MODULES_DIR"]) if os.environ.get("BF_SHARED_MODULES_DIR") else None
RENAME = re.compile(r"\bbf_(guru|trend|deepfake)(\w*)")
FORBIDDEN_IMPORTS = {"socket", "ssl", "http", "urllib.request", "urllib.error", "urllib3", "requests", "httpx", "aiohttp", "subprocess", "smtplib", "ftplib",
                     "telnetlib", "asyncio", "webbrowser", "selenium", "playwright", "ctypes", "multiprocessing", "xmlrpc", "imaplib", "poplib"}
FORBIDDEN_CALLS = {"urlopen", "system", "popen", "Popen", "check_output", "create_connection", "getaddrinfo", "urlretrieve"}


def lf_sha(data: bytes) -> str:
    return hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest()


def rows():
    return [dict(zip(("path", "kind", "module", "version", "source", "copy"), m.groups())) for m in ROW.finditer(DOC.read_text(encoding="utf-8"))]


def code_files():
    return sorted(p for p in SCRIPTS.glob("fnbf_*.py") if re.fullmatch(r"fnbf_(guru\w*|trend|deepfake)\.py", p.name))


class TheTable(unittest.TestCase):
    def test_the_table_lists_every_copied_file(self):
        listed = {r["path"] for r in rows()}
        self.assertEqual(len(listed), len(rows()))
        for p in code_files():
            self.assertIn(p.relative_to(ROOT).as_posix(), listed)
        for name in ("money-claims.json", "funnel.json", "testimonials.json", "trend.json"):
            self.assertIn(f"skills/fake-news-bullshit-firewall/scripts/rules/{name}", listed)
        for name in ("test_guru.py", "test_trend.py", "test_deepfake.py", "make_shots.py", "fixtures/money_golden.v1.json", "fixtures/domains_export_gbf.v1.json"):
            self.assertIn(f"tests/{name}", listed)
        self.assertGreaterEqual(len(listed), 28)

    def test_every_copy_has_the_hash_in_the_table(self):
        for r in rows():
            f = ROOT / r["path"]
            self.assertTrue(f.is_file(), r["path"])
            self.assertEqual(lf_sha(f.read_bytes()), r["copy"], f"{r['path']} differs from docs/shared-rules.md: do not edit a copied file, fix the shared source")

    def test_byte_exact_files_have_the_source_hash(self):
        """Rule packs, fixtures and the test support file are copied byte for byte: the copy hash is the source hash."""
        n = 0
        for r in rows():
            if r["kind"] in ("rules", "fixture", "support"):
                self.assertEqual(r["copy"], r["source"], r["path"])
                n += 1
        self.assertGreaterEqual(n, 7)

    def test_the_money_claims_pack_is_the_family_pack(self):
        pack = ROOT / "skills" / "fake-news-bullshit-firewall" / "scripts" / "rules" / "money-claims.json"
        self.assertEqual(lf_sha(pack.read_bytes()), "2a5148c54ca9394432a94ac9ff3ab2b253b4b4a99366b9c95622bad364b8026f")
        import fnbf_guru_money
        self.assertEqual(fnbf_guru_money.PACK_SHA256, "2a5148c54ca9394432a94ac9ff3ab2b253b4b4a99366b9c95622bad364b8026f")

    def test_rule_pack_versions_are_the_recorded_ones(self):
        for r in rows():
            if r["kind"] == "rules":
                data = json.loads((ROOT / r["path"]).read_text(encoding="utf-8"))
                self.assertEqual(r["version"], f"rules v{data['version']}", r["path"])
                self.assertRegex(data["schema"], r"^g?bf\.rule(s|pack)/1$", r["path"])   # funnel and testimonials keep the GBF schema name byte for byte


@unittest.skipUnless(SOURCE and SOURCE.is_dir(), "set BF_SHARED_MODULES_DIR to the shared modules folder to compare with the source")
class AgainstTheSource(unittest.TestCase):
    def test_each_source_file_still_has_the_recorded_hash(self):
        sys.path.insert(0, str(SOURCE))
        try:
            import copy_to_repo as C
        finally:
            sys.path.remove(str(SOURCE))
        by_name = {r["path"].split("/")[-1].replace("fnbf_", "bf_", 1) if r["kind"] == "code" else r["path"].split("/")[-1]: r for r in rows()}
        checked = 0
        for kind, _m, p in C.source_files():
            r = by_name[p.name]
            self.assertEqual(C.sha(p.read_bytes()), r["source"], f"the shared source changed: {p.name}")
            copy = ROOT / r["path"]
            text = kind in ("code", "test")
            self.assertEqual(C.lf(copy.read_bytes()), C.expected(p, text, "fnbf"), f"{r['path']} is not the source with the prefix applied")
            checked += 1
        self.assertEqual(checked, len(rows()))


class NoNetworkNoLogin(unittest.TestCase):
    """The new modules open no socket, start no process and have no login, cookie, form or POST path: scanned on the imports and calls, not on words in prose."""

    def scan(self, path: Path):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        names, calls, strings = set(), set(), []
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names |= {a.name for a in node.names}
            elif isinstance(node, ast.ImportFrom):
                names.add(node.module or "")
                names |= {f"{node.module}.{a.name}" for a in node.names}
            elif isinstance(node, ast.Call):
                f = node.func
                calls.add(f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", ""))
            elif isinstance(node, ast.Constant) and isinstance(node.value, str) and len(node.value) < 40:
                strings.append(node.value)
        return names, calls, strings

    def test_the_shared_modules_import_no_network_or_process_code(self):
        files = code_files()
        self.assertGreaterEqual(len(files), 10)
        for p in files:
            names, calls, strings = self.scan(p)
            bad = {n for n in names if n.split(".")[0] in {x.split(".")[0] for x in FORBIDDEN_IMPORTS if "." not in x} or n in FORBIDDEN_IMPORTS}
            self.assertEqual(bad, set(), f"{p.name} imports {bad}")
            self.assertEqual(calls & FORBIDDEN_CALLS, set(), f"{p.name} calls {calls & FORBIDDEN_CALLS}")
            own = {n for n in names if n.startswith(("aibf", "smbf", "gbf", "fnbf_media", "fnbf_netfetch", "fnbf_netguard", "fnbf_fetch", "fnbf_reach", "fnbf_research"))}
            self.assertEqual(own, set(), f"{p.name} imports {own}")

    def test_no_http_method_form_or_cookie_code_in_the_shared_modules(self):
        for p in code_files():
            names, calls, strings = self.scan(p)
            self.assertNotIn("POST", strings, p.name)
            self.assertNotIn("PUT", strings, p.name)
            self.assertNotIn("DELETE", strings, p.name)
            self.assertEqual({c for c in calls if c.lower() in ("post", "submit", "login", "authenticate", "set_cookie", "add_cookie", "click")}, set(), p.name)
            self.assertFalse({n for n in names if "cookie" in n.lower() or "mechanize" in n.lower()}, p.name)

    def test_only_the_modules_file_may_start_a_process_and_only_through_the_media_runner(self):
        """fnbf_modules.py is FNBF's own host code: it takes the OCR and exiftool functions from the media step; it has no network import."""
        names, calls, _ = self.scan(SCRIPTS / "fnbf_modules.py")
        self.assertEqual({n for n in names if n.split(".")[0] in ("socket", "ssl", "http", "urllib", "requests", "httpx", "subprocess")}, set())
        self.assertEqual(calls & FORBIDDEN_CALLS, set())
        self.assertNotIn("fnbf_netfetch", names)
        self.assertNotIn("fnbf_fetch", names)

    def test_the_shared_modules_never_name_a_private_path(self):
        pat = re.compile(r"\b[A-Za-z]:[\\/](Users|REPOS|PUBLIC|CACHE)\b")
        for p in code_files() + sorted((ROOT / "skills" / "fake-news-bullshit-firewall" / "scripts" / "rules").glob("*.json")):
            self.assertIsNone(pat.search(p.read_text(encoding="utf-8")), p.name)


class Packaging(unittest.TestCase):
    def test_the_rule_packs_are_installed_next_to_the_other_data(self):
        import tomllib
        cfg = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
        listed = cfg["tool"]["setuptools"]["data-files"]["share/fnbf/rules"]
        on_disk = sorted(f"skills/fake-news-bullshit-firewall/scripts/rules/{p.name}" for p in (SCRIPTS / "rules").glob("*.json"))
        self.assertEqual(sorted(listed), on_disk)
        self.assertEqual(len(on_disk), 4)

    def test_the_loaders_find_the_packs_next_to_the_scripts(self):
        import fnbf_guru_funnel
        import fnbf_guru_money
        import fnbf_guru_testimonials
        import fnbf_trend
        self.assertEqual(fnbf_trend.rules_path().parent, SCRIPTS / "rules")
        self.assertEqual(fnbf_guru_money.pack_sha256(), fnbf_guru_money.PACK_SHA256)
        self.assertTrue(fnbf_guru_funnel.load_rules() and fnbf_guru_testimonials.load_rules())


if __name__ == "__main__":
    unittest.main()
