import fnbf_guru_testimonials as T
from make_shots import draw

ITEMS = [
    {"id": "T1", "name": "Jamie R.", "text": "I was skeptical at first, but this course changed my life. I quit my 9-to-5 within 30 days!", "date": "2026-11-02", "site": "course.example.com", "funnel": "ai-cashflow"},
    {"id": "T2", "name": "Alex P.", "text": "Life-changing. Best investment I've ever made. Highly recommend.", "date": "2026-11-03", "site": "course.example.com", "funnel": "ai-cashflow"},
    {"id": "T3", "name": "Sam K.", "text": "Game changer, worth every penny.", "date": "2026-11-03", "site": "course.example.com", "funnel": "ai-cashflow"},
    {"id": "T4", "name": "Morgan L.", "text": "I was skeptical at first, but this course changed my life. I quit my 9-to-5 within 30 days!", "date": "2026-11-04", "site": "other.example.net", "funnel": "crypto-coach"},
    {"id": "T5", "name": "Jamie R.", "text": "A solid program that helped me plan my week.", "date": "2026-11-04", "site": "other.example.net", "funnel": "crypto-coach"},
]


def kinds(res):
    return {s["kind"] for s in res["signals"]}


def test_fake_looking_set_hits_every_check():
    res = T.analyze(ITEMS)
    assert {"TESTIMONIAL_DUPLICATE", "TESTIMONIAL_TEMPLATE", "TESTIMONIAL_BURST", "TESTIMONIAL_UNVERIFIABLE", "TESTIMONIAL_SAME_STUDENT"} <= kinds(res)
    assert len(res["duplicate_groups"]) == 1 and res["duplicate_groups"][0] == ["T1", "T4"]
    assert all(s["evidence"] and 0 <= s["confidence"] <= 1 for s in res["signals"])


def test_honest_reviews_stay_quiet():
    honest = [{"id": f"H{i}", "name": f"Fictional Person {i}", "link": f"https://profiles.example.com/p{i}",
               "text": t, "date": d, "site": "course.example.com"}
              for i, (t, d) in enumerate([("The spreadsheet module was useful; the video quality in week two was poor.", "2026-03-01"),
                                          ("Good intro to bookkeeping, but slow. Refund was processed when I asked.", "2026-06-12"),
                                          ("Clear examples. I still had to read the docs for formulas.", "2026-09-30")])]
    assert T.analyze(honest)["signals"] == []


def test_photo_reuse_and_ai_metadata(tmp_path):
    draw(tmp_path / "a.png", ["1234"])
    draw(tmp_path / "b.png", ["1234"], software="Stable Diffusion")
    items = [{"id": "T1", "name": "Jamie R.", "text": "Nice.", "photo": "a.png"}, {"id": "T2", "name": "Chris D.", "text": "Great.", "photo": "b.png"}]
    res = T.analyze(items, base_dir=str(tmp_path))
    assert "TESTIMONIAL_PHOTO_REUSE" in kinds(res)
    ai = [s for s in res["signals"] if s["kind"] == "AI_HEADSHOT"]
    assert ai and ai[0]["modality"] == "media"
    assert all("never use it to identify" in p for p in res["reverse_image_plan"])
