# Final AV QA and Handoff

Read this reference against every final language master. Final compiled output,
not preview alone, is the proof.

## Compiled-output QA

For each final file:

1. Full-decode the complete file and fail on any decode error.
2. Use `ffprobe` or an equivalent structured probe to record streams,
   dimensions, frame rate, duration, codecs, pixel format, audio layout, and
   language/master identity.
3. Measure integrated loudness and true peak after final encode against the
   configured delivery target.
4. Verify A/V sync at the beginning, representative middle sections, and end.
5. Verify burned-in captions cover every spoken word, including the hook, VO,
   qualifications, and CTA; match the correct language; stay within two lines;
   remain readable; and avoid the presenter's face, hands, motion text, and
   material evidence. Missing subtitles fail the master unless the user
   explicitly requested a clean or platform-native-caption variant.
6. Verify that every A-roll has a documented motion-text decision. When the
   approved plan includes text, confirm it appears at the intended times with
   restrained animation, readable shadow/stroke/backing, and face-safe
   placement. A clean hook, middle shot, or CTA passes when that was the
   intentional editorial decision; subtitles remain independently required.
7. Compare matched source and final A-roll frames at the hook, a representative
   middle shot, and the CTA in a color-managed viewer. Fail unexplained
   yellow/red casts, brightness or white-balance shifts, damaged skin tones,
   clipped highlights, crushed shadows, avoidable softness, stretching, or an
   unapproved creative treatment. Record source and output color metadata and
   the exact HDR-to-SDR transform when one was required.
8. Inspect real frames or contact sheets around every transition, evidence
   change, caption mode, and layout change.
9. Scan for black frames, blank renders, stale labels, clipping, illegible
   text, obsolete claims, frozen footage, and unintended private details.
10. Reconcile every visible and spoken claim with the final claim ledger,
   allowed wording, evidence, caveat, scope, and current freshness deadline.

When preview and render diverge, the compiled path fails. Reduce it, fix it,
full-decode again, and retain a regression proof for the divergence.

## Integrity and Provenance

Preserve hashes for original recordings, source evidence, benchmark manifests,
project files, and final masters. Record the exact command or tool version used
for the final encode. If only audio is remuxed, hash or compare the video stream
to verify video-stream identity rather than assuming it remained unchanged.

Never place private recordings, raw benchmark logs, credentials, or unpublished
masters in a public repository. The public handoff may reference approved-safe
artifacts while private evidence remains in its authorized storage boundary.

## Master contract

Return one `master` record per requested language. Keep exact file paths,
private evidence and account details local; use safe artifact IDs on transfer.

| Field | Value |
| --- | --- |
| `language` | Exact variant code, such as `en` or `es` |
| `sha256` | SHA-256 of the actual encoded bytes, or null if absent |
| `qa` | Check results with evidence IDs bound to this digest and language |
| `claims` | Final claim IDs, status, allowed wording, sources and freshness |
| `readiness` | Current stage; `final` only after all applicable QA passes |
| `pending` | Missing material, failures, approvals and next steps with owners |

A verified master with no production blockers is `final`; this is not consent
to publish. Missing footage, incomplete captions on a subtitled master, failed
checks or unsupported claims block final status. Rehash on resume or transfer.
A changed master invalidates QA and publication approval. Recheck the new file.

## Handoff

Deliver or report, as applicable:

- separately identified English and Spanish masters;
- stream/probe, full-decode, loudness, sync, caption, transition, and frame-scan
  QA artifacts;
- language-specific subtitle sidecars when produced, caption-coverage proof,
  the A-roll motion-text decisions and any rendered overlay/CTA map, and matched
  source-versus-master A-roll color frames;
- source/output color metadata, the documented color transform, encode settings,
  and any explicitly approved creative treatment;
- final claim ledger and source/evidence map;
- source, project, and final hashes plus the benchmark manifest when used;
- production state, missing material, blocked claims, and known limitations;
- a final shot breakdown table containing the complete exact script inline for
  every scene and requested language, separate timing per language, actual
  A-roll/VO ownership, B-roll or HyperFrames treatment, evidence, readiness,
  and verified asset path; and
- remaining publication actions and the authority required for each.

Use exact local or approved storage paths and explicit readiness states. Do not
claim a master exists when only a project, preview, or partial render exists.
Use `previsualized` for a designed placeholder, `checked preview` for a
HyperFrames project that passed checks and visual inspection, `rendered` for an
encoded file awaiting full QA, and `verified` for clips that passed all applicable checks.
When B-roll was requested, do not claim production completion while its table
contains `planned`, `build`, or preview-only rows. Do not replace exact script
columns with topic summaries or links. Do not claim a full-production master is
complete when subtitles, an A-roll overlay decision, any overlay approved by
that decision, or color-fidelity evidence is missing. The user-facing response
ends with the final shot breakdown table so the edit and recording state are
visible at a glance.

## Publication Authority Boundary

Production completion does not authorize publishing. Hosting, uploads, social
posts, scheduling, Notion sharing, DMs, and external messages remain separate
authority gates. Stop at handoff. Only for separately requested distribution, include the
intended platform, variant, aspect ratio, audio decision, copy and timing in the
private handoff. The publishing workflow must obtain separate confirmation for
the exact account, file, language, copy and time before submission.
