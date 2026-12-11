"""fnbf_deepfake - the deepfake module (VBF), SKELETON: registered, honest about what it does not do yet. Standard library only.

Shared source of the Bullshit Firewall family, copied with a repo prefix on the file name into the Social Media Bullshit
Firewall (smbf_deepfake.py) and the Fake News Bullshit Firewall (fnbf_deepfake.py). It imports nothing from smbf_*, fnbf_* or gbf_*.

    run(inputs, ctx=None) -> {"module": "deepfake", "status": "SKIPPED", "signals": [], "leads": [], "limits": [...], "data": {...}}

What it does now: it reports the provenance evidence that the host repository already read from the file (a C2PA manifest, the
tags of the container: inputs["provenance"], in the shape the host's media step returns) and says plainly, with the release
named in ctx["release"], that the detectors for pixels and for audio are not implemented. It never decides that a file is or is
not a deepfake, and a missing manifest proves nothing. It adds no signals of its own: the provenance signals are already
scored by the host as AI media signals, and counting them again here would count the same evidence twice.

Planned and NOT built (later, in this shared source): pixel and frame detectors, audio detectors, lip-sync and voice-clone
checks. Each will return evidence with a confidence, never a verdict, and will say what it did not check.
"""
from __future__ import annotations

MODULE = "deepfake"
SOURCE_VERSION = "1"
PLANNED = ("pixel and frame detectors", "audio detectors", "lip-sync and voice-clone checks")


def _provenance(raw) -> dict | None:
    if not isinstance(raw, dict):
        return None
    out = {}
    for k in ("file", "kind", "exif_status", "notes"):
        if raw.get(k) is not None:
            out[k] = raw[k]
    c2 = raw.get("c2pa")
    if isinstance(c2, dict):
        c2 = c2.get("c2pa", c2)
    if c2 is not None:
        out["c2pa"] = c2
    aig = [s.get("signal") for s in raw.get("ai_signals") or [] if isinstance(s, dict) and s.get("signal")]
    if aig:
        out["provenance_signals_already_scored"] = aig
    return out or None


def run(inputs: dict | None, ctx: dict | None = None) -> dict:
    inputs = inputs if isinstance(inputs, dict) else {}
    ctx = ctx or {}
    release = str(ctx.get("release") or "this release")
    prov = [_provenance(x) for x in (inputs.get("provenance") if isinstance(inputs.get("provenance"), list) else [inputs.get("provenance")])]
    prov = [x for x in prov if x]
    limits = [f"pixel and audio deepfake detectors: not implemented in {release}",
              "a missing C2PA manifest or container tag proves nothing; a present one can be stripped or faked",
              "no file is declared real or synthetic by this module"]
    data = {"source_version": SOURCE_VERSION, "implemented": False, "planned": list(PLANNED),
            "reason": f"not implemented in {release}", "provenance": prov}
    return {"module": MODULE, "status": "SKIPPED", "signals": [], "leads": [], "limits": limits, "data": data}
