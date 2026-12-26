"""Plan changes without consulting the destination or mutating either input."""

from __future__ import annotations

from typing import Any

from skill_relationships import resolve_bundled_closure

Doc = dict[str, Any]

# The selectorless install contract predates profiles and must not grow with the catalog.
HISTORICAL = [
    "charlies-workflow", "hallmark", "emil-design-eng", "ui-ux-pro-max",
    "doc-it", "pr-title-and-description", "playwright", "playwright-interactive",
    "brainstorming", "writing-plans", "test-driven-development",
    "using-git-worktrees", "subagent-driven-development",
]


def _kind(entry: Doc) -> str:
    if "kind" in entry:
        return entry["kind"]
    return "workflow" if entry["activation"].get("role") == "explicit-entry" else "helper"


def _roots(profile: Doc) -> list[str]:
    return profile["workflows"] + profile["skills"]


def _expand(manifest: Doc, profile: Doc, harness: str, excluded: list[str]) -> Doc:
    entries = {entry["name"]: entry for entry in manifest["skills"]}
    expanded = {"name": profile["name"], "skills": [], "workflows": []}
    for key in ("workflows", "skills"):
        for root in profile[key]:
            closure = resolve_bundled_closure(manifest, [root])
            if key == "workflows" and _kind(entries[root]) != "workflow":
                raise ValueError(f"{root}: --workflow requires a workflow entry")
            unsupported = [name for name in closure
                           if harness not in entries[name].get("harnesses", [harness])]
            if unsupported:
                if profile["name"] == "full":
                    excluded.append(root)
                    continue
                raise ValueError(f"{root}: incompatible with {harness}: {', '.join(unsupported)}")
            expanded[key].append(root)
    return expanded


def _select(manifest: Doc, previous: Doc, request: Doc, excluded: list[str]) -> tuple[Doc, set[str]]:
    command = request["command"]
    direct = set(previous.get("requested_skills", []))
    legacy = set(previous.get("preserved_legacy", []))
    profiles = dict(previous.get("profiles", {}))
    old = {entry["name"]: entry for entry in previous.get("skills", [])}
    workflows = request.get("workflows", [])
    skills = request.get("skills", [])
    names = set(skills + workflows)
    requested_profiles = request.get("profiles", {})
    selected = set()

    if command == "uninstall":
        if request.get("all"):
            direct.clear()
            profiles.clear()
            legacy.clear()
        for name in workflows:
            if old.get(name, {}).get("kind") != "workflow":
                raise ValueError(f"{name}: not an installed workflow")
        for name in names:
            if name in direct:
                direct.remove(name)
            elif name in legacy:
                legacy.remove(name)
            else:
                raise ValueError(f"{name}: not a direct selection; check installed profiles")
        for name in requested_profiles:
            if name not in profiles:
                raise ValueError(f"profile not installed: {name}")
            del profiles[name]
    else:
        harness = request["harness"]
        _expand(manifest, {"name": "", "workflows": workflows, "skills": skills},
                harness, excluded)
        if command == "install":
            direct.update(names)
        elif command == "update":
            if not names <= old.keys() or not requested_profiles.keys() <= profiles.keys():
                raise ValueError("update requires installed selections")
        else:
            raise ValueError(f"unknown command: {command}")
        selected.update(names)
        for name, profile in requested_profiles.items():
            expanded = _expand(manifest, profile, harness, excluded)
            if not _roots(expanded):
                raise ValueError(f"{name}: no compatible selections")
            if command == "install" and name in profiles and expanded != profiles[name]:
                raise ValueError(f"{name}: profile changed; use update --profile {name}")
            profiles[name] = expanded
            selected.update(_roots(expanded))

    return {
        "requested_skills": sorted(direct),
        "profiles": profiles,
        "preserved_legacy": sorted(legacy),
    }, selected


def _inventory(records: dict[str, Doc], selection: Doc) -> tuple[list[str], dict[str, set[str]]]:
    # Keep unrelated roots pinned to their installed graph, even across releases.
    roots = set(selection["requested_skills"] + selection["preserved_legacy"])
    for profile in selection["profiles"].values():
        roots.update(_roots(profile))
    graph = {"schema_version": 1, "skills": [
        {"name": name, "dependencies": {"bundled": record["bundled"]}}
        for name, record in records.items()
    ]}
    resolved = resolve_bundled_closure(graph, sorted(roots))
    consumers = {name: set() for name in resolved}
    for root in roots:
        for dependency in resolve_bundled_closure(graph, [root]):
            if dependency != root:
                consumers[dependency].add(root)
    return resolved, consumers


def plan_change(manifest: Doc, receipt: Doc | None, request: Doc) -> Doc:
    """Profiles map names to definitions (only keys for uninstall).

    The first pass identifies which units to stage. Supplying their digests in
    request['units'] also detects edits made without a release version change.
    """
    previous = receipt or {}
    result = {"operations": [], "next_receipt": receipt, "conflicts": [],
              "affected_consumers": [], "excluded": [], "stage": []}
    if previous and previous.get("package") != manifest["name"]:
        result["conflicts"].append("receipt belongs to another package")
        return result
    if previous and previous.get("harness") != request["harness"]:
        result["conflicts"].append("harness conflict; choose separate destinations")
        return result
    try:
        selection, selected = _select(manifest, previous, request, result["excluded"])
        old = {unit["name"]: unit for unit in previous.get("skills", [])}
        if previous:
            installed, _ = _inventory(old, previous)
            if set(installed) != old.keys():
                raise ValueError("receipt selections do not match installed units")
        records = old.copy()
        entries = {entry["name"]: entry for entry in manifest["skills"]}
        result["stage"] = resolve_bundled_closure(manifest, sorted(selected))
        for name in result["stage"]:
            entry = entries[name]
            records[name] = {
                **old.get(name, {"action": "created", "backup_path": None, "backup_digest": None}),
                "name": name, "kind": _kind(entry), "package_version": manifest["package_version"],
                "source": entry.get("source"), "bundled": entry["dependencies"]["bundled"],
                "external_required": entry["dependencies"].get("external_required", []),
                **request.get("units", {}).get(name, {}),
            }
        resolved, consumers = _inventory(records, selection)
    except (AssertionError, ValueError) as error:
        result["conflicts"].append(str(error))
        return result

    affected = set()
    for name in resolved:
        for requirement in records[name].get("external_required", []):
            external = requirement["name"]
            if external in consumers or external in old:
                result["conflicts"].append(f"{name}: external skill {external} conflicts with managed unit")
        if records[name] != old.get(name):
            action = "install" if name not in old else "update"
            result["operations"].append({"name": name, "action": action})
            if name in old:
                affected.update(consumers[name])
                if request["command"] != "update":
                    result["conflicts"].append(f"{name} changed; use update")
                others = consumers[name] - selected
                if others:
                    result["conflicts"].append(
                        f"{name}: update consumers together: {', '.join(sorted(others))}"
                    )
        records[name] = {**records[name], "consumers": sorted(consumers[name])}

    for name in reversed(previous.get("resolved_skills", [])):
        if name not in consumers:
            action = "restore" if old[name]["backup_path"] else "remove"
            result["operations"].append({"name": name, "action": action})

    result["affected_consumers"] = sorted(affected)
    result["next_receipt"] = {
        **previous, **selection, "schema_version": 2, "harness": request["harness"],
        "package": manifest["name"],
        "resolved_skills": resolved, "skills": [records[name] for name in resolved],
    } if resolved else None
    return result
