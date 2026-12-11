"""`fnbf.py quote find`: the research plan for a QUOTE claim. Offline: no socket is opened (blocked below)."""
import contextlib
import io
import json
import socket
import unittest
import urllib.parse

from helpers import ROOT

import fnbf
import fnbf_mcp
import fnbf_quote as Q
import fnbf_verify

WORDS = "We will close every school in the district by 2027"
SPEAKER = "Mayor Jane Roe"


def run(*argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = fnbf.main(list(argv))
    return code, out.getvalue(), err.getvalue()


class Offline(unittest.TestCase):
    def setUp(self):
        def refuse(*a, **k):
            raise AssertionError("quote find must not open a socket")
        real = socket.socket.connect
        socket.socket.connect = refuse
        self.addCleanup(setattr, socket.socket, "connect", real)


class Normalisation(Offline):
    def test_the_same_words_in_other_styles_have_one_fingerprint(self):
        a = Q.normalize("\u201cWe will close every school in the district by 2027.\u201d")
        b = Q.normalize("we  will close every SCHOOL in the district by 2027")
        c = Q.normalize("\"We will close every school in the district by 2027\"")
        self.assertEqual(a["fingerprint"], b["fingerprint"])
        self.assertEqual(a["fingerprint"], c["fingerprint"])
        self.assertTrue(a["fingerprint"].startswith("sha256:"))
        self.assertEqual(a["word_count"], 10)
        self.assertEqual(a["loose"], "we will close every school in the district by 2027")

    def test_different_words_have_different_fingerprints(self):
        self.assertNotEqual(Q.normalize(WORDS)["fingerprint"], Q.normalize(WORDS.replace("close", "open"))["fingerprint"])

    def test_the_normalised_text_matches_the_source_with_the_engine_comparison(self):
        plan = Q.plan("\u201c" + WORDS + "\u201d", SPEAKER)
        source = "Rumours say. " + WORDS.replace("We", "we") + ". That is false."
        self.assertIn(fnbf_verify.quote_check(plan["compare"]["argv"][2], source)["status"], ("EXACT", "NORMALIZED"))

    def test_invisible_and_control_characters_are_dropped(self):
        plan = Q.plan("We will\u200b close\x07 every\u202e school", SPEAKER)
        self.assertEqual(plan["words"]["text"], "We will close every school")
        text = json.dumps(plan, ensure_ascii=True)
        for esc in ("\\u200b", "\\u202e", "\\u0007"):
            self.assertNotIn(esc, text)


class Plan(Offline):
    def setUp(self):
        super().setUp()
        self.plan = Q.plan(WORDS, SPEAKER, "https://example.com/posts/roe", "2026-03-04")

    def test_the_search_order_is_the_first_record_first(self):
        self.assertEqual([s["stage"] for s in self.plan["steps"]],
                         ["own-channel-and-full-recording", "archives-and-books", "parliamentary-and-court-records", "fact-checkers"])
        self.assertEqual([s["order"] for s in self.plan["steps"]], [1, 2, 3, 4])
        self.assertTrue(all(s["manual"] for s in self.plan["steps"]))

    def test_exact_phrase_queries_and_negation_queries(self):
        first = self.plan["steps"][0]["queries"]
        self.assertIn('"' + WORDS + '" "' + SPEAKER + '"', first)
        negations = [n["query"] for n in self.plan["negation_queries"]]
        self.assertTrue(any('"never said"' in q and SPEAKER in q for q in negations))
        self.assertTrue(any("misattributed" in q for q in negations))
        self.assertTrue(any("out of context" in q for q in negations))

    def test_the_claimed_date_narrows_the_queries_and_the_source_gets_a_wayback_link(self):
        joined = json.dumps(self.plan)
        self.assertIn("before:2026-03-04", joined)
        urls = [l["url"] for s in self.plan["steps"] for l in s["links"]]
        self.assertIn("https://web.archive.org/web/*/https://example.com/posts/roe", urls)
        bare = Q.plan(WORDS, SPEAKER)
        self.assertNotIn("before:", json.dumps(bare))
        self.assertFalse(any("web.archive.org" in l["url"] for s in bare["steps"] for l in s["links"]))

    def test_links_go_to_a_fixed_set_of_hosts_and_a_human_opens_them(self):
        hosts = {urllib.parse.urlsplit(l["url"]).hostname for s in self.plan["steps"] for l in s["links"]}
        self.assertEqual(hosts, {"archive.org", "www.google.com", "web.archive.org", "toolbox.google.com"})
        self.assertTrue(all(l["opened_by"] == "a human" for s in self.plan["steps"] for l in s["links"]))

    def test_a_long_quotation_is_also_searched_by_its_first_and_last_words(self):
        long_words = " ".join(f"word{i}" for i in range(30))
        plan = Q.plan(long_words, SPEAKER)
        qs = plan["steps"][1]["queries"]
        self.assertEqual(len(qs), 3)
        self.assertIn('"' + " ".join(f"word{i}" for i in range(10)) + '"', qs)
        self.assertIn('"' + " ".join(f"word{i}" for i in range(20, 30)) + '"', qs)
        self.assertEqual(len(Q.plan(WORDS, SPEAKER)["steps"][1]["queries"]), 1)

    def test_the_comparison_step_names_the_word_for_word_tool_and_never_builds_a_shell_line(self):
        cmp = self.plan["compare"]
        self.assertEqual((cmp["tool"], cmp["argv"][0], cmp["argv"][1]), ("fnbf_verify.py", "quote", "--quote"))
        self.assertEqual(cmp["argv"][-2:], ["--source-file", "FILE"])
        hostile = Q.plan("$(rm -rf x); `id` \"x\"", SPEAKER)
        self.assertNotIn("$(rm", Q.render_text(hostile).split("fnbf_verify.py quote --quote")[1].split("\n")[0])

    def test_the_status_is_only_a_suggestion(self):
        guide = self.plan["status_guide"]
        self.assertEqual(set(guide["attribution_status_suggestion"]), {"CONFIRMED", "OUT_OF_CONTEXT", "ALTERED", "WRONG_SPEAKER", "NOT_FOUND", "UNCLEAR"})
        self.assertIn("analyst decides", guide["note"])
        self.assertNotIn("status", self.plan)

    def test_the_limits_say_nothing_was_searched_and_the_database_is_planned(self):
        joined = " ".join(self.plan["limits"])
        self.assertIn("Nothing was searched", joined)
        self.assertIn("planned", joined)

    def test_the_plan_is_json_and_deterministic(self):
        self.assertEqual(json.dumps(self.plan), json.dumps(Q.plan(WORDS, SPEAKER, "https://example.com/posts/roe", "2026-03-04")))
        self.assertEqual(self.plan["schema"], "fnbf.quote-plan/1")


class SpeakersAndInput(Offline):
    def test_a_private_person_is_refused(self):
        for who in ("a local resident", "witness Anna", "his mother", "sąsiad"):
            with self.assertRaises(Q.QuoteError, msg=who):
                Q.plan(WORDS, who)

    def test_offices_and_organisations_are_public_and_a_bare_name_is_unknown_not_refused(self):
        self.assertEqual(Q.plan(WORDS, "Ministry of Health")["speaker"]["kind_guess"], "public")
        self.assertEqual(Q.plan(WORDS, "Mayor Jane Roe")["speaker"]["kind_guess"], "public")
        unknown = Q.plan(WORDS, "Jane Roe")["speaker"]
        self.assertEqual(unknown["kind_guess"], "unknown")
        self.assertIn("private person", unknown["note"])
        self.assertEqual(Q.plan(WORDS, "Roe")["speaker"]["kind_guess"], "unknown")

    def test_bad_input_is_refused_in_one_line(self):
        for args in ((" ", SPEAKER), (WORDS, ""), ("x" * 1001, SPEAKER), ("...", SPEAKER),
                     (WORDS, SPEAKER, "ftp://example.com/x"), (WORDS, SPEAKER, "https://user:pw@example.com/x"),
                     (WORDS, SPEAKER, None, "2026-13-01"), (WORDS, SPEAKER, None, "March 2026"), (WORDS, SPEAKER, None, "2026-02-30")):
            with self.assertRaises(Q.QuoteError, msg=args):
                Q.plan(*args)

    def test_partial_dates_are_accepted(self):
        for d in ("2026", "2026-03", "2026-03-04"):
            self.assertEqual(Q.plan(WORDS, SPEAKER, None, d)["claimed_date"], d)


class Cli(Offline):
    def test_text_and_json(self):
        code, out, err = run("quote", "find", WORDS, "--speaker", SPEAKER, "--claimed-date", "2026-03-04")
        self.assertEqual((code, err), (0, ""))
        self.assertIn("QUOTE plan (offline: nothing was searched)", out)
        self.assertIn("1. own-channel-and-full-recording", out)
        code, out, _ = run("quote", "find", WORDS, "--speaker", SPEAKER, "--json")
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["words"]["word_count"], 10)

    def test_errors_exit_2_with_one_line(self):
        code, _, err = run("quote", "find", WORDS, "--speaker", "a local resident")
        self.assertEqual(code, 2)
        self.assertEqual(err.count("\n"), 1)
        self.assertTrue(err.startswith("error: "))
        code, _, err = run("quote", "find", WORDS, "--speaker", SPEAKER, "--claimed-date", "soon")
        self.assertEqual(code, 2)
        with self.assertRaises(SystemExit) as exc:
            with contextlib.redirect_stderr(io.StringIO()):
                fnbf.main(["quote", "find", WORDS])          # --speaker is required
        self.assertEqual(exc.exception.code, 2)

    def test_the_command_is_documented_in_the_module_help(self):
        self.assertIn("quote find", fnbf.__doc__)


class McpTool(Offline):
    def test_find_quote_is_a_tool_and_returns_the_plan_or_an_error(self):
        self.assertIn("find_quote", [t[0] for t in fnbf_mcp.TOOLS])
        ok = fnbf_mcp.find_quote(WORDS, SPEAKER)
        self.assertEqual(ok["plan"]["schema"], "fnbf.quote-plan/1")
        self.assertIn("error", fnbf_mcp.find_quote(WORDS, "a local resident"))
        self.assertIn("error", fnbf_mcp.find_quote(WORDS, SPEAKER, "gopher://x"))
        self.assertEqual(fnbf_mcp.find_quote(WORDS, SPEAKER, "", "")["plan"]["claimed_date"], "")

    def test_the_tool_has_no_path_argument(self):
        schema = next(t[3] for t in fnbf_mcp.TOOLS if t[0] == "find_quote")
        self.assertEqual(set(schema["properties"]), {"words", "speaker", "claimed_source", "claimed_date"})
        self.assertEqual(schema["required"], ["words", "speaker"])


if __name__ == "__main__":
    unittest.main()
