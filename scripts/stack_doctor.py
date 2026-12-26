"""Read-only package diagnostics and conservative receipt-only migration."""

from __future__ import annotations

import argparse
import json
import re
import runpy
import shutil
import uuid
from functools import lru_cache
from pathlib import Path
from typing import Any

from skill_relationships import catalog, load_manifest, resolve_bundled_closure


Doc = dict[str, Any]
ROOT = Path(__file__).resolve().parents[1]
STATE = ".charlies-workflow-skills"
CONTENT = "charlies-content-workflow"
HARNESSES = ("codex", "claude", "cursor")
NAME = re.compile(r"[a-z0-9][a-z0-9-]*")
DIGEST = re.compile(r"[a-f0-9]{64}")


@lru_cache(maxsize=1)
def _installer() -> Doc:
    # Reuse the CLI's destination rules without running its main function.
    return runpy.run_path(str(Path(__file__).with_name("skill-package.py")))


def _digest(path: Path) -> str:
    try:
        from stack_state import tree_digest
    except ModuleNotFoundError as error:
        if error.name != "stack_state":
            raise
        tree_digest = _installer()["tree_digest"]
    return tree_digest(path)


def _names(value: Any) -> bool:
    return isinstance(value, list) and all(
        isinstance(name, str) and NAME.fullmatch(name) for name in value
    )


def _receipt(target: Path) -> tuple[Doc, list[str]]:
    state = target / STATE
    path = state / "receipt.json"
    if target.is_symlink() or state.is_symlink() or path.is_symlink():
        return {}, ["unsafe-receipt"]
    if (target.exists() and not target.is_dir()) or (state.exists() and not state.is_dir()):
        return {}, ["invalid-destination"]
    if not path.exists():
        return {}, ["missing-receipt"]
    if not path.is_file():
        return {}, ["invalid-receipt"]
    try:
        receipt = json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        return {}, ["invalid-receipt"]
    if not isinstance(receipt, dict):
        return {}, ["invalid-receipt"]
    if receipt.get("target_dir") != str(target):
        return {}, ["target-mismatch"]
    records = receipt.get("skills")
    requested = receipt.get("requested_skills")
    resolved = receipt.get("resolved_skills")
    version = receipt.get("schema_version")
    if (
        type(version) is not int or version not in (1, 2)
        or receipt.get("package") != load_manifest()["name"]
        or receipt.get("scope") not in ("custom", "user", "project")
        or receipt.get("harness") not in HARNESSES
        or not all(isinstance(receipt.get(key), str) and receipt[key]
                   for key in ("run_id", "installed_at", "package_version"))
        or not re.fullmatch(r"[a-zA-Z0-9_-]+", receipt["run_id"])
        or "uninstall_status" in receipt
        or not isinstance(records, list) or not records
        or not _names(requested) or (version == 1 and not requested)
        or not _names(resolved) or len(resolved) != len(set(resolved))
        or not set(requested).issubset(resolved)
        or any(not isinstance(record, dict) for record in records)
        or [record.get("name") for record in records] != resolved
    ):
        return {}, ["incomplete-receipt"]
    return receipt, []


def _backup_valid(target: Path, receipt: Doc, record: Doc) -> bool:
    if "backup_path" not in record or "backup_digest" not in record:
        return False
    if record.get("action") == "created":
        if receipt["schema_version"] == 1:
            # A partial record must not strand an original on uninstall.
            original = target / STATE / "backups" / receipt["run_id"] / record["name"]
            if (original.parent.parent.is_symlink() or original.parent.is_symlink()
                    or original.is_symlink() or original.exists()):
                return False
        return record.get("backup_path") is None and record.get("backup_digest") is None
    if record.get("action") != "replaced":
        return False
    value = record.get("backup_path")
    digest = record.get("backup_digest")
    if not isinstance(value, str) or not isinstance(digest, str) or not DIGEST.fullmatch(digest):
        return False
    parts = Path(value).parts
    if (len(parts) != 4 or parts[:2] != (STATE, "backups") or parts[2] == ".."
            or parts[3] != record["name"]
            or (receipt["schema_version"] == 1 and parts[2] != receipt["run_id"])):
        return False
    backup = target / value
    return (not backup.parent.parent.is_symlink() and not backup.parent.is_symlink()
            and not backup.is_symlink() and backup.is_dir() and _digest(backup) == digest)


def _check(target: Path) -> tuple[Doc, list[str], list[str]]:
    receipt, conflicts = _receipt(target)
    drift = []
    for record in receipt.get("skills", []):
        name = record["name"]
        for key in ("installed_digest", "source_digest"):
            value = record.get(key)
            if not isinstance(value, str) or not DIGEST.fullmatch(value):
                conflicts.append(f"{name}: invalid {key}")
        try:
            if not _backup_valid(target, receipt, record):
                conflicts.append(f"{name}: invalid backup")
        except (OSError, RuntimeError, ValueError):
            conflicts.append(f"{name}: unreadable backup")
        installed = target / name
        try:
            matches = (
                not installed.is_symlink() and installed.is_dir()
                and not (installed / "SKILL.md").is_symlink()
                and (installed / "SKILL.md").is_file()
                and _digest(installed) == record.get("installed_digest")
            )
        except (OSError, RuntimeError, ValueError):
            matches = False
        if not matches:
            drift.append(name)
            conflicts.append(f"{name}: missing or modified")
    return receipt, conflicts, drift


def _explicit_adapter(root: Path, harness: str) -> bool:
    # Check only the package's canonical forms. Never follow metadata links.
    if harness == "codex":
        path = root / "agents/openai.yaml"
        if path.parent.is_symlink() or path.is_symlink() or not path.is_file():
            return False
        text = path.read_text(encoding="utf-8")
        return (len(re.findall(r"(?m)^policy:", text)) == 1
                and len(re.findall(r"(?m)^\s*allow_implicit_invocation:", text)) == 1
                and bool(re.search(r"(?m)^policy:\s*\n  allow_implicit_invocation: false\s*$", text)))
    lines = (root / "SKILL.md").read_text(encoding="utf-8").splitlines()
    if not lines or lines[0] != "---" or "---" not in lines[1:]:
        return False
    header = lines[1:lines.index("---", 1)]
    return [line for line in header if line.startswith("disable-model-invocation:")] == [
        "disable-model-invocation: true"
    ]


def _other_roots(target: Path, harness: str) -> set[Path]:
    relative = ".claude/skills" if harness == "claude" else ".agents/skills"
    home = Path.home().resolve()
    roots = {home / relative}
    if harness == "codex":
        roots.add(home / ".codex/skills")
    if target in roots:
        roots.add(Path.cwd() / relative)
    return roots - {target}


def _unit_version(receipt: Doc, record: Doc) -> str | None:
    # Only v1 installations necessarily belong to a single release.
    if receipt["schema_version"] == 1:
        return receipt["package_version"]
    return record.get("package_version")


def _installed_entry(target: Path, receipt: Doc, record: Doc) -> Doc:
    """Read only from a digest-verified tree, never through a metadata link."""
    path = target / record["name"] / "PACKAGE_MANIFEST.json"
    version = _unit_version(receipt, record)
    if not version or path.is_symlink() or not path.is_file():
        return {}
    try:
        manifest = json.loads(path.read_text(encoding="utf-8"))
        if (not isinstance(manifest, dict) or manifest.get("name") != receipt["package"]
                or manifest.get("package_version") != version):
            return {}
        entry = catalog(manifest)["entries"].get(record["name"], {})
        dependencies = entry.get("dependencies")
        if not isinstance(dependencies, dict) or not _names(dependencies.get("bundled")):
            return {}
        return entry
    except (OSError, ValueError, AssertionError, TypeError):
        return {}


def _attribution(entry: Doc) -> Doc:
    return {key: entry.get(key) for key in ("source", "license", "ownership", "capabilities")}


def _diagnose(target: Path, harness: str | None, manifest: Doc) -> tuple[Doc, Doc, Doc]:
    receipt, conflicts, drift = _check(target)
    if receipt and manifest.get("name", receipt["package"]) != receipt["package"]:
        conflicts.append("package-mismatch")
    recorded = receipt.get("harness")
    harness = harness or recorded or "codex"
    current = {entry["name"]: entry for entry in manifest["skills"]}
    managed = set(receipt.get("resolved_skills", []))
    manual = set()
    if not target.is_symlink() and target.is_dir():
        for child in target.iterdir():
            if child.name in managed or not NAME.fullmatch(child.name):
                continue
            if child.name in current or (not child.is_symlink() and (child / "SKILL.md").is_file()):
                manual.add(child.name)

    others = _other_roots(target, harness)
    duplicates = sorted(
        name for name in managed | manual
        if any((root / name).is_symlink() or (root / name / "SKILL.md").is_file()
               for root in others)
    )
    conflicts.extend(f"{name}: duplicate root" for name in duplicates if name in managed)
    incompatible = []
    details = {}
    installed = {}
    for record in receipt.get("skills", []):
        name = record["name"]
        entry = current.get(name)
        metadata = {} if name in drift else _installed_entry(target, receipt, record)
        if metadata:
            installed[name] = metadata
        details[name] = {
            "package_version": _unit_version(receipt, record),
            **_attribution({**record, **metadata}),
            "metadata_source": "installed-manifest" if metadata else "receipt",
            "catalogued": bool(entry),
            "catalog": _attribution(entry) if entry else None,
        }
        if name in drift:
            continue
        entry = metadata or entry or {}
        compatible = harness in entry.get("harnesses", HARNESSES)
        if entry.get("activation", {}).get("implicit") is False:
            try:
                compatible = compatible and _explicit_adapter(target / name, harness)
            except (OSError, UnicodeError):
                compatible = False
        if not compatible:
            incompatible.append(name)
            conflicts.append(f"{name}: incompatible adapter")
    mismatch = recorded is not None and recorded != harness
    if mismatch:
        conflicts.append("harness-mismatch")
    blocked = manual | set(duplicates) | set(drift) | set(incompatible) | (managed - current.keys())
    if mismatch or "package-mismatch" in conflicts:
        blocked.update(managed)
    return receipt, installed, {
        "target_dir": str(target),
        "installation": {
            "managed": bool(receipt),
            "schema_version": receipt.get("schema_version"),
            "package_version": receipt.get("package_version"),
            "catalog_version": manifest.get("package_version"),
        },
        "adapter": {
            "requested": harness, "recorded": recorded,
            "compatible": bool(receipt) and not (mismatch or incompatible or drift),
        },
        "skills": details,
        "manual": sorted(manual),
        "duplicates": duplicates,
        "drift": drift,
        "resolution": {"blocked": sorted(blocked)},
        "conflicts": conflicts,
    }


def inspect_target(target: Path, harness: str) -> Doc:
    _, _, report = _diagnose(target, harness, load_manifest())
    codex = Path.home() / ".codex"
    report["legacy_receipt"] = (codex / "skills" / STATE / "receipt.json").is_file()
    report["mode_receipt"] = (codex / "charlies-stack/installation-receipt.json").is_file()
    report["tools"] = {
        name: shutil.which(name) is not None
        for name in ("ffmpeg", "ffprobe", "hyperframes", "node", "uv")
    }
    report.update(discovery="unverified", execution="unverified")
    return report


def _historical_names() -> set[str]:
    inventory = ROOT / "evals/stack-baseline.json"
    if inventory.is_file():
        return set(json.loads(inventory.read_text(encoding="utf-8"))["legacy_names"])
    try:
        from stack_selection import HISTORICAL
    except ModuleNotFoundError as error:
        if error.name != "stack_selection":
            raise
        # Standalone doctor on the original engineering-only checkout.
        legacy = load_manifest()["skills"]
        if len(legacy) != 13:
            raise ValueError("missing historical engineering inventory")
        return {entry["name"] for entry in legacy}

    return set(HISTORICAL)


def _upgrade(receipt: Doc, manifest: Doc, installed: Doc) -> Doc:
    resolved = receipt["resolved_skills"]
    requested = receipt["requested_skills"]
    if CONTENT in resolved and not _historical_names().issubset(resolved):
        raise ValueError("incomplete legacy content")
    if set(resolve_bundled_closure(manifest, resolved)) != set(resolved):
        raise ValueError("incomplete closure")
    current = {entry["name"]: entry for entry in manifest["skills"]}
    preserved = [name for name in resolved if name not in requested]
    updated = dict(receipt, schema_version=2, profiles={}, preserved_legacy=preserved, skills=[])
    for old in receipt["skills"]:
        name = old["name"]
        metadata = installed.get(name, {})
        entry = metadata or current[name]
        explicit = entry.get("activation", {}).get("role") == "explicit-entry"
        # The legacy content overlay keeps its historical pin, but engineering
        # survives independently through preserved_legacy, not a consumer edge.
        unit = {
            **old,
            "kind": old.get("kind", entry.get("kind", "workflow" if explicit else "helper")),
            "bundled": [] if name == CONTENT else old.get("bundled", entry["dependencies"]["bundled"]),
            "external_required": metadata.get("dependencies", {}).get(
                "external_required", old.get("external_required", [])
            ),
            "package_version": receipt["package_version"],
            "source": metadata.get("source", old.get("source")),
        }
        unit.pop("catalog_digest", None)
        if metadata:
            unit["catalog_digest"] = _installer()["catalog_digest"](metadata)
        updated["skills"].append(unit)

    # A no-selection plan computes P04 consumer edges without staging new files.
    try:
        from stack_selection import plan_change
    except ModuleNotFoundError as error:
        if error.name != "stack_selection":
            raise
        # Standalone preview against the historical checkout: all units are roots.
        graph = {"schema_version": 1, "skills": [
            {"name": unit["name"], "dependencies": {"bundled": unit["bundled"]}}
            for unit in updated["skills"]
        ]}
        closures = {name: resolve_bundled_closure(graph, [name]) for name in resolved}
        for record in updated["skills"]:
            record["consumers"] = sorted(
                root for root, names in closures.items()
                if record["name"] != root and record["name"] in names
            )
        return updated
    plan = plan_change(manifest, updated, {"command": "install", "harness": receipt["harness"]})
    if plan["conflicts"] or plan["operations"]:
        raise ValueError("selection requires changes")
    return plan["next_receipt"]


def plan_migration(target: Path, manifest: Doc) -> Doc:
    receipt, installed, report = _diagnose(target, None, manifest)
    conflicts = report["conflicts"]
    if receipt and receipt["schema_version"] != 1:
        conflicts.append("requires-v1")
    updated = None
    if not conflicts:
        try:
            updated = _upgrade(receipt, manifest, installed)
        except (AssertionError, ValueError) as error:
            conflicts.append(str(error))
    return {"conflicts": conflicts, "operations": [],
            "prior_receipt": receipt, "next_receipt": updated}


def apply_migration(target: Path, manifest: Doc) -> Doc:
    """Recheck live state; never accept a cached plan or overwrite a skill."""
    plan = plan_migration(target, manifest)
    if plan["conflicts"]:
        return dict(plan, applied=False)
    import stack_state

    changes = {
        "id": uuid.uuid4().hex,
        "operations": [],
        "prior_receipt": plan["prior_receipt"],
        "next_receipt": plan["next_receipt"],
    }
    transaction = stack_state.apply_transaction(target, changes)
    return dict(plan, applied=True, transaction=transaction)


def main() -> int:
    parser = argparse.ArgumentParser(description="Inspect a skills destination without writing.")
    parser.add_argument("--scope", choices=("project", "user"))
    parser.add_argument("--project-dir")
    parser.add_argument("--target-dir")
    parser.add_argument("--harness", choices=HARNESSES)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    installer = _installer()
    try:
        target = installer["resolve_target"](args, Path.home())
        report = inspect_target(target, args.harness or "codex")
    except (installer["PackageError"], OSError, AssertionError) as error:
        parser.error(str(error))
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        for key, value in report.items():
            print(f"{key}: {json.dumps(value, sort_keys=True)}")
    return int(bool(report["conflicts"] and report["conflicts"] != ["missing-receipt"]))


if __name__ == "__main__":
    raise SystemExit(main())
