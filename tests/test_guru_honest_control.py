"""The honest-course control: modest claims, a working refund, no timers. It must stay quiet, end to end."""
import fnbf_guru as G

HONEST = """<html><body><h1>Spreadsheet basics for small shops</h1>
<p>A six-week course on spreadsheets for bookkeeping. It will not make you rich and we make no income promises.</p>
<p>Price: $49. Refund: email us within 30 days for a full refund, no questions asked.</p>
<p>Course outline: formulas, pivot tables, charts.</p></body></html>"""

GURU = """<html><body><p>I made $40,000 in my first month with AI. My students earn $10,000 a month on autopilot.
Make 5% a day guaranteed. Only 3 spots left! Regular price $1,997, today $497. No refunds.</p>
<script>var countdown_end = Date.now() + 15*60*1000;</script></body></html>"""


def _strength(res):
    keep = 1.0
    for s in res["signals"]:
        keep *= 1.0 - s["confidence"]
    return 1.0 - keep


def test_honest_page_stays_quiet():
    res = G.run({"html": HONEST, "location": "https://course.example.com/"})
    assert res["status"] == "OK"
    assert res["signals"] == [], [s["kind"] for s in res["signals"]]


def test_guru_page_fires_and_is_far_above_the_honest_one():
    res = G.run({"html": GURU, "location": "https://course.example.com/"})
    kinds = {s["kind"] for s in res["signals"]}
    assert {"MONEY_INCOME_CLAIM", "MONEY_RETURN_EXTREME", "NO_REFUND", "EVERGREEN_TIMER"} & kinds
    assert _strength(res) > _strength(G.run({"html": HONEST})) + 0.5
    assert res["data"]["claim_drafts"] and all(c["text"] for c in res["data"]["claim_drafts"])
