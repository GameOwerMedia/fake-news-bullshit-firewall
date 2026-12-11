import fnbf_guru_shot as SH
from make_shots import draw

CONSISTENT = ["ACCOUNT: 4471-22", "2026-11-30", "START: $10,000.00", "PROFIT: $2,500.00", "BALANCE: $12,500.00", "+25%"]
MISMATCH = ["ACCOUNT: 4471-22", "2026-11-30", "START: $10,000.00", "PROFIT: $8,500.00", "BALANCE: $12,500.00", "+25%"]


def fake_ocr(lines):
    return lambda path: {"status": "OK", "backend": "test", "text": "\n".join(lines), "words": []}


def kinds(res):
    return {s["kind"] for s in res["signals"]}


def test_consistent_screenshot_has_no_hard_fact(tmp_path):
    p = draw(tmp_path / "ok.png", CONSISTENT)
    res = SH.analyze(str(p), ocr_backend=fake_ocr(CONSISTENT), use_exiftool=False)
    assert res["status"] == "OK" and res["format"] == "png"
    assert all(c["status"] == "OK" for c in res["checks"]), res["checks"]
    assert kinds(res) == set()
    assert len(res["dhash"]) == 16 and res["money"]["confidence"] < 0.85


def test_arithmetic_mismatch_is_a_hard_fact(tmp_path):
    p = draw(tmp_path / "bad.png", MISMATCH)
    res = SH.analyze(str(p), ocr_backend=fake_ocr(MISMATCH), use_exiftool=False)
    fails = [c["check"] for c in res["checks"] if c["status"] == "FAIL"]
    assert fails == ["start + profit = balance", "profit / start = stated percent"]
    sig = [s for s in res["signals"] if s["kind"] == "SHOT_ARITHMETIC_MISMATCH"]
    assert sig and sig[0]["confidence"] == 0.85 and sig[0]["evidence"]
    assert res["money"]["hard_facts"] == ["ARITHMETIC_MISMATCH"] and res["money"]["confidence"] >= 0.85


def test_demo_banner_missing_id_and_date_and_rows(tmp_path):
    lines = ["DEMO ACCOUNT", "DAY 1: $1,200.00", "DAY 2: $900.00", "TOTAL: $2,500.00"]
    p = draw(tmp_path / "demo.png", lines)
    res = SH.analyze(str(p), ocr_text="\n".join(lines), use_exiftool=False)
    assert {"SHOT_DEMO_ACCOUNT", "SHOT_NO_ACCOUNT_ID", "SHOT_NO_DATE", "SHOT_ARITHMETIC_MISMATCH"} <= kinds(res)


def test_editor_metadata_and_reuse(tmp_path):
    a = draw(tmp_path / "a.png", CONSISTENT, software="Adobe Photoshop 27.0")
    b = draw(tmp_path / "b.png", CONSISTENT)
    res = SH.analyze(str(a), ocr_text="\n".join(CONSISTENT), compare=[str(b)], use_exiftool=False)
    assert "SHOT_EDITOR_METADATA" in kinds(res) and "SHOT_REUSED" in kinds(res)
    assert res["comparisons"][0]["dhash_distance"] == 0 and res["money"]["hard_facts"] == ["REUSED_SCREENSHOT"]


def test_no_ocr_tool_is_a_note_not_a_guess(tmp_path):
    p = draw(tmp_path / "x.png", CONSISTENT)
    res = SH.analyze(str(p), use_exiftool=False)
    assert res["ocr"]["status"] == "SKIPPED" and res["checks"] == [] and res["signals"] == []
    assert any("OCR text" in x for x in res["limits"])


def test_reverse_image_plan_is_manual_and_missing_file(tmp_path):
    p = draw(tmp_path / "x.png", CONSISTENT)
    res = SH.analyze(str(p), ocr_text="", use_exiftool=False)
    assert all("upload the file yourself" in s or "in compare" in s for s in res["reverse_image_plan"])
    assert SH.analyze(str(tmp_path / "nope.png"))["status"] == "NO_FILE"


def test_to_cents():
    assert SH.to_cents("12,500.00") == 1250000 and SH.to_cents("12 500,00") == 1250000
    assert SH.to_cents("12,500") == 1250000
    assert SH.to_cents("abc") is None


def test_the_host_supplies_ocr_and_exiftool_through_ctx(tmp_path):
    p = draw(tmp_path / "ctx.png", MISMATCH)
    calls = []

    def host_ocr(path):
        calls.append(("ocr", path))
        return {"status": "OK", "backend": "host-ocr", "text": "\n".join(MISMATCH), "words": []}

    def host_exif(path):
        calls.append(("exif", path))
        return {"status": "OK", "Software": "Adobe Photoshop 27.0", "SourceFile": "x"}
    res = SH.analyze(str(p), ctx={"ocr": host_ocr, "exiftool": host_exif})
    assert {c[0] for c in calls} == {"ocr", "exif"}
    assert "SHOT_ARITHMETIC_MISMATCH" in kinds(res) and "SHOT_EDITOR_METADATA" in kinds(res)
    assert res["ocr"]["backend"] == "host-ocr"


def test_a_failing_host_tool_is_a_note_not_a_crash(tmp_path):
    p = draw(tmp_path / "boom.png", CONSISTENT)

    def boom(path):
        raise RuntimeError("tool crashed")
    res = SH.analyze(str(p), ctx={"ocr": boom, "exiftool": boom})
    assert res["status"] == "OK" and res["ocr"]["status"] == "FAILED" and res["checks"] == []
    assert any("OCR failed" in x for x in res["limits"])
