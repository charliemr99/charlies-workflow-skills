# Edit decisions and review

## Assemble a reversible timeline

- Inventory read-only originals by SHA-256. Probe streams, timebase, frame
  rate, duration, rotation, color tags and audio layout. Work on copies;
  keep originals, derivatives and exports distinct. Log every conversion.
- Map each beat to take ID, source in/out, timeline in/out, dialogue, room
  tone, caption and purpose. Confirm reorderings before cutting. Remove
  false starts and dead air selectively; preserve intentional pauses,
  breaths, sentence endings and reaction time. Review both sides of every
  join with sound. Do not change meaning through juxtaposition.
- For factual claims in speech, captions or graphics, flag the exact text,
  timestamps and evidence gaps. Request a bounded research handoff to
  `charlies-content-workflow` when authorized. Pass objectives, scope,
  decisions, claim IDs, evidence and pending questions, not private footage.
  If unavailable or unauthorized, seek evidence or omit disputed wording
  with approval. Block final delivery of unverified claims.
- Use `hyperframes-core` for separate timed tracks with source offsets,
  `media-use` for the local asset ledger and `hyperframes-creative` for
  framing. Keep B-roll clear of the speaker's face, key gestures and proof.
  Use `motion-graphics`, `hyperframes-animation` and
  `hyperframes-keyframes` only for necessary, seekable treatments. Wire
  already present components with `hyperframes-registry`. Balance voice
  and transitions with `hyperframes-audio`; avoid doubled source audio.
- Retain editable, timed caption cues per language. Check against actual
  speech after retiming; proofread names, numbers, line breaks and reading
  speed. Check contrast and safe margins without covering protected
  regions. Burn captions into social exports unless the agreed variant
  specifies otherwise; provide the reviewed sidecar where supported.

## Inspect the actual deliverable

From the project root use the local CLI: `hyperframes lint`, then
`hyperframes check` and `hyperframes preview` on loopback only. Inspect
the timeline in Studio, scrub starts, cuts and endings, and capture control
frames around each cue and transition. Compare faces, framing, exposure
and skin tones against the original. Verify order, readable captions,
language, lip sync, pauses and sound at playback speed. Record timecodes,
reviewer, revision, findings and preview approval. A server response or
a lint pass alone does not count as visual review.

For approved exports render from this same revision to a fresh path with
`hyperframes render --output <new-file.mp4>`. Probe the output and fully
decode video and audio with `ffmpeg -v error -xerror -i <file> -map 0:v:0
-map 0:a:0 -f null -`. Verify actual frame cadence, length, audio presence
and levels, sync at multiple points, visible subtitles, color and protected
areas in decoded frames. Recheck original hashes. Record SHA-256 of the
encoded bytes, not the preview. Any changed input or edit invalidates
affected evidence; changed master bytes invalidate QA and approval.

Return one `master` per requested language with `language` (exact variant),
`sha256` (null if absent), `qa` (results and evidence IDs bound to digest
and language), `claims` (IDs, status, allowed wording, sources and freshness),
`readiness` and `pending` (gaps, approvals and owners). Use `rendered` while
review is outstanding and `final` only after all applicable checks pass.
A checked preview is not a master. Final production is not publication consent.
