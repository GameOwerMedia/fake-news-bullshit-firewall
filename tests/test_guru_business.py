import fnbf_guru_business as B


def test_sells_the_dream_recruitment_and_affiliate():
    bio = "Founder of AI Cashflow Academy. Build your team, grow your downline and unlock rank advancement."
    res = B.analyze(bio, products=["AI Cashflow course: make money with AI", "Passive income mastermind", "Six figures coaching"],
                    links=[{"label": "Free AI tool list", "url": "https://tools.example.com/list?ref=vex7"}])
    k = {s["kind"]: s for s in res["signals"]}
    assert k["SELLS_THE_DREAM"]["confidence"] == 0.6 and k["MONEY_RECRUITMENT"]["confidence"] == 0.6
    assert "AFFILIATE_FREE_RESOURCE" in k
    assert all(ld["looked_up"] is None for ld in res["leads"])


def test_ordinary_teacher_stays_quiet():
    res = B.analyze("I teach spreadsheet bookkeeping to small shops.", products=["Bookkeeping course", "Excel formulas course"],
                    links=["https://docs.example.org/free-guide"])
    assert res["signals"] == []
