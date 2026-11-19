"""Match Panopto recordings to the lecture notes taught that day, using the lectures repo README.

The README lists lectures as "### Lecture 8 (Thu Oct 15): RL II" followed by links ending in "?trace=<notes>".
Panopto names recordings "CS221 on 10/15/2026 (Thu)". Joining the two on the date gives the notes for each
recording, in README order (one recording can cover several sets of notes).

    python recording_ingest_pipeline/match_recordings.py --readme path/to/README.md "CS221 on 10/15/2026 (Thu)"
"""
import argparse
import datetime
import re

HEADING = re.compile(r"^###\s+Lecture\s+(\d+)\s+\((\w+)\s+(\w+)\s+(\d+)\):\s*(.*)$")
TRACE_LINK = re.compile(r"\?trace=([A-Za-z0-9_]+)")
TITLE = re.compile(r"CS221\s+(\w+)\s+(\d{4})")
RECORDING_NAME = re.compile(r"(\d{1,2})/(\d{1,2})/(\d{4})")


class NoMatch(Exception):
    pass


def parse_readme(text: str) -> dict:
    """{"term": "Autumn 2026", "lectures": {date: {"number", "title", "notes": [...]}}}."""
    title = TITLE.search(text)
    if not title:
        raise NoMatch("README has no 'CS221 <Term> <Year>' title, so dates can't be resolved")
    term, year = f"{title.group(1)} {title.group(2)}", int(title.group(2))
    lectures, current = {}, None
    for line in text.splitlines():
        m = HEADING.match(line.strip())
        if m:
            date = datetime.datetime.strptime(f"{m.group(3)[:3]} {m.group(4)} {year}", "%b %d %Y").date()
            current = lectures.setdefault(date, {"number": int(m.group(1)), "title": m.group(5).strip(), "notes": []})
            continue
        if line.startswith("#"):
            current = None
        elif current is not None:
            for notes in TRACE_LINK.findall(line):
                if notes not in current["notes"]:
                    current["notes"].append(notes)
    if not lectures:
        raise NoMatch("README lists no '### Lecture N (Day Mon D): ...' headings; has its format changed?")
    return {"term": term, "lectures": lectures}


def recording_date(name: str) -> datetime.date:
    m = RECORDING_NAME.search(name or "")
    if not m:
        raise NoMatch(f"can't read a date from the recording name {name!r}")
    return datetime.date(int(m.group(3)), int(m.group(1)), int(m.group(2)))


def match(name: str, readme: dict) -> dict:
    """{"date", "term", "number", "title", "notes": [...]} for one recording, or raise NoMatch."""
    date = recording_date(name)
    lecture = readme["lectures"].get(date)
    if lecture is None:
        raise NoMatch(f"no lecture on {date} in the README (guest lecture, review session, or a moved date?)")
    if not lecture["notes"]:
        raise NoMatch(f"README lecture on {date} lists no notes")
    return {"date": date.isoformat(), "term": readme["term"], **lecture}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--readme", required=True)
    ap.add_argument("names", nargs="+", help='recording names, e.g. "CS221 on 10/15/2026 (Thu)"')
    args = ap.parse_args()
    parsed = parse_readme(open(args.readme, encoding="utf-8").read())
    for n in args.names:
        try:
            m = match(n, parsed)
            print(f"{n} -> Lecture {m['number']} ({m['title']}): {', '.join(m['notes'])}")
        except NoMatch as e:
            print(f"{n} -> NO MATCH: {e}")
