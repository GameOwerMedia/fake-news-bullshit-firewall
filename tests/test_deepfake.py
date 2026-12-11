"""Deepfake module (VBF) skeleton: registered, honest, never a verdict."""
import re
from pathlib import Path

import fnbf_deepfake as V

HERE = Path(V.__file__).resolve().parent


def test_the_skeleton_is_skipped_and_names_the_release():
    res = V.run({"file": "clip.mp4"}, {"release": "9.9.9"})
    assert res["module"] == "deepfake" and res["status"] == "SKIPPED" and res["signals"] == []
    assert res["data"]["reason"] == "not implemented in 9.9.9" and res["data"]["implemented"] is False
    assert any("not implemented in 9.9.9" in x for x in res["limits"]) and "pixel and frame detectors" in res["data"]["planned"]
    assert V.run(None)["status"] == "SKIPPED" and V.run(None)["data"]["reason"] == "not implemented in this release"


def test_existing_provenance_is_reported_but_never_scored_again():
    prov = {"file": "clip.mp4", "kind": "video", "exif_status": "OK", "c2pa": {"c2pa": "manifest found"}, "notes": ["n1"],
            "ai_signals": [{"signal": "C2PA manifest declares AI-generated content", "confidence": 0.9}]}
    res = V.run({"provenance": prov})
    assert res["status"] == "SKIPPED" and res["signals"] == []
    p = res["data"]["provenance"][0]
    assert p["c2pa"] == "manifest found" and p["provenance_signals_already_scored"] == ["C2PA manifest declares AI-generated content"]
    many = V.run({"provenance": [prov, prov, None, "junk"]})
    assert len(many["data"]["provenance"]) == 2


def test_it_never_calls_a_file_real_or_fake():
    text = " ".join(V.run({"provenance": {"file": "x.png"}})["limits"])
    assert "no file is declared real or synthetic" in text and "proves nothing" in text
    src = (HERE / "fnbf_deepfake.py").read_text(encoding="utf-8")
    assert not re.search(r"^\s*(import|from)\s+(smbf|fnbf|gbf|aibf)\w*", src, re.M)
    for rx in (r"urlopen", r"socket", r"subprocess", r"os\.system", r"requests\."):
        assert not re.search(rx, src), rx


def test_the_result_has_the_family_module_format():
    res = V.run({})
    assert set(res) == {"module", "status", "signals", "leads", "limits", "data"} and res["leads"] == []
