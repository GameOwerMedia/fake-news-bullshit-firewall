"""fnbf_ifcn - a dated snapshot of IFCN Code of Principles signatories, and a lookup by domain.

The snapshot (data/ifcn-signatories.json) carries its retrieval date and source URLs. It keeps only organisation
fields (name, profile slug, website domain, status, approval date, expired): no people. "fnbf.py ifcn refresh" rebuilds
it from the public signatories list; the lookup is offline. A missing or old snapshot gives "unknown", never a guess.
"""
from __future__ import annotations

import datetime as dt
import json
import urllib.parse
from pathlib import Path

PAGE_URL = "https://ifcncodeofprinciples.poynter.org/signatories"
# The public signatories page loads its list from this endpoint (read without login, as the page does).
API_URL = "https://ifcn-cop-prod-server-8q9x7.ondigitalocean.app/api/organization/signatories"
SNAPSHOT = Path(__file__).resolve().parent.parent / "data" / "ifcn-signatories.json"   # a clone or a copied skill
HOME_COPY = "ifcn-signatories.json"                                                      # FNBF_HOME copy (refresh without a clone)


def _home_copy() -> Path:
    import os
    return Path(os.environ.get("FNBF_HOME") or (Path.home() / ".fnbf")) / HOME_COPY


def _packaged() -> Path | None:
    """The copy shipped inside the pip/pipx install (package fnbf_data)."""
    try:
        import importlib.resources as ir
        p = Path(str(ir.files("fnbf_data") / "ifcn-signatories.json"))
        return p if p.is_file() else None
    except (ImportError, ModuleNotFoundError, OSError, TypeError):
        return None


def domain(url_or_host: str) -> str:
    s = (url_or_host or "").strip().lower()
    if not s:
        return ""
    if "//" not in s:
        s = "https://" + s
    host = (urllib.parse.urlsplit(s).hostname or "").lower()
    for pre in ("www.", "m.", "amp."):
        host = host.removeprefix(pre)
    return host


def parse_api(j) -> list[dict]:
    orgs = j.get("organizations") if isinstance(j, dict) else j
    out = []
    for o in orgs or []:
        if not isinstance(o, dict) or not str(o.get("name", "")).strip():
            continue
        owner = o.get("organization_owner") or {}
        site = str(owner.get("website") or "").strip()
        out.append({"name": " ".join(str(o["name"]).split()), "slug": str(o.get("slug", "")).strip(),
                    "domain": domain(site), "status": str(o.get("signatory_status", "")).strip(),
                    "approved": str(o.get("signatory_status_approval_date", ""))[:10], "expired": bool(o.get("expired"))})
    out.sort(key=lambda x: x["name"].lower())
    return out


def build_snapshot(j, retrieved: str | None = None) -> dict:
    sig = parse_api(j)
    return {"source_url": PAGE_URL, "api_url": API_URL, "retrieved": retrieved or dt.date.today().isoformat(),
            "count": len(sig), "fields": ["name", "slug", "domain", "status", "approved", "expired"],
            "note": "Organisations only. Refresh with: fnbf.py ifcn refresh. Status as published by the IFCN on the retrieval date.",
            "signatories": sig}


def load(path=None) -> dict | None:
    cands = [Path(path)] if path else [c for c in (_home_copy(), SNAPSHOT, _packaged()) if c]
    for c in cands:
        try:
            return json.loads(c.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
    return None


def lookup(url_or_host: str, snap=None) -> dict:
    """{'status': 'yes'|'no'|'unknown', 'name', 'as_of'}. 'no' means: not an active signatory in the snapshot."""
    snap = snap if snap is not None else load()
    d = domain(url_or_host)
    if not snap or not d:
        return {"status": "unknown", "name": "", "as_of": (snap or {}).get("retrieved", "")}
    for s in snap.get("signatories", []):
        sd = s.get("domain")
        if sd and (d == sd or d.endswith("." + sd)):
            st = s.get("status", "").lower()
            active = not s.get("expired") and "expired" not in st
            return {"status": "yes" if active else "no", "name": s["name"], "as_of": snap.get("retrieved", ""),
                    "detail": s.get("status", "")}
    return {"status": "no", "name": "", "as_of": snap.get("retrieved", "")}


def refresh(http_get, path=None) -> dict:
    import fnbf_evidence
    j = fnbf_evidence.api_get(API_URL, http_get, max_bytes=20_000_000, timeout=60)
    snap = build_snapshot(j)
    if snap["count"] < 20:
        raise fnbf_evidence.ProviderError(f"only {snap['count']} signatories parsed; the list format may have changed, snapshot kept")
    target = Path(path) if path else (SNAPSHOT if SNAPSHOT.parent.is_dir() else _home_copy())
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(snap, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return snap
