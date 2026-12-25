#!/usr/bin/env python3
"""Local package tests and small synthetic FFmpeg edits; no Studio or network."""
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from skill_relationships import catalog, load_manifest
from test_skill_package import SCRIPT
from test_stack_baseline import EDITING, EDITORIAL, ROOT, TATIROU


class IsolatedTestCase(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        env = patch.dict(os.environ, HOME=temp.name)
        env.start()
        self.addCleanup(env.stop)


class MediaTests(IsolatedTestCase):
    def test_direct_install(self):
        for harness in ("codex", "claude", "cursor"):
            target = self.home / harness
            result = subprocess.run(
                [sys.executable, SCRIPT, "install", "--harness", harness,
                 "--target-dir", target, "--skill", TATIROU],
                capture_output=True, text=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual({d.parent.name for d in target.glob("*/SKILL.md")},
                             EDITING | {TATIROU})
            entry = (target / TATIROU / "SKILL.md").read_text()
            self.assertEqual("disable-model-invocation: true" in entry, harness != "codex")
            for helper in EDITING:
                self.assertTrue((target / helper / "NOTICE.txt").is_file())

    def test_catalog_and_provenance(self):
        units = catalog(load_manifest(ROOT))["entries"]
        inventory = json.loads((ROOT / "evals/stack-baseline.json").read_text())
        self.assertTrue(EDITING | EDITORIAL <= units.keys())
        for row in inventory["transfer"]:
            name = row["name"]
            if name not in EDITING | EDITORIAL:
                continue
            entry = units[name]
            self.assertEqual(entry["source"]["commit"], inventory["revisions"]["transfer"])
            self.assertEqual(entry["source"]["tree"], row["tree"])
            self.assertEqual(entry["license"], row["license"])
            folder = ROOT / entry["package_path"]
            self.assertIn(row["upstream"], (folder / "NOTICE.txt").read_text())
            self.assertEqual(set(entry["required_resources"]),
                             {p.relative_to(folder).as_posix() for p in folder.rglob("*")
                              if p.is_file() and p != folder / "SKILL.md"})
        self.assertEqual(units[TATIROU]["routing"]["deliverables"], ["studio"])
        self.assertFalse(units[TATIROU]["activation"]["implicit"])

    def test_offline_package(self):
        licenses = {
            "MIT": "be8811056fcb4e42ffc633e7d6a81d24891b08df063e58178128c5061257265d",
            "Apache-2.0": "4259155fb06f127687ee7b0a8a3682d45132db0f2da26cbc0b7a2d1e796436b8",
        }
        for name in EDITING | EDITORIAL:
            folder = ROOT / "skills" / name
            license_id = "MIT" if name in EDITORIAL else "Apache-2.0"
            self.assertEqual(hashlib.sha256((folder / "LICENSE.txt").read_bytes()).hexdigest(),
                             licenses[license_id])
            for path in folder.rglob("*"):
                self.assertNotIn(path.suffix, {".woff2", ".mp3"})
                if path.suffix == ".md":
                    for line in path.read_text().splitlines():
                        self.assertNotRegex(line, r"^\s*(?:npx |heygen |git push |gh pr |"
                                            r"hyperframes (?:browser ensure|capture https?://|"
                                            r"upgrade|add |skills |auth |feedback|publish))", str(path))

    def test_media_preflight(self):
        from check_stack_media import require_media_tools

        with patch("check_stack_media.shutil.which", return_value=None):
            with self.assertRaisesRegex(RuntimeError, "ffmpeg.*ffprobe"):
                require_media_tools()
        with patch("check_stack_media.shutil.which", return_value="/tools/fake"), \
                patch("check_stack_media.subprocess.run"), \
                patch("check_stack_media.ffmpeg", return_value=b""):
            with self.assertRaisesRegex(RuntimeError, "drawtext.*libx264"):
                require_media_tools()


class EncodedMediaTests(IsolatedTestCase):
    @classmethod
    def setUpClass(cls):
        from check_stack_media import require_media_tools

        require_media_tools()

    def test_burned_captions_match_each_shot(self):
        from check_stack_media import check_master, create_project, encode, ffmpeg, make_takes

        spec = json.loads((ROOT / "evals/fixtures/stack/media.json").read_text())
        project = create_project(self.home, make_takes(self.home, spec), spec)
        valid = encode(project, spec)
        for name, overlay in {
            "wrong-text": "drawtext=text=ONE:fontsize=24:fontcolor=white:x=(w-tw)/2:y=201:enable='lt(t,2)',"
                          "drawtext=text=TWO:fontsize=24:fontcolor=white:x=(w-tw)/2:y=201:enable='gte(t,2)'",
            "rectangle": "drawbox=135:201:50:18:white:fill",
        }.items():
            with self.subTest(name=name):
                broken = project / f"{name}.mp4"
                ffmpeg("-i", valid, "-map", "0", "-c", "copy", "-c:v", "libx264",
                       "-vf", "drawbox=112:192:96:40:black:fill," + overlay, broken)
                self.assertEqual(check_master(broken, spec)["errors"], ["captions"])

    def test_timestamp_only_audio_drift(self):
        from check_stack_media import check_master, create_project, encode, ffmpeg, make_takes

        spec = json.loads((ROOT / "evals/fixtures/stack/media.json").read_text())
        project = create_project(self.home, make_takes(self.home, spec), spec)
        # Avoid AAC priming differences when shifting the first audio packet.
        aligned = project / "aligned.mp4"
        shifted = project / "shifted.mp4"
        ffmpeg("-i", encode(project, spec), "-map", "0", "-c", "copy", "-c:a", "alac", aligned)
        ffmpeg("-i", aligned, "-itsoffset", "0.2", "-i", aligned, "-map", "0:v",
               "-map", "1:a", "-map", "0:s", "-c", "copy", shifted)
        decode = ("-map", "0:a", "-f", "s16le", "-")
        self.assertEqual(ffmpeg("-i", aligned, *decode), ffmpeg("-i", shifted, *decode))
        self.assertEqual(check_master(aligned, spec)["errors"], [])
        self.assertEqual(check_master(shifted, spec)["errors"], ["sync"])

    def test_combined_pcm_and_timestamp_drift(self):
        from check_stack_media import check_master, create_project, encode, ffmpeg, make_takes

        spec = json.loads((ROOT / "evals/fixtures/stack/media.json").read_text())
        project = create_project(self.home, make_takes(self.home, spec), spec)
        delayed = project / "delayed.mp4"
        shifted = project / "shifted.mp4"
        ffmpeg("-i", encode(project, spec), "-map", "0", "-c", "copy", "-c:a", "alac",
               "-af", "adelay=30,atrim=duration=4", delayed)
        ffmpeg("-i", delayed, "-itsoffset", "0.04", "-i", delayed, "-map", "0:v",
               "-map", "1:a", "-map", "0:s", "-c", "copy", shifted)
        self.assertEqual(check_master(delayed, spec)["errors"], [])
        self.assertEqual(check_master(shifted, spec)["errors"], ["sync"])

    def test_audio_relative_to_actual_video_mark(self):
        from check_stack_media import RATE, timeline_in_sync, ffmpeg

        spec = json.loads((ROOT / "evals/fixtures/stack/media.json").read_text())
        audio = ffmpeg("-f", "lavfi", "-i",
                       "sine=f=880:r=48000:d=0.20,adelay=250,apad=whole_dur=2,aloop=loop=1:size=96000",
                       "-ar", str(RATE), "-f", "s16le", "-")
        video = [{"media_type": "video", "pts_time": i / spec["fps"] - (0.04 if i else 0)}
                 for i in range(4 * spec["fps"])]
        frame = {"media_type": "audio", "pts_time": 0.03, "nb_samples": len(audio) // 2}
        with patch("check_stack_media.subprocess.check_output",
                   return_value=json.dumps({"frames": video + [frame]})):
            self.assertFalse(timeline_in_sync(Path("fixture"), spec, RATE, audio))

    def test_simulated_stream_metadata_is_not_enough(self):
        self.assertTrue((ROOT / "scripts/check_stack_media.py").exists())
        from check_stack_media import check_master

        fixture = json.loads((ROOT / "evals/fixtures/stack/media.json").read_text())
        fake = self.home / "invalid.mp4"
        fake.write_bytes(b"not encoded media")
        streams = [
            {"codec_type": "video", "width": 320, "height": 240, "avg_frame_rate": "24/1"},
            {"codec_type": "audio", "tags": {"language": "spa"}},
            {"codec_type": "subtitle", "tags": {"language": "spa"}},
        ]
        with patch("check_stack_media.probe", return_value=streams):
            self.assertFalse(check_master(fake, fixture)["passed"])

    def test_editable_project_and_encoded_output(self):
        self.assertTrue((ROOT / "scripts/check_stack_media.py").exists(),
                        "missing editable project and encoded master verification")
        from check_stack_media import check_master, create_project, encode, make_takes

        expected = json.loads((ROOT / "evals/fixtures/stack/media.json").read_text())
        takes = make_takes(self.home, expected)
        before = [hashlib.sha256(p.read_bytes()).digest() for p in takes]
        project = create_project(self.home, takes, expected)
        handoff = json.loads((project / "handoff.json").read_text())
        self.assertEqual((project / handoff["studio"]).resolve(),
                         (project / handoff["chat"]).resolve())
        html = (project / "index.html").read_text()
        self.assertIn("data-composition-id", html)
        for take in takes:
            self.assertIn(take.name, html)
        valid = encode(project, expected)
        result = check_master(valid, expected)
        self.assertTrue(result["passed"], result)
        self.assertEqual(result["sha256"], hashlib.sha256(valid.read_bytes()).hexdigest())
        self.assertFalse(check_master(valid, dict(expected, tone_hz=440))["passed"])
        for issue in ("sync", "language", "captions", "face", "color", "order", "truncated"):
            with self.subTest(issue=issue):
                broken = encode(project, expected, issue)
                report = check_master(broken, expected)
                self.assertFalse(report["passed"], report)
                self.assertIn(issue, report["errors"])
        self.assertEqual(before, [hashlib.sha256(p.read_bytes()).digest() for p in takes])


if __name__ == "__main__":
    unittest.main()
