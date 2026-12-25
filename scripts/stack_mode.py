"""Stage Mode in one transaction unit; prepare only on explicit invocation."""
from __future__ import annotations

import argparse
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import shutil
import stat
from tempfile import TemporaryDirectory
from zipfile import ZipFile, ZipInfo


REVISION = "dfb45595d31ea5ab77164703fce60982b64c6ecb"
ARCHIVE_SHA256 = "078c59df4abf92b9159e45fee99b0e40c5ea29b77a5b6cb413060a208eabb374"
FILES = (
    "LICENSE",
    "PROVENANCE.md",
    "docs/run-state.md",
    "skills/charlies-workflow/SKILL.md",
    "skills/charlies-workflow/playbooks/autonomous-run.md",
    "skills/charlies-workflow/playbooks/orchestrate.md",
    "skills/charlies-workflow/playbooks/pause-safely.md",
    "skills/charlies-workflow/playbooks/session-pickup.md",
    "skills/charlies-workflow/references/codex-coordination.md",
    "skills/charlies-workflow/references/quality-gates.md",
    "skills/charlies-workflow/references/run-journal.md",
    "skills/charlies-workflow/scripts/run_state.py",
)


def _read(base: Path, name: str) -> bytes:
    path = base
    for part in Path(name).parts:
        path /= part
        if path.is_symlink():
            raise ValueError(f"Mode resource is a symlink: {name}")
    if not path.is_file() or path.stat().st_nlink != 1:
        raise ValueError(f"Missing or unsafe Mode resource: {name}")
    return path.read_bytes()


def _verify(data: bytes) -> None:
    if sha256(data).hexdigest() != ARCHIVE_SHA256:
        raise ValueError("Mode package digest mismatch; check the pinned revision")


def stage_mode(staged_skill: Path, root: Path) -> None:
    """Call on the fresh wrapper copy before computing the installed digest."""
    buffer = BytesIO()
    with ZipFile(buffer, "w") as archive:
        archive.comment = REVISION.encode("ascii")
        for name in FILES:
            # Fix timestamps and permissions, independent of the checkout and OS.
            info = ZipInfo(name, (2000, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = 0o100600 << 16
            archive.writestr(info, _read(root, "packages/pstack/" + name))
    data = buffer.getvalue()
    _verify(data)
    if staged_skill.is_symlink() or not staged_skill.is_dir():
        raise ValueError("Expected a fresh Mode staging directory")
    private = staged_skill / "private"
    scripts = staged_skill / "scripts"
    scripts.mkdir()
    private.mkdir()
    (private / "pstack.zip").write_bytes(data)
    shutil.copyfile(__file__, scripts / "stack_mode.py")


def mode_root(target: Path, revision: str) -> Path:
    """Deterministic private resource path for one discovery root and build."""
    if not re.fullmatch("[a-f0-9]{40}", revision):
        raise ValueError("Invalid Mode revision")
    target = target.resolve()
    key = sha256(os.fsencode(target)).hexdigest()
    base = Path.home().resolve() / ".charlies-mode"
    if base.is_relative_to(target) or target.is_relative_to(base):
        raise ValueError("Mode storage overlaps the discovery root")
    return base / key / revision / ARCHIVE_SHA256 / "pstack"


def _private_dir(path: Path) -> None:
    current = Path.home().resolve()
    for part in path.relative_to(current).parts:
        current /= part
        current.mkdir(mode=0o700, exist_ok=True)
        meta = current.lstat()
        if (not stat.S_ISDIR(meta.st_mode) or meta.st_uid != os.getuid()
                or meta.st_mode & 0o077):
            raise ValueError("Unsafe Mode storage directory")


def _materialize(root: Path, archive: ZipFile) -> None:
    if archive.comment != REVISION.encode("ascii") or archive.namelist() != list(FILES):
        raise ValueError("Unexpected Mode revision or inventory")
    _private_dir(root.parent)
    if not root.exists() and not root.is_symlink():
        with TemporaryDirectory(dir=root.parent) as tmp:
            # Only constant allowlisted paths ever reach the filesystem.
            for name in FILES:
                path = Path(tmp) / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(archive.read(name))
            try:
                Path(tmp).rename(root)
            except OSError:
                if not root.exists():
                    raise
                # A concurrent first invocation may have published its copy.
    _private_dir(root)
    expected = {p for name in FILES for p in (Path(name), *Path(name).parents)}
    actual = {p.relative_to(root) for p in root.rglob("*")}
    if actual != expected - {Path(".")}:
        raise ValueError("Unexpected private Mode tree")
    for name in FILES:
        if _read(root, name) != archive.read(name):
            raise ValueError(f"Changed Mode resource: {name}")


def _prepare(wrapper: Path, run_id: str) -> dict[str, str]:
    if not re.fullmatch("[a-z0-9][a-z0-9_-]{0,95}", run_id):
        raise ValueError("Invalid Mode run ID")
    if wrapper.name != "charlies-mode" or wrapper.is_symlink():
        raise ValueError("Expected the installed Mode wrapper")
    root = mode_root(wrapper.parent, REVISION)
    data = _read(wrapper, "private/pstack.zip")
    _verify(data)
    with ZipFile(BytesIO(data)) as archive:
        _materialize(root, archive)
    run = root.parent / "runs" / run_id
    _private_dir(run)
    for name in ("run.json", "handoff.md"):
        path = run / name
        if path.is_symlink() or (path.exists() and
                                 (not path.is_file() or path.stat().st_nlink != 1)):
            raise ValueError("Unsafe Mode run file")
    workflow = root / "skills/charlies-workflow"
    return {
        "revision": REVISION, "digest": ARCHIVE_SHA256,
        "entry": str(workflow / "SKILL.md"),
        "controller": str(workflow / "scripts/run_state.py"),
        "state": str(run / "run.json"), "journal": str(run / "handoff.md"),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--harness", required=True, choices=["codex"])
    parser.add_argument("--explicit", required=True, choices=["direct", "stack"])
    parser.add_argument("--delegation", action="store_true", required=True)
    parser.add_argument("--run-id", required=True)
    args = parser.parse_args()
    try:
        print(json.dumps(_prepare(Path(__file__).absolute().parents[1], args.run_id)))
    except (ValueError, OSError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
