import fnbf_guru_funnel as F

EVERGREEN = """<html><body><h1>AI Cashflow (fictional)</h1><p>Normally $1,997, today only $97!</p><p>Only 3 spots left</p>
<div id="t"></div><script>
var k='offer_deadline'; var d=localStorage.getItem(k);
if(!d){ d=Date.now()+15*60*1000; localStorage.setItem(k,d); }
function tick(){ var left=d-Date.now(); document.getElementById('t').textContent='countdown '+left; }
</script></body></html>"""
FIXED = """<html><body><p>Early-bird price $97 until the course starts.</p><script>
var deadline = new Date("2027-01-15T18:00:00Z"); function countdown(){ return deadline - Date.now(); }
</script></body></html>"""
CHECKOUT = """<html><body><p>Yes, add the AI prompt vault to my order for $27 (order bump)</p>
<a href="/upsell/vip">VIP</a><p>30-day money-back guarantee, no questions asked.</p>
<p>To qualify for a refund, show proof that you completed all modules and earned 3x the course price.</p>
<p>7-day trial for $1, then $97/month. To cancel, call our office.</p>
<form action="https://pay.example.com/checkout" method="post"><input name="email" type="email"><input name="card" type="text"><input type="submit"></form>
</body></html>"""


def kinds(res):
    return {s["kind"] for s in res["signals"]}


def test_evergreen_timer_versus_fixed_deadline():
    ev = F.analyze([{"url": "https://course.example.com/", "html": EVERGREEN}])
    assert [t["kind"] for t in ev["timers"]] == ["EVERGREEN"] and "EVERGREEN_TIMER" in kinds(ev)
    fx = F.analyze([{"url": "https://course.example.com/early", "html": FIXED}])
    assert [t["kind"] for t in fx["timers"]] == ["FIXED"] and "EVERGREEN_TIMER" not in kinds(fx)


def test_per_load_timer():
    html = "<script>var end = Date.now() + 600000; function countdown(){ return end - Date.now(); }</script>"
    res = F.analyze([{"url": "https://x.example.com/", "html": html}])
    assert res["timers"][0]["kind"] == "PER_LOAD"


def test_price_ladder_against_archive():
    arch = [{"date": "2026-06-01", "url": "https://archive.example.org/1", "price": 97}, {"date": "2026-09-01", "url": "https://archive.example.org/2", "price": 97},
            {"date": "2026-12-01", "url": "https://archive.example.org/3", "price": 97}]
    res = F.analyze([{"url": "https://course.example.com/", "html": EVERGREEN}], archive=arch)
    assert {"PRICE_ANCHOR_UNSUPPORTED", "PERMANENT_DISCOUNT"} <= kinds(res)
    assert res["price_ladder"]["anchors"] == [1997.0] and res["price_ladder"]["prices"] == [97.0]
    honest = [{"date": "2026-06-01", "url": "https://archive.example.org/1", "price": 1997}, {"date": "2026-12-01", "url": "https://archive.example.org/2", "price": 97}]
    assert "PRICE_ANCHOR_UNSUPPORTED" not in kinds(F.analyze([{"url": "u", "html": EVERGREEN}], archive=honest))
    assert "note" in F.analyze([{"url": "u", "html": EVERGREEN}])["price_ladder"]


def test_static_scarcity_across_captures():
    pages = [{"url": "https://course.example.com/", "html": EVERGREEN, "captured": "2026-11-01"},
             {"url": "https://course.example.com/", "html": EVERGREEN, "captured": "2026-12-01"}]
    assert "STATIC_SCARCITY" in kinds(F.analyze(pages))
    assert "SCARCITY_CLAIM" in kinds(F.analyze(pages[:1]))


def test_checkout_terms_and_the_end_of_the_map():
    res = F.analyze([{"url": "https://course.example.com/", "html": EVERGREEN}, {"url": "https://course.example.com/checkout", "html": CHECKOUT},
                     {"url": "https://course.example.com/never-reached", "html": "<p>secret</p>"}])
    assert {"ORDER_BUMP", "UPSELL_CHAIN", "TRIAL_TO_SUBSCRIPTION", "CANCELLATION_FRICTION", "REFUND_IMPOSSIBLE_CONDITION", "GUARANTEE_FINE_PRINT"} <= kinds(res)
    assert len(res["steps"]) == 2 and "step 2" in res["end_of_map"] and "no form is ever submitted" in res["end_of_map"]
    assert res["forms"] == [{"step": 2, "action": "https://pay.example.com/checkout", "method": "post", "fields": ["email:email", "card:text"],
                             "asks_for": ["email:email", "card:text"], "submitted": False}]


def test_honest_sales_page_stays_quiet():
    html = "<p>Spreadsheet bookkeeping course, $49. Refunds within 30 days by email, no conditions.</p>"
    res = F.analyze([{"url": "https://honest.example.com/", "html": html}])
    assert res["signals"] == []
