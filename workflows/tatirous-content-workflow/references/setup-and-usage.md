# Local setup and use

Invoke directly with the take list, edit goal and intended project. Example:
"Use $tatirous-content-workflow to edit takes B then A, retain the pause
before the answer, add Spanish captions and stop at Studio review."

Keep preferences and paths in a user-controlled local file outside the
distribution, only when provided. Fictional example:

```json
{"language":"es","canvas":[1080,1920],"fps":30,"order":["B","A"],
 "retain_pause_after":["B"],"captions":"burned","export":false}
```

Resolve helpers by name as siblings of this installed workflow in the same
target. Check the receipt and report conflicts rather than falling back to
another root. Read only the relevant local references. The bundled
`hyperframes-cli` is guidance, not an executable. Verify Node.js >=22,
local HyperFrames CLI, Chrome, FFmpeg and ffprobe executables and record
actual versions. Except Node's floor, supported versions are pending
verification. Use a network-isolated local environment with telemetry
disabled and an existing browser binary. Never use a package runner,
installer, remote provider, asset fetch, cloud command or helper bootstrap.
Provider and upstream test scripts in media-use are reference source only.
Use approved local fonts and effects; none are supplied.

Check local commands with `command -v` and their version flags. Verify the
CLI supports the needed commands and run `hyperframes doctor` offline
before use. On missing tools or required resources stop the affected
phase and report the unmet prerequisite. Do not substitute a flattened
render for an editable project.

For speech, check for a locally available transcriber (for example
`command -v whisper-cli`) **and** compatible local weights, language
support and permission before use. Do not download models or send media
out. Prefer supplied reviewed timecodes. Without a trusted transcript,
report transcription unavailable and captions pending; an uncaptained
preview is not a finished subtitled master.

Create a new project folder per independent job. For revisions reopen the
same root, preserve the last approved state and make a new revision there.
Keep index.html, local media derivatives, cue sheet, edit decisions and QA
together. Record a single canonical path and revision for both the Studio
timeline and chat. Check the active Studio project before applying chat
changes; reconcile any unsaved or divergent revisions first.
