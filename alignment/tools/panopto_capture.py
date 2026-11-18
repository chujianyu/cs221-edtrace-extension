"""Validate PR #2 viewer captures without inventing SRT end times or shifting starts."""
import re
from urllib.parse import urlsplit, parse_qs

UUID = re.compile(r'[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}', re.I)


def validate(capture, session=None, host=None):
    if not isinstance(capture, dict) or capture.get('schema') != 'cs221.panopto-captions.v1':
        raise ValueError('Expected a cs221.panopto-captions.v1 capture')
    sid = capture.get('session_id', '')
    if not isinstance(sid, str) or not UUID.fullmatch(sid) or (session and sid != session):
        raise ValueError('Capture recording identity does not match')
    if not isinstance(capture.get('recording_url'), str):
        raise ValueError('Capture URL must be text')
    url = urlsplit(capture['recording_url'])
    if (url.scheme != 'https' or not re.fullmatch(r'.+\.hosted\.panopto\.(com|eu)', url.hostname or '', re.I)
            or url.username or url.password or url.path.lower() != '/panopto/pages/viewer.aspx'
            or parse_qs(url.query).get('id') != [sid] or (host and f'https://{url.netloc}' != host)):
        raise ValueError('Invalid Panopto capture URL')
    if capture.get('method') != 'logged_in_viewer_dom':
        raise ValueError('Unsupported capture method')
    scan = capture.get('completeness', {})
    if not isinstance(scan, dict) or scan.get('stable') is not True or type(scan.get('passes')) is not int or scan['passes'] < 2:
        raise ValueError('Capture did not complete two stable passes')
    rows = capture.get('captions')
    if not isinstance(rows, list) or not rows or type(capture.get('caption_count')) is not int or capture['caption_count'] != len(rows):
        raise ValueError('Capture caption count does not match')
    previous, seen = -1, set()
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get('id'), str) or not row['id'] or row['id'] in seen:
            raise ValueError('Caption IDs must be unique')
        seen.add(row['id'])
        stamp = row.get('time', '')
        if not isinstance(stamp, str) or not re.fullmatch(r'(?:\d+:)?\d{1,2}:[0-5]\d', stamp):
            raise ValueError('Invalid caption timestamp')
        parts = [int(p) for p in stamp.split(':')]
        seconds = 0
        for part in parts:
            seconds = seconds * 60 + part
        if (len(parts) == 3 and parts[1] > 59) or type(row.get('seconds')) is not int or seconds != row['seconds'] or seconds < previous:
            raise ValueError('Caption timestamps are inconsistent or decreasing')
        previous = seconds
        text = row.get('text')
        if not isinstance(text, str) or not text.strip() or '\n' in text or '\r' in text:
            raise ValueError('Invalid normalized caption text')
    if capture.get('transcript') != ''.join(f"{r['text']}\n{r['time']}\n" for r in rows):
        raise ValueError('Transcript does not match caption rows')
    return [{'start': r['seconds'], 'text': r['text']} for r in rows]


def recording(capture):
    validate(capture)
    title = capture.get('title')
    if not isinstance(title, str) or not title.strip():
        raise ValueError('Capture has no recording title for lecture-date matching')
    return {'recording_title': title, 'recording_session_id': capture['session_id'],
            'recording_url': capture['recording_url'], 'captions_capture': capture,
            'captions_origin': 'PR #2 logged-in viewer DOM capture; original displayed video times'}
