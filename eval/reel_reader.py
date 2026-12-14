#!/usr/bin/env python3
"""Watch an Instagram reel: download it, sample frames, and summarize the
visual sequence with the local vision model."""

import json
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from opencode_client import EVAL, discover_cli

CACHE = EVAL / ".cache/reels"
MODEL = "opencode-go/deepseek-v4.1-flash"


def shortcode(url):
    match = re.search(r"/(?:reel|reels|p|tv)/([A-Za-z0-9_-]+)", url)
    return match.group(1) if match else ""


def run(cmd, cwd=None, timeout=120):
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout)


def watch(url, video=None, force=False):
    code = shortcode(url)
    if not code:
        return {"ok": False, "error": "not a reel url"}
    CACHE.mkdir(parents=True, exist_ok=True)
    cached = CACHE / f"{code}.json"
    if cached.exists() and not force:
        try:
            data = json.loads(cached.read_text())
            if data.get("ok") and time.time() - data.get("time", 0) < 7 * 86400:
                return data
        except ValueError:
            pass

    ytdlp = shutil.which("yt-dlp")
    ffmpeg = shutil.which("ffmpeg")
    ffprobe = shutil.which("ffprobe")
    if not (ytdlp and ffmpeg and ffprobe):
        return {"ok": False, "error": "yt-dlp, ffmpeg, and ffprobe are required"}

    work = Path(tempfile.mkdtemp(prefix=f"reel-{code}-"))
    try:
        source = Path(video) if video else work / "reel.mp4"
        if not video:
            result = run([ytdlp, "--no-warnings", "-f", "mp4/best", "-o", str(source), url], timeout=90)
            if result.returncode != 0 or not source.exists():
                return {"ok": False, "error": (result.stderr or "download failed").strip()[:300]}

        probe = run([ffprobe, "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", str(source)])
        try:
            duration = float(probe.stdout.strip() or 0)
        except ValueError:
            duration = 0
        if duration <= 0:
            return {"ok": False, "error": "could not read video duration"}

        points = [0.08, 0.28, 0.5, 0.72, 0.92]
        frames = []
        for index, fraction in enumerate(points):
            at = max(0.0, min(duration - 0.1, duration * fraction))
            frame = work / f"frame_{index:02d}.jpg"
            result = run([ffmpeg, "-v", "error", "-ss", f"{at:.2f}", "-i", str(source), "-frames:v", "1", "-q:v", "3", str(frame), "-y"])
            if result.returncode == 0 and frame.exists():
                frames.append(frame)
        if not frames:
            return {"ok": False, "error": "could not extract frames"}

        contact = work / "contact.jpg"
        result = run([
            ffmpeg, "-v", "error", "-framerate", "1", "-i", str(work / "frame_%02d.jpg"),
            "-vf", "scale=360:640:force_original_aspect_ratio=decrease,pad=360:640:(ow-iw)/2:(oh-ih)/2,tile=3x2",
            "-frames:v", "1", str(contact), "-y",
        ])
        if result.returncode != 0 or not contact.exists():
            return {"ok": False, "error": "could not build contact sheet"}

        prompt = (
            "This is a contact sheet of five frames from one short Instagram reel, in order. "
            "Watch it as a sequence. Describe what happens, read the on-screen text that matters, "
            "and state the joke or point. Two sentences maximum. Do not invent details."
        )
        cli = discover_cli()
        result = run([
            cli, "run", "--agent", "voice", "--model", MODEL, "--format", "json",
            "--archived", "--file", str(contact), prompt,
        ], cwd=EVAL, timeout=180)
        text = []
        for line in result.stdout.splitlines():
            try:
                event = json.loads(line)
            except ValueError:
                continue
            part = event.get("part") or {}
            if part.get("type") == "text" and part.get("text"):
                text.append(part["text"].strip())
        summary = " ".join(text).strip()
        if summary:
            summary = " ".join(re.split(r"(?<=[.!?])\s+", summary)[:2])
        if not summary:
            return {"ok": False, "error": (result.stderr or "no summary").strip()[:300]}

        data = {"ok": True, "summary": summary, "duration": round(duration, 2), "time": time.time(), "code": code}
        cached.write_text(json.dumps(data, indent=2) + "\n")
        return data
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": "timed out"}
    finally:
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    import sys
    print(json.dumps(watch(sys.argv[1], force="--force" in sys.argv), indent=2))
