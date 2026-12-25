# Charlie's Mode: private Pstack subset

Source: local Pstack adaptation at `dfb45595d31ea5ab77164703fce60982b64c6ecb`,
subdirectory `pstack`. Its upstream is Lauren Tan's
[cursor/plugins Pstack](https://github.com/cursor/plugins/tree/2776ddd2355d6d6c8747d3964600f28daf62f049/pstack)
0.15.36 at `2776ddd2355d6d6c8747d3964600f28daf62f049`. See the unchanged
[MIT license](LICENSE). The adaptation credits Charlie's Workflow
`87cab0e6b14d8f33abaaef395565c39f8359fd58` for selected approval and QA gates.

Changes relative to the local adaptation:

- Replace the internal workflow index with a private Codex-only dispatch guide.
  Retain autonomous-run, orchestrate, pause-safely and session-pickup. Resolve
  all instructions locally, without other skill, plugin or tool discovery.
- Keep quality gates and run journal. Require explicit delegation, preserve the
  chosen model and effort, and remove session-specific fallback rules.
- Preserve the schema 2 state controller; normalize Git diagnostic locale.
  Replace machine-specific examples and fixture identities in its guide and
  offline protocol tests. Tests stay in the checkout only.
- Exclude other skills, startup scripts, watchers, automations, media, native
  plugin metadata, dependency trees, runtime files and installation state.

The wrapper's `scripts/stack_mode.py` lists every shipped path and pins the
deterministic archive digest. The internal workflow is data, not an additional
installation or a public entry. Private runs and verified resources survive
removal of the wrapper; reinstall the same build to resume an existing run.
