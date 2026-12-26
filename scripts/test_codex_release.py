"""Exercise the actual Codex distribution, outside the source checkout."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]


class CodexRelease(unittest.TestCase):
    def test_clean_distribution(self):
        with tempfile.TemporaryDirectory() as temp:
            archive = Path(temp) / "codex.tar.gz"
            subprocess.run(["bash", "scripts/package-codex.sh", archive], cwd=ROOT, check=True)
            subprocess.run(["tar", "-xzf", archive, "-C", temp], check=True)
            package = Path(temp) / "charlies-stack"
            home = Path(temp) / "home"
            home.mkdir()
            target = home / ".agents/skills"

            def cli(command, *args, harness="codex", success=True):
                result = subprocess.run(
                    [f"./scripts/{command}.sh", "--scope", "user", "--harness", harness, *args],
                    cwd=package, env={"PATH": os.environ["PATH"], "HOME": str(home),
                                      "PYTHON": sys.executable},
                    capture_output=True, text=True,
                )
                self.assertEqual(result.returncode == 0, success, result.stderr)
                if not success:
                    self.assertIn("Codex only", result.stderr)

            for harness in ("claude", "cursor"):
                cli("install", "--profile", "full", harness=harness, success=False)
            cli("install", "--profile", "full", "--dry-run")
            self.assertFalse(target.exists())
            cli("install", "--profile", "full")
            expected = {e["name"] for e in json.loads((package / "manifest.json").read_text())["skills"]}
            self.assertEqual({p.parent.name for p in target.glob("*/SKILL.md")}, expected)
            cli("doctor", "--json")
            cli("update", "--profile", "full")
            cli("uninstall", "--all")
            self.assertFalse(list(target.glob("*/SKILL.md")))
            self.assertFalse((target / ".charlies-workflow-skills/receipt.json").exists())

            legacy = target / ".charlies-workflow-skills/receipt.json"
            legacy.parent.mkdir(parents=True, exist_ok=True)
            legacy.write_text(json.dumps({
                "schema_version": 1, "target_dir": str(target.resolve()), "skills": [],
                "package": "charlies-workflow-skills", "harness": "claude",
            }))
            result = subprocess.run(
                [sys.executable, "scripts/skill-package.py", "uninstall", "--target-dir", target],
                cwd=package, capture_output=True, text=True,
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("does not match", result.stderr)
            self.assertTrue(legacy.exists())


if __name__ == "__main__":
    unittest.main()
