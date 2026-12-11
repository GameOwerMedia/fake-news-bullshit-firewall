"""Trend module (TBF): thresholds from rules/trend.json, the label, the sample size, determinism. Fictional handles, example.com links."""
import datetime as dt
import hashlib
import random
import re
from pathlib import Path

import fnbf_trend as T

HERE = Path(T.__file__).resolve().parent
BASE = dt.datetime(2026, 12, 1, 8, 0, tzinfo=dt.timezone.utc)
WORDS = "river market council bridge school harbour festival library station tunnel garden museum airport clinic stadium".split()


def iso(minutes):
    return (BASE + dt.timedelta(minutes=minutes)).isoformat().replace("+00:00", "Z")


VOCAB = ("amber basalt cobalt dune ember fjord glacier harbor island juniper kelp lagoon meadow nectar orchid prairie quartz reef summit tundra "
         "umber valley willow yarrow zephyr almond bramble clover dahlia elder fennel ginger hazel indigo jasmine kestrel lavender maple nutmeg "
         "olive pepper quince rowan sage thistle violet walnut yew zinnia aspen birch cedar dogwood elm fir gorse holly ivy larch moss oak pine").split()


def organic(n=40):
    rng = random.Random(3)
    posts = []
    for i in range(n):
        posts.append({"id": str(i), "platform": "x", "handle": f"{rng.choice(VOCAB)}_{rng.choice(VOCAB)}{i % 7}",
                      "time": iso(i * 137 + (i % 5) * 11), "text": " ".join(rng.sample(VOCAB, 9)) + f" number {i}",
                      "links": [f"https://news{i}.test/story/{i}"], "account_age_days": 400 + i * 7})
    return posts


def pushed(n=40, young=True):
    base = "BREAKING: the Northbridge dam has failed right now, share before they delete this"
    posts = []
    for i in range(n):
        posts.append({"id": str(i), "platform": "x", "handle": f"newsfan{48210 + i}", "time": iso(i % 8),
                      "text": base + ("!" * (i % 3)) + " https://dam-alert.example.com/n?x=" + str(i),
                      "account_age_days": 3 if young else 900})
    return posts


def run(posts, **kw):
    return T.run({"posts": posts, **kw})


def kinds(res):
    return {s["kind"] for s in res["signals"]}


def test_an_organic_sample_is_organic_likely_with_its_numbers():
    res = run(organic())
    d = res["data"]
    assert res["status"] == "OK" and d["label"] == "ORGANIC_LIKELY"
    assert d["sample"] == {"posts": 40, "accounts": len({p["handle"] for p in organic()}), "dated_posts": 40, "low_sample": False}
    assert d["metrics"]["clone_groups"] == 0 and d["metrics"]["young_accounts"] == 0
    assert kinds(res) <= {"TREND_LOW_TIME_ENTROPY"}


def test_a_pushed_sample_is_pushed_likely_with_every_main_check_firing():
    res = run(pushed())
    d = res["data"]
    assert d["label"] == "PUSHED_LIKELY" and d["pushed_confidence"] >= 0.7 and not d["sample"]["low_sample"]
    assert {"TREND_YOUNG_ACCOUNTS", "TREND_SYNCHRONISED", "TREND_TEXT_CLONES", "TREND_LINK_CONCENTRATION", "TREND_NICK_CLUSTER"} <= kinds(res)
    assert d["metrics"]["young_share"] == 1.0 and d["metrics"]["top_domain"] == "example.com"
    assert d["metrics"]["clone_share"] == 1.0 and d["metrics"]["densest_window_posts"] == 40


def test_a_low_sample_is_flagged_and_never_more_than_mixed():
    res = run(pushed(12))
    d = res["data"]
    assert d["sample"]["low_sample"] is True and d["label"] == "MIXED"
    assert all(s["confidence"] <= 0.6 for s in res["signals"])
    assert any("LOW SAMPLE" in x for x in res["limits"])


def test_young_accounts_use_the_known_age_only():
    posts = pushed(10, young=False)
    for p in posts[:6]:
        p["account_age_days"] = 5
    for p in posts[6:]:
        del p["account_age_days"]
    res = run(posts)
    young = [s for s in res["signals"] if s["kind"] == "TREND_YOUNG_ACCOUNTS"]
    assert young and res["data"]["metrics"]["accounts_with_known_age"] == 6 and res["data"]["metrics"]["young_accounts"] == 6
    old = run(pushed(10, young=False))
    assert "TREND_YOUNG_ACCOUNTS" not in kinds(old)
    created = run([dict(p, account_age_days=None, account_created="2026-11-25T00:00:00Z") for p in pushed(10)])
    assert "TREND_YOUNG_ACCOUNTS" in kinds(created)


def test_sync_needs_many_accounts_inside_one_window():
    spread = [dict(p, time=iso(i * 60)) for i, p in enumerate(pushed(10))]
    assert "TREND_SYNCHRONISED" not in kinds(run(spread))
    tight = [dict(p, time=iso(i)) for i, p in enumerate(pushed(10))]
    assert "TREND_SYNCHRONISED" in kinds(run(tight))
    one_account = [dict(p, handle="same_person", time=iso(i)) for i, p in enumerate(pushed(10))]
    assert "TREND_SYNCHRONISED" not in kinds(run(one_account))


def test_clones_need_different_accounts_and_the_jaccard_limit():
    same_account = [dict(p, handle="same_person") for p in pushed(8)]
    assert "TREND_TEXT_CLONES" not in kinds(run(same_account))
    texts = ["the council voted on the new harbour budget after a long debate on Tuesday evening"] * 3 + \
            ["completely different words about a football match on the weekend in the old stadium"] * 2
    posts = [{"id": str(i), "platform": "x", "handle": f"h{i}name", "time": iso(i * 200), "text": t} for i, t in enumerate(texts)]
    res = run(posts)
    assert res["data"]["metrics"]["clone_groups"] == 2 and res["data"]["metrics"]["posts_in_clone_groups"] == 5


def test_one_domain_counts_but_platform_links_do_not():
    posts = [{"id": str(i), "platform": "x", "handle": f"user{i}abc", "time": iso(i * 300), "text": f"post {i} words alpha{i} beta{i} gamma{i}",
              "links": ["https://www.instagram.com/p/abc" + str(i)]} for i in range(10)]
    assert "TREND_LINK_CONCENTRATION" not in kinds(run(posts))
    for p in posts:
        p["links"] = [f"https://shop.example.net/offer/{p['id']}"]
    res = run(posts)
    assert "TREND_LINK_CONCENTRATION" in kinds(res) and res["data"]["metrics"]["top_domain"] == "example.net"


def test_name_clusters_stem_and_digit_tail():
    names = ["patriot_eagle7421", "patriot_eagle8832", "patriot_eagle9103", "patriot_eagle1177", "maria_k", "tomasz.nowak", "jan_w"]
    posts = [{"id": str(i), "platform": "x", "handle": h, "time": iso(i * 90), "text": f"unique text number {i} about topic {WORDS[i]}"} for i, h in enumerate(names)]
    res = run(posts)
    assert "TREND_NICK_CLUSTER" in kinds(res) and res["data"]["metrics"]["nick_cluster_size"] == 4
    plain = [dict(p, handle=h) for p, h in zip(posts, ["anna", "bob_smith", "chen", "dora.l", "ed", "fiona_g", "greg"])]
    assert "TREND_NICK_CLUSTER" not in kinds(run(plain))


def test_low_hour_entropy_is_weak_and_needs_twenty_dated_posts():
    posts = [{"id": str(i), "platform": "x", "handle": f"w{WORDS[i % 15]}{i}x", "time": iso((i % 4) * 5 + (i // 4) * 1440), "text": f"note {i} {WORDS[i % 15]} {WORDS[(i + 4) % 15]} {WORDS[(i + 7) % 15]}"} for i in range(24)]
    res = run(posts)
    low = [s for s in res["signals"] if s["kind"] == "TREND_LOW_TIME_ENTROPY"]
    assert low and low[0]["confidence"] == 0.2
    assert "TREND_LOW_TIME_ENTROPY" not in kinds(run(posts[:19]))


def test_paid_promotion_is_marked_not_condemned():
    posts = organic(10)
    posts[0]["paid"] = True
    posts[1]["text"] += " #ad"
    res = run(posts)
    paid = [s for s in res["signals"] if s["kind"] == "TREND_PAID_PROMOTION"]
    assert paid and res["data"]["metrics"]["paid_posts"] == 2 and "not a deception" in paid[0]["evidence"][0]


def test_the_probable_source_is_information_only():
    res = run(pushed(12)[::-1])
    src = res["data"]["likely_source"]
    assert src["post_id"] == "0" and src["handle"] == "@newsfan48210" and "not necessarily the origin" in src["note"]


def test_same_input_same_answer_whatever_the_order():
    posts = pushed(40)
    shuffled = random.Random(7).sample(posts, len(posts))
    assert run(posts) == run(shuffled) == run(posts)


def test_too_few_posts_and_posts_without_time():
    assert run(pushed(1))["status"] == "NO_INPUT"
    assert T.run(None)["status"] == "NO_INPUT"
    undated = [{k: v for k, v in p.items() if k != "time"} for p in pushed(10)]
    res = run(undated)
    assert res["status"] == "OK" and "TREND_SYNCHRONISED" not in kinds(res) and any("no post had a readable time" in x for x in res["limits"])
    assert "likely_source" not in res["data"]


def test_signals_have_stable_ids_and_the_family_format():
    a, b = run(pushed()), run(pushed())
    assert [s["id"] for s in a["signals"]] == [s["id"] for s in b["signals"]] and len({s["id"] for s in a["signals"]}) == len(a["signals"])
    for s in a["signals"]:
        assert set(s) == {"id", "kind", "confidence", "modality", "evidence", "note"} and s["kind"] in T.KINDS and s["evidence"] and s["modality"] is None
        assert s["id"] == hashlib.sha256((s["kind"] + "\x1f" + "\x1e".join(s["evidence"])).encode("utf-8")).hexdigest()[:16]
    assert set(a) == {"module", "status", "signals", "leads", "limits", "data"}
    assert "not a verdict" in a["limits"][2] or "verdict" in " ".join(a["limits"])


def test_the_rules_file_holds_the_thresholds():
    r = T.load_rules()
    assert r["young_account_days"] == 30 and r["low_sample_posts"] == 30 and r["clone_jaccard"] == 0.7 and r["shingle_k"] == 4
    assert r["label"] == {"pushed_at": 0.7, "mixed_at": 0.35}


def test_no_network_login_form_or_process_code_and_no_host_imports():
    src = (HERE / "fnbf_trend.py").read_text(encoding="utf-8")
    for rx in (r"urlopen", r"http\.client", r"requests\.", r"socket", r"subprocess", r"os\.system", r"\.post\(", r"cookiejar", r"http\.cookies", r"login\(", r"selenium"):
        assert not re.search(rx, src), rx
    assert not re.search(r"^\s*(import|from)\s+(smbf|fnbf|gbf|aibf)\w*", src, re.M)
