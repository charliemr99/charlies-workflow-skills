# Production and HyperFrames

Read this reference after the claim and evidence gate passes.

## Editorial Package

Derive the script from approved claim wording. Give each language a natural
hook, progression, proof, caveat, and CTA. English and Spanish are separately
timed variants; translation may seed the second script but must not force the
same sentence length or reuse obsolete timing. Natural recorded audio becomes
the edit master clock.

Create an exact language-specific shot matrix with these fields. This matrix
becomes the required final **shot breakdown table**; update it from the rendered
timeline rather than leaving it as an early storyboard estimate. The complete
spoken script lives inside this table. A script link may be added as a convenience,
but it never substitutes for the verbatim scene lines in the table.

| Field | Requirement |
| --- | --- |
| Time per language | Separate start/end against each current language audio, for example `Time EN` and `Time ES` |
| Exact script per language | Complete verbatim A-roll or VO words for that scene, for example `Exact script EN` and `Exact script ES`; never a synopsis |
| Language/master | English, Spanish, or another exact variant identity; aligned bilingual scenes may share one row |
| Final visual owner | A-roll, VO, product/site, source, terminal, benchmark, HyperFrames, or hybrid |
| A-roll / spoken line | Whether the creator is visible or the line is VO; the actual words belong in the exact-script language columns |
| B-roll | Exact source, capture, generated treatment, or HyperFrames scene; use `none` only intentionally |
| On-screen text | Final readable copy, units, and labels |
| Evidence source | Claim ID and source/raw artifact ID |
| Caveat | Visible or spoken qualification and timing |
| Edit instruction | Crop, transition, emphasis, caption mode, or hold |
| Readiness | Planned, record, build, previsualized, checked preview, rendered, verified, revise, or blocked |
| Final asset | Exact local or approved storage path; never a proposed filename presented as delivered |

### Visual-ownership contract

Assign one explicit owner to every beat before composing:

- `A-roll`: the creator is visibly delivering the line.
- `B-roll`: source screenshots, explanatory graphics, product footage, or
  another visual carries the line while the creator is off camera or in VO.
- `hybrid`: the creator remains visible while evidence or restrained callouts share
  the frame.
- `transition`: a short bridge whose purpose and source are named.

Do not use `A-roll` as a vague synonym for all narration or leave its location
implicit in a prose recording guide. The shot table, storyboard, and actual
HyperFrames timeline must agree. A creator-led explanatory Reel should normally
open with a concise 3-4 second A-roll hook, then move into the strongest
explanatory B-roll; return to A-roll only when presence improves comprehension
or the CTA. This is a strong default, not a requirement when another structure
better serves the evidence.

List what already exists and what the creator still needs to record or
approve. Do not hide missing proof behind an animation.

If A-roll is missing during previsualization, show a neutral silhouette or
clearly labeled replacement window with authored head-and-shoulder safe space.
Arrange hook text around that safe region so the creator can evaluate the intended
composition. The placeholder is `previsualized`, never `recorded`, `rendered`,
or `verified`, and must be replaced before final-master closure.

## A-roll, VO, and Capture Guide

For each recording block specify framing, camera height, eye line, background,
lighting intent, vertical safe areas, delivery intention, alternate takes,
handles before and after each line, room tone, and expected file name. Prefer
vertical 4K/30 or 1080p/30 for social video unless the platform requires a
different format.

Preserve original recordings. Transform copies or proxies, retain take and
language identity, and ingest transcripts before final edit decisions. Capture
real product or site behavior with enough lead-in, action, result, and state to
prove continuity. Remove or mask private data before any public-safe export.

### A-roll fidelity contract

The recorded appearance is the default creative intent. Before processing
A-roll, probe and record its codec, bit depth, color primaries, transfer
function, matrix, range, orientation, dimensions, and frame rate. Then:

- Pass SDR footage through without creative color changes. Do not add LUTs,
  filters, beauty or skin treatments, white-balance changes, brightness boosts,
  contrast curves, saturation changes, or sharpening unless the user explicitly
  approves the look.
- Treat HDR-to-SDR as a color-management operation, not a stylistic grade. Use
  a conservative, documented transform suited to the source metadata. Do not
  reuse an aggressive generic tone map or desaturation recipe merely because it
  produces legal BT.709 metadata.
- Preserve the highest practical bit depth and resolution through intermediate
  renders, avoid unnecessary encode generations, and never stretch the frame to
  satisfy a target aspect ratio. Crop, pad, or reframe intentionally.
- Compare matched source and rendered frames in a color-managed viewer at the
  hook, a representative middle shot, and the CTA. Inspect skin tone, neutral
  objects, highlight roll-off, shadow detail, exposure, and sharpness. A visible
  yellow/red cast, brightness shift, crushed or washed-out detail, or avoidable
  quality loss requires revision before assembly.

Record the chosen transform, encode settings, and comparison evidence in the
production package. A technically valid encode is not visually approved proof.

### A-roll motion-text layer

Full-production social masters require a deliberate A-roll overlay decision,
not text on every A-roll. Map the decision in the shot table and, when text is
chosen, time it against the final spoken edit. The default candidates are:

- An opening title or topic label during the hook, placed on the side opposite
  the creator's face when practical.
- Selective animated keyword, claim, or number callouts where they add
  comprehension. Intermediate A-roll may remain clean; do not decorate every
  sentence.
- The exact spoken CTA as a synchronized final callout when visual
  reinforcement improves the ending.
- Readable contrast using subtle shadow, stroke, or a restrained translucent
  backing, with entrance and exit motion that does not compete with delivery.

The hook and CTA recommendations are editorial defaults, not universal gates.
`No motion text` is a valid recorded decision for any A-roll, including the
opening or CTA, when the clean frame serves the piece better. Subtitles remain a
separate requirement and do not count as optional motion-text decoration.

Establish a face-, hand-, and evidence-safe region from real frames rather than
coordinates alone. Reposition overlays when the subject moves. Keep titles,
callouts, CTA text, and subtitles visually distinct and within platform-safe
zones.

## Evidence Graphics and HyperFrames

HyperFrames is optional. Use it when deterministic reusable motion explains
evidence more clearly than real footage or a static card. Use real brand assets
and keep evidence values separate from presentation where practical.

Optimize every evidence card for mobile with large type, consistent safe
margins, compact layouts, high contrast, readable units, and restrained motion.
Before/after bars and other quantitative graphics must use proportional
comparisons and a disclosed scale; animation must not exaggerate the result.
Build deterministic timelines from the final audio duration and shot matrix.

When using HyperFrames for end-to-end production, build the full review
surface, including the A-roll slot, explanatory B-roll, source screenshots,
labels, precision/caveat cards, transitions, and CTA. The composition should
make the intended edit understandable without relying on the handoff document.

Use one HyperFrames project per visible-language variant, for example,
`hyperframes-en/index.html` and `hyperframes-es/index.html`, instead of placing
two root composition files in one project. Share frozen source media when safe,
but localize visible copy and timing independently. Preserve original English
source screenshots; put translated explanation in the composition around them.

For a timeline with seven or more beats, prefer coherent scene files under
`compositions/` mounted with `data-composition-src`. A monolithic timeline may
remain when it is already stable and the density warning is the only finding,
but do not let a one-file shortcut make the project difficult to revise.

### One-round preview closure

Before presenting the first full production review:

1. Build every approved B-roll beat, not just the opening card.
2. Represent missing A-roll with the explicit replacement slot described above.
3. When using HyperFrames, run `hyperframes check` for every language project
   and resolve runtime, layout, motion, and contrast errors.
4. Capture one representative frame per beat and inspect the contact sheet for
   hierarchy, source legibility, safe areas, and language correctness.
5. For HyperFrames, start local Studio previews, verify each preview URL
   returns HTTP 200, and provide the requested links plus contact-sheet paths.
6. Update the shot table from the implemented timeline and distinguish
   `previsualized`, `checked preview`, `rendered`, and `verified` honestly.

This closure is a strong first-round result, but it is not a final master.
Rendering waits for visual approval; missing A-roll, voice, captions, or audio
remains explicit.

Preview is not final proof. Validate the compiled or rendered output. If
preview and render diverge, reduce the compiled path to a minimal reproduction,
fix it, and retain a regression check before restoring complexity.

## B-roll Completion Gate

When the approved scope includes B-roll:

1. Build every planned B-roll scene in its owning tool. If HyperFrames owns the
   scene, its project must pass `hyperframes check` and visual inspection.
2. Render each requested deliverable or language variant. A Studio preview,
   storyboard frame, source screenshot, or composition HTML is not a finished
   B-roll clip.
3. Full-decode every rendered clip, probe its duration/dimensions/frame rate and
   inspect representative beginning/middle/end frames or a contact sheet.
4. Reconcile the rendered clip with the approved claim, source, crop, caveat,
   language, and timing row.
5. Record the verified asset path in the final shot breakdown table. Any
   requested B-roll row without a verified asset path blocks a production-
   complete claim.

Silent B-roll does not require loudness or A/V-sync measurements. Mark those
checks `not applicable: silent B-roll` rather than inventing audio evidence.
English and Spanish B-roll may share a visual source, but any visible language
creates a distinct rendered variant with its own timing and verification.

## Required Final Table Shape

End the user-facing delivery with this table, populated from actual outputs. Do
not abbreviate the spoken lines, write only their topic, or make the user open a
separate script to understand what to record:

| Scene | Time EN | Exact script EN | Time ES | Exact script ES | Final visual owner | B-roll / HyperFrames | On-screen text | Evidence | Status | Final asset |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Hook | `00:00-00:03` | Complete English words spoken in this scene | `00:00-00:03.4` | Complete Spanish words spoken in this scene | `A-roll` | `none` | Exact copy | Claim/source IDs | `record` | Exact path or recording need |

If the delivery has only one language, omit the unused language pair rather than
creating empty columns. If a sentence crosses two visual scenes, split the exact
words at the editorial cut and preserve their uninterrupted reading order.

For pre-production-only scope, `planned` paths may be omitted, but the handoff
must say that B-roll production remains incomplete. For full production or an
explicit B-roll request, only `verified` B-roll rows satisfy closure.

## Captions

For social masters, `subtitles` means language-correct burned-in
captions by default; provide a matching `.srt` or `.vtt` sidecar when the export
workflow supports it. Produce a clean or platform-native-caption master only
when the user explicitly requests that variant.

Caption every spoken word with phrase- or word-aware timing, including the hook,
VO, qualifications, and CTA. Use no more than two readable lines and prefer
short phrase groups of roughly three to five words per line. Keep punctuation,
names, model versions, numbers, and language accents accurate. Captions may be
centered over evidence, but move them toward the lower-middle or another safe
region when central placement covers the presenter's face, hands, motion text,
or material evidence. Inspect real frames at representative moments and every
layout transition; coordinates alone do not prove face avoidance, completeness,
or readability. Missing or mistimed captions block a full-production delivery.

## Audio

Prioritize intelligible, consistent dialogue across both language masters.
For spoken-social output, an initial target may be approximately `-14 LUFS`
integrated with final true peak `<= -1.5 dBTP`; both remain configurable by the
delivery contract. Measure after final encode, not only on a mix preview. Do
not synthesize the creator's voice without explicit authorization.
