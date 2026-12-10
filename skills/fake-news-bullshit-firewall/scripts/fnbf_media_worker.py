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


class _Warnings:
    """rapidocr does not raise when its engine fails: it logs a warning or error and returns an empty result. Collect those
    records so an empty frame caused by an engine problem is reported as a failure, not as 'no text on this frame'."""

    def __init__(self):
        import logging
        self.records: list = []
        outer = self

        class H(logging.Handler):
            def emit(self, record):
                if record.levelno >= logging.WARNING:
                    outer.records.append(f"{record.levelname}: {record.getMessage()[:200]}")
        self.handler = H(level=logging.WARNING)
        logging.getLogger().addHandler(self.handler)


def ocr(out: Path, frames_dir: Path) -> int:
    import time
    try:
        from rapidocr import RapidOCR
    except ImportError:
        try:
            from rapidocr_onnxruntime import RapidOCR  # older package name
        except ImportError:
            print("rapidocr is not installed", file=sys.stderr)
            return 3
    logged = _Warnings()
    t0 = time.time()
    eng = RapidOCR()
    startup = len(logged.records)
    res, failed, secs = {}, {}, {}
    for p in sorted(frames_dir.glob("kf_*.jpg")):
        mark, t1 = len(logged.records), time.time()
        try:
            r = eng(str(p))
            rows = []
            if isinstance(r, tuple):  # rapidocr_onnxruntime: (result, elapse)
                for box, text, score in (r[0] or []):
                    rows.append({"box": [[float(x), float(y)] for x, y in box], "text": text, "score": float(score)})
            else:
                boxes = r.boxes if getattr(r, "boxes", None) is not None else []
                for box, text, score in zip(boxes, r.txts or [], r.scores or []):
                    rows.append({"box": [[float(x), float(y)] for x, y in box], "text": text, "score": float(score)})
        except Exception as exc:  # noqa: BLE001 - one bad frame must not hide the others; it is reported below
            failed[p.name] = f"{type(exc).__name__}: {str(exc)[:160]}"
            continue
        secs[p.name] = round(time.time() - t1, 1)
        if not rows and len(logged.records) > mark:
            failed[p.name] = "engine warning and no text: " + logged.records[mark][:160]   # empty because of an engine problem
        res[p.name] = rows
    if startup and not any(res.values()):
        msg = "engine warning at startup and no text: " + logged.records[0][:160]
        for name in res:
            failed.setdefault(name, msg)
        if not failed:
            failed["startup"] = msg
    out.write_text(json.dumps({"engine": "rapidocr", "frames": res, "failed": failed, "warnings": logged.records[:20],
                               "seconds": round(time.time() - t0, 1), "frame_seconds": secs}, ensure_ascii=False), encoding="utf-8")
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
