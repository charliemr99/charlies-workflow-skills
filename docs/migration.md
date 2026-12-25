# Inspect and migrate an existing installation

The Stack candidate uses package version `2.0.0` and receipt schema 2.
The schema version governs removal behavior, not the package version.
Migrating a receipt does not upgrade any installed workflow.

Run the doctor from the checkout. Choose one destination; it never installs
tools, changes files, runs a harness, or reads account configuration.

```bash
./scripts/doctor.sh --scope project --project-dir ../my-project --harness codex
./scripts/doctor.sh --scope user --harness claude --json
./scripts/doctor.sh --target-dir "$HOME/.codex/skills" --harness codex --json
```

Project and user scopes require a harness. Codex and Cursor use
`.agents/skills`; Claude uses `.claude/skills`. A custom target defaults to
Codex. The legacy Codex location is **not** automatically moved to the new
user root. Inspect it explicitly. The separate Mode receipt is reported by
presence only; this migration does not import it or change its recovery data.

## Reading the report

- `installation` shows the receipt and current catalog versions. After a
  selective update, check each unit's `skills.NAME.package_version` for its
  installed release. Attribution and declared capabilities come from the
  digest-verified installed manifest or, when unavailable, the receipt
  (`metadata_source`). Unknown fields are null. Compare with `skills.NAME.catalog`
  for the current checkout. Neither source proves execution.
- `drift` means the installed tree is missing or differs from its digest.
  The doctor also checks backup locations and digests. Source hashes are
  checked for valid format and retained, not regenerated from a newer checkout.
- `manual` lists unowned names. `duplicates` identifies collisions with user
  roots, including legacy Codex. When checking a user root, run from the
  project directory to include that project in the comparison. Resolve the
  conflict before proceeding. Use separate destinations for incompatible
  adapters, including Codex and Cursor metadata on a shared root.
- `resolution.blocked` lists names that cannot be selected safely.
  `tools` reports executable presence on PATH only. Harness discovery and
  execution remain **unverified** even when all files match.

Exit status is 0 for a completed inspection without receipt conflicts
(including no receipt), 1 for conflicts, and 2 for usage or inspection
errors. No receipt means no managed installation, not permission to adopt.
Keep reports local: they include the destination and installed names.

## Choosing a selection

With an explicit destination but no selector, installation still selects the
historical 13 engineering skills and prints a warning. No profile is a
default. Use `--workflow NAME` to install a workflow and its dependencies
without Stack, or explicitly request a profile. Each profile includes Stack.

| Profile | Additional selections |
| --- | --- |
| `developer` | `charlies-workflow` and its engineering helpers |
| `advanced-developer` | `charlies-mode` (Codex only) |
| `creator` | `charlies-content-workflow`, `viral-hooks`, `viral-captions-and-ctas` |
| `filmmaker` | `tatirous-content-workflow` and its 11 editing helpers |
| `social` | `charlies-social-publishing` (Codex only) |
| `full` | All compatible selections above |

Preview `--profile full --dry-run` first. Claude Code and Cursor exclude Mode
and publishing; requesting either explicitly fails. Installing Mode does not
enable it. Stack defaults to stable engineering unless you explicitly select
Mode or set a local preference. Installation never authorizes publication.

Both preview and install warn by name about experimental package-only
workflows in the [local compatibility matrix](../evals/stack-harness.json):
Tatirou on Claude Code, and Stack, engineering, content and Tatirou on Cursor.
Package-only means installation checks, not verified discovery or execution.
Requesting `--profile full` explicitly opts into all compatible workflows,
including those in the warning. The warning does not change the historical
13-skill default or download anything.

Use `validate.sh` for strict sources and `doctor.sh` for installed adapter
metadata. Do not run strict schema checks on harness-specific frontmatter.

Tatirou bundles skills, not runtimes. Check HyperFrames, Node.js 22+, Chrome,
FFmpeg (drawtext and libx264) and ffprobe for the media phase. Local
transcription is optional. None is downloaded or required at install time.

## Migration procedure

The standalone doctor is read-only. The following commands require the
integrated installer with migration support. Check `install.sh --help` first.

```bash
./scripts/install.sh --target-dir "$HOME/.codex/skills" --harness codex --migrate --dry-run
./scripts/install.sh --target-dir "$HOME/.codex/skills" --harness codex --migrate
```

1. Keep a separate copy of customizations. Compare changed trees with the
   original release and reconcile them before migrating. Do not edit receipt
   hashes to accept drift. Recover missing or damaged originals from a trusted
   backup. A partial receipt, wrong destination, unknown catalog entry, or
   unverified original blocks migration.
2. Review the dry run. The change is **receipt only**: v1 to v2, no file
   operations. It keeps direct requests, installed versions, digests and
   original backup references. Profiles start empty. Only a unit's own
   verified installed manifest can supply its `catalog_digest`. Migration
   never pins metadata from the current checkout.
   A legacy content-only request keeps all 13 engineering units as independent
   roots in `preserved_legacy`. Content has no bundled engineering dependency
   in the new receipt, so engineering can be updated separately. The installed
   content workflow and its metadata remain historical until explicitly updated.
   Preview `update.sh --workflow charlies-content-workflow --dry-run` with
   the same destination before replacing the historical workflow.
3. Apply only a clean plan. The installer rechecks the current destination
   and journals the change. Retain the transaction ID for rollback. Do not
   edit files concurrently. Migration does not update the installed workflows.
   If interrupted, run `update.sh --recover ID` with the same destination and
   harness before uninstalling. Rollback and recovery check the journal's
   harness even if the live receipt is absent.

Manual copies stay unmanaged. To replace one, verify the destination, select
the specific unit with `--skill NAME`, preview with `--dry-run --force`, then
authorize that backed-up replacement explicitly. Name every conflicting unit:
for example, `--workflow charlies-workflow --skill brainstorming --force`
also authorizes replacing a manual copy of `brainstorming`. Dependencies,
defaults and profiles never grant replacement permission. Never combine
this with migration.

## Removal

For v1, uninstall without a selector still removes the managed selection.
With the integrated v2 installer, no selector only previews the scope:
choose a direct root with `--workflow NAME` or `--skill NAME`, remove a profile
with `--profile NAME`, or use `--all` for full removal. Removing a profile
retains direct selections and units still required by another profile.
Removing the last consumer restores a verified pre-install original where
one exists. Use the same destination and harness throughout, for example:

```bash
dest=(--scope project --project-dir "../my project" --harness codex)
./scripts/install.sh "${dest[@]}" --workflow charlies-content-workflow
./scripts/install.sh "${dest[@]}" --profile creator
./scripts/update.sh "${dest[@]}" --profile creator --dry-run
./scripts/uninstall.sh "${dest[@]}" --profile creator
./scripts/doctor.sh "${dest[@]}"
```

On a fresh destination this leaves only the directly selected content workflow.
