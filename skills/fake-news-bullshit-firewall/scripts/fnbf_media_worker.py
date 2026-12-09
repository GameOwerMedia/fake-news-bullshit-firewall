"""fnbf_media_worker - OCR or speech-to-text in a child process, so a heavy model never runs in the main process.

  python fnbf_media_worker.py ocr <out.json> <frames-dir>          rapidocr on kf_*.jpg
  python fnbf_media_worker.py asr <out.json> <media-file> [model]  faster-whisper, CPU, int8, local model cache only

Writes JSON to <out.json>. Exit 3 when the module is missing. Models are read from the local cache only
(the caller sets HF_HUB_OFFLINE=1); nothing is downloaded silently.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path


def ocr(out: Path, frames_dir: Path) -> int:
    try:
        from rapidocr import RapidOCR
    except ImportError:
        try:
            from rapidocr_onnxruntime import RapidOCR  # older package name
        except ImportError:
            print("rapidocr is not installed", file=sys.stderr)
            return 3
    eng = RapidOCR()
    res = {}
    for p in sorted(frames_dir.glob("kf_*.jpg")):
        r = eng(str(p))
        rows = []
        if isinstance(r, tuple):  # rapidocr_onnxruntime: (result, elapse)
            for box, text, score in (r[0] or []):
                rows.append({"box": [[float(x), float(y)] for x, y in box], "text": text, "score": float(score)})
        else:
            boxes = r.boxes if getattr(r, "boxes", None) is not None else []
            for box, text, score in zip(boxes, r.txts or [], r.scores or []):
                rows.append({"box": [[float(x), float(y)] for x, y in box], "text": text, "score": float(score)})
        res[p.name] = rows
    out.write_text(json.dumps({"engine": "rapidocr", "frames": res}, ensure_ascii=False), encoding="utf-8")
    return 0


def asr(out: Path, media: Path, model: str = "small") -> int:
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        print("faster-whisper is not installed", file=sys.stderr)
        return 3
    m = WhisperModel(model, device="cpu", compute_type="int8", cpu_threads=2, local_files_only=True)
    segments, info = m.transcribe(str(media), vad_filter=True, word_timestamps=True, beam_size=1)
    segs = []
    for s in segments:
        segs.append({"start": round(s.start, 2), "end": round(s.end, 2), "text": s.text.strip(),
                     "no_speech_prob": round(getattr(s, "no_speech_prob", 0.0), 3),
                     "words": [{"start": round(w.start, 2), "end": round(w.end, 2), "word": w.word,
                                "probability": round(w.probability, 3)} for w in (s.words or [])]})
    out.write_text(json.dumps({"engine": "faster-whisper", "model": model, "language": info.language,
                               "language_probability": round(info.language_probability, 3), "segments": segs},
                              ensure_ascii=False), encoding="utf-8")
    return 0


def main(argv=None) -> int:
    a = list(sys.argv[1:] if argv is None else argv)
    if len(a) < 3 or a[0] not in ("ocr", "asr"):
        print(__doc__, file=sys.stderr)
        return 2
    if a[0] == "ocr":
        return ocr(Path(a[1]), Path(a[2]))
    return asr(Path(a[1]), Path(a[2]), a[3] if len(a) > 3 else "small")


if __name__ == "__main__":
    sys.exit(main())
