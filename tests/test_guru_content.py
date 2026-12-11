import fnbf_guru_content as C

FREE = {"url": "https://docs.example.org/prompting-guide", "title": "Free prompting guide (fictional)", "accessed": "2026-12-10",
        "text": "# Writing clear prompts\nA good prompt states the task, gives the context, shows an example of the output and says what to avoid. "
                "Short prompts with one clear task work better than long prompts with many tasks.\n# Asking for a format\n"}


def test_recycled_transcript_is_found_with_both_locations(tmp_path):
    t = tmp_path / "lesson.txt"
    t.write_text("Welcome back.\n\nIn this premium lesson: a good prompt states the task, gives the context, shows an example of the output "
                 "and says what to avoid. Short prompts with one clear task work better than long prompts with many tasks.\n", encoding="utf-8")
    items = C.items_from_file(str(t), "transcript")
    res = C.compare(items, [FREE])
    top = res["matches"][0]
    assert top["item"] == "lesson.txt:3" and top["source_url"] == FREE["url"] and top["containment"] >= 0.7
    assert "states the task" in top["excerpt"]
    sig = [s for s in res["signals"] if s["kind"] == "RECYCLED_CONTENT"]
    assert sig and sig[0]["confidence"] == 0.8 and "lesson.txt:3" in sig[0]["evidence"][0]
    assert "not proof" in sig[0]["note"]


def test_original_material_is_not_flagged(tmp_path):
    t = tmp_path / "own.txt"
    t.write_text("We build a tiny invoice tracker in a spreadsheet, step by step, with our own sample data and quirks.\n", encoding="utf-8")
    res = C.compare(C.items_from_file(str(t), "transcript"), [FREE])
    assert res["signals"] == [] and res["matches"] == []


def test_lesson_title_matches_a_free_heading(tmp_path):
    c = tmp_path / "curriculum.txt"
    c.write_text("1. Writing clear prompts\n2. Our secret money machine\n", encoding="utf-8")
    res = C.compare(C.items_from_file(str(c), "curriculum"), [FREE])
    tm = [s for s in res["signals"] if s["kind"] == "TITLE_MATCH"]
    assert len(tm) == 1 and "curriculum.txt:1" in tm[0]["evidence"][0] and tm[0]["confidence"] == 0.2


def test_no_sources_is_a_limit():
    assert any("no free sources" in x for x in C.compare([{"id": "a", "location": "a", "text": "x y z"}], [])["limits"])
