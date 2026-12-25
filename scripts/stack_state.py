"""Destination-local write-ahead journal for skill tree and receipt changes.

One advisory lock per target. The latest journal names all moves before the
first rename. A tree's location (live, before, or staged) records progress
even if a process dies between a rename and the next journal write.
"""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import tempfile
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator


Doc = dict[str, Any]
Fingerprint = tuple[str, str]
STATE = ".charlies-workflow-skills"


def _ignored_mode_storage(repo: Path, base: Path) -> bool:
    # An ignored directory can still contain previously tracked files.
    relative = "./" + base.relative_to(repo).as_posix() + "/"
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
    git = ["git", "-C", str(repo), "-c", "core.excludesFile=/dev/null"]
    ignored = subprocess.run([*git, "check-ignore", "-q", "--", relative], env=env)
    if ignored.returncode == 1:
        return False
    if ignored.returncode:
        raise ValueError("Cannot verify Mode storage ignore rules")
    tracked = subprocess.run([*git, "--literal-pathspecs", "ls-files", "-z", "--", relative],
                             env=env, stdout=subprocess.PIPE)
    if tracked.returncode or tracked.stdout:
        raise ValueError("Cannot verify untracked Mode storage")
    return True


def mode_root(target: Path, revision: str, archive_sha256: str, *, pinned: str | None = None) -> Path:
    """Select a private sibling, or step outside each non-ignoring Git project."""
    if (not re.fullmatch("[a-f0-9]{40}", revision)
            or not re.fullmatch("[a-f0-9]{64}", archive_sha256)):
        raise ValueError("Invalid Mode build identity")
    if not target.name or target.resolve() != target:
        raise ValueError("Expected canonical Mode target")
    key = hashlib.sha256(os.fsencode(target)).hexdigest()
    suffix = Path(key) / revision / archive_sha256 / "pstack"
    base = target.parent / ".charlies-mode"
    if base.is_symlink() or target.is_relative_to(base):
        raise ValueError("Unsafe Mode sibling")
    for repo in target.parents:
        if _mode(repo / ".git") is None:
            continue
        fallback = repo.parent / ".charlies-mode"
        # A new ignore rule must not move a previously pinned fallback.
        if pinned == str(fallback / suffix) or not _ignored_mode_storage(repo, base):
            if repo == repo.parent or target.is_relative_to(fallback):
                raise ValueError("No private Mode location")
            base = fallback
    root = base / suffix
    if pinned is not None and pinned != str(root):
        raise ValueError("Mode storage differs from receipt")
    mode_directory(root, root, create=False)
    return root


def mode_directory(root: Path, path: Path, *, create: bool = True) -> None:
    """Check from .charlies-mode down, never descending through a link."""
    base = root.parents[3]  # .charlies-mode/<target>/<revision>/<archive>/pstack
    current = base.parent
    for part in path.relative_to(current).parts:
        current /= part
        if create:
            current.mkdir(mode=0o700, exist_ok=True)
        try:
            meta = current.lstat()
        except FileNotFoundError:
            if create:
                raise
            return
        if (not stat.S_ISDIR(meta.st_mode) or meta.st_uid != os.getuid()
                or meta.st_mode & 0o077 or _mode(current / ".git") is not None):
            raise ValueError("Unsafe Mode storage directory")


def tree_digest(path: Path) -> str:
    """Match skill-package.py, including chunk framing and link text."""
    return _fingerprint(path)[0]


def _fingerprint(path: Path) -> Fingerprint:
    digest = hashlib.sha256()
    permissions = hashlib.sha256()

    def add(data: bytes) -> None:
        digest.update(len(data).to_bytes(8, "big"))
        digest.update(data)

    def descendants(root: Path) -> Iterator[Path]:
        for child in root.iterdir():
            yield child
            if stat.S_ISDIR(child.lstat().st_mode):
                yield from descendants(child)

    items = [path]
    if stat.S_ISDIR(path.lstat().st_mode):
        items.extend(sorted(descendants(path), key=Path.as_posix))
    for item in items:
        mode = item.lstat().st_mode
        # One fixed-width mode per entry, in the legacy digest's path order.
        permissions.update(stat.S_IMODE(mode).to_bytes(2, "big"))
        add(item.relative_to(path).as_posix().encode())
        add(f"{mode & 0o111:o}".encode())
        if stat.S_ISLNK(mode):
            add(b"symlink")
            add(os.readlink(item).encode())
        elif stat.S_ISDIR(mode):
            add(b"directory")
        elif stat.S_ISREG(mode):
            add(b"file")
            with item.open("rb") as handle:
                while chunk := handle.read(1024 * 1024):
                    add(chunk)
        else:
            raise ValueError(f"unsupported filesystem entry: {item}")
    return digest.hexdigest(), permissions.hexdigest()


def _mode(path: Path) -> int | None:
    try:
        return path.lstat().st_mode
    except FileNotFoundError:
        return None


def _directory(path: Path, *, create: bool = False) -> Path:
    """Check each component before descending, including dangling links."""
    if ".." in path.parts:
        raise ValueError(f"unsafe path: {path}")
    for part in (*reversed(path.parents), path):
        mode = _mode(part)
        if mode is None and create:
            part.mkdir(mode=0o700, exist_ok=True)
            _sync(part)
            _sync(part.parent)
            mode = part.lstat().st_mode
        if mode is None or not stat.S_ISDIR(mode):
            raise ValueError(f"expected a real directory: {part}")
    return path


def _read(path: Path) -> str | None:
    _directory(path.parent)
    mode = _mode(path)
    if mode is None:
        return None
    if not stat.S_ISREG(mode):
        raise ValueError(f"expected a regular file: {path}")
    return path.read_bytes().decode()


def _sync(path: Path, *, directory: bool = True) -> None:
    flags = os.O_RDONLY | os.O_NOFOLLOW | (os.O_DIRECTORY if directory else os.O_NONBLOCK)
    fd = os.open(path, flags)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _sync_tree(path: Path) -> None:
    """Flush copies bottom-up. Link entries are covered by their parent directory."""
    for child in path.iterdir():
        mode = child.lstat().st_mode
        if stat.S_ISDIR(mode):
            _sync_tree(child)
        elif stat.S_ISREG(mode):
            _sync(child, directory=False)
        elif not stat.S_ISLNK(mode):
            raise ValueError(f"unsupported filesystem entry: {child}")
    _sync(path)


def _write(path: Path, text: str, mode: int = 0o600) -> None:
    _directory(path.parent)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as temp:
        temp.write(text.encode())
        temp.flush()
        os.fchmod(temp.fileno(), mode)
        os.fsync(temp.fileno())
    os.replace(Path(temp.name), path)
    _sync(path.parent)


def _move(src: Path, dst: Path, expected: Fingerprint) -> None:
    _check(src, expected)
    _directory(dst.parent)
    if _mode(dst) is not None:
        raise ValueError(f"destination occupied: {dst}")
    os.replace(src, dst)
    _sync(src.parent)
    _sync(dst.parent)


def _document(value: Any) -> Doc:
    if not isinstance(value, dict):
        raise ValueError("expected a JSON object")
    return value


def _json(document: Doc | None) -> str | None:
    if document is None:
        return None
    try:
        return json.dumps(_document(document), sort_keys=True, allow_nan=False) + "\n"
    except TypeError as error:
        raise ValueError("invalid JSON data") from error


def _id(value: Any) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]*", value):
        raise ValueError("unsafe transaction id")
    return value


def _operations(plan: Doc, *, require_source: bool) -> list[Doc]:
    tx = _id(plan.get("id"))
    ops = plan.get("operations")
    if not isinstance(ops, list):
        raise ValueError("expected operations list")
    names = set()
    for op in ops:
        if not {"name", "before_hash", "after_hash", "backup"} <= _document(op).keys():
            raise ValueError("incomplete operation")
        name = op["name"]
        if not isinstance(name, str) or not re.fullmatch("[a-z0-9][a-z0-9-]*", name):
            raise ValueError("unsafe skill name")
        if name in names:
            raise ValueError(f"duplicate operation: {name}")
        names.add(name)
        for value in (op["before_hash"], op["after_hash"]):
            if value is not None and (
                not isinstance(value, str) or not re.fullmatch("[a-f0-9]{64}", value)
            ):
                raise ValueError(f"invalid digest: {name}")
        before, after = op["before_hash"], op["after_hash"]
        if before is None and after is None:
            raise ValueError(f"empty operation: {name}")
        if require_source and ("source" not in op or (op["source"] is None) != (after is None)):
            raise ValueError("source and after_hash must agree")
        if before is None:
            action = "install"
        elif after is None:
            action = "remove"
        else:
            action = "update"
        if "action" in op and op["action"] != action:
            raise ValueError(f"expected {action} operation: {name}")
        if op["backup"] is not None and (
            not op["before_hash"] or op["backup"] != f"{STATE}/backups/{tx}/{name}"
        ):
            raise ValueError(f"invalid backup: {name}")
    return ops


@contextmanager
def _locked(target: Path, *, create: bool = False) -> Iterator[Path]:
    if not isinstance(target, Path) or not target.absolute().name:
        raise ValueError("expected a target directory")
    _directory(target.absolute(), create=create)
    fd = os.open(target, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield target / STATE / "transactions"
    finally:
        os.close(fd)


def _tree(path: Path) -> Fingerprint | None:
    _directory(path.parent)
    mode = _mode(path)
    if mode is None:
        return None
    if not stat.S_ISDIR(mode):
        raise ValueError(f"expected a real tree: {path}")
    return _fingerprint(path)


def _capture_permissions(path: Path, expected_hash: str | None) -> str | None:
    actual = _tree(path)
    if (actual[0] if actual else None) != expected_hash:
        raise ValueError(f"tree changed: {path}")
    return actual[1] if actual else None


def _expected(op: Doc, side: str) -> Fingerprint | None:
    digest = op[f"{side}_hash"]
    permissions = op.get(f"{side}_permissions")
    if digest is None and permissions is None:
        return None
    if (digest is None or not isinstance(permissions, str)
            or not re.fullmatch("[a-f0-9]{64}", permissions)):
        raise ValueError(f"invalid {side} permissions: {op['name']}")
    return digest, permissions


def _check(path: Path, expected: Fingerprint | None) -> None:
    if _tree(path) != expected:
        raise ValueError(f"tree changed: {path}")


def _journal(root: Path) -> Doc | None:
    text = _read(root.parent / "transaction.json")
    return None if text is None else _document(json.loads(text))


@contextmanager
def mutation_lock(target: Path, *, create: bool = False) -> Iterator[Path]:
    """Serialize new writes without creating transaction state for v1 uninstall."""
    with _locked(target, create=create) as root:
        if create:
            _directory(root, create=True)
        current = _journal(root)
        if current is not None and current.get("status") not in ("committed", "restored"):
            raise ValueError("recover the unfinished transaction first")
        yield root


def _record(root: Path, journal: Doc, status: str) -> None:
    journal["status"] = status
    _write(root.parent / "transaction.json", json.dumps(journal, sort_keys=True))


def _receipt(path: Path, expected: str | None, new: str | None, mode: int) -> None:
    if _read(path) != expected:
        raise ValueError("receipt changed")
    if new == expected:
        return
    if new is None:
        path.unlink()
        _sync(path.parent)
    else:
        _write(path, new, mode)


def _stage(target: Path, tx: Path, ops: list[Doc]) -> None:
    for op in ops:
        live = target / op["name"]
        op["before_permissions"] = _capture_permissions(live, op["before_hash"])
        source = op["source"]
        op["after_permissions"] = None
        if source is not None:
            if not isinstance(source, str) or not Path(source).is_absolute():
                raise ValueError("expected absolute source directory")
            src = _directory(Path(source))
            if tx.absolute().is_relative_to(src):
                raise ValueError("source contains staging area")
            op["after_permissions"] = _capture_permissions(src, op["after_hash"])
        if op["backup"]:
            backup = target / op["backup"]
            _directory(backup.parent, create=True)
            _check(backup, None)

    tx.mkdir(mode=0o700)
    for slot in ("before", "staged", "original"):
        (tx / slot).mkdir()
    for op in ops:
        name = op["name"]
        if op["source"]:
            stage = tx / "staged" / name
            shutil.copytree(op["source"], stage, symlinks=True)
        if op["backup"]:
            original = tx / "original" / name
            shutil.copytree(target / name, original, symlinks=True)

    _sync_tree(tx)
    _sync(tx.parent)

    # An editor need not honor our lock. Recheck the whole batch after copying.
    for op in ops:
        name = op["name"]
        _check(target / name, _expected(op, "before"))
        _check(tx / "staged" / name, _expected(op, "after"))
        if op["backup"]:
            _check(tx / "original" / name, _expected(op, "before"))
            _check(target / op["backup"], None)


def apply_transaction(target: Path, changes: Doc) -> Doc:
    """Stage all copies, publish the undo plan, then commit the receipt last."""
    ops = [op.copy() for op in _operations(_document(changes), require_source=True)]
    if not {"prior_receipt", "next_receipt"} <= changes.keys():
        raise ValueError("missing receipt preconditions")
    tx_id = changes["id"]
    with mutation_lock(target, create=True) as root:
        receipt = root.parent / "receipt.json"
        prior = _read(receipt)
        parsed = None if prior is None else _document(json.loads(prior))
        if _json(parsed) != _json(changes["prior_receipt"]):
            raise ValueError("stale receipt")
        mode = stat.S_IMODE(receipt.lstat().st_mode) if prior is not None else 0o600
        # Recovery must never need the caller's external staging directory.
        fields = ("name", "before_hash", "after_hash", "backup",
                  "before_permissions", "after_permissions")
        journal = {
            "id": tx_id,
            "prior": prior,
            "next": _json(changes["next_receipt"]),
            "mode": mode,
        }
        tx = root / tx_id
        _stage(target, tx, ops)
        journal["operations"] = [{k: op[k] for k in fields} for op in ops]
        if _read(receipt) != prior:
            raise ValueError("receipt changed during staging")
        _record(root, journal, "applying")
        for op in ops:
            name = op["name"]
            live = target / name
            before, after = _expected(op, "before"), _expected(op, "after")
            if before:
                if op["backup"]:
                    _check(live, before)
                    _move(tx / "original" / name, target / op["backup"], before)
                _move(live, tx / "before" / name, before)
            if after:
                _move(tx / "staged" / name, live, after)
        for op in ops:
            _verify_and_plan_undo(target, tx, op, completed=True)
        _record(root, journal, "committing")
        _receipt(receipt, prior, journal["next"], mode)
        _record(root, journal, "committed")
        return {"id": tx_id, "status": "committed"}


def _verify_and_plan_undo(
    target: Path, tx: Path, op: Doc, completed: bool
) -> list[tuple[Path, Path, Fingerprint]]:
    """Only the states before, between, and after the two renames are valid.

    Undo uses the same slots in reverse, so a second interruption is resumable.
    A force backup stays separate and is never consumed by recovery.
    """
    name = op["name"]
    live = target / name
    snapshot = tx / "before" / name
    stage = tx / "staged" / name
    before, after = _expected(op, "before"), _expected(op, "after")
    actual = (_tree(snapshot), _tree(live), _tree(stage))
    if op["backup"]:
        copies = (_tree(tx / "original" / name), _tree(target / op["backup"]))
        untouched = not completed and actual == (None, before, after)
        if copies != (None, before) and not (untouched and copies == (before, None)):
            raise ValueError(f"backup changed: {name}")
    if actual == (before, after, None):
        moves = [(live, stage, after)] if after else []
        if before:
            moves.append((snapshot, live, before))
        return moves
    if not completed:
        if actual == (None, before, after):
            return []
        if actual == (before, None, after) and before:
            return [(snapshot, live, before)]
    raise ValueError(f"unexpected tree state: {name}")


def _restore(target: Path, transaction_id: str, *, committed: bool, harness: str | None) -> Doc:
    tx_id = _id(transaction_id)
    with _locked(target) as root:
        _directory(root)
        journal = _journal(root)
        if journal is None or journal.get("id") != tx_id:
            raise ValueError("not the latest transaction")
        if not {"prior", "next", "mode"} <= journal.keys():
            raise ValueError("incomplete receipt journal")
        prior, new = journal["prior"], journal["next"]
        # Fresh installs and full removals have only one receipt snapshot.
        recorded = []
        for text in (prior, new):
            if text is not None:
                if not isinstance(text, str):
                    raise ValueError("invalid receipt journal")
                recorded.append(_document(json.loads(text)).get("harness"))
        if harness is not None and (not recorded or any(value != harness for value in recorded)):
            raise ValueError("requested harness does not match the transaction")
        status = journal.get("status")
        if status == "restored":
            return {"id": tx_id, "status": "already-restored"}
        if status == "committed" and not committed:
            return {"id": tx_id, "status": "committed"}
        if status not in ("applying", "committing", "committed", "restoring"):
            raise ValueError("invalid journal status")
        mode = journal["mode"]
        if type(mode) is not int or not 0 <= mode <= 0o7777:
            raise ValueError("invalid receipt mode")
        receipt = root.parent / "receipt.json"
        actual = _read(receipt)
        allowed = {"applying": (prior,), "committed": (new,)}.get(status, (prior, new))
        if actual not in allowed:
            raise ValueError("receipt diverged")
        tx = _directory(root / tx_id)
        moves = []
        completed = status in ("committing", "committed")
        ops = _operations(journal, require_source=False)
        for op in reversed(ops):
            moves.extend(_verify_and_plan_undo(target, tx, op, completed))

        _record(root, journal, "restoring")
        for src, dst, expected in moves:
            _move(src, dst, expected)
        for op in ops:
            if _verify_and_plan_undo(target, tx, op, completed=False):
                raise ValueError(f"incomplete restore: {op['name']}")
        _receipt(receipt, actual, prior, mode)
        _record(root, journal, "restored")
        return {"id": tx_id, "status": "restored"}


def recover(target: Path, transaction_id: str, *, harness: str | None = None) -> Doc:
    """Undo an interrupted write or resume an interrupted rollback."""
    return _restore(target, transaction_id, committed=False, harness=harness)


def rollback(target: Path, transaction_id: str, *, harness: str | None = None) -> Doc:
    """Explicitly undo the latest transaction, even after commit."""
    return _restore(target, transaction_id, committed=True, harness=harness)
