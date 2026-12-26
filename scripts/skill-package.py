#!/usr/bin/env python3
"""Install, update and uninstall the bundled skills with receipts and safe rollback."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import stack_state
from skill_relationships import catalog, load_manifest, validate_entry
from stack_selection import Doc, HISTORICAL, plan_change
from stack_state import tree_digest


ROOT = Path(__file__).resolve().parents[1]
SKILLS_ROOT = ROOT / "skills"
PACKAGE_STATE = ".charlies-workflow-skills"
RECEIPT_NAME = "receipt.json"
HARNESSES = ("codex", "claude", "cursor")
SKILL_NAME_PATTERN = re.compile(r"^[a-z0-9][a-z0-9-]*$")
DIGEST_PATTERN = re.compile(r"^[0-9a-f]{64}$")
PACKAGE_DOCUMENTS = {
    "LICENSE": "PACKAGE_LICENSE.txt",
    "THIRD_PARTY_NOTICES.md": "PACKAGE_THIRD_PARTY_NOTICES.md",
    "manifest.json": "PACKAGE_MANIFEST.json",
}


class PackageError(RuntimeError):
    """A user-correctable package operation failure."""


def path_exists(path: Path) -> bool:
    return path.exists() or path.is_symlink()


def remove_path(path: Path) -> None:
    if path.is_symlink() or path.is_file():
        path.unlink()
    elif path.is_dir():
        shutil.rmtree(path)


def resolve_target(args: argparse.Namespace, home: Path) -> Path:
    target_value = getattr(args, "target_dir", None)
    scope = getattr(args, "scope", None)
    project_value = getattr(args, "project_dir", None)
    harness = getattr(args, "harness", None)
    if (ROOT / "CODEX_ONLY").is_file():
        if harness and harness != "codex":
            raise PackageError("This distribution supports Codex only")
        if target_value and not harness:
            # Do not inherit a different adapter from a custom target's receipt.
            args.harness = "codex"

    if target_value:
        if scope or project_value:
            raise PackageError(
                "--target-dir cannot be combined with --scope or --project-dir"
            )
        return Path(target_value).expanduser().resolve()

    if not scope:
        raise PackageError(
            "an explicit destination is required: use --scope project/user "
            "or --target-dir"
        )
    if not harness:
        raise PackageError("--harness is required with --scope")

    if scope == "project":
        if not project_value:
            raise PackageError("--project-dir is required for project scope")
        base = Path(project_value).expanduser().resolve()
    elif scope == "user":
        if project_value:
            raise PackageError("--project-dir is only valid for project scope")
        base = home.expanduser().resolve()
    else:
        raise PackageError(f"unsupported scope: {scope}")

    relative = Path(".claude/skills") if harness == "claude" else Path(
        ".agents/skills"
    )
    return base / relative


def adapt_explicit_skill(skill_root: Path, harness: str, implicit: bool) -> None:
    if harness not in {"claude", "cursor"} or implicit:
        return

    skill_file = skill_root / "SKILL.md"
    content = skill_file.read_text(encoding="utf-8")
    lines = content.splitlines(keepends=True)
    if not lines or lines[0].strip() != "---":
        raise PackageError(f"{skill_file}: missing YAML frontmatter")

    closing = next(
        (index for index, line in enumerate(lines[1:], start=1) if line.strip() == "---"),
        None,
    )
    if closing is None:
        raise PackageError(f"{skill_file}: unterminated YAML frontmatter")

    for index in range(1, closing):
        if lines[index].startswith("disable-model-invocation:"):
            if lines[index].strip() != "disable-model-invocation: true":
                lines[index] = "disable-model-invocation: true\n"
            skill_file.write_text("".join(lines), encoding="utf-8")
            return

    lines.insert(closing, "disable-model-invocation: true\n")
    skill_file.write_text("".join(lines), encoding="utf-8")


def _entry_map(manifest: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {
        entry["name"]: entry
        for entry in manifest["skills"]
        if isinstance(entry, dict) and isinstance(entry.get("name"), str)
    }


def _safe_state_roots(target: Path) -> tuple[Path, Path]:
    state_root = target / PACKAGE_STATE
    if state_root.is_symlink():
        raise PackageError(f"{state_root}: package state may not be a symlink")
    if path_exists(state_root) and not state_root.is_dir():
        raise PackageError(f"{state_root}: package state must be a directory")

    backups_root = state_root / "backups"
    if backups_root.is_symlink():
        raise PackageError(f"{backups_root}: package backups may not be a symlink")
    if path_exists(backups_root) and not backups_root.is_dir():
        raise PackageError(f"{backups_root}: package backups must be a directory")
    return state_root, backups_root


def _safe_backup_path(target: Path, backup_value: str) -> Path:
    relative = Path(backup_value)
    if relative.is_absolute() or ".." in relative.parts:
        raise PackageError(
            f"receipt backup escapes package state: {backup_value}"
        )
    backup = target / relative
    _state_root, backups_root = _safe_state_roots(target)
    backup_root = backups_root.resolve()
    try:
        backup.parent.resolve().relative_to(backup_root)
    except ValueError as error:
        raise PackageError(
            f"receipt backup escapes package state: {backup_value}"
        ) from error
    return backup


def _safe_skill_path(root: Path, name: str, source: str) -> Path:
    if not isinstance(name, str) or not SKILL_NAME_PATTERN.fullmatch(name):
        raise PackageError(f"unsafe skill name in {source}: {name!r}")
    return root / name


def _write_json_atomic(path: Path, document: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    temporary.write_text(
        json.dumps(document, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(temporary, path)


def _write_uninstall_progress(
    receipt_path: Path,
    receipt: dict[str, Any],
    pending_names: set[str],
    status: str,
) -> None:
    pending_receipt = dict(receipt)
    pending = [
        entry
        for entry in receipt["skills"]
        if entry["name"] in pending_names
    ]
    pending_receipt["skills"] = pending
    pending_receipt["resolved_skills"] = [entry["name"] for entry in pending]
    pending_receipt["uninstall_status"] = status
    pending_receipt["uninstall_attempted_at"] = datetime.now(
        timezone.utc
    ).isoformat()
    _write_json_atomic(receipt_path, pending_receipt)


def _add_package_documents(skill_root: Path) -> None:
    for source_name, installed_name in PACKAGE_DOCUMENTS.items():
        source = ROOT / source_name
        destination = skill_root / installed_name
        if not source.is_file():
            raise PackageError(f"missing package document: {source}")
        if path_exists(destination):
            raise PackageError(
                f"{skill_root.name}: reserved package document exists: "
                f"{installed_name}"
            )
        shutil.copy2(source, destination)


def _prune_empty_state_directories(state_root: Path) -> None:
    if not state_root.is_dir() or state_root.is_symlink():
        return
    for directory in sorted(
        (path for path in state_root.rglob("*") if path.is_dir()),
        key=lambda path: len(path.parts),
        reverse=True,
    ):
        try:
            directory.rmdir()
        except OSError:
            pass
    try:
        state_root.rmdir()
    except OSError:
        pass


def _profile(name: str) -> Doc:
    path = _safe_skill_path(ROOT / "profiles", name, "profile").with_suffix(".json")
    if path.is_symlink() or not path.is_file():
        raise PackageError(f"unknown profile: {name}")
    profile = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(profile, dict) or profile.get("name") != name:
        raise PackageError(f"invalid profile: {name}")
    for key in ("workflows", "skills"):
        if not isinstance(profile.get(key), list):
            raise PackageError(f"{name}: expected a list of {key}")
        for skill in profile[key]:
            _safe_skill_path(ROOT, skill, "profile")
    return profile


def _request(args: argparse.Namespace, command: str, receipt: Doc | None) -> Doc:
    skills = args.skill or []
    workflows = getattr(args, "workflow", None) or []
    profiles = getattr(args, "profile", None) or []
    all_units = getattr(args, "all", False)
    if all_units and (skills or workflows or profiles):
        raise PackageError("--all cannot be combined with selectors")
    if not (skills or workflows or profiles or all_units):
        if command == "install":
            print("warning: defaulting to the historical 13 skills", file=sys.stderr)
            skills = HISTORICAL
        elif command == "update":
            raise PackageError("update requires --skill, --workflow or --profile")
        else:
            print("Preview only. Use --all to uninstall everything.")
            all_units = True
            args.dry_run = True
    return {
        "command": command, "all": all_units,
        "harness": args.harness or (receipt or {}).get("harness", "codex"),
        "skills": skills, "workflows": workflows,
        "profiles": {name: None if command == "uninstall" else _profile(name)
                     for name in profiles},
    }


def _check_external(target: Path, entry: Doc) -> None:
    for requirement in entry["dependencies"].get("external_required", []):
        name, version = requirement["name"], requirement["version"]
        root = _safe_skill_path(target, name, "external dependency")
        metadata = root / "metadata.json"
        skill = root / "SKILL.md"
        if (not root.is_symlink() and not metadata.is_symlink() and metadata.is_file()
                and not skill.is_symlink() and skill.is_file()):
            data = json.loads(metadata.read_text(encoding="utf-8"))
            if (isinstance(data, dict) and data.get("name") == name and version
                    and data.get("version") == version):
                continue
        raise PackageError(
            f"{entry['name']}: install external skill {name} version {version} "
            f"with matching metadata.json in {root} first"
        )


def catalog_digest(entry: Doc) -> str:
    metadata = {key: value for key, value in entry.items() if key != "source_digest"}
    return hashlib.sha256(json.dumps(metadata, sort_keys=True).encode()).hexdigest()


def _stage_units(target: Path, staging: Path, entries: Doc, names: list[str], harness: str,
                 prior: Doc | None = None) -> Doc:
    other_roots = [Path.home() / (".claude" if harness == "claude" else ".agents") / "skills"]
    if harness == "codex":
        other_roots.append(Path.home() / ".codex/skills")
    units = {}
    for name in names:
        entry = entries[name]
        for root in other_roots:
            if root.resolve() != target and path_exists(root / name) and entry["kind"] == "workflow":
                raise PackageError(f"{name}: conflicting installation under {root}; check resolution")
        source = validate_entry(ROOT, entry)
        skill = source / "SKILL.md"
        if source.is_symlink() or not source.is_dir() or skill.is_symlink() or not skill.is_file():
            raise PackageError(f"missing or unsafe source skill: {source}")
        staged = staging / name
        shutil.copytree(source, staged, symlinks=True)
        extra = {}
        if name == "charlies-mode":
            from stack_mode import ARCHIVE_SHA256, REVISION, stage_mode
            if (entry["resources"] != ["packages/pstack"]
                    or entry["source"].get("revision") != REVISION
                    or entry["source"].get("archive_sha256") != ARCHIVE_SHA256):
                raise PackageError("Mode resource build mismatch")
            previous = _entry_map(prior).get(name) if prior else None
            if (previous and previous["source"].get("revision") == REVISION
                    and (not previous["source"].get("archive_sha256")
                         or not previous.get("archive_sha256") or not previous.get("mode_root"))):
                raise PackageError(
                    "Unpinned Mode installation: use the original HOME to finish any open runs "
                    "and back up journals under $HOME/.charlies-mode before continuing. "
                    "Then uninstall and reinstall charlies-mode; old runs are not migrated."
                )
            pinned = None
            if previous and previous["source"] == entry["source"]:
                pinned = previous.get("mode_root")
                if not isinstance(pinned, str) or previous.get("archive_sha256") != ARCHIVE_SHA256:
                    raise PackageError("Invalid Mode receipt identity")
            private = stack_state.mode_root(target, REVISION, ARCHIVE_SHA256, pinned=pinned)
            stage_mode(staged, ROOT)
            extra["archive_sha256"] = ARCHIVE_SHA256
            extra["mode_root"] = str(private)
        if name == "charlies-stack":
            index = staged / "references/catalog.json"
            pinned = {
                key: {**item, "source_digest": tree_digest(validate_entry(ROOT, item))}
                for key, item in entries.items()
            }
            index.write_text(json.dumps({"entries": pinned}, sort_keys=True) + "\n", encoding="utf-8")
        _add_package_documents(staged)
        adapt_explicit_skill(staged, harness, entry["activation"]["implicit"])
        units[name] = {
            "source_digest": tree_digest(source), "installed_digest": tree_digest(staged),
            "catalog_digest": catalog_digest(entry),
            **extra,
        }
    return units


def _check_receipt(target: Path, receipt: Doc) -> None:
    if receipt.get("schema_version") != 2:
        raise PackageError("expected a v2 receipt; migrate or uninstall the legacy package first")
    if receipt.get("harness") not in HARNESSES:
        raise PackageError("invalid harness in receipt")
    names = []
    for unit in receipt["skills"]:
        name = unit["name"]
        _safe_skill_path(target, name, "receipt")
        names.append(name)
        for key in ("installed_digest", "source_digest"):
            if not DIGEST_PATTERN.fullmatch(unit[key]):
                raise PackageError(f"{name}: invalid {key}")
        if unit["action"] == "created":
            if unit["backup_path"] is not None or unit["backup_digest"] is not None:
                raise PackageError(f"{name}: unexpected backup")
        elif unit["action"] == "replaced":
            backup = _safe_backup_path(target, unit["backup_path"])
            if (backup.parent.parent != target / PACKAGE_STATE / "backups"
                    or backup.name != name or backup.parent.is_symlink() or backup.is_symlink()
                    or not backup.is_dir() or tree_digest(backup) != unit["backup_digest"]):
                raise PackageError(f"{name}: unsafe, missing or modified backup")
        else:
            raise PackageError(f"{name}: invalid receipt action")
    if len(set(names)) != len(names) or names != receipt["resolved_skills"]:
        raise PackageError("invalid receipt inventory")


def _operations(target: Path, staging: Path, plan: Doc, prior: Doc | None,
                run_id: str, replacements: set[str]) -> list[Doc]:
    old = _entry_map(prior) if prior else {}
    new = _entry_map(plan["next_receipt"]) if plan["next_receipt"] else {}
    operations = []
    for name in set(plan["stage"]) | {op["name"] for op in plan["operations"]}:
        if name in old:
            live = target / name
            if not path_exists(live) or tree_digest(live) != old[name]["installed_digest"]:
                raise PackageError(f"{name}: locally modified or missing; resolve before continuing")
    for op in plan["operations"]:
        name = op["name"]
        live = target / name
        backup = None
        before = old.get(name, {}).get("installed_digest")
        if name not in old and path_exists(live):
            if name not in replacements:
                raise PackageError(
                    f"{live} already exists; use --skill {name} --force to replace with backup"
                )
            if live.is_symlink() or not live.is_dir():
                raise PackageError(f"{live}: replacement requires a real directory")
            before = tree_digest(live)
            backup = f"{PACKAGE_STATE}/backups/{run_id}/{name}"
            new[name].update(action="replaced", backup_path=backup, backup_digest=before)
            op["action"] = "replace"
        if name in new:
            source = str(staging / name)
            after = new[name]["installed_digest"]
        else:
            original = old[name]["backup_path"]
            source = str(target / original) if original else None
            after = old[name]["backup_digest"]
        operations.append({"name": name, "before_hash": before, "after_hash": after,
                           "source": source, "backup": backup})
    return operations


def _change(args: argparse.Namespace, command: str) -> int:
    target = resolve_target(args, Path.home())
    for root in (ROOT / "skills", ROOT / "workflows", ROOT / "packages"):
        if target == root.resolve() or root.resolve() in target.parents:
            raise PackageError(f"{target}: install target may not be inside the source package")
    state, _ = _safe_state_roots(target)
    if command == "install" and getattr(args, "migrate", False):
        from stack_doctor import apply_migration, plan_migration

        if args.force or args.skill or args.workflow or args.profile:
            raise PackageError("--migrate requires a destination without selectors or --force")
        manifest = load_manifest(ROOT)
        migration = plan_migration(target, manifest)
        if migration["conflicts"]:
            raise PackageError("; ".join(migration["conflicts"]))
        upgraded = migration["next_receipt"]
        if args.harness and args.harness != upgraded["harness"]:
            raise PackageError("requested harness does not match the legacy receipt")
        print("v1 -> v2; preserved: " + ", ".join(upgraded["preserved_legacy"]))
        if not args.dry_run:
            result = apply_migration(target, manifest)
            if not result["applied"]:
                raise PackageError("; ".join(result["conflicts"]))
            print("transaction: " + result["transaction"]["id"])
        return 0
    if command == "update" and (args.rollback or args.recover):
        if args.dry_run or args.skill or args.workflow or args.profile:
            raise PackageError("rollback/recover cannot be combined with selectors or --dry-run")
        action = stack_state.rollback if args.rollback else stack_state.recover
        print(json.dumps(action(target, args.rollback or args.recover, harness=args.harness)))
        return 0

    receipt = None
    if command != "install" or path_exists(state / RECEIPT_NAME):
        path, receipt = _load_receipt(target)
        if command == "uninstall" and receipt.get("schema_version") == 1:
            if args.harness and receipt.get("harness", "codex") != args.harness:
                raise PackageError("requested harness does not match the legacy receipt")
            if any(getattr(args, key, None) for key in ("skill", "workflow", "profile", "all")):
                raise PackageError("v1 uninstall does not support selectors")
            with stack_state.mutation_lock(target):
                if _load_receipt(target)[1] != receipt:
                    raise PackageError("stale receipt")
                return _uninstall_v1(args, target, path, receipt)
        _check_receipt(target, receipt)

    manifest = load_manifest(ROOT)
    for name in _entry_map(manifest):
        _safe_skill_path(target, name, "manifest")
    entries = catalog(manifest)["entries"]
    request = _request(args, command, receipt)
    harness = request["harness"]
    plan = plan_change(manifest, receipt, request)
    print(f"target: {target}")
    print(f"harness: {harness}")
    if plan["excluded"]:
        print("excluded: " + ", ".join(plan["excluded"]))
    with tempfile.TemporaryDirectory() as directory:
        staging = Path(directory).resolve()
        if plan["stage"] and not plan["conflicts"]:
            experimental = [name for name in plan["stage"]
                            if harness in entries[name].get("package_only", [])]
            if experimental:
                print(f"warning: experimental package-only workflows on {harness}: "
                      + ", ".join(experimental), file=sys.stderr)
            for name in plan["stage"]:
                entry = entries[name]
                source = validate_entry(ROOT, entry)
                if entry["resources"] and name != "charlies-mode":
                    raise PackageError(f"{name}: unmanaged private resource")
                if not entry["activation"]["implicit"]:
                    meta = source / "agents/openai.yaml"
                    if not meta.is_file() or not re.search(
                        r"(?m)^policy:\s*\n  allow_implicit_invocation: false\s*$",
                        meta.read_text(encoding="utf-8")
                    ):
                        raise PackageError(f"{name}: missing explicit policy in agents/openai.yaml")
                _check_external(target, entry)
            request["units"] = _stage_units(target, staging, entries, plan["stage"], harness, receipt)
            plan = plan_change(manifest, receipt, request)
        if plan["affected_consumers"]:
            print("affected consumers: " + ", ".join(plan["affected_consumers"]))
        if plan["conflicts"]:
            raise PackageError("; ".join(plan["conflicts"]))

        run_id = uuid.uuid4().hex
        replacements = set()
        if getattr(args, "force", False):
            # Only literal selectors authorize replacement, never defaults, profiles or dependencies.
            replacements.update(args.skill or [])
            replacements.update(args.workflow or [])
        operations = _operations(target, staging, plan, receipt, run_id, replacements)
        following = plan["next_receipt"]
        print("resolved skills: " + ", ".join((following or {}).get("resolved_skills", [])))
        for op in plan["operations"]:
            print(f"would {op['action']}: {op['name']}")
        if not operations and following == receipt:
            print("no changes")
            return 0
        if args.dry_run:
            return 0
        if following:
            following.update(
                package_version=manifest["package_version"],
                installed_at=datetime.now(timezone.utc).isoformat(), run_id=run_id,
                target_dir=str(target), scope=(receipt or {}).get("scope", args.scope or "custom"),
            )
        print(f"transaction: {run_id}", flush=True)
        stack_state.apply_transaction(target, {
            "id": run_id, "operations": operations,
            "prior_receipt": receipt, "next_receipt": following,
        })
    print(f"committed: {run_id}")
    return 0


def install(args: argparse.Namespace) -> int:
    return _change(args, "install")


def uninstall(args: argparse.Namespace) -> int:
    return _change(args, "uninstall")


def update(args: argparse.Namespace) -> int:
    return _change(args, "update")


def _load_receipt(target: Path) -> tuple[Path, dict[str, Any]]:
    state_root, _backups_root = _safe_state_roots(target)
    receipt_path = state_root / RECEIPT_NAME
    if receipt_path.is_symlink():
        raise PackageError("receipt may not be a symlink")
    if not receipt_path.is_file():
        raise PackageError(f"{target}: no active package receipt")
    try:
        receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise PackageError(f"{receipt_path}: invalid receipt: {error}") from error
    if not isinstance(receipt, dict) or not isinstance(receipt.get("skills"), list):
        raise PackageError(f"{receipt_path}: invalid receipt structure")
    recorded_target = receipt.get("target_dir")
    if recorded_target != str(target):
        raise PackageError(
            f"{receipt_path}: target mismatch ({recorded_target!r} != {str(target)!r})"
        )
    return receipt_path, receipt


def _uninstall_v1(args: argparse.Namespace, target: Path, receipt_path: Path, receipt: Doc) -> int:
    classifications: list[tuple[dict[str, Any], str, Path | None]] = []
    seen_names: set[str] = set()
    migrated_legacy_digests = False

    for raw_entry in reversed(receipt["skills"]):
        if not isinstance(raw_entry, dict) or not isinstance(
            raw_entry.get("name"), str
        ):
            raise PackageError("receipt contains an invalid skill entry")
        name = raw_entry["name"]
        if name in seen_names:
            raise PackageError(f"receipt contains duplicate skill entry: {name}")
        seen_names.add(name)
        destination = _safe_skill_path(target, name, "receipt")
        action = raw_entry.get("action")
        if action not in {"created", "replaced"}:
            raise PackageError(f"{name}: invalid action in receipt")
        for digest_key in ("source_digest", "installed_digest"):
            digest = raw_entry.get(digest_key)
            if not isinstance(digest, str) or not DIGEST_PATTERN.fullmatch(digest):
                raise PackageError(f"{name}: invalid {digest_key} in receipt")
        current_digest: str | None = None
        if path_exists(destination):
            current_digest = tree_digest(destination)
            state = (
                "unchanged"
                if current_digest == raw_entry.get("installed_digest")
                else "modified"
            )
        else:
            state = "missing"

        backup: Path | None = None
        backup_value = raw_entry.get("backup_path")
        backup_digest = raw_entry.get("backup_digest")
        if action == "replaced" and not backup_value:
            raise PackageError(f"{name}: replaced entry requires a backup path")
        if action == "created" and backup_value is not None:
            raise PackageError(f"{name}: created entry may not have a backup path")
        if action == "replaced" and backup_digest is not None and (
            not isinstance(backup_digest, str)
            or not DIGEST_PATTERN.fullmatch(backup_digest)
        ):
            raise PackageError(f"{name}: invalid backup digest")
        if action == "created" and backup_digest is not None:
            raise PackageError(f"{name}: created entry may not have a backup digest")
        if backup_value is not None:
            if not isinstance(backup_value, str):
                raise PackageError(f"{name}: invalid backup path in receipt")
            backup = _safe_backup_path(target, backup_value)
            if path_exists(backup):
                if backup_digest is None:
                    backup_digest = tree_digest(backup)
                    raw_entry["backup_digest"] = backup_digest
                    migrated_legacy_digests = True
            elif backup_digest is None:
                raise PackageError(
                    f"{name}: required backup and legacy digest are missing: {backup}"
                )
            else:
                if current_digest == backup_digest:
                    state = "restored"
                else:
                    raise PackageError(f"{name}: required backup is missing: {backup}")
        classifications.append((raw_entry, state, backup))

    for entry, state, _backup in classifications:
        name = entry["name"]
        if state == "restored":
            print(
                f"would retain restored: {name}"
                if args.dry_run
                else f"already restored: {name}"
            )
        elif state == "modified":
            print(f"would retain modified: {name}" if args.dry_run else f"retained modified: {name}")
        elif entry.get("action") == "replaced":
            print(f"would restore: {name}" if args.dry_run else f"restored: {name}")
        else:
            print(f"would remove: {name}" if args.dry_run else f"removed: {name}")
    if args.dry_run:
        return 1 if any(state == "modified" for _, state, _ in classifications) else 0
    if migrated_legacy_digests:
        _write_json_atomic(receipt_path, receipt)

    retained: list[dict[str, Any]] = []
    pending_names = {entry["name"] for entry, _state, _backup in classifications}
    for entry, state, backup in classifications:
        name = entry["name"]
        destination = _safe_skill_path(target, name, "receipt")
        if state == "restored":
            pending_names.remove(name)
            _write_uninstall_progress(
                receipt_path,
                receipt,
                pending_names,
                "uninstall-in-progress",
            )
            continue
        if state == "modified":
            retained.append(entry)
            _write_uninstall_progress(
                receipt_path,
                receipt,
                pending_names,
                "uninstall-in-progress",
            )
            continue

        if path_exists(destination):
            remove_path(destination)
        if entry.get("action") == "replaced" and backup is not None:
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(backup), str(destination))
        pending_names.remove(name)
        _write_uninstall_progress(
            receipt_path,
            receipt,
            pending_names,
            "uninstall-in-progress",
        )

    state_root = target / PACKAGE_STATE
    if retained:
        _write_uninstall_progress(
            receipt_path,
            receipt,
            {entry["name"] for entry in retained},
            "incomplete-modified-skills-retained",
        )
        print(
            "error: uninstall incomplete; locally modified skills remain under "
            "the active receipt",
            file=sys.stderr,
        )
        return 1

    receipt_path.unlink()

    _prune_empty_state_directories(state_root)

    print(f"uninstalled package receipt from: {target}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Install, update or uninstall Charlie's workflow skill package."
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    def add_destination_arguments(subparser: argparse.ArgumentParser) -> None:
        subparser.add_argument("--scope", choices=("project", "user"))
        subparser.add_argument("--project-dir")
        subparser.add_argument("--target-dir")
        subparser.add_argument("--harness", choices=HARNESSES)
        subparser.add_argument("--skill", action="append")
        subparser.add_argument("--workflow", action="append")
        subparser.add_argument("--profile", action="append")
        subparser.add_argument("--dry-run", action="store_true")

    install_parser = subparsers.add_parser("install")
    add_destination_arguments(install_parser)
    install_parser.add_argument("--force", action="store_true")
    install_parser.add_argument("--migrate", action="store_true")
    install_parser.set_defaults(handler=install)

    update_parser = subparsers.add_parser("update")
    add_destination_arguments(update_parser)
    recovery = update_parser.add_mutually_exclusive_group()
    recovery.add_argument("--rollback", metavar="ID")
    recovery.add_argument("--recover", metavar="ID")
    update_parser.set_defaults(handler=update)

    uninstall_parser = subparsers.add_parser("uninstall", allow_abbrev=False)
    add_destination_arguments(uninstall_parser)
    uninstall_parser.add_argument("--all", action="store_true")
    uninstall_parser.set_defaults(handler=uninstall)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.handler(args)
    except (AssertionError, OSError, ValueError, PackageError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    except (KeyError, TypeError, AttributeError) as error:
        print(f"error: invalid package metadata or receipt: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
