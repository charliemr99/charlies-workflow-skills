#!/usr/bin/env python3
"""Validate and resolve relationships in the bundled Agent Skills package."""

from __future__ import annotations

import json
import re
from collections.abc import Iterable
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
HARNESSES = ("codex", "claude", "cursor")
PUBLIC_ROOTS = ("skills", "workflows")
SKILL_NAME_PATTERN = re.compile(r"^[a-z0-9][a-z0-9-]*$")
LINK_PATTERN = re.compile(r"!?\[[^\]]*\]\(([^)]+)\)")
REFERENCE_LINK_PATTERN = re.compile(
    r"(?m)^[ \t]{0,3}\[[^\]]+\]:[ \t]*(<[^>\n]+>|\S+)"
)
PACKAGE_VERSION_PATTERN = re.compile(r"^\d+\.\d+\.\d+$")
EXTERNAL_SCHEMES = {"http", "https", "mailto"}
ACTIVATION_ROLES = {"explicit-entry", "routed-helper", "standalone-helper"}
OWNERSHIP_TYPES = {
    "greenbyte-authored",
    "third-party",
    "third-party-adapted",
    "third-party-derived",
}
SOURCE_TYPES = {
    "repository-owned",
    "upstream",
    "upstream-adapted",
    "upstream-derived",
}


def load_manifest(root: Path = ROOT) -> dict[str, Any]:
    path = root / "manifest.json"
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise AssertionError(f"{path}: invalid manifest: {error}") from error
    if not isinstance(document, dict):
        raise AssertionError(f"{path}: manifest must be an object")
    return document


def _legacy_entry(entry: dict[str, Any]) -> dict[str, Any]:
    activation = entry.get("activation", {})
    workflow = isinstance(activation, dict) and activation.get("role") == "explicit-entry"
    dependencies = entry.get("dependencies")
    if isinstance(dependencies, dict):
        dependencies = {**dependencies, "external_required": []}
    return {
        **entry,
        "kind": "workflow" if workflow else "helper",
        "package_path": f"skills/{entry['name']}",
        "harnesses": list(HARNESSES),
        "capabilities": [],
        "resources": [],
        "routing": {},
        "dependencies": dependencies,
    }


def _check_package_path(entry: dict[str, Any]) -> str:
    name = entry["name"]
    if not isinstance(name, str) or not SKILL_NAME_PATTERN.fullmatch(name):
        raise AssertionError(f"unsafe skill name: {name}")
    path = entry.get("package_path", f"skills/{name}")
    if path not in (f"skills/{name}", f"workflows/{name}"):
        raise AssertionError(f"{name}: invalid package_path: {path}")
    if entry.get("kind") == "helper" and path.startswith("workflows/"):
        raise AssertionError(f"{name}: invalid package_path for helper")
    return path


def _check_catalog_fields(entry: dict[str, Any]) -> None:
    name = entry["name"]
    kind = entry.get("kind")
    if kind not in ("workflow", "helper"):
        raise AssertionError(f"{name}: invalid public kind")
    activation = entry.get("activation")
    if not isinstance(activation, dict) or (
        (activation.get("role") == "explicit-entry") != (kind == "workflow")
    ):
        raise AssertionError(f"{name}: activation role does not match kind")
    if "package_path" not in entry:
        raise AssertionError(f"{name}: missing package_path")
    for field in ("harnesses", "capabilities", "resources"):
        values = entry.get(field)
        if not isinstance(values, list) or not all(
            isinstance(value, str) and value.strip() for value in values
        ):
            raise AssertionError(f"{name}: {field} must be a list of strings")
    harnesses = entry["harnesses"]
    if not harnesses or set(harnesses).difference(HARNESSES):
        raise AssertionError(f"{name}: invalid harnesses")
    if not isinstance(entry.get("routing"), dict):
        raise AssertionError(f"{name}: routing must be an object")
    if kind == "workflow" and activation.get("implicit") is not False:
        raise AssertionError(f"{name}: explicit-entry requires implicit false")
    for resource in entry["resources"]:
        path = Path(resource)
        if (
            len(path.parts) < 2
            or path.parts[0] != "packages"
            or ".." in path.parts
            or path.as_posix() != resource
            or "\\" in resource
        ):
            raise AssertionError(f"{name}: invalid private resource: {resource}")
    dependencies = entry.get("dependencies")
    if not isinstance(dependencies, dict):
        raise AssertionError(f"{name}: dependencies must be an object")
    required = dependencies.get("external_required")
    if not isinstance(required, list) or not all(
        isinstance(item, dict)
        and all(
            isinstance(item.get(key), str) and item[key].strip()
            for key in ("name", "version")
        )
        for item in required
    ):
        raise AssertionError(f"{name}: external_required needs name and version")


def catalog(manifest: dict[str, Any]) -> dict[str, Any]:
    """Index public units without using upstream paths as local sources."""
    version = manifest.get("schema_version")
    if type(version) is not int or version not in (1, 2):
        raise AssertionError("manifest schema_version must be 1 or 2")
    entries = manifest.get("skills")
    if not isinstance(entries, list):
        raise AssertionError("manifest skills must be a list")
    by_name: dict[str, dict[str, Any]] = {}
    for entry in entries:
        if not isinstance(entry, dict) or not isinstance(entry.get("name"), str):
            raise AssertionError("every manifest skill must be an object with a name")
        name = entry["name"]
        if name in by_name:
            raise AssertionError(f"duplicate manifest skill: {name}")
        if version == 1:
            fields = {"kind", "package_path", "harnesses", "capabilities", "routing", "resources"}
            if fields.intersection(entry) or "external_required" in entry.get("dependencies", {}):
                raise AssertionError(f"{name}: v2 constraints require schema_version 2")
            entry = _legacy_entry(entry)
        else:
            _check_catalog_fields(entry)
        _check_package_path(entry)
        by_name[name] = entry
    if "charlies-stack" in by_name:
        for name, entry in by_name.items():
            if entry["kind"] != "workflow":
                continue
            rule = entry["routing"]
            if not isinstance(rule.get("maturity"), str) or not rule["maturity"].strip():
                raise AssertionError(f"{name}: missing routing maturity")
            for field in ("deliverables", "positive", "negative", "inputs", "outputs",
                          "limits", "optional_capabilities"):
                values = rule.get(field)
                empty_ok = field == "optional_capabilities" or (
                    field == "deliverables" and name == "charlies-stack"
                )
                if (not isinstance(values, list) or (not values and not empty_ok)
                        or not all(isinstance(v, str) and v.strip() for v in values)):
                    raise AssertionError(f"{name}: invalid routing {field}")
    return {"entries": by_name}


def _checked_source(root: Path, relative: str) -> Path:
    # A symlink safe in the checkout can escape after copying to a flat target.
    path = root
    parts = Path(relative).parts
    for part in parts:
        path = path / part
        if path.is_symlink():
            raise AssertionError(f"source may not be a symlink: {path}")
    if path.is_dir():
        for child in path.rglob("*"):
            if child.is_symlink():
                raise AssertionError(f"source may not contain a symlink: {child}")
            if (
                parts[0] in PUBLIC_ROOTS
                and child.name.lower() == "skill.md"
                and child.parent != path
            ):
                raise AssertionError(f"public unit exposes nested SKILL.md: {child}")
    return path


def source_dir(root: Path, entry: dict[str, Any]) -> Path:
    """Return the checkout directory for a public unit, never its provenance."""
    return _checked_source(root, _check_package_path(entry))


def resolve_bundled_closure(
    manifest: dict[str, Any], requested: Iterable[str]
) -> list[str]:
    by_name = catalog(manifest)["entries"]
    ordered: list[str] = []
    visited: set[str] = set()
    active: set[str] = set()
    active_path: list[str] = []

    def visit(name: str) -> None:
        if name not in by_name:
            raise AssertionError(f"unknown requested skill: {name}")
        if name in active:
            cycle_start = active_path.index(name)
            cycle = [*active_path[cycle_start:], name]
            raise AssertionError(f"dependency cycle: {' -> '.join(cycle)}")
        if name in visited:
            return

        active.add(name)
        active_path.append(name)
        dependencies = by_name[name].get("dependencies")
        if not isinstance(dependencies, dict):
            raise AssertionError(f"{name}: dependencies must be an object")
        bundled = dependencies.get("bundled")
        if not isinstance(bundled, list) or not all(
            isinstance(dependency, str) for dependency in bundled
        ):
            raise AssertionError(f"{name}: bundled dependencies must be strings")
        for dependency in sorted(bundled):
            if dependency not in by_name:
                raise AssertionError(
                    f"{name}: missing bundled dependency {dependency}"
                )
            visit(dependency)
        active_path.pop()
        active.remove(name)
        visited.add(name)
        ordered.append(name)

    for requested_name in requested:
        visit(requested_name)
    return ordered


def validate_entry(root: Path, entry: dict[str, Any]) -> Path:
    """Validate one catalog unit and return its source before staging."""
    name = entry["name"]
    required_fields = {
        "category",
        "ownership",
        "license",
        "adapted",
        "activation",
        "dependencies",
        "required_resources",
        "source",
    }
    missing = sorted(required_fields - set(entry))
    if missing:
        raise AssertionError(f"{name}: manifest fields missing {missing}")
    if not isinstance(entry["license"], str) or not entry["license"].strip():
        raise AssertionError(f"{name}: license must be a non-empty string")
    if not isinstance(entry["adapted"], bool):
        raise AssertionError(f"{name}: adapted must be a boolean")
    ownership = entry["ownership"]
    if ownership not in OWNERSHIP_TYPES:
        raise AssertionError(f"{name}: invalid ownership")

    activation = entry["activation"]
    if not isinstance(activation, dict):
        raise AssertionError(f"{name}: activation must be an object")
    if activation.get("role") not in ACTIVATION_ROLES:
        raise AssertionError(f"{name}: invalid activation role")
    if not isinstance(activation.get("implicit"), bool):
        raise AssertionError(f"{name}: activation.implicit must be a boolean")
    role = activation["role"]
    implicit = activation["implicit"]
    if role == "explicit-entry" and implicit is not False:
        raise AssertionError(f"{name}: explicit-entry requires implicit false")
    if role == "routed-helper" and implicit is not True:
        raise AssertionError(f"{name}: routed-helper requires implicit true")

    dependencies = entry["dependencies"]
    if not isinstance(dependencies, dict):
        raise AssertionError(f"{name}: dependencies must be an object")
    for key in ("bundled", "external_optional"):
        values = dependencies.get(key)
        if not isinstance(values, list) or not all(
            isinstance(value, str) and value for value in values
        ):
            raise AssertionError(f"{name}: dependencies.{key} must be strings")

    source = entry["source"]
    if not isinstance(source, dict) or source.get("type") not in SOURCE_TYPES:
        raise AssertionError(f"{name}: source must identify its type")
    source_type = source["type"]
    if source_type == "repository-owned" and ownership != "greenbyte-authored":
        raise AssertionError(
            f"{name}: repository-owned source requires greenbyte-authored ownership"
        )
    if source_type != "repository-owned" and ownership == "greenbyte-authored":
        raise AssertionError(
            f"{name}: greenbyte-authored ownership requires repository-owned source"
        )
    ownership_contracts = {
        "third-party": ("upstream", False),
        "third-party-adapted": ("upstream-adapted", True),
        "third-party-derived": ("upstream-derived", True),
    }
    if ownership in ownership_contracts:
        expected_source, expected_adapted = ownership_contracts[ownership]
        if source_type != expected_source or entry["adapted"] is not expected_adapted:
            raise AssertionError(
                f"{name}: ownership {ownership} requires source type "
                f"{expected_source} and adapted={str(expected_adapted).lower()}"
            )
    if source_type.startswith("upstream") and not any(
        isinstance(source.get(locator), str) and source[locator].strip()
        for locator in ("repository", "package")
    ):
        raise AssertionError(
            f"{name}: upstream source requires a repository or package"
        )
    if isinstance(source.get("repository"), str):
        commit = source.get("commit")
        if not isinstance(commit, str) or not re.fullmatch(r"[0-9a-f]{40}", commit):
            raise AssertionError(
                f"{name}: upstream repository requires an immutable commit"
            )
    if isinstance(source.get("package"), str):
        version = source.get("version")
        if not isinstance(version, str) or not version.strip():
            raise AssertionError(
                f"{name}: upstream package requires an immutable version"
            )
    source_path = source.get("path")
    if isinstance(source_path, str) and Path(source_path).is_absolute():
        raise AssertionError(f"{name}: machine-local source path is forbidden")

    resources = entry["required_resources"]
    if not isinstance(resources, list) or not all(
        isinstance(resource, str) and resource for resource in resources
    ):
        raise AssertionError(f"{name}: required_resources must be strings")
    skill_root = source_dir(root, entry)
    for resource in entry["resources"]:
        private = _checked_source(root, resource)
        if not private.is_file() and not private.is_dir():
            raise AssertionError(f"{name}: missing private resource: {resource}")
    for resource in resources:
        relative = Path(resource)
        if relative.is_absolute() or ".." in relative.parts:
            raise AssertionError(
                f"{name}: required resource escapes skill root: {resource}"
            )
        if not (skill_root / relative).is_file():
            raise AssertionError(
                f"{name}: required resource is missing or not a file: {resource}"
            )
    return skill_root


def validate_manifest_graph(root: Path = ROOT) -> None:
    manifest = load_manifest(root)
    if "schema_version" not in manifest:
        raise AssertionError("missing manifest schema_version")
    package_version = manifest.get("package_version")
    if not isinstance(package_version, str) or not PACKAGE_VERSION_PATTERN.fullmatch(
        package_version
    ):
        raise AssertionError("manifest package_version must be semantic x.y.z")

    by_name = catalog(manifest)["entries"]
    skill_directories = {}
    for directory in PUBLIC_ROOTS:
        base = root / directory
        if base.is_symlink():
            raise AssertionError(f"source may not be a symlink: {base}")
        if base.is_dir():
            for path in base.iterdir():
                if path.is_symlink():
                    raise AssertionError(f"source may not be a symlink: {path}")
                if path.is_dir():
                    skill_directories[path.relative_to(root).as_posix()] = path
    missing_skill_files = sorted(
        name
        for name, path in skill_directories.items()
        if not (path / "SKILL.md").is_file()
    )
    if missing_skill_files:
        raise AssertionError(
            f"skill directories missing SKILL.md: {missing_skill_files}"
        )
    directory_names = set(skill_directories)
    manifest_names = {entry["package_path"] for entry in by_name.values()}
    if manifest_names != directory_names:
        missing = sorted(directory_names - manifest_names)
        extra = sorted(manifest_names - directory_names)
        raise AssertionError(
            "manifest and skill directories differ: "
            f"missing manifest entries={missing}, missing directories={extra}"
        )

    for entry in by_name.values():
        validate_entry(root, entry)
    resolve_bundled_closure(manifest, by_name)


def _link_target(raw_target: str) -> str:
    target = raw_target.strip()
    if target.startswith("<") and target.endswith(">"):
        target = target[1:-1]
    elif " " in target:
        target = target.split(" ", 1)[0]
    return unquote(target)


def validate_markdown_links(root: Path = ROOT) -> None:
    resolved_root = root.resolve()
    for markdown in sorted(root.rglob("*.md")):
        parts = markdown.relative_to(root).parts
        if len(parts) >= 3 and parts[0] in PUBLIC_ROOTS:
            boundary = (root / parts[0] / parts[1]).resolve()
            boundary_label = "skill root"
        else:
            boundary = resolved_root
            boundary_label = "package root"

        content = markdown.read_text(encoding="utf-8")
        matches = [
            *LINK_PATTERN.finditer(content),
            *REFERENCE_LINK_PATTERN.finditer(content),
        ]
        for match in matches:
            target = _link_target(match.group(1))
            if not target or target.startswith("#"):
                continue
            parsed = urlsplit(target)
            if parsed.scheme in EXTERNAL_SCHEMES or target.startswith("//"):
                continue
            relative_path = parsed.path
            if not relative_path:
                continue
            candidate = (markdown.parent / relative_path).resolve()
            try:
                candidate.relative_to(boundary)
            except ValueError as error:
                raise AssertionError(
                    f"{markdown}: link escapes {boundary_label}: {target}"
                ) from error
            if not candidate.exists():
                raise AssertionError(f"{markdown}: missing link target: {target}")


def validate_activation_policies(root: Path = ROOT) -> None:
    try:
        import yaml
    except ModuleNotFoundError as error:
        raise AssertionError(
            "PyYAML is required to validate agents/openai.yaml activation policy"
        ) from error

    manifest = load_manifest(root)
    for name, entry in catalog(manifest)["entries"].items():
        expected_implicit = entry["activation"]["implicit"]
        metadata_path = source_dir(root, entry) / "agents" / "openai.yaml"
        document: Any = None
        if metadata_path.is_file():
            document = yaml.safe_load(metadata_path.read_text(encoding="utf-8"))
        policy = document.get("policy") if isinstance(document, dict) else None
        actual = (
            policy.get("allow_implicit_invocation")
            if isinstance(policy, dict)
            else None
        )
        if expected_implicit is False and actual is not False:
            raise AssertionError(
                f"{name}: explicit activation requires agents/openai.yaml policy"
            )
        if expected_implicit is True and actual is False:
            raise AssertionError(
                f"{name}: routed helper may not disable implicit invocation"
            )


def validate_all(root: Path = ROOT) -> None:
    validate_manifest_graph(root)
    validate_markdown_links(root)
    validate_activation_policies(root)
