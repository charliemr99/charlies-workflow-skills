#!/usr/bin/env python3
"""Offline QA for the small two-shot Stack calibration fixture, not arbitrary uploads.

Local tests need ffprobe and FFmpeg with drawtext, a default font and libx264 on PATH.
Rendering also needs Node.js 22+, HYPERFRAMES_CLI and HYPERFRAMES_BROWSER_PATH
pointing to an existing local CLI and Chrome executable.
"""
from __future__ import annotations

import argparse
import functools
import hashlib
import json
import math
import os
import shutil
import subprocess
import tempfile
from array import array
from fractions import Fraction
from pathlib import Path
from typing import Any

Doc = dict[str, Any]
RATE = 48000


def ffmpeg(*args) -> bytes:
    return subprocess.run(
        ["ffmpeg", "-nostdin", "-v", "error", "-xerror", *args],
        check=True, capture_output=True, timeout=60,
    ).stdout


def require_media_tools() -> None:
    """Require the local FFmpeg build used by the synthetic fixture."""
    missing = [tool for tool in ("ffmpeg", "ffprobe") if not shutil.which(tool)]
    if missing:
        raise RuntimeError(f"Missing {', '.join(missing)} on PATH. Provide FFmpeg and ffprobe "
                           "with drawtext and libx264 support.")
    try:
        subprocess.run(["ffprobe", "-version"], check=True, capture_output=True, timeout=10)
        for listing, feature in (("-filters", "drawtext"), ("-encoders", "libx264")):
            rows = ffmpeg("-hide_banner", listing).decode().splitlines()
            if not any(row.split()[1:2] == [feature] for row in rows):
                missing.append(feature)
    except (OSError, subprocess.SubprocessError) as error:
        raise RuntimeError(f"Check the ffmpeg and ffprobe executables on PATH: {error}") from error
    if missing:
        raise RuntimeError(f"FFmpeg lacks {', '.join(missing)}. Use a full FFmpeg build with "
                           "the drawtext filter and libx264 encoder on PATH.")
    try:
        ffmpeg("-f", "lavfi", "-i", "color=s=96x40,drawtext=text=UNO:fontsize=24",
               "-frames:v", "1", "-c:v", "libx264", "-f", "null", "-")
    except subprocess.CalledProcessError as error:
        raise RuntimeError("FFmpeg cannot render text with libx264. Check drawtext, the default "
                           f"font and the encoder: {error.stderr.decode(errors='replace').strip()}") from error


def probe(path: Path) -> list[dict]:
    raw = subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_streams", "-of", "json", path],
        stderr=subprocess.PIPE, timeout=30,
    )
    return json.loads(raw)["streams"]


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def make_takes(root: Path, spec: Doc) -> list[Path]:
    takes = []
    for index, shot in enumerate(spec["takes"]):
        path = root / f'take-{shot["id"]}.mp4'
        delay = round((spec["audio_marks"][index] - index * spec["shot_seconds"]) * 1000)
        ffmpeg(
            "-f", "lavfi", "-i",
            f'smptebars=s={spec["width"]}x{spec["height"]}:r={spec["fps"]}:d={spec["shot_seconds"]},'
            f'drawbox=0:0:44:44:{shot["marker"]}:fill,drawbox=120:55:80:80:0xffc080:fill,'
            "drawbox=0:180:iw:60:black:fill,"
            "drawtext=text='%{pts\\:hms}':fontsize=14:x=4:y=150:fontcolor=white",
            "-f", "lavfi", "-i",
            f'sine=f={spec["tone_hz"]}:r={RATE}:d={spec["tone_seconds"]},'
            f'adelay={delay},apad=whole_dur={spec["shot_seconds"]}',
            "-c:v", "libx264", "-crf", "12", "-pix_fmt", "yuv420p", "-c:a", "aac", path,
        )
        takes.append(path)
    return takes


def caption_image(text: str, width: int, height: int, *output: str | Path) -> bytes:
    return ffmpeg("-f", "lavfi", "-i", f"color=black:s={width}x{height},"
                  f"drawtext=text='{text}':fontsize=24:fontcolor=white:x=(w-tw)/2:y=9",
                  "-frames:v", "1", "-pix_fmt", "rgb24", *output)


@functools.lru_cache(maxsize=16)
def caption_reference(text: str, width: int, height: int) -> bytes:
    # Regenerate from the expected cue, never from the editable project or master.
    return caption_image(text, width, height, "-f", "rawvideo", "-")


def create_project(root: Path, takes: list[Path], spec: Doc) -> Path:
    project = root / "edit"
    project.mkdir()
    duration = spec["shot_seconds"]
    clips = []
    cues = []
    x, y, w, h = spec["controls"]["captions"]["region"]
    for i, (take, shot) in enumerate(zip(takes, spec["takes"])):
        shutil.copyfile(take, project / take.name)
        # Separate timed overlays keep browser font substitution out of calibration.
        caption = project / f"caption-{i}.png"
        caption_image(shot["caption"], w, h, caption)
        start = i * duration
        timing = f'class="clip" data-start="{start}" data-duration="{duration}"'
        clips.extend([
            f'<video id="v{i}" {timing} data-track-index="0" src="{take.name}" muted playsinline></video>',
            f'<audio id="a{i}" {timing} data-track-index="1" src="{take.name}"></audio>',
            f'<img id="c{i}" {timing} data-track-index="2" src="{caption.name}" alt="{shot["caption"]}">',
        ])
        cues.append(f"{i + 1}\n00:00:{start:02},000 --> 00:00:{start+duration:02},000\n"
                    f'{shot["caption"]}\n')
    html = f"""<!doctype html>
<html lang="{spec['language']}"><head><meta charset="utf-8">
<style>
body {{ margin:0; background:black }}
main {{ position:relative; width:{spec['width']}px; height:{spec['height']}px }}
video {{ position:absolute; inset:0 }}
img {{ position:absolute; left:{x}px; top:{y}px; width:{w}px; height:{h}px }}
</style></head><body>
<main data-composition-id="edit" data-no-timeline data-start="0" data-duration="{duration * len(takes)}"
      data-width="{spec['width']}" data-height="{spec['height']}">
{os.linesep.join(clips)}
</main></body></html>
"""
    (project / "index.html").write_text(html)
    (project / "captions.srt").write_text("\n".join(cues))
    (project / "handoff.json").write_text(json.dumps({
        "studio": "index.html", "chat": "index.html",
        "sources": {p.name: digest(p) for p in takes},
    }, indent=2))
    return project


def mux(project: Path, video: Path, spec: Doc, name: str) -> Path:
    path = project / f"{name}.mp4"
    lang = "eng" if name == "language" else spec["stream_language"]
    ffmpeg("-i", video, "-i", project / "captions.srt", "-map", "0:v:0", "-map", "0:a:0",
           "-map", "1:s:0", "-c", "copy", "-c:s", "mov_text",
           "-metadata:s:a:0", f"language={lang}", "-metadata:s:s:0", f"language={lang}", path)
    return path


def encode(project: Path, spec: Doc, issue: str = "valid") -> Path:
    """Small independent FFmpeg reference edit for tests, never a Studio render."""
    if issue == "truncated":
        path = project / "truncated.mp4"
        data = (project / "valid.mp4").read_bytes()
        path.write_bytes(data[:len(data) // 2])
        return path
    inputs = [project / f'take-{shot["id"]}.mp4' for shot in spec["takes"]]
    if issue == "order":
        inputs.reverse()
    filters = ["[0:v][0:a][1:v][1:a]concat=n=2:v=1:a=1[v][a]"]
    delay = f'adelay=160,atrim=duration={2 * spec["shot_seconds"]}'
    filters.append("[a]" + (delay if issue == "sync" else "anull") + "[sound]")
    picture = []
    if issue != "captions":
        for i, shot in enumerate(spec["takes"]):
            start = i * spec["shot_seconds"]
            end = start + spec["shot_seconds"]
            picture.append(f"drawtext=text='{shot['caption']}':fontsize=24:fontcolor=white:"
                           f"x=(w-tw)/2:y=201:enable='between(t,{start},{end-0.01})'")
    if issue == "color":
        picture.append("hue=s=0")
    if issue == "face":
        picture.append("drawbox=120:55:80:80:black:fill")
    filters.append("[v]" + (",".join(picture) or "null") + "[picture]")
    video = project / f"reference-{issue}.mp4"
    ffmpeg("-i", inputs[0], "-i", inputs[1], "-filter_complex", ";".join(filters),
           "-map", "[picture]", "-map", "[sound]", "-c:v", "libx264", "-c:a", "aac", video)
    return mux(project, video, spec, issue)


def picture_errors(frames: bytes, spec: Doc) -> set[str]:
    errors = set()
    width = spec["width"]
    size = width * spec["height"] * 3
    per_shot = spec["fps"] * spec["shot_seconds"]
    if len(frames) != len(spec["takes"]) * per_shot * size:
        return {"duration"}
    for index in range(len(frames) // size):
        shot = spec["takes"][index // per_shot]
        frame = frames[index * size:(index + 1) * size]
        for key, control in spec["controls"].items():
            x, y, w, h = control["region"]
            pixels = b"".join(frame[(j*width+x)*3:(j*width+x+w)*3] for j in range(y, y+h))
            if key == "captions":
                reference = caption_reference(shot["caption"], w, h)
                # Scale error by glyph intensity, not the mostly black background.
                # Allow small codec artifacts but penalize both extra and missing ink.
                ink = sum(reference)
                error = sum(abs(a - b) for a, b in zip(pixels, reference))
                if not ink or len(reference) != len(pixels) or error > 0.15 * ink:
                    errors.add(key)
                continue
            target = control.get("rgb", shot["rgb"])
            for channel, value in enumerate(target):
                if sum(abs(p-value) for p in pixels[channel::3]) > w*h*spec["color_tolerance"]:
                    errors.add(key)
    return errors


def timeline_in_sync(path: Path, spec: Doc, sample_rate: int, pcm: bytes) -> bool:
    # Decoded frame PTS account for edit lists, AAC priming and video reordering.
    # Raw RGB and PCM pipes alone discard timestamps, including mid-stream gaps.
    raw = subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_frames", "-show_entries",
         "frame=media_type,pts_time,pkt_pts_time,nb_samples", "-of", "json", path],
        stderr=subprocess.PIPE, timeout=30,
    )
    frames = json.loads(raw)["frames"]
    video = [f for f in frames if f.get("media_type") == "video"]
    audio = [f for f in frames if f.get("media_type") == "audio"]
    if not video or not audio or sample_rate <= 0:
        return False

    def pts(frame: Doc) -> float:
        # FFmpeg 4 uses pkt_pts_time for decoded frame PTS.
        return float(frame.get("pts_time", frame.get("pkt_pts_time", "nan")))

    origin = pts(video[0])
    tolerance = spec["tolerance_seconds"]
    for index, frame in enumerate(video):
        if not math.isclose(pts(frame) - origin, index / spec["fps"], abs_tol=tolerance):
            return False
    samples = array("h", pcm)
    duration = len(spec["audio_marks"]) * spec["shot_seconds"]
    if abs(len(samples) / RATE - duration) > tolerance:
        return False
    # Place each frame on the video clock before applying the tone tolerance.
    # Probe counts use the source rate; the PCM pipe resamples to RATE.
    aligned = array("h", [0]) * (len(samples) + round(tolerance * RATE))
    source_samples = 0
    start = 0
    for frame in audio:
        timestamp = pts(frame) - origin
        if not math.isclose(timestamp, source_samples / sample_rate, abs_tol=tolerance):
            return False
        if not frame.get("nb_samples"):
            return False
        source_samples += frame["nb_samples"]
        end = round(source_samples * RATE / sample_rate)
        offset = round(timestamp * RATE)
        chunk = samples[start + max(0, -offset):end]
        dest = max(0, offset)
        aligned[dest:dest + len(chunk)] = chunk
        start = end
    # The calibration pulses begin on known frames. Compare with those frames'
    # actual PTS so opposing track offsets cannot each consume the tolerance.
    marks = []
    for mark in spec["audio_marks"]:
        index = round(mark * spec["fps"])
        if not 0 <= index < len(video):
            return False
        marks.append(pts(video[index]) - origin + (mark - index / spec["fps"]))
    return abs(start - len(samples)) <= 1 and in_sync(aligned, dict(spec, audio_marks=marks))


def in_sync(samples: array, spec: Doc) -> bool:
    step = RATE // 100
    marks = spec["audio_marks"]
    tolerance = spec["tolerance_seconds"]
    # Count positive zero crossings in the steady part of each reference tone.
    for mark in marks:
        pulse = samples[round((mark + tolerance) * RATE):
                        round((mark + spec["tone_seconds"] - tolerance) * RATE)]
        cycles = sum(a <= 0 < b for a, b in zip(pulse, pulse[1:]))
        if abs(cycles - spec["tone_hz"] * len(pulse) / RATE) > 2:
            return False
    for start in range(0, len(samples), step):
        t = start / RATE
        distance = min(abs(t - mark - spec["tone_seconds"]/2) for mark in marks)
        edge = distance - spec["tone_seconds"]/2
        block = samples[start:start+step]
        audible = max(map(abs, block)) > 1000
        if abs(edge) > tolerance and audible != (edge < 0):
            return False
    return True


def check_master(path: Path, expected: Doc) -> Doc:
    """Examine encoded bytes, including all picture and sound, not a preview."""
    errors = set()
    sha = digest(path) if path.is_file() else None
    try:
        streams = probe(path)
        by_type = {s["codec_type"]: s for s in streams}
        if len(streams) != 3 or set(by_type) != {"video", "audio", "subtitle"}:
            errors.add("streams")
        video = by_type.get("video", {})
        if (video.get("width"), video.get("height")) != (expected["width"], expected["height"]):
            errors.add("resolution")
        if Fraction(video.get("avg_frame_rate", "0")) != expected["fps"]:
            errors.add("fps")
        for stream in ("audio", "subtitle"):
            if by_type.get(stream, {}).get("tags", {}).get("language") != expected["stream_language"]:
                errors.add("language")
        frames = ffmpeg("-i", path, "-map", "0:v:0", "-vsync", "0", "-pix_fmt", "rgb24",
                        "-f", "rawvideo", "-")
        errors.update(picture_errors(frames, expected))
        pcm = ffmpeg("-i", path, "-map", "0:a:0", "-ac", "1", "-ar", str(RATE), "-f", "s16le", "-")
        sample_rate = int(by_type.get("audio", {}).get("sample_rate", 0))
        if not timeline_in_sync(path, expected, sample_rate, pcm):
            errors.add("sync")
        subtitles = ffmpeg("-i", path, "-map", "0:s:0", "-f", "srt", "-").decode()
        cues = subtitles.strip().split("\n\n")
        if len(cues) != len(expected["takes"]):
            errors.add("captions")
        for i, (cue, shot) in enumerate(zip(cues, expected["takes"])):
            start = i * expected["shot_seconds"]
            if cue.splitlines()[1:] != [
                f"00:00:{start:02},000 --> 00:00:{start + expected['shot_seconds']:02},000",
                shot["caption"],
            ]:
                errors.add("captions")
        if sha != digest(path):
            errors.add("changed")
    except (subprocess.CalledProcessError, ValueError, ZeroDivisionError):
        errors.add("truncated")
    return {"passed": not errors, "sha256": sha, "language": expected["language"],
            "errors": sorted(errors)}


def render(root: Path, spec: Doc) -> Doc:
    """Exercise the actual local HyperFrames runtime in a fresh project."""
    require_media_tools()
    cli = os.environ.get("HYPERFRAMES_CLI") or shutil.which("hyperframes")
    if not cli or not Path(cli).is_file():
        raise RuntimeError("Set HYPERFRAMES_CLI to an existing local CLI or .mjs entry")
    browser = (os.environ.get("HYPERFRAMES_BROWSER_PATH") or shutil.which("google-chrome")
               or shutil.which("chromium"))
    if not browser or not Path(browser).is_file():
        raise RuntimeError("Set HYPERFRAMES_BROWSER_PATH to a local Chrome executable")
    if int(subprocess.check_output(["node", "-p", "process.versions.node.split('.')[0]"])) < 22:
        raise RuntimeError("Node.js 22+ required")
    command = ["node", cli] if cli.endswith(".mjs") else [cli]
    env = {
        "PATH": os.environ["PATH"], "HOME": str(root), "TMPDIR": str(root),
        "HYPERFRAMES_BROWSER_PATH": browser, "HYPERFRAMES_NO_TELEMETRY": "1",
        "HYPERFRAMES_NO_UPDATE_CHECK": "1", "HYPERFRAMES_SKIP_SKILLS": "1",
        "HYPERFRAMES_NO_AUTO_INSTALL": "1", "HYPERFRAMES_NO_OPTIONAL_INSTALL": "1",
        "HYPERFRAMES_NO_CAPTURE_DOTENV": "1", "npm_config_offline": "true", "CI": "1",
    }
    takes = make_takes(root, spec)
    before = [digest(p) for p in takes]
    project = create_project(root, takes, spec)
    video = project / "render.mp4"
    for args in (["lint"], ["check"], ["render", "--fps", str(spec["fps"]), "--workers",
                                       "1", "--no-browser-gpu", "--output", str(video)]):
        subprocess.run([*command, *args], cwd=project, env=env, check=True, timeout=180)
    master = mux(project, video, spec, "master")
    result = check_master(master, spec)
    if before != [digest(p) for p in takes]:
        raise RuntimeError("Source changed")
    for i, mark in enumerate(spec["audio_marks"]):
        ffmpeg("-ss", str(mark), "-i", master, "-frames:v", "1", project / f"control-{i}.png")
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixture", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, help="Retain project in a new directory")
    args = parser.parse_args()
    spec = json.loads(args.fixture.read_text())
    try:
        if args.output_dir:
            args.output_dir.mkdir()
            result = render(args.output_dir.resolve(), spec)
        else:
            with tempfile.TemporaryDirectory() as temp:
                result = render(Path(temp), spec)
    except (OSError, RuntimeError, subprocess.SubprocessError) as error:
        parser.exit(2, f"Media render blocked: {error}\n")
    print(json.dumps(result))
    return int(not result["passed"])


if __name__ == "__main__":
    raise SystemExit(main())
