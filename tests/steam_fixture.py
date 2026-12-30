"""Make a small recording laid out the way Steam writes them."""
import struct
import subprocess
from array import array
from pathlib import Path


def shift(data: bytes, ticks: int) -> bytes:
    """Move a chunk's timestamps later, and drop the index boxes Steam doesn't write."""
    result, offset = b"", 0
    while offset < len(data):
        size, kind = struct.unpack(">I4s", data[offset:offset + 8])
        body = data[offset + 8:offset + size]
        if kind in (b"moof", b"traf"):
            body = shift(body, ticks)
        elif kind == b"tfdt":
            layout = ">Q" if body[0] else ">I"
            body = body[:4] + struct.pack(layout, struct.unpack(layout, body[4:])[0] + ticks)
        if kind != b"sidx":
            result += struct.pack(">I4s", len(body) + 8, kind) + body
        offset += size
    return result


def make_recording(clip: Path, late: float = 0.7, seconds: float = 5) -> Path:
    """Write <clip>/video/<session>/ with sound that starts late, and return the session.

    Steam puts the late start in the chunks' own timestamps. FFmpeg would describe it in the
    file header instead, which some versions read differently, so it is added afterwards.
    """
    session = clip / "video" / "fg_10_20260101_000000"
    session.mkdir(parents=True)
    subprocess.run(
        ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"testsrc=s=64x64:r=60:d={seconds}",
         "-f", "lavfi", "-i", f"sine=sample_rate=48000:duration={seconds - late}",
         "-map", "0:v", "-map", "1:a", "-c:v", "mpeg4", "-g", "60", "-c:a", "aac", "-ac", "2",
         "-f", "dash", "-seg_duration", "1", "-use_template", "1", "-use_timeline", "0",
         "session.mpd"], cwd=session, check=True, capture_output=True)
    chunks = sorted(session.glob("chunk-stream1-*.m4s"))
    assert chunks, "FFmpeg wrote no sound"
    for chunk in chunks:
        chunk.write_bytes(shift(chunk.read_bytes(), round(late * 48000)))
    return session


def sound_starts(path: Path) -> list[float]:
    """The times, in seconds, where sound begins after silence, on the file's own timeline."""
    raw = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(path), "-map", "0:a",
         "-af", "aresample=async=1:first_pts=0", "-ac", "1", "-ar", "8000", "-f", "s16le", "-"],
        check=True, capture_output=True, stdin=subprocess.DEVNULL).stdout
    samples = array("h", raw)
    starts, quiet = [], True
    for index in range(0, len(samples) - 80, 80):  # 10 ms at a time
        loud = max(map(abs, samples[index:index + 80])) > 500
        if loud and quiet:
            starts.append(index / 8000)
        quiet = not loud
    return starts
