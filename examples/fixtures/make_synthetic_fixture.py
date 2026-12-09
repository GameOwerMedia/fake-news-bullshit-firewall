#!/usr/bin/env python3
"""Build the FNBF synthetic test fixture with ffmpeg only.

SYNTHETIC TEST FIXTURE / FIKCJA. Everything in the video is invented: no real people, no real footage, no real
politicians, outlets or logos. "Minister Fictus" and "FNN - Fictional News Network" are made up for the test.
Sound is a plain synthetic tone and noise (no voice, no text-to-speech).

Structure (about 34 s, 640x360, 15 fps):
   0-4   text card            SYNTHETIC TEST FIXTURE / FIKCJA
   4-6   freeze / stop frame  the speaker frame frozen, STOP
   6-14  the fictional politician, burned-in subtitle with the FULL sentence
  14-18  protest placeholder (abstract orange card with a label)
  18-22  the SPLICED short version of the sentence: a jump cut at 19.8 s and a 0.3 s audio gap with a level jump
  22-30  war placeholder (abstract dark-red card) with a fictional news picture-in-picture box and a ticker
         repeating the spliced quote
  30-34  end card

Usage: python make_synthetic_fixture.py [--out fnbf-synthetic-fixture.mp4] [--ffmpeg PATH]
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

W, H, FPS, RATE = 640, 360, 15, 16000
LABEL = "SYNTHETIC TEST FIXTURE / FIKCJA"
FULL = ["Minister Fictus: We will not raise taxes next year", "unless the crisis gets much worse."]
SPLICED = "Minister Fictus: We will raise taxes next year."
TICKER = "BREAKING: Minister Fictus: We will raise taxes next year"
FONT_CANDIDATES = (os.environ.get("SystemRoot", "") + "/Fonts/arial.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
                   "/System/Library/Fonts/Supplemental/Arial.ttf", "/Library/Fonts/Arial.ttf")


def font() -> str:
    for f in FONT_CANDIDATES:
        if Path(f).is_file():
            return f.replace(":", "\\:")
    sys.exit("no TrueType font found (tried Arial and DejaVu Sans)")


class Seg:
    def __init__(self, tmp: Path, fontfile: str):
        self.tmp, self.font, self.n, self.files = tmp, fontfile, 0, []

    def text(self, s: str, size: int, x: str, y: str, color: str = "white", border: int = 2) -> str:
        self.n += 1
        name = f"t{self.n:03d}.txt"
        (self.tmp / name).write_text(s, encoding="utf-8")
        return (f"drawtext=fontfile='{self.font}':textfile={name}:fontsize={size}:fontcolor={color}:x={x}:y={y}"
                f":borderw={border}:bordercolor=black")

    def label(self) -> str:
        return self.text(LABEL, 14, "10", "8", "white@0.9", 1)

    def make(self, ffmpeg: str, dur: float, color: str, vf: list[str], audio: str) -> None:
        out = f"seg{len(self.files):02d}.mp4"
        cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-y",
               "-f", "lavfi", "-i", f"color=c={color}:s={W}x{H}:r={FPS}:d={dur}",
               "-f", "lavfi", "-i", audio,
               "-vf", ",".join(vf + [self.label()]), "-t", str(dur),
               "-c:v", "libx264", "-preset", "veryfast", "-crf", "30", "-pix_fmt", "yuv420p", "-g", "30",
               "-c:a", "aac", "-b:a", "32k", "-ac", "1", "-ar", str(RATE), "-shortest", out]
        subprocess.run(cmd, cwd=self.tmp, check=True)
        self.files.append(out)


def speaker(s: Seg, zoom: bool = False) -> list[str]:
    """A placeholder figure made of boxes: no face, no likeness."""
    k = 1.25 if zoom else 1.0
    hw, bw, bh = int(70 * k), int(190 * k), int(110 * k)
    cx, top = W // 2 + (14 if zoom else 0), int(70 - (12 if zoom else 0))
    return [f"drawbox=x={cx - hw // 2}:y={top}:w={hw}:h={hw}:color=0xc9b38f:t=fill",
            f"drawbox=x={cx - bw // 2}:y={top + hw + 6}:w={bw}:h={bh}:color=0x1f2a3d:t=fill",
            s.text("Minister Fictus (fictional)", 16, "(w-text_w)/2", "40", "0xffe08a", 2)]


def subtitle(s: Seg, lines: list[str]) -> list[str]:
    y0 = 262 if len(lines) == 2 else 280
    return [s.text(t, 20, "(w-text_w)/2", str(y0 + 28 * i), "white", 3) for i, t in enumerate(lines)]


def build(out: Path, ffmpeg: str) -> float:
    tone = lambda f, v, d: f"sine=frequency={f}:sample_rate={RATE}:duration={d},volume={v}"  # noqa: E731
    silent = lambda d: f"anullsrc=r={RATE}:cl=mono:d={d}"  # noqa: E731
    noise = lambda c, a, d: f"anoisesrc=color={c}:amplitude={a}:sample_rate={RATE}:duration={d}"  # noqa: E731
    with tempfile.TemporaryDirectory(prefix="fnbf-fixture-") as td:
        tmp = Path(td)
        s = Seg(tmp, font())
        s.make(ffmpeg, 4, "0x101a33", [s.text(LABEL, 34, "(w-text_w)/2", "120", "white", 3),
                                     s.text("FNBF test video: fictional people, outlets and events", 18, "(w-text_w)/2", "180", "0xdddddd", 1),
                                     s.text("Nothing in this video is real.", 18, "(w-text_w)/2", "212", "0xdddddd", 1)], silent(4))
        s.make(ffmpeg, 2, "0x2b3a55", speaker(s) + [s.text("STOP", 72, "(w-text_w)/2", "150", "0xff3030", 4),
                                                   s.text("FREEZE FRAME", 20, "(w-text_w)/2", "236", "white", 2)], silent(2))
        s.make(ffmpeg, 8, "0x2b3a55", speaker(s) + subtitle(s, FULL), tone(220, 0.12, 8))
        s.make(ffmpeg, 4, "0xd9822b", [f"drawbox=x={60 + 90 * i}:y=230:w=60:h=70:color=0x7a3d0a:t=fill" for i in range(6)]
               + [s.text("PROTEST (placeholder)", 34, "(w-text_w)/2", "110", "white", 3),
                  s.text("abstract scene, no real event", 18, "(w-text_w)/2", "160", "white", 1)], noise("pink", 0.06, 4))
        # the splice: same speaker frame, shorter sentence; a jump cut (zoom) and an audio gap with a level jump
        s.make(ffmpeg, 1.8, "0x2b3a55", speaker(s) + subtitle(s, [SPLICED]),
               f"{tone(220, 0.12, 1.5)},apad=whole_dur=1.8")
        s.make(ffmpeg, 2.2, "0x33445f", speaker(s, zoom=True) + subtitle(s, [SPLICED]), tone(247, 0.35, 2.2))
        pip = ["drawbox=x=360:y=40:w=240:h=135:color=0x2b3a55:t=fill",
               "drawbox=x=462:y=86:w=36:h=36:color=0xc9b38f:t=fill", "drawbox=x=432:y=126:w=96:h=44:color=0x1f2a3d:t=fill",
               "drawbox=x=360:y=40:w=240:h=135:color=white:t=4",
               s.text("FNN LIVE", 14, "372", "50", "white", 1),
               s.text("Fictional News Network", 12, "372", "68", "0xdddddd", 1)]
        ticker = ["drawbox=x=0:y=318:w=640:h=42:color=0x101010:t=fill", "drawbox=x=0:y=318:w=64:h=42:color=0xc01010:t=fill",
                  s.text("FNN", 18, "14", "330", "white", 1), s.text(TICKER, 17, "76", "330", "0xffd400", 1)]
        s.make(ffmpeg, 8, "0x5a1010", [s.text("WAR (placeholder)", 34, "40", "200", "white", 3),
                                     s.text("abstract scene, no real event", 18, "40", "246", "white", 1)] + pip + ticker,
               f"{noise('brown', 0.08, 8)}")
        s.make(ffmpeg, 4, "0x101a33", [s.text("END - " + LABEL, 28, "(w-text_w)/2", "130", "white", 3),
                                     s.text("Made with ffmpeg by examples/fixtures/make_synthetic_fixture.py", 15, "(w-text_w)/2", "184", "0xdddddd", 1),
                                     s.text("Minister Fictus and FNN are fictional.", 15, "(w-text_w)/2", "210", "0xdddddd", 1)], silent(4))
        (tmp / "list.txt").write_text("".join(f"file '{f}'\n" for f in s.files), encoding="utf-8")
        out.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run([ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-y", "-f", "concat", "-safe", "0",
                        "-i", "list.txt", "-c:v", "copy", "-c:a", "aac", "-b:a", "32k", "-movflags", "+faststart",
                        "-metadata", f"title={LABEL}", "-metadata", "comment=Synthetic FNBF test fixture; all content is fictional.",
                        str(out.resolve())], cwd=tmp, check=True)
    return 34.0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", default=str(Path(__file__).with_name("fnbf-synthetic-fixture.mp4")))
    ap.add_argument("--ffmpeg", default=os.environ.get("FNBF_FFMPEG") or shutil.which("ffmpeg") or "")
    a = ap.parse_args(argv)
    if not a.ffmpeg:
        print("ffmpeg not found (PATH or FNBF_FFMPEG); nothing was built", file=sys.stderr)
        return 3
    build(Path(a.out), a.ffmpeg)
    print(f"{a.out} ({Path(a.out).stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
