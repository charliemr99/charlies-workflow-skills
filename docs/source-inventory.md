# Stack source inventory

[The frozen baseline](../evals/stack-baseline.json) describes inputs, not an
installable catalog. The 13 historical
names come from the engineering [manifest](../manifest.json); its license and
source records and the [notices](../THIRD_PARTY_NOTICES.md) still apply.

| Revision key | Source and decision |
| --- | --- |
| `engineering` | `charliemr99/charlies-workflow-skills` at `933954081f4fd8750b4edf79d73b435d52856ae7`. Keep all 13 entries, CLI behavior, validators and contracts. |
| `content_pr` | Same repository at `73def40a4f8154319ee8e920599af2c5bc306efb`. Adapted the MIT content contract, checker and tests. Content now ships its own copy of the [shared planning contract](../packages/shared/planning.md) without requiring engineering. |
| `transfer` | `charliemr99/charlies-content-production-skills` at `317aa3596469e6433101f613e7ef627c76ec71c9`. Select reviewed material only, as specified below. |
| `mode` | Local cursor/plugins Pstack adaptation at `dfb45595d31ea5ab77164703fce60982b64c6ecb`. Preserve MIT notices, record adaptations and keep internal helpers isolated. Do not import installation state or automatic startup behavior. |

## Transfer decisions

Each row identifies a complete Git tree at
`payload/<target>-skills/<name>`, the attributed upstream, license, decision
and reason. The tree ID pins the input, **not** a list of files to copy.
The [license evidence](../THIRD_PARTY_NOTICES.md#stack-source-review-inventory-only)
is keyed by upstream. Attribution alone is not a redistribution grant.

- **Included (14):** port the content workflow, the MIT creator editorial
  helpers `viral-hooks` and `viral-captions-and-ctas`, and the 11 Apache-2.0
  editing helpers below. Editorial captions do not replace timed subtitles.
- **Shared (2):** the exact intersection with engineering is `playwright`
  and `playwright-interactive`. Use the existing copies, licenses and notices.
- **External optional (12):** use only when already available and relevant.
  Do not install these on invocation or rely on them for the basic edit.
- **Excluded (1):** exclude the entire `tatirous-content-workflow` transfer
  payload, including its instructions, metadata and references. Its source
  has no explicit license (`NOASSERTION`). **P09 ships an independently
  authored, portable `tatirous-content-workflow` entry** from the approved
  requirements, not a copy of the transfer tree.

Never import Git internals, the watch archive, transfer metadata, installer,
inventory, checksums, selected lock, package manifests, machine files,
plugin hooks, credentials or local settings. Preserve applicable license
and notice texts separately. Do not assume asset rights from a code license:
omit the audio files in `media-use` and fonts in `hyperframes-creative`
unless independently cleared.

### Editing chain for P09

Use the pinned skill directories, including needed references and scripts:

| Stage | Included sources |
| --- | --- |
| Route and plan footage | `hyperframes`, `general-video` |
| Compose and frame media | `hyperframes-core`, `hyperframes-creative`, `media-use` |
| Time graphics, captions and sound | `motion-graphics`, `hyperframes-animation`, `hyperframes-keyframes`, `hyperframes-audio` |
| Resolve local components and validate | `hyperframes-registry`, `hyperframes-cli` |

The CLI skill is documentation, not an executable. Require a preinstalled
HyperFrames CLI, Node.js 22+, local Chrome, FFmpeg and ffprobe. Check local
availability before doctor, lint, check, preview, render and final decode.
Remove upstream install, upgrade and on-demand fetch steps; use local
components and assets. Local transcription is optional. P01 does not
claim a render or test a harness.

## Comparison and reproduction

The six content files match the content revision byte for byte, including
`SKILL.md` (Git blob `7b69c653024ed2b40d3f1e9df291ffc6c49aec02`).
The two Playwright trees also match engineering after separating the three
package wrappers in each copy. The wrappers match the content revision's
license, notices and manifest.

For a read-only recheck, use the transfer revision as `REV` and the repository
slug as `REPO`. Inspect `gh api "repos/$REPO/git/trees/$REV?recursive=1"`
and reject a truncated result. Compare all paths, blob IDs and modes within
each tree, not just entry files. Read the pinned notices and license paths
via `gh api "repos/$REPO/contents/$PATH_IN_REPO?ref=$REV"`. No checkout
or transfer installer is required. Offline, the baseline test reconstructs
the two directory IDs from the 24 agents and five Codex subtree records.

### Local requirements (not transfer files)

- Content: the entry, activation metadata and four references differ.
  Preserve bilingual previews, A-roll and B-roll rules, timed subtitles
  and color checks as separate acceptance cases.
- Tatirou: the four files match the excluded source. Keep user preferences
  outside the portable implementation.
- Publishing: no transfer entry. Specify the reusable behavior independently
  with synthetic templates and external account configuration.
- Migration: simulate a v1 content selection with 13 dependencies, seven
  replaced and seven created entries, and one edited copy. The test creates
  invented records, files and backups under a temporary home.
