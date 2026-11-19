"""Read Panopto's caption download (SubRip "SRT" text) into the transcript format the aligner uses.

Panopto serves captions at {host}/Panopto/Pages/Transcription/GenerateSRT.ashx?id=<session>&language=0
(signed-in browser only). Each block is a number, "HH:MM:SS,mmm --> HH:MM:SS,mmm", and one or more lines of text.
The aligner's transcript.txt format is: the caption text, then a line with its start time (M:SS or H:MM:SS),
with times rounded to the nearest second, as Panopto's own viewer shows them.

    python recording_ingest_pipeline/panopto_captions.py captions.srt transcript.txt
"""
import re
import sys

TIMING = re.compile(r"(\d+):(\d{2}):(\d{2})[,.](\d{1,3})\s*-->\s*(\d+):(\d{2}):(\d{2})[,.](\d{1,3})")
AUTO_NOTE = re.compile(r"^\[Auto-generated transcript[^\]]*\]\s*", re.I)


def _secs(h, m, s, ms):
    return int(h) * 3600 + int(m) * 60 + int(s) + int(ms.ljust(3, "0")) / 1000


def parse_srt(text: str) -> list[dict]:
    """[{"start": seconds, "end": seconds, "text": str}], in order; empty captions dropped."""
    segments = []
    for block in re.split(r"\r?\n\s*\r?\n", text.replace("﻿", "").strip()):
        lines = [l.strip() for l in block.splitlines() if l.strip()]
        for i, line in enumerate(lines):
            m = TIMING.search(line)
            if m:
                words = AUTO_NOTE.sub("", " ".join(lines[i + 1:])).strip()
                if words:
                    segments.append({"start": _secs(*m.groups()[:4]), "end": _secs(*m.groups()[4:]), "text": words})
                break
    return segments


def fmt(t: float) -> str:
    t = int(t + 0.5)
    h, m, s = t // 3600, (t % 3600) // 60, t % 60
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def to_transcript(segments: list[dict]) -> str:
    """The aligner's transcript.txt text (load with align.load_transcript)."""
    return "".join(f"{s['text']}\n{fmt(s['start'])}\n" for s in segments)


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit("usage: panopto_captions.py captions.srt transcript.txt")
    segs = parse_srt(open(sys.argv[1], encoding="utf-8").read())
    open(sys.argv[2], "w", encoding="utf-8").write(to_transcript(segs))
    print(f"{len(segs)} captions -> {sys.argv[2]}")
