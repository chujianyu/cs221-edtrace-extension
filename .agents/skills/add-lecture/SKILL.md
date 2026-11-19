---
name: add-lecture
description: Add a new CS221 lecture recording to the release pipeline when the extension's maintainer button can't, or when the pipeline stopped on a recording (no matching notes, missing captions, uncertain notes version). Fetches Panopto captions through a browser signed in to Panopto and writes the same inbox file the button produces.
---

# Add a lecture recording (backup for the maintainer button)

Normally the maintainer button in the extension's settings does this. Use this procedure when the button fails (for example Panopto changed its pages), or when `process-recordings` opened an issue saying a recording needs attention. It works for any agent with a browser and a shell, or for a person following it by hand.

Background: `docs/panopto-mapping.md` (output format), `recording_ingest_pipeline/process_recordings.py` (pipeline steps), `release/course.json` (Panopto host, course folder, class times).

## 1. Get the recording's captions

You need a browser that is **signed in to Panopto** (`https://stanford-pilot.hosted.panopto.com`).
- Never type, store or ask for the user's password or Duo codes. If the browser isn't signed in, ask the user to sign in themselves.
- Only read pages; don't change anything in Panopto.

1. **Find the recording.**
   - Open the course folder: `{panopto_host}/Panopto/Pages/Sessions/List.aspx#folderID="{panopto_folder}"` (both values are in `release/course.json`).
   - Recordings are named like `CS221 on 11/17/2026 (Tue)`.
   - The session id is the `id=` part of the recording's viewer URL.
   - To list all of them at once, run this in a Panopto tab (it uses the tab's sign-in):
   ```js
   const body = {queryParameters: {query: null, sortColumn: 1, sortAscending: true, maxResults: 200, page: 0, startDate: null, endDate: null,
     folderID: "<panopto_folder>", bookmarked: false, getFolderData: true, isSharedWithMe: false, isSubscriptionsPage: false,
     includeArchived: true, includeArchivedStateCount: true, sessionListOnlyArchived: false, includePlaylists: true}};
   const j = await (await fetch("/Panopto/Services/Data.svc/GetSessions", {method: "POST", credentials: "include",
     headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)})).json();
   j.d.Results.map(s => [s.SessionName, s.DeliveryID])
   ```
   Recordings already processed are listed in `release/recordings.json`. Skip those.
2. **Download the captions.**
   - In the same signed-in tab, fetch `/Panopto/Pages/Transcription/GenerateSRT.ashx?id=<session id>&language=0`.
   - Use `language=0`. `language=1` returns an empty file.
   - The result is SRT text: numbered blocks with `HH:MM:SS,mmm --> ...` lines.
   - An empty result means you're not signed in, or captions aren't ready yet (new recordings take a few hours).
3. **If Panopto changed and these URLs stop working:**
   - Use whatever the viewer offers. The captions panel lists caption text with times, and a creator account may have a download option.
   - Build either SRT text or a `transcript.txt` (each caption's text on one line, followed by a line with its start time, `M:SS` or `H:MM:SS`, rounded to the nearest second).
   - Note what changed in the PR, so the button can be fixed.

## 2. Write the inbox file

Create `release/inbox/inbox-<YYYY-MM-DD-HH-MM-SS>.json`:

```json
{"recordings": [{
  "recording_title": "CS221 on 11/17/2026 (Tue)",
  "recording_session_id": "<session id>",
  "recording_url": "https://stanford-pilot.hosted.panopto.com/Panopto/Pages/Viewer.aspx?id=<session id>",
  "captions_srt": "<the SRT text>",
  "captions_origin": "add-lecture skill: <how you got them>"
}]}
```

If you built a `transcript.txt` instead, save it under `alignment/data/<notes>/transcript.txt` and use `"transcript_path": "alignment/data/<notes>/transcript.txt"` in place of `captions_srt`.

## 3. Check it locally before pushing

```sh
git clone --filter=blob:none https://github.com/stanford-cs221/lectures ../lectures   # once
python recording_ingest_pipeline/process_recordings.py release/inbox/<your file> --lectures-repo ../lectures --dry-run
```

**If it prints `OK`:** commit the inbox file on a branch and push. The `process-recordings` workflow does the rest and opens a PR with the mapping files for review.

**If it prints `FAILED`:** the reason says what to resolve.

| Reason | What to do |
|---|---|
| `no lecture on <date> in the README` | Probably a guest lecture or review session. Confirm with the user which notes (if any) it covers. If it's none, don't add it. If it's a moved lecture, tell the user; the README is the source of truth and should be fixed upstream. |
| `notes changed during class` *(warning)* | Open the recording near the start, compare the slide on screen with the chosen commit's notes, and tell the user which version was shown. |
| `only N captions` | Captions weren't fetched while signed in, or aren't ready yet. |
| `lines got the same time` / `gap` / `cover` | Alignment looks wrong. Check that the captions are for the right recording and the whole recording. Don't push; report to the user. |

## Rules

- Never change files in `release/panopto/` or `extension/data/panopto/` by hand. The pipeline writes them.
- Don't commit captions anywhere except our private repo. The mapping files that go to the professor's public repo contain no transcript text.
- Ask the user before pushing, and never push to `main` directly.
