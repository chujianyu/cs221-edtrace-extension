"""Find the version of a lecture's notes that was shown in class, from the lectures repo history.

Rule: the last commit that changed var/traces/<lecture>.json before the class ended on the recording's date.
The professor often pushes right as class starts (3:00-3:03pm) and sometimes touches notes up afterwards, so:
  - commits up to class end count (they were on screen);
  - a commit more than `edit_grace_minutes` after class start is flagged for a person to check;
  - a trace whose embedded source differs from the .py file in the same commit is flagged too
    (the trace is what students saw, so it is still used).
Panopto's StartTime field is not reliable (every recording reports the same clock time, and one lands on the
wrong day), so times come from the recording's date plus the class times in release/course.json.

TODO: replace with B's prepare_lecture.py once it is back on main; keep this rule (cutoff = class end).
"""
import datetime
import json
import subprocess
from zoneinfo import ZoneInfo


class NotesError(Exception):
    pass


def _git(repo: str, *args: str) -> str:
    out = subprocess.run(["git", "-C", repo, *args], capture_output=True, text=True)
    if out.returncode != 0:
        raise NotesError(f"git {' '.join(args)} failed: {out.stderr.strip()}")
    return out.stdout


def _at(date: str, hhmm: str, tz: str) -> datetime.datetime:
    h, m = map(int, hhmm.split(":"))
    return datetime.datetime.combine(datetime.date.fromisoformat(date), datetime.time(h, m), ZoneInfo(tz))


def lecture_day_notes(repo: str, lecture: str, date: str, course: dict, ref: str = "HEAD") -> dict:
    """{"commit", "commit_time", "trace", "warnings": [...]} for one set of notes taught on `date`."""
    tz = course["timezone"]
    start, end = _at(date, course["class_start"], tz), _at(date, course["class_end"], tz)
    path = f"var/traces/{lecture}.json"
    line = _git(repo, "log", "-1", "--format=%H %cI", f"--before={end.isoformat()}", ref, "--", path).strip()
    if not line:
        raise NotesError(f"no version of {path} exists before {end.isoformat()}")
    commit, when = line.split()
    commit_time = datetime.datetime.fromisoformat(when)
    trace = json.loads(_git(repo, "show", f"{commit}:{path}"))
    if f"{lecture}.py" not in trace.get("files", {}):
        raise NotesError(f"{path} at {commit[:7]} doesn't contain {lecture}.py")
    warnings = []
    if commit_time > start + datetime.timedelta(minutes=course.get("edit_grace_minutes", 10)):
        warnings.append(f"{lecture}: notes changed during class ({commit[:7]} at "
                        f"{commit_time.astimezone(ZoneInfo(tz)):%H:%M}); check the version shown in the video")
    try:
        py = _git(repo, "show", f"{commit}:{lecture}.py")
        if py != trace["files"][f"{lecture}.py"]:
            warnings.append(f"{lecture}: trace at {commit[:7]} doesn't match {lecture}.py in that commit "
                            "(edited without recompiling?); using the trace, which is what was shown")
    except NotesError:
        pass
    return {"commit": commit, "commit_time": commit_time.isoformat(), "trace": trace, "warnings": warnings}
