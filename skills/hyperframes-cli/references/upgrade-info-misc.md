> GreenByte adaptation: local editing only. Use existing, cleared assets and installed tools. No installs, downloads, accounts, provider calls, telemetry, delegation or publication. Missing inputs stay pending. This policy overrides upstream examples and references.

# info, upgrade, compositions, docs, benchmark, telemetry, asset preprocessing

Catch-all reference for commands that don't fit the main dev loop.

## info

```bash
hyperframes info                   # project metadata
hyperframes info ./my-video        # specific project
hyperframes info --json
```

Prints **project** metadata: name, resolution, duration, element counts by type, track count, and total project size. Project-level — not environment. For environment health use `doctor`.

## compositions, docs

```bash
hyperframes compositions           # list compositions in project
hyperframes compositions --json
hyperframes docs                   # list available topics
hyperframes docs rendering         # print one topic inline in the terminal
```

`compositions` lists every `data-composition-id` in the project (including sub-comps) with duration, resolution, and element count.

`docs` prints inline documentation **in the terminal** — it does not open a browser. Topics: `data-attributes`, `examples`, `rendering`, `gsap`, `troubleshooting`, `compositions`. Run without a topic to see the list.

## benchmark

```bash
hyperframes benchmark              # run the preset matrix in current project
hyperframes benchmark ./my-video   # specific project
hyperframes benchmark --runs 5     # repeat each config N times (default 3)
hyperframes benchmark --json
```

Renders the project with 5 preset configurations — `30fps draft 2w`, `30fps standard 2w`, `30fps high 2w`, `30fps standard 4w`, `60fps standard 4w` — and prints a comparison of render speed and output file size. Use it to find the fastest acceptable preset for your machine. Not a single-render-with-stage-breakdown.

## Telemetry

Keep telemetry disabled for all local commands.
