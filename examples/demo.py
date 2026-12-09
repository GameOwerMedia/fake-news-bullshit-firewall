#!/usr/bin/env python3
"""Regenerate examples/sample-report.md from examples/sample-report.json (deterministic, offline).

  python examples/demo.py          write the markdown
  python examples/demo.py --check  fail if the committed markdown is out of date

The sample data is fictional: invented people, invented organisations, reserved example domains.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "skills" / "fake-news-bullshit-firewall" / "scripts"))

import json  # noqa: E402

import fnbf_render  # noqa: E402
import fnbf_schema  # noqa: E402


def build() -> str:
    rep = json.loads((ROOT / "examples" / "sample-report.json").read_text(encoding="utf-8"))
    errs = fnbf_schema.validate(rep)
    if errs:
        raise SystemExit("sample report invalid: " + "; ".join(errs))
    return fnbf_render.render_markdown(rep, "en")


if __name__ == "__main__":
    target = ROOT / "examples" / "sample-report.md"
    md = build()
    if "--check" in sys.argv:
        current = target.read_text(encoding="utf-8") if target.exists() else ""
        if current.replace("\r\n", "\n") != md:
            raise SystemExit("examples/sample-report.md is out of date: run python examples/demo.py")
        print("sample report up to date")
    else:
        target.write_text(md, encoding="utf-8", newline="\n")
        print(target)
