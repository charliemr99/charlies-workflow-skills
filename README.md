<p align="center">
  <img src="assets/greenbyte_logo.png" alt="GreenByte Studios logo" width="96">
</p>

# Charlie's Stack

**GreenByte Studios** workflows for engineering, content and delivery.
The source is **Codex-first, portable by the Agent Skills format**.
The **v2.0.0 distribution supports Codex only**. Claude Code and Cursor
adapters remain in source for development, not as supported release targets.

## Choose an Entry

Request a workflow directly, or ask the optional router to choose from
verified installations in the same destination. Check the catalog below
for entries in this checkout and the [harness matrix](docs/compatibility.md)
for exclusions. Use the bare name with `--workflow`.

- `charlies-stack`: choose a workflow or coordinate a handoff.
- `charlies-workflow`: deliver a software feature or project.
- `charlies-mode`: opt into experimental orchestration on Codex.
- `charlies-content-workflow`: research, script and produce a master.
- `tatirous-content-workflow`: edit footage into a reopenable Studio project.
- `charlies-social-publishing`: prepare a reviewed master for distribution
  on Codex. Confirm the exact batch separately. Stack evaluations only simulate it.

For example, preview a standalone content install or add the router with
editorial helpers. Run one command from the checkout, inspect the proposed
changes, then repeat without `--dry-run`.

```bash
./scripts/install.sh --scope project --project-dir ../my-project --harness codex \
  --workflow charlies-content-workflow --dry-run
./scripts/install.sh --scope project --project-dir ../my-project --harness codex \
  --profile creator --dry-run
```

## Engineering Workflow

`charlies-workflow` is an explicit-only router:

- **Feature Track** handles a bounded change in an existing product.
- **Project Track** takes a greenfield product or MVP through vertical
  milestones.

Both tracks ground decisions in the repository, shape and approve a
proportional spec, derive a separate implementation plan, execute through TDD,
plan and capture browser evidence when relevant, update durable documentation,
review the exact candidate commit, and open a draft PR by default. Meaningful
UI work includes a three-viewport quality review.

## Included Skills

<!-- stack-catalog:start -->
| Name | Kind | Invocation | Harnesses | License |
| --- | --- | --- | --- | --- |
| `charlies-workflow` | workflow | Explicit only | codex, claude, cursor | MIT |
| `hallmark` | helper | Explicit only | codex, claude, cursor | MIT |
| `emil-design-eng` | helper | Implicit allowed | codex, claude, cursor | MIT |
| `ui-ux-pro-max` | helper | Implicit allowed | codex, claude, cursor | MIT |
| `doc-it` | helper | Implicit allowed | codex, claude, cursor | MIT |
| `pr-title-and-description` | helper | Implicit allowed | codex, claude, cursor | MIT |
| `playwright` | helper | Implicit allowed | codex, claude, cursor | Apache-2.0 |
| `playwright-interactive` | helper | Implicit allowed | codex, claude, cursor | Apache-2.0 |
| `brainstorming` | helper | Implicit allowed | codex, claude, cursor | MIT |
| `writing-plans` | helper | Implicit allowed | codex, claude, cursor | MIT |
| `test-driven-development` | helper | Implicit allowed | codex, claude, cursor | MIT |
| `using-git-worktrees` | helper | Implicit allowed | codex, claude, cursor | MIT |
| `subagent-driven-development` | helper | Implicit allowed | codex, claude, cursor | MIT |
| `charlies-stack` | workflow | Explicit only | codex, claude, cursor | MIT |
| `charlies-content-workflow` | workflow | Explicit only | codex, claude, cursor | MIT |
| `charlies-mode` | workflow | Explicit only | codex | MIT |
| `charlies-social-publishing` | workflow | Explicit only | codex | MIT |
| `tatirous-content-workflow` | workflow | Explicit only | codex, claude, cursor | MIT |
| `general-video` | helper | Explicit only | codex, claude, cursor | Apache-2.0 |
| `hyperframes-animation` | helper | Explicit only | codex, claude, cursor | Apache-2.0 |
| `hyperframes-audio` | helper | Explicit only | codex, claude, cursor | Apache-2.0 |
| `hyperframes-cli` | helper | Explicit only | codex, claude, cursor | Apache-2.0 |
| `hyperframes-core` | helper | Explicit only | codex, claude, cursor | Apache-2.0 |
| `hyperframes-creative` | helper | Explicit only | codex, claude, cursor | Apache-2.0 |
| `hyperframes-keyframes` | helper | Explicit only | codex, claude, cursor | Apache-2.0 |
| `hyperframes-registry` | helper | Explicit only | codex, claude, cursor | Apache-2.0 |
| `hyperframes` | helper | Explicit only | codex, claude, cursor | Apache-2.0 |
| `media-use` | helper | Explicit only | codex, claude, cursor | Apache-2.0 |
| `motion-graphics` | helper | Explicit only | codex, claude, cursor | Apache-2.0 |
| `viral-captions-and-ctas` | helper | Explicit only | codex, claude, cursor | MIT |
| `viral-hooks` | helper | Explicit only | codex, claude, cursor | MIT |
<!-- stack-catalog:end -->

The table comes from [manifest.json](manifest.json). Harnesses here mean
installer targets, not measured behavior. See [compatibility](docs/compatibility.md)
for evidence by harness. Full live lifecycle comparisons are pending.

## Install

Use Bash and Python 3.11+ on macOS or Linux. The installer uses only the
standard library. Installing a workflow does not install its optional tools.

Download `charlies-stack-codex-v2.0.0.tar.gz` and its SHA-256 file from
[Releases](https://github.com/charliemr99/charlies-stack/releases).
Verify and extract the Codex archive, then preview all six entries:

```bash
shasum -a 256 -c charlies-stack-codex-v2.0.0.tar.gz.sha256
tar -xzf charlies-stack-codex-v2.0.0.tar.gz
cd charlies-stack
./scripts/install.sh --scope user --harness codex --profile full --dry-run
```

### Project Install

For a project install, this is the safest default because it keeps the skills
with one repository:

```bash
# Codex -> /path/to/project/.agents/skills
./scripts/install.sh --scope project --project-dir /path/to/project \
  --harness codex --workflow charlies-workflow --dry-run
```

### User Install

Use an explicit user install to make the workflow available across projects:

```bash
./scripts/install.sh --scope user --harness codex \
  --skill charlies-workflow --dry-run
```

Codex user installs use `~/.agents/skills`. Remove `--dry-run` only after reviewing
the target, affected consumers and resolved dependencies.

### Selective Install

Repeat `--skill` for a selective install. Bundled dependencies are added
automatically:

```bash
./scripts/install.sh --scope project --project-dir /path/to/project \
  --harness codex --skill hallmark --skill emil-design-eng --dry-run
```

Use `--target-dir /explicit/skills/path` for a custom destination. Running
without a project, user, or custom destination is rejected. Without a selector
the installer keeps the historical 13 skills. Use repeatable `--workflow NAME`
for a direct entry without adding an optional router.

Profiles use `--profile NAME` instead of listing entries. The profiles
are `developer` (engineering), `advanced-developer` (experimental Mode),
`creator` (content), `filmmaker` (Tatirou), `social` (publishing), and `full`
(compatible entries). They add Stack; installing Mode does not opt into
delegation. Only use profiles shipped in `profiles/` for your release.
Review exclusions before applying.

Every successful install writes a receipt under
`<skills-root>/.charlies-workflow-skills/receipt.json`. With a v2 receipt,
add selections incrementally; repeating the same install is a no-op.
To replace an unowned copy, name that unit explicitly with `--skill NAME`
or `--workflow NAME` and preview `--force`. A workflow or profile does not authorize overwriting
its dependencies. The installer backs up approved replacements.
Each installed skill also carries package license, third-party notice, and
manifest provenance files so selective copies remain self-describing.

### Inspect, Update and Recover

Run doctor first. Resolve duplicate names, missing backups or modified copies
before updating. Doctor does not prove harness discovery. For v1 receipts
follow the [migration guide](docs/migration.md) before changing selections.

```bash
./scripts/doctor.sh --scope project --project-dir ../my-project --harness codex
./scripts/update.sh --scope project --project-dir ../my-project --harness codex \
  --workflow charlies-workflow --dry-run
```

Review shared consumers, then apply without `--dry-run` and keep the printed
transaction ID. Stop concurrent writes. Use **one** of these commands on
the same destination: recover an interrupted write or roll back a completed
transaction. Neither accepts selectors or `--dry-run`. Run doctor again.

```bash
./scripts/update.sh --scope project --project-dir ../my-project --harness codex --recover ID
./scripts/update.sh --scope project --project-dir ../my-project --harness codex --rollback ID
```

### Uninstall

Use the same scope, or point directly to the receipted skills root:

```bash
./scripts/uninstall.sh --scope project --project-dir /path/to/project \
  --harness codex --workflow charlies-workflow --dry-run

./scripts/uninstall.sh --target-dir /explicit/skills/path --all --dry-run
```

With v2, no selector previews only; `--all` removes the whole selection.
With v1, no selector **removes** the managed selection. With v2, removing a
profile or workflow preserves other direct selections and shared dependencies.
The last consumer restores any verified original. Reconcile local changes
before retrying a blocked removal.

## Use

Start a new Codex session in the intended project. Use `$charlies-stack`
to route a request or invoke an installed entry directly. The router is optional.

```text
$charlies-stack Fix the registration flow and then prepare a short video demo.
$charlies-content-workflow Research a benchmark Reel. Stop at the shot list.
$tatirous-content-workflow Edit the supplied takes into an editable Studio project.
```

Stack selects only verified installed entries. If the next workflow is
missing, it explains what to install and stops. A finished video does not
authorize an upload. Publishing in this package is a local simulation.

```text
$charlies-workflow Add team invitations to this existing application.
```

Override automatic track selection only when needed:

```text
$charlies-workflow
Track: project

Create an MVP for independent consultants to collect client approvals.
```

Track, tier, helper loading and proof scope are automatic; no Small or efficiency
flag is required. Small Feature Track uses a concise brief and separate plan in
conversation. Medium/Complex keep separate approved specs and implementation
plans while reusing grounded facts and one evidence ledger. Helpers load for a
concrete need, and unchanged proof is reused with its tested identity preserved.
Security/permissions/payment risk, RED/GREEN for behavior, responsive UI checks,
documentation and exact-HEAD review remain required.

Interactive work stops for approval of the final spec before planning, except
when a complete Small request already includes explicit execution authorization.
Autonomous work records approval evidence and preserves the same ordered gates
without routine check-ins.

Durable decisions enter canonical documentation before the review candidate is
frozen. Ignored run artifacts remain available through publication and required
child checkpoints; terminal cleanup preserves any evidence linked in the handoff.

## Optional Integrations

Hallmark is bundled for suitable expressive visual work. **Automatic Ponytail Routing**
can use the separately installed
[Ponytail plugin](https://github.com/DietrichGebert/ponytail) for scoped
simplicity guidance and diff review; `ultra` and repo-wide audit remain
explicit choices.

See [compatibility and evidence boundaries](docs/compatibility.md) for harness
roots, invocation policy, Hallmark network behavior, and current proof status.

## Validate

For an installed archive, use `./scripts/doctor.sh --scope user --harness codex`
or the matching project scope. The development checks below require a source
checkout: `git clone https://github.com/charliemr99/charlies-stack.git`.

For repository checks use Git, uv/uvx, Python 3.11+, FFprobe and FFmpeg
with `drawtext` and `libx264`. These checks don't require model access.
The separate Studio render needs Node 22+, a local HyperFrames CLI and
Chrome. Set `HYPERFRAMES_CLI` and `HYPERFRAMES_BROWSER_PATH` if the tools
aren't on PATH. See the [release checklist](docs/release-checklist.md).

```bash
uv run --with pyyaml ./scripts/validate.sh
uv run --with pyyaml python scripts/test_eval_stack.py
uv run --with pyyaml python scripts/eval-stack.py --check-readme
uv run --with pyyaml python scripts/eval-stack.py --dry-run
```

After catalog changes regenerate the table with
`python3 scripts/eval-stack.py --write-readme`. The Stack dry run lists
requirements, not measured results. See the [release checklist](docs/release-checklist.md).

Normal validation includes a deterministic contract proof of the complete
lifecycle plus unit tests for the real-run adapters. It does not call a model.
The following **Behavioral Smoke Evaluations** and lifecycle commands are
separate, opt-in engineering tools, not Stack validation:

```bash
python3 scripts/eval-workflow.py --help
# Optional model-driven comparison:
python3 scripts/eval-workflow.py --compare-control
```

The maintainer-only lifecycle evaluator uses a private immutable fixture,
consumes Codex or Claude subscription capacity, creates a real draft PR, runs
an independent browser oracle, and keeps transcripts under ignored `output/`:

```bash
python3 scripts/eval-full-lifecycle.py --harness codex \
  --repo-dir /path/to/charlies-workflow-e2e-fixture
python3 scripts/eval-full-lifecycle.py --harness claude \
  --repo-dir /path/to/charlies-workflow-e2e-fixture
```

The evaluator runs a pinned Decant release automatically. A global install is
optional for interactive analysis:

```bash
npm install --global @dosu/decant@0.4.0
decant --version
```

See [cross-harness E2E telemetry](docs/e2e-validation.md) for the contract,
per-turn models, time, tokens, cache activity, cost reconciliation, tool calls,
delivery footprint, and interpretation limits.

## License

GreenByte Studios packaging and Charlie-authored skill bodies are MIT licensed.
Vendored skills keep their original terms. See [LICENSE](LICENSE) and
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
