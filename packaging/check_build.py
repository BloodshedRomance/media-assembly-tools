"""Check a packaged build: join and convert a Steam-style recording, then start the window.

Usage: python packaging/check_build.py <folder with the programs>
"""
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

folder = Path(sys.argv[1]).resolve()
suffix = ".exe" if os.name == "nt" else ""
command, window = folder / f"assemble-media{suffix}", folder / f"MediaAssemblyTools{suffix}"

print(subprocess.run([command, "--version"], check=True, capture_output=True, text=True).stdout)
with tempfile.TemporaryDirectory() as directory:
    root = Path(directory)
    session = root / "clip_1" / "video" / "fg_1"
    session.mkdir(parents=True)
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=s=64x64:r=60:d=4",
                    "-itsoffset", "0.5", "-f", "lavfi", "-i", "sine=sample_rate=48000:duration=3.5",
                    "-map", "0:v", "-map", "1:a", "-c:v", "mpeg4", "-g", "60", "-c:a", "aac",
                    "-f", "dash", "-seg_duration", "1", "session.mpd"], cwd=session, check=True)
    for profile in ("pcm", "h264"):
        output = root / f"{profile}.mov"
        subprocess.run([command, output, root / "clip_1", "--profile", profile], check=True)
        streams = json.loads(subprocess.run(
            ["ffprobe", "-v", "error", "-show_streams", "-of", "json", output],
            check=True, capture_output=True).stdout)["streams"]
        assert [s["codec_type"] for s in streams] == ["video", "audio"], streams

    process = subprocess.Popen([window], env={**os.environ, "QT_QPA_PLATFORM": "offscreen"}
                               if sys.platform == "linux" else None)
    time.sleep(8)
    assert process.poll() is None, f"The window closed with exit code {process.returncode}"
    process.terminate()
    process.wait(20)
print("Build works")
