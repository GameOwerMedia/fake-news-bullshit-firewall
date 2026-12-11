"""fnbf_trend - the trend module (TBF): is a topic or a post being pushed? Offline, read-only, standard library only.

Shared source of the Bullshit Firewall family, copied with a repo prefix on the file name into the Social Media Bullshit
Firewall (smbf_trend.py) and the Fake News Bullshit Firewall (fnbf_trend.py). It imports nothing from smbf_*, fnbf_* or gbf_*.

    run(inputs, ctx=None) -> {"module": "trend", "status", "signals", "leads", "limits", "data"}

Inputs: posts the user or the agent collected from public pages (never from a login):
  posts     [{"id", "platform", "handle", "time" (ISO 8601), "text", "links" (list), "account_age_days" or "account_created",
              "paid" (true when the post is labelled as paid promotion), "url"}]
  accounts  optional: [{"handle", "age_days" or "created"}] when the age is known from the public profile
  now       optional ISO time the account ages are counted to (default: the latest post, so the same input always gives the same answer)

Checks (rules/trend.json holds every threshold): young accounts (under 30 days), posts synchronised in time, text clones
(word 4-shingles, Jaccard 0.7), concentration on one link or domain, clusters of look-alike account names, the entropy of
the hours of the day, labelled paid promotion. The answer is ORGANIC_LIKELY, MIXED or PUSHED_LIKELY with the numbers and the
size of the sample; below 30 posts the sample is "low sample" and the label is at most MIXED. The probable source (the
earliest post seen) is information only. A pushed claim may be true: the result is context, never a verdict about a claim,
and never about a person; no account is named as guilty.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import math
import re
import sys
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit

HERE = Path(__file__).resolve().parent
MODULE = "trend"
SOURCE_VERSION = "1"
LABELS = ("ORGANIC_LIKELY", "MIXED", "PUSHED_LIKELY")
KINDS = ("TREND_YOUNG_ACCOUNTS", "TREND_SYNCHRONISED", "TREND_TEXT_CLONES", "TREND_LINK_CONCENTRATION", "TREND_NICK_CLUSTER",
         "TREND_LOW_TIME_ENTROPY", "TREND_PAID_PROMOTION")
URL_RX = re.compile(r"https?://[^\s<>\"')\]]+", re.I)
NOTE = "a lead about how the topic is pushed, not proof of a campaign and not a verdict about the claim"


def rules_path() -> Path:
    local = HERE / "rules" / "trend.json"
    if local.is_file():
        return local
    return Path(sys.prefix) / "share" / __name__.partition("_")[0] / "rules" / "trend.json"


_RULES: dict = {}


def load_rules(path: Path | None = None) -> dict:
    p = path or rules_path()
    key = str(p)
    if key not in _RULES:
        r = json.loads(p.read_text(encoding="utf-8"))
        if r.get("schema") != "bf.rules/1" or r.get("name") != "trend" or r.get("version") != 1:
            raise ValueError("trend rules: unexpected schema, name or version")
        _RULES[key] = r
    return _RULES[key]


def signal_id(kind: str, evidence) -> str:
    """Stable id: the same kind with the same evidence always gets the same id, so a scorer counts it once."""
    body = str(kind) + "\x1f" + "\x1e".join(str(e) for e in (evidence or []))
    return hashlib.sha256(body.encode("utf-8")).hexdigest()[:16]


def _parse_time(x):
    if isinstance(x, dt.datetime):
        return x if x.tzinfo else x.replace(tzinfo=dt.timezone.utc)
    try:
        t = dt.datetime.fromisoformat(str(x).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return t if t.tzinfo else t.replace(tzinfo=dt.timezone.utc)


def _norm_words(text: str) -> list:
    t = URL_RX.sub(" ", (text or "").lower())
    t = re.sub(r"[@#]\w+", " ", t)
    return re.findall(r"[a-z0-9\u00c0-\u017f]+", t)


def _shingles(text: str, k: int) -> set:
    w = _norm_words(text)
    if len(w) < k:
        return {tuple(w)} if w else set()
    return {tuple(w[i:i + k]) for i in range(len(w) - k + 1)}


def _jaccard(a: set, b: set) -> float:
    return len(a & b) / len(a | b) if a and b else 0.0


def _tier(value: float, table) -> float:
    for floor, conf in table:
        if value >= floor:
            return float(conf)
    return 0.0


def _domain(url: str, r: dict) -> str:
    try:
        host = (urlsplit(url).hostname or "").lower()
    except ValueError:
        return ""
    host = host[4:] if host.startswith("www.") else host
    parts = host.strip(".").split(".")
    if len(parts) >= 3 and ".".join(parts[-2:]) in r["second_level"]:
        return ".".join(parts[-3:])
    return ".".join(parts[-2:]) if len(parts) >= 2 else host


def _links_of(p: dict) -> list:
    out = [str(u) for u in (p.get("links") or []) if isinstance(u, str)]
    out += [u.rstrip(".,;:!?") for u in URL_RX.findall(p.get("text") or "")]
    return list(dict.fromkeys(out))


def _handle(p: dict) -> str:
    return str(p.get("handle") or "").lstrip("@").lower()


def _age_days(rec: dict, now):
    if isinstance(rec.get("age_days"), (int, float)) and not isinstance(rec.get("age_days"), bool):
        return float(rec["age_days"])
    created = _parse_time(rec.get("created") or rec.get("account_created"))
    if created is not None and now is not None:
        return max(0.0, (now - created).total_seconds() / 86400)
    return None


def _densest_window(times: list, minutes: float):
    """(count, start index) of the most posts inside any window of that many minutes; times sorted."""
    best, best_i, j = 0, 0, 0
    span = minutes * 60
    for i in range(len(times)):
        while times[i][0] - times[j][0] > span:
            j += 1
        if i - j + 1 > best:
            best, best_i = i - j + 1, j
    return best, best_i


def run(inputs: dict | None, ctx: dict | None = None) -> dict:
    r = load_rules()
    inputs = inputs if isinstance(inputs, dict) else {}
    posts = [p for p in (inputs.get("posts") or []) if isinstance(p, dict)]
    base = {"source_version": SOURCE_VERSION}
    if len(posts) < r["min_posts"]:
        return {"module": MODULE, "status": "NO_INPUT", "signals": [], "leads": [],
                "limits": [f"give at least {r['min_posts']} public posts about the topic, with handles and times"], "data": base}
    n = len(posts)
    stamped = [(t, p) for p in posts for t in [_parse_time(p.get("time"))] if t is not None]
    stamped.sort(key=lambda x: (x[0], str(x[1].get("id")), _handle(x[1])))
    now = _parse_time(inputs.get("now")) or (stamped[-1][0] if stamped else None)
    handles = sorted({_handle(p) for p in posts if _handle(p)})
    low_sample = n < r["low_sample_posts"]
    cap = r["low_sample_signal_cap"] if low_sample else 1.0
    metrics: dict = {}
    raw: list = []

    def add(kind, conf, evidence):
        if conf <= 0:
            return
        raw.append({"kind": kind, "confidence": round(min(conf, cap), 4), "modality": None,
                    "evidence": evidence, "note": NOTE + (" (low sample: confidence capped)" if low_sample and conf > cap else "")})

    # accounts younger than the limit (only where the age is known)
    known: dict = {}
    for a in inputs.get("accounts") or []:
        if isinstance(a, dict) and a.get("handle"):
            d = _age_days(a, now)
            if d is not None:
                known[str(a["handle"]).lstrip("@").lower()] = d
    for p in posts:
        h = _handle(p)
        if h and h not in known:
            d = _age_days({"age_days": p.get("account_age_days"), "created": p.get("account_created")}, now)
            if d is not None:
                known[h] = d
    young = sorted(h for h, d in known.items() if d < r["young_account_days"])
    metrics["accounts_with_known_age"] = len(known)
    metrics["young_accounts"] = len(young)
    if len(known) >= r["young"]["min_known_accounts"]:
        share = len(young) / len(known)
        metrics["young_share"] = round(share, 3)
        add("TREND_YOUNG_ACCOUNTS", _tier(share, r["young"]["share_conf"]),
            [f"{len(young)} of {len(known)} accounts with a known age are younger than {r['young_account_days']} days (examples: "
             + ", ".join("@" + h for h in young[:3]) + ")"] if young else [])

    # synchronisation in time
    if stamped:
        count, i0 = _densest_window([(t.timestamp(), p) for t, p in stamped], r["sync"]["window_minutes"])
        in_window = stamped[i0:i0 + count]
        win_handles = {_handle(p) for _, p in in_window if _handle(p)}
        sync_share = count / len(stamped)
        metrics["densest_window_posts"] = count
        metrics["densest_window_share"] = round(sync_share, 3)
        metrics["densest_window_minutes"] = r["sync"]["window_minutes"]
        if count >= r["sync"]["min_posts"] and len(win_handles) >= r["sync"]["min_handles"]:
            add("TREND_SYNCHRONISED", _tier(sync_share, r["sync"]["share_conf"]),
                [f"{count} of {len(stamped)} dated posts from {len(win_handles)} accounts fall inside {r['sync']['window_minutes']:g} minutes "
                 f"({in_window[0][0].isoformat()} to {in_window[-1][0].isoformat()})"])

    # text clones
    sh = [_shingles(p.get("text", ""), r["shingle_k"]) for p in posts]
    parent = list(range(n))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    for i in range(n):
        for j in range(i + 1, n):
            if _jaccard(sh[i], sh[j]) >= r["clone_jaccard"]:
                parent[find(i)] = find(j)
    groups: dict = {}
    for i in range(n):
        groups.setdefault(find(i), []).append(i)
    clone_groups = [g for g in groups.values() if len(g) >= 2 and len({_handle(posts[i]) for i in g}) >= 2]
    in_clones = sum(len(g) for g in clone_groups)
    metrics["clone_groups"] = len(clone_groups)
    metrics["posts_in_clone_groups"] = in_clones
    metrics["clone_share"] = round(in_clones / n, 3)
    if in_clones >= r["clones"]["min_posts"]:
        big = max(clone_groups, key=len)
        add("TREND_TEXT_CLONES", _tier(in_clones / n, r["clones"]["share_conf"]),
            [f"{in_clones} of {n} posts sit in {len(clone_groups)} group(s) of near-identical text from different accounts "
             f"(Jaccard of word {r['shingle_k']}-shingles at least {r['clone_jaccard']}); the largest group has {len(big)} posts"])

    # one link or one domain
    with_links = [(p, _links_of(p)) for p in posts]
    with_links = [(p, [u for u in us if _domain(u, r) and _domain(u, r) not in r["platform_domains"]]) for p, us in with_links]
    with_links = [(p, us) for p, us in with_links if us]
    metrics["posts_with_external_links"] = len(with_links)
    if len(with_links) >= r["links"]["min_posts_with_links"]:
        dom_posts = Counter()
        link_posts = Counter()
        for p, us in with_links:
            dom_posts.update({_domain(u, r) for u in us})
            link_posts.update({u.split("?")[0].split("#")[0].rstrip("/").lower() for u in us})
        top_dom, dom_n = sorted(dom_posts.items(), key=lambda kv: (-kv[1], kv[0]))[0]
        top_link, link_n = sorted(link_posts.items(), key=lambda kv: (-kv[1], kv[0]))[0]
        dom_handles = {_handle(p) for p, us in with_links if any(_domain(u, r) == top_dom for u in us) and _handle(p)}
        share = dom_n / len(with_links)
        metrics["top_domain"] = top_dom
        metrics["top_domain_share"] = round(share, 3)
        metrics["top_link_share"] = round(link_n / len(with_links), 3)
        if len(dom_handles) >= r["links"]["min_handles"]:
            conf = max(_tier(share, r["links"]["share_conf"]), _tier(link_n / len(with_links), r["links"]["share_conf"]))
            add("TREND_LINK_CONCENTRATION", conf,
                [f"{dom_n} of {len(with_links)} posts with an external link point to {top_dom} ({len(dom_handles)} accounts); "
                 f"the most shared exact link is in {link_n} of them"])

    # clusters of look-alike account names
    metrics["accounts"] = len(handles)
    if len(handles) >= r["nicks"]["min_handles"]:
        tail = re.compile(r"\d{%d,}$" % r["nicks"]["digits_tail"])
        stem_clusters: dict = {}
        for h in handles:
            stem = re.sub(r"[\d_.]+$", "", h)
            if len(stem) >= r["nicks"]["stem_min_len"] and stem != h:
                stem_clusters.setdefault(stem, []).append(h)
        biggest_stem = max(stem_clusters.values(), key=len, default=[])
        digit_tail = [h for h in handles if tail.search(h)]
        cluster = max([biggest_stem, digit_tail], key=len)
        metrics["nick_cluster_size"] = len(cluster)
        metrics["nick_cluster_share"] = round(len(cluster) / len(handles), 3)
        if len(cluster) >= r["nicks"]["min_cluster"]:
            why = "a shared stem followed by digits" if cluster is biggest_stem and len(biggest_stem) >= len(digit_tail) else \
                f"names ending in {r['nicks']['digits_tail']} or more digits"
            add("TREND_NICK_CLUSTER", _tier(len(cluster) / len(handles), r["nicks"]["share_conf"]),
                [f"{len(cluster)} of {len(handles)} account names follow one pattern ({why}); examples: " + ", ".join("@" + h for h in cluster[:3])])

    # entropy of the hour of the day
    if len(stamped) >= 1:
        hours = Counter(t.astimezone(dt.timezone.utc).hour for t, _ in stamped)
        total = sum(hours.values())
        ent = -sum((c / total) * math.log2(c / total) for c in hours.values()) / math.log2(24)
        metrics["hour_entropy"] = round(ent, 3)
        if len(stamped) >= r["entropy"]["min_timed_posts"] and ent < r["entropy"]["below"]:
            add("TREND_LOW_TIME_ENTROPY", r["entropy"]["confidence"],
                [f"the publication hours (UTC) of {len(stamped)} posts have a normalised entropy of {ent:.2f} (below {r['entropy']['below']})"])

    # labelled paid promotion
    marks = [m.lower() for m in r["paid"]["markers"]]
    paid = [p for p in posts if p.get("paid") is True or any(m in (p.get("text") or "").lower() for m in marks)]
    metrics["paid_posts"] = len(paid)
    if paid:
        add("TREND_PAID_PROMOTION", r["paid"]["confidence"],
            [f"{len(paid)} of {n} posts are labelled as paid promotion; a disclosed promotion is not a deception, it says the push was paid for"])

    seen, signals = set(), []
    for s in raw:
        sid = signal_id(s["kind"], s["evidence"])
        if sid not in seen and s["evidence"]:
            seen.add(sid)
            signals.append({"id": sid, **s})
    keep = 1.0
    for s in signals:
        keep *= 1.0 - s["confidence"]
    pushed = round(1.0 - keep, 4)
    label = "PUSHED_LIKELY" if pushed >= r["label"]["pushed_at"] else "MIXED" if pushed >= r["label"]["mixed_at"] else "ORGANIC_LIKELY"
    if low_sample and label == "PUSHED_LIKELY":
        label = "MIXED"
    limits = [f"sample of {n} posts from {len(handles)} accounts: " + ("LOW SAMPLE (under %d posts), the label is at most MIXED" % r["low_sample_posts"] if low_sample else "enough posts for a label"),
              "only the posts given were read; a topic can be pushed where nobody looked, and an organic wave can look pushed",
              "a pushed claim may still be true: this is context for the claim, not a verdict about it, and no account is named as guilty"]
    if not stamped:
        limits.append("no post had a readable time: the checks of timing were skipped")
    data = dict(base, label=label, pushed_confidence=pushed,
                sample={"posts": n, "accounts": len(handles), "dated_posts": len(stamped), "low_sample": low_sample},
                metrics=metrics)
    if stamped:
        t0, p0 = stamped[0]
        data["likely_source"] = {"handle": "@" + _handle(p0) if _handle(p0) else None, "platform": p0.get("platform"), "time": t0.isoformat(),
                                 "post_id": p0.get("id"),
                                 "note": "information only: the earliest post in this sample is not necessarily the origin"}
    return {"module": MODULE, "status": "OK", "signals": signals, "leads": [], "limits": limits, "data": data}
