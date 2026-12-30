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

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tests"))
from steam_fixture import make_recording, sound_starts  # noqa: E402

folder = Path(sys.argv[1]).resolve()
suffix = ".exe" if os.name == "nt" else ""
command, window = folder / f"assemble-media{suffix}", folder / f"MediaAssemblyTools{suffix}"

print(subprocess.run([command, "--version"], check=True, capture_output=True, text=True).stdout)
with tempfile.TemporaryDirectory() as directory:
    root = Path(directory)
    make_recording(root / "clip_1")
    for profile in ("pcm", "h264"):
        output = root / f"{profile}.mov"
        subprocess.run([command, output, root / "clip_1", "--profile", profile], check=True)
        streams = json.loads(subprocess.run(
            ["ffprobe", "-v", "error", "-show_streams", "-of", "json", output],
            check=True, capture_output=True).stdout)["streams"]
        assert [s["codec_type"] for s in streams] == ["video", "audio"], streams
        starts = sound_starts(output)
        assert len(starts) == 1 and abs(starts[0] - 0.7) < 0.06, starts

    process = subprocess.Popen([window], env={**os.environ, "QT_QPA_PLATFORM": "offscreen"}
                               if sys.platform == "linux" else None)
    time.sleep(8)
    assert process.poll() is None, f"The window closed with exit code {process.returncode}"
    process.terminate()
    process.wait(20)
print("Build works")
