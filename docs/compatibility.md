# Compatibility and Evidence Boundaries

This package is Codex-first and portable by the Agent Skills format. The source
skills stay within the strict Agent Skills frontmatter schema; harness-specific
invocation extensions are added only to installed copies.

The v2.0.0 archive supports **Codex only**. The following matrix describes
source adapters, not the archive. The CLI in the archive rejects other targets.

## Source Harness Matrix

| Harness | Project discovery root | User discovery root | Explicit invocation | Installer behavior |
|---|---|---|---|---|
| Codex | `.agents/skills` | `~/.agents/skills` | `$charlies-workflow` | Preserves strict source frontmatter and `agents/openai.yaml` policy |
| Claude Code | `.claude/skills` | `~/.claude/skills` | `/charlies-workflow` | Adds `disable-model-invocation: true` to explicit-only installed copies |
| Cursor | `.agents/skills` | `~/.agents/skills` | `/charlies-workflow` | Adds `disable-model-invocation: true` to explicit-only installed copies |

The installer does not mutate source skills. A custom `--target-dir` uses the
Codex adapter unless `--harness claude` or `--harness cursor` is supplied.
Legacy Codex locations remain available through an explicit custom target, but
the package defaults to the current shared `.agents/skills` root.

## Future Cross-Harness Release Targets

These are **required checks, not results**. Live verification is pending.
No current direct/routed model comparison is claimed.

| Entry | Codex | Claude Code | Cursor |
| --- | --- | --- | --- |
| Stack | Live routing and inactivity | Live routing and inactivity | Package |
| Engineering | Live pair | Live pair | Package |
| Content | Live pair | Live pair | Package |
| Tatirou | Edit, reopen and verify | Package | Package |
| Mode | Opt-in coexistence and resume | Excluded | Excluded |
| Publishing | Simulated confirmation only | Excluded | Excluded |

Package means installation and contract checks only, not discovery or execution.
Treat package-only combinations as experimental and keep them out of default
profiles. Check registration separately in a clean project using the prefix
above and the catalog name. A failed explicit-only policy excludes that
entry on that harness and blocks any required combination. Do not silently
switch harnesses or workflows.

## Catalog and Paths

Manifest v2 keeps public workflows and helpers in `skills[]`. Each
`package_path` is relative to the checkout, not to the upstream `source.path`.
New workflows live in `workflows/<name>`; helpers live in `skills/<name>`.
The explicit workflow [charlies-workflow](../skills/charlies-workflow/SKILL.md)
keeps its historical source directory for pinned consumers. Version 1 manifests
still resolve from `skills/<name>`. Both layouts install flat at
`<target>/<name>` with bundled dependencies first. Without a selector, the
v2 installer selects the original 13 skills, not every new catalog entry.

`required_resources` names files inside a unit. In contrast, `resources`
identifies private paths under `packages/`, never public skills or bundled
dependencies. The historical 13 units need no private packages or required
external installations. `dependencies.external_required` records name/version
pairs; optional dependencies remain separate. Unresolved requirements
block installation. The installer does not download dependencies.

Mode installs a verified archive inside its wrapper. On first authorized
use it materializes private resources and journals in a separate
`.charlies-mode` directory beside the discovery root or outside an
unignored Git project. Its location is pinned in the receipt. Removing the
wrapper preserves these private files. Reinstall the same build at the same
destination to resume. Never commit or share that state.

Default validation checks both public source trees. Use
`scripts/validate.sh --skills-dir <directory>` for a flat tree of strict
Agent Skills copies, before any harness-only frontmatter extensions.

## Invocation Policy

All public workflows and standalone Hallmark are explicit-only. Codex policy is
declared in each skill's `agents/openai.yaml`. Claude Code and Cursor receive
their equivalent top-level extension only after copying. Routed helpers remain
available for the parent workflow to select without disabling model invocation.

## Evidence Status

Normal validation proves package structure, dependency closure, activation
policy, reversible installation, and the ordered request-to-draft-PR contract.
The canonical lifecycle fixture is synthetic and labels itself
`deterministic-contract-fixture`; it cannot claim a model, browser, GitHub, or
harness actually performed the work.

Real Codex and Claude Code lifecycle runs have been measured for the historical
engineering workflow only; Cursor remains
pending. On 2026-08-23, Codex CLI `0.149.0-alpha.4.1` and Claude Code `2.1.132`
both completed discovery, spec approval, a separate plan, TDD delivery,
three-viewport browser verification, cleanup, and real draft PR publication
against the same immutable fixture and hidden oracle. See
[cross-harness E2E validation](e2e-validation.md).

The optional smoke runner remains labeled `model-driven-smoke-evaluation`, and
neither it nor the full lifecycle runner is executed by normal validation.
Passing schema and deterministic checks therefore proves package coherence;
the dated E2E evidence remains a separate, refreshable compatibility claim.

## Hallmark Network and Third-Party Asset Boundary

The Hallmark network and third-party asset boundary is explicit:

Hallmark's local design rules work offline. URL study, web asset discovery,
external brand material, and examples linked to the pinned upstream repository
may require network access. Third-party assets remain subject to their source
licenses and usage terms; bundling Hallmark does not grant rights to fetch,
copy, or publish those assets.

Ponytail is an optional external plugin. Its absence cannot block Charlie's
core lifecycle, and its repo-wide audit mode is never selected implicitly.

## Validation Layers

Each source skill is checked by:

1. package relationship, resource, link, and activation validators
2. deterministic lifecycle mutation tests
3. the commit-pinned Codex `quick_validate.py`
4. `skills-ref==0.1.1` through `agentskills validate`

The final layer is the Agent Skills reference schema. Harness-only extensions
are intentionally excluded from source before that validation runs.
