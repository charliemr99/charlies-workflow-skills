"""Crash and conflict tests for the destination transaction engine."""

from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from stack_state import apply_transaction, recover, rollback, tree_digest
from test_skill_package import load_package_module


STATE = ".charlies-workflow-skills"
legacy = load_package_module()


def interrupt(target: Path, plan: dict, point: str) -> None:
    """Exit without unwinding Python frames at a real filesystem boundary."""
    replace = os.replace
    live = target / "sample"
    backup = target / STATE / "backups" / plan["id"] / "sample"
    receipt = target / STATE / "receipt.json"

    def stop(src, dst):
        if point == "before-receipt" and Path(dst) == receipt:
            os._exit(77)
        replace(src, dst)
        if (point == "backup" and Path(dst) == backup
                or point == "replacement" and Path(dst) == live
                or point == "removed" and Path(src) == live
                or point == "receipt" and Path(dst) == receipt):
            os._exit(77)

    with mock.patch("os.replace", stop):
        apply_transaction(target, plan)


class TransactionTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.enterContext(mock.patch.dict(os.environ, HOME=str(self.root)))
        self.target = self.root / "target"
        self.state = self.target / STATE
        self.state.mkdir(parents=True)
        self.receipt = self.state / "receipt.json"
        self.prior = b'{ "version": 1 }\n\n'
        self.receipt.write_bytes(self.prior)
        self.live = self.target / "sample"
        self.live.mkdir()
        (self.live / "run").write_text("original")
        (self.live / "run").chmod(0o751)
        (self.live / "link").symlink_to("run")
        self.source = self.root / "new"
        self.source.mkdir()
        (self.source / "run").write_text("replacement")
        self.before = legacy.tree_digest(self.live)
        self.after = legacy.tree_digest(self.source)

    def plan(self, tx="tx"):
        return {
            "id": tx,
            "operations": [{
                "name": "sample", "source": str(self.source),
                "before_hash": self.before, "after_hash": self.after,
                "backup": f"{STATE}/backups/{tx}/sample",
            }],
            "prior_receipt": {"version": 1}, "next_receipt": {"version": 2},
        }

    def crash(self, plan, point):
        child = subprocess.run(
            [sys.executable, __file__, "crash", str(self.target), point],
            input=json.dumps(plan), text=True, capture_output=True, timeout=15,
        )
        self.assertEqual(child.returncode, 77, child.stderr)

    def check_recovery(self, tx):
        self.assertEqual(recover(self.target, tx)["status"], "restored")
        self.assertEqual(recover(self.target, tx)["status"], "already-restored")
        self.assertEqual(tree_digest(self.live), self.before)
        self.assertEqual((self.live / "run").read_text(), "original")
        self.assertEqual((self.live / "run").stat().st_mode & 0o777, 0o751)
        self.assertEqual(os.readlink(self.live / "link"), "run")
        self.assertEqual(self.receipt.read_bytes(), self.prior)

    def test_digest_matches_installer_without_following_links(self):
        nested = self.live / "nested"
        nested.mkdir()
        (nested / "large").write_bytes(b"x" * (1024 * 1024 + 1))
        (nested / "loop").symlink_to("..")
        (nested / "external").symlink_to(self.source)
        (nested / "dangling").symlink_to("missing")
        expected = legacy.tree_digest(self.live)
        (self.source / "run").write_text("changed outside")
        self.assertEqual(tree_digest(self.live), expected)

    def test_crash_between_backup_and_receipt(self):
        for point in ("backup", "removed", "replacement", "before-receipt", "receipt"):
            with self.subTest(point=point):
                self.crash(self.plan(point), point)
                self.check_recovery(point)

    def test_staged_removal_and_rollback(self):
        plan = self.plan()
        plan["operations"][0].update(source=None, after_hash=None, backup=None)
        plan["next_receipt"] = None
        self.crash(plan, "removed")
        self.assertFalse(self.live.exists())
        self.check_recovery("tx")
        plan["id"] = "remove"
        apply_transaction(self.target, plan)
        self.assertFalse(self.live.exists())
        self.assertFalse(self.receipt.exists())
        self.assertEqual(rollback(self.target, "remove")["status"], "restored")
        self.assertEqual(self.receipt.read_bytes(), self.prior)
        self.assertEqual(legacy.tree_digest(self.live), self.before)

    def test_force_update_restore_and_latest_only_rollback(self):
        force = self.plan()
        backup = self.target / force["operations"][0]["backup"]
        self.assertEqual(apply_transaction(self.target, force)["status"], "committed")
        self.assertEqual(tree_digest(backup), self.before)
        self.assertEqual(tree_digest(self.live), self.after)
        self.assertEqual(recover(self.target, "tx")["status"], "committed")
        update = self.plan("update")
        (self.source / "run").write_text("upgrade")
        upgraded = tree_digest(self.source)
        update["operations"][0].update(before_hash=self.after, after_hash=upgraded, backup=None)
        update.update(prior_receipt={"version": 2}, next_receipt={"version": 3})
        apply_transaction(self.target, update)
        restore = self.plan("restore")
        restore["operations"][0].update(
            source=str(backup), before_hash=upgraded, after_hash=self.before, backup=None,
        )
        restore.update(prior_receipt={"version": 3}, next_receipt=None)
        apply_transaction(self.target, restore)
        self.assertEqual(tree_digest(self.live), self.before)
        with self.assertRaises(ValueError):
            rollback(self.target, "update")
        rollback(self.target, "restore")
        self.assertEqual(rollback(self.target, "restore")["status"], "already-restored")
        self.assertEqual(tree_digest(self.live), upgraded)
        self.assertEqual(tree_digest(backup), self.before)
        self.assertEqual(json.loads(self.receipt.read_bytes()), {"version": 3})

    def test_fresh_install_and_rollback(self):
        plan = self.plan()
        plan["operations"][0].update(before_hash=None, backup=None)
        plan["prior_receipt"] = None
        target = self.root / "fresh"
        apply_transaction(target, plan)
        self.assertEqual(legacy.tree_digest(target / "sample"), self.after)
        rollback(target, "tx")
        self.assertFalse((target / "sample").exists())
        self.assertFalse((target / STATE / "receipt.json").exists())

    def test_disk_failure_is_recoverable_and_blocks_other_writers(self):
        replace = os.replace

        def full(src, dst):
            if dst == self.receipt:
                raise OSError("disk full")
            replace(src, dst)

        with mock.patch("os.replace", full), self.assertRaisesRegex(OSError, "disk full"):
            apply_transaction(self.target, self.plan())
        competing = self.plan("other")
        competing["operations"][0].update(before_hash=self.after, backup=None)
        with self.assertRaises(ValueError):
            apply_transaction(self.target, competing)
        self.check_recovery("tx")

    def test_copies_and_directories_synced_before_journal(self):
        nested = self.source / "nested"
        nested.mkdir()
        (nested / "data").write_bytes(b"payload")
        (nested / "external").symlink_to(self.live)
        self.after = legacy.tree_digest(self.source)
        tx = self.state / "transactions" / "tx"
        stage = tx / "staged" / "sample"
        original = tx / "original" / "sample"
        backup = self.state / "backups" / "tx"
        fsync, replace = os.fsync, os.replace
        synced = set()

        def sync(fd):
            fsync(fd)
            synced.add(os.fstat(fd).st_ino)

        def publish(src, dst):
            if dst == self.state / "transaction.json" and not dst.exists():
                expected = (
                    stage / "run", stage / "nested" / "data", stage / "nested", stage,
                    original / "run", original, tx / "staged", tx / "original",
                    tx / "before", tx, tx.parent, backup, backup.parent, self.state,
                )
                self.assertEqual([p for p in expected if p.stat().st_ino not in synced], [])
                self.assertNotIn((self.live / "run").stat().st_ino, synced)
            replace(src, dst)

        with mock.patch("os.fsync", sync), mock.patch("os.replace", publish):
            apply_transaction(self.target, self.plan())

    def test_failed_backup_sync_stops_before_journal(self):
        original = self.state / "transactions" / "tx" / "original" / "sample" / "run"
        fsync = os.fsync

        def fail(fd):
            if original.exists() and os.path.samestat(os.fstat(fd), original.stat()):
                raise OSError("backup sync failed")
            fsync(fd)

        with mock.patch("os.fsync", fail), self.assertRaisesRegex(OSError, "backup sync"):
            apply_transaction(self.target, self.plan())
        self.assertFalse((self.state / "transaction.json").exists())
        self.assertEqual(tree_digest(self.live), self.before)
        self.assertEqual(self.receipt.read_bytes(), self.prior)

    def test_two_writers(self):
        # While the first writer is staging, a second process cannot enter.
        copytree = shutil.copytree
        results = []

        def competing_copy(*args, **kwargs):
            if not results:
                results.append(subprocess.run(
                    [sys.executable, __file__, "crash", str(self.target), "never"],
                    input=json.dumps(self.plan("other")), text=True,
                    capture_output=True, timeout=5,
                ))
            return copytree(*args, **kwargs)

        with mock.patch("shutil.copytree", competing_copy):
            apply_transaction(self.target, self.plan())
        self.assertIn("BlockingIOError", results[0].stderr)
        self.assertEqual(legacy.tree_digest(self.live), self.after)

    def test_preflight_rejects_stale_receipt_source_and_destination(self):
        for field in ("prior_receipt", "before_hash", "after_hash"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                plan = self.plan(field)
                if field == "prior_receipt":
                    plan[field] = {"version": True}
                else:
                    plan["operations"][0][field] = "0" * 64
                apply_transaction(self.target, plan)
        self.assertEqual(legacy.tree_digest(self.live), self.before)
        self.assertEqual(self.receipt.read_bytes(), self.prior)

    def test_inconsistent_actions_rejected_before_staging(self):
        cases = (
            dict(action="install", source=None, after_hash=None),
            dict(action="remove"),
            dict(action="install"),
            dict(action=None),
            dict(action="unknown"),
            dict(action="update", before_hash=None, name="fresh", backup=None),
            dict(source=None, before_hash=None, after_hash=None, name="fresh", backup=None),
            dict(action="remove", after_hash=None),
        )
        for index, fields in enumerate(cases):
            with self.subTest(fields=fields):
                target = self.root / f"case{index}"
                shutil.copytree(self.target, target, symlinks=True)
                plan = self.plan()
                plan["operations"][0].update(fields)
                with self.assertRaises(ValueError):
                    apply_transaction(target, plan)
                self.assertFalse((target / STATE / "transactions" / "tx").exists())
                self.assertFalse((target / STATE / "backups").exists())
                self.assertEqual(tree_digest(target / "sample"), self.before)
                self.assertEqual((target / STATE / "receipt.json").read_bytes(), self.prior)

    def test_consistent_optional_actions(self):
        plan = self.plan()
        op = plan["operations"][0]
        op["action"] = "update"
        plan["operations"].extend([
            dict(op, action="install", name="fresh", before_hash=None, backup=None),
            dict(op, action="remove", name="old", after_hash=None, source=None, backup=None),
        ])
        old = self.target / "old"
        shutil.copytree(self.live, old, symlinks=True)
        apply_transaction(self.target, plan)
        self.assertEqual(tree_digest(self.live), self.after)
        self.assertEqual(tree_digest(self.target / "fresh"), self.after)
        self.assertFalse(old.exists())
        rollback(self.target, "tx")
        self.assertEqual(tree_digest(old), self.before)

    def test_edit_during_staging_stops_before_first_move(self):
        other = self.target / "other"
        copytree = shutil.copytree
        for change in ("other", "receipt"):
            with self.subTest(change=change):
                if other.exists():
                    other.rmdir()
                self.receipt.write_bytes(self.prior)
                plan = self.plan(change)
                op = plan["operations"][0]
                plan["operations"].append(dict(op, name="other", before_hash=None, backup=None))

                def edit(*args, **kwargs):
                    result = copytree(*args, **kwargs)
                    if change == "receipt":
                        self.receipt.write_bytes(b"{}")
                    else:
                        other.mkdir(exist_ok=True)
                    return result

                with mock.patch("shutil.copytree", edit), self.assertRaises(ValueError):
                    apply_transaction(self.target, plan)
                self.assertEqual(legacy.tree_digest(self.live), self.before)
                self.assertFalse((self.target / op["backup"]).exists())
                if change == "receipt":
                    self.assertEqual(self.receipt.read_bytes(), b"{}")
                else:
                    self.assertTrue(other.is_dir())

    def test_live_edit_before_force_backup_stops_publication(self):
        plan = self.plan()
        replace = os.replace

        def edit(src, dst):
            replace(src, dst)
            if dst == self.state / "transaction.json":
                (self.live / "run").write_text("late edit")

        with mock.patch("os.replace", edit), self.assertRaises(ValueError):
            apply_transaction(self.target, plan)
        self.assertFalse((self.target / plan["operations"][0]["backup"]).exists())
        self.assertEqual((self.live / "run").read_text(), "late edit")
        self.assertEqual(self.receipt.read_bytes(), self.prior)

    def test_recovery_resumes_interrupted_rollback(self):
        apply_transaction(self.target, self.plan())
        replace = os.replace

        def stop(src, dst):
            replace(src, dst)
            if src == self.live:
                raise OSError("interrupted rollback")

        with mock.patch("os.replace", stop), self.assertRaisesRegex(OSError, "interrupted"):
            rollback(self.target, "tx")
        self.assertFalse(self.live.exists())
        self.check_recovery("tx")

    def test_recovery_rechecks_sources_after_restoring_record(self):
        journal = self.state / "transaction.json"
        replace = os.replace
        for slot in ("live", "before"):
            with self.subTest(slot=slot):
                self.crash(self.plan(slot), "receipt")
                receipt = self.receipt.read_bytes()
                tx = self.state / "transactions" / slot
                snapshot = tx / "before" / "sample"
                source = self.live if slot == "live" else snapshot

                def edit(src, dst):
                    replace(src, dst)
                    if dst == journal and json.loads(journal.read_bytes())["status"] == "restoring":
                        (source / "run").write_text("late edit")

                with mock.patch("os.replace", edit), self.assertRaises(ValueError):
                    recover(self.target, slot)
                self.assertEqual((source / "run").read_text(), "late edit")
                self.assertEqual(self.receipt.read_bytes(), receipt)
                (source / "run").write_text("replacement" if slot == "live" else "original")
                self.check_recovery(slot)

    def test_recovery_rechecks_whole_batch_before_receipt(self):
        plan = self.plan()
        plan["operations"].append(dict(plan["operations"][0], name="other",
                                       before_hash=None, backup=None))
        self.crash(plan, "receipt")
        receipt = self.receipt.read_bytes()
        other = self.target / "other"
        replace = os.replace

        def edit(src, dst):
            replace(src, dst)
            if dst == self.live:
                other.mkdir()

        with mock.patch("os.replace", edit), self.assertRaises(ValueError):
            recover(self.target, "tx")
        self.assertTrue(other.is_dir())
        self.assertEqual(self.receipt.read_bytes(), receipt)
        other.rmdir()
        self.check_recovery("tx")

    def test_recovery_preserves_destination_created_during_source_check(self):
        self.crash(self.plan(), "receipt")
        receipt = self.receipt.read_bytes()
        snapshot = self.state / "transactions" / "tx" / "before" / "sample"
        open_path = Path.open

        def edit(path, *args, **kwargs):
            if path == snapshot / "run" and not self.live.exists():
                self.live.mkdir()
            return open_path(path, *args, **kwargs)

        with mock.patch.object(Path, "open", edit), self.assertRaises(ValueError):
            recover(self.target, "tx")
        self.assertEqual(list(self.live.iterdir()), [])
        self.assertEqual(tree_digest(snapshot), self.before)
        self.assertEqual(self.receipt.read_bytes(), receipt)
        self.live.rmdir()
        self.check_recovery("tx")

    def test_edited_backup_or_snapshot_blocks_rollback(self):
        plan = self.plan()
        apply_transaction(self.target, plan)
        snapshot = self.state / "transactions" / "tx" / "before" / "sample"
        backup = self.target / plan["operations"][0]["backup"]
        for tree in (snapshot, backup):
            with self.subTest(tree=tree):
                (tree / "run").write_text("local change")
                with self.assertRaises(ValueError):
                    rollback(self.target, "tx")
                self.assertEqual((tree / "run").read_text(), "local change")
                self.assertEqual(legacy.tree_digest(self.live), self.after)
                (tree / "run").write_text("original")
        rollback(self.target, "tx")
        self.assertEqual(legacy.tree_digest(backup), self.before)
        self.assertEqual(legacy.tree_digest(self.live), self.before)

    def test_recovery_rejects_mode_changes_in_snapshot_backup_and_live(self):
        plan = self.plan()
        self.crash(plan, "receipt")
        receipt = self.receipt.read_bytes()
        tx = self.state / "transactions" / "tx"
        snapshot = tx / "before" / "sample"
        backup = self.target / plan["operations"][0]["backup"]
        for path in (snapshot / "run", snapshot, backup / "run", self.live / "run"):
            original = stat.S_IMODE(path.stat().st_mode)
            changed = 0o773 if path == snapshot / "run" else original ^ 0o020
            path.chmod(changed)
            self.assertEqual(tree_digest(snapshot), self.before)
            self.assertEqual(tree_digest(backup), self.before)
            self.assertEqual(tree_digest(self.live), self.after)
            with self.assertRaises(ValueError, msg=str(path)):
                recover(self.target, "tx")
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), changed)
            self.assertEqual(self.receipt.read_bytes(), receipt)
            path.chmod(original)
        self.check_recovery("tx")

    def test_mode_change_during_copy_stops_before_journal(self):
        copytree = shutil.copytree

        def edit(src, dst, **kwargs):
            result = copytree(src, dst, **kwargs)
            if Path(src) == self.source:
                run = dst / "run"
                run.chmod(stat.S_IMODE(run.stat().st_mode) ^ 0o020)
            return result

        with mock.patch("shutil.copytree", edit), self.assertRaises(ValueError):
            apply_transaction(self.target, self.plan())
        self.assertFalse((self.state / "transaction.json").exists())
        self.assertEqual(tree_digest(self.live), self.before)
        self.assertEqual(self.receipt.read_bytes(), self.prior)

    def test_divergence_stops_entire_recovery(self):
        plan = self.plan()
        other = self.target / "another"
        plan["operations"].append(dict(plan["operations"][0], name="another",
                                       before_hash=None, backup=None))
        self.crash(plan, "before-receipt")
        (self.live / "run").write_text("user edit")
        with self.assertRaises(ValueError):
            recover(self.target, "tx")
        self.assertEqual((self.live / "run").read_text(), "user edit")
        self.assertEqual(legacy.tree_digest(other), self.after)
        backup = self.target / plan["operations"][0]["backup"]
        self.assertEqual(legacy.tree_digest(backup), self.before)
        (self.live / "run").write_text("replacement")
        self.receipt.write_bytes(b"{}")
        with self.assertRaises(ValueError):
            recover(self.target, "tx")
        self.assertEqual(self.receipt.read_bytes(), b"{}")
        self.assertEqual(legacy.tree_digest(other), self.after)

    def test_invalid_paths_and_duplicate_names(self):
        for field, value in (("name", "../outside"), ("name", "unsafe/name"),
                             ("backup", f"{STATE}/backups/../sample"),
                             ("backup", f"{STATE}/backups/other/sample"),
                             ("source", "relative"), ("source", str(self.root)),
                             ("source", None), ("name", None)):
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                plan = self.plan()
                plan["operations"][0][field] = value
                apply_transaction(self.target, plan)
        plan = self.plan()
        plan["operations"] *= 2
        with self.assertRaises(ValueError):
            apply_transaction(self.target, plan)
        with self.assertRaises(ValueError):
            apply_transaction(self.target, self.plan("../escape"))
        with self.assertRaises(ValueError):
            recover(self.target, "../escape")
        self.assertEqual(legacy.tree_digest(self.live), self.before)

    def test_symlink_traversal_is_rejected(self):
        outside = self.root / "outside"
        outside.mkdir()
        paths = (
            "", STATE, f"{STATE}/transactions", f"{STATE}/transaction.json",
            f"{STATE}/backups", f"{STATE}/backups/tx", f"{STATE}/backups/tx/sample",
            f"{STATE}/receipt.json", "sample",
        )
        for index, rel in enumerate(paths):
            with self.subTest(rel=rel):
                target = self.root / f"case{index}"
                link = target / rel
                link.parent.mkdir(parents=True, exist_ok=True)
                link.symlink_to(outside)
                plan = self.plan()
                plan["prior_receipt"] = None
                if rel != "sample" and rel != "":
                    (target / "sample").mkdir()
                plan["operations"][0]["before_hash"] = legacy.tree_digest(outside)
                with self.assertRaises((OSError, ValueError)):
                    apply_transaction(target, plan)
                self.assertTrue(link.is_symlink())
                self.assertEqual(list(outside.iterdir()), [])
        link = self.root / "alias"
        link.symlink_to(self.root)
        plan = self.plan()
        plan["operations"][0]["source"] = str(link / "new")
        with self.assertRaises((OSError, ValueError)):
            apply_transaction(self.target, plan)

    def test_recovery_revalidates_journal_paths(self):
        self.crash(self.plan(), "replacement")
        journal = self.state / "transaction.json"
        original = journal.read_bytes()
        for field, value in (("name", "../new"), ("backup", str(self.source))):
            with self.subTest(field=field):
                data = json.loads(original)
                data["operations"][0][field] = value
                journal.write_text(json.dumps(data))
                with self.assertRaises(ValueError):
                    recover(self.target, "tx")
                self.assertEqual(tree_digest(self.source), self.after)
                self.assertEqual(tree_digest(self.live), self.after)
        journal.write_bytes(original)
        self.check_recovery("tx")

    def test_recovery_rechecks_symlinks(self):
        self.crash(self.plan(), "replacement")
        tx = self.state / "transactions" / "tx"
        saved = self.root / "saved"
        tx.rename(saved)
        tx.symlink_to(saved)
        with self.assertRaises((OSError, ValueError)):
            recover(self.target, "tx")
        self.assertEqual(legacy.tree_digest(self.live), self.after)
        tx.unlink()
        saved.rename(tx)
        self.check_recovery("tx")


if __name__ == "__main__":
    if sys.argv[1:2] == ["crash"]:
        interrupt(Path(sys.argv[2]), json.load(sys.stdin), sys.argv[3])
    else:
        unittest.main()
