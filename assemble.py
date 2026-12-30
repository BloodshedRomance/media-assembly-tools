#!/usr/bin/env python3
"""Join Steam recordings and ordered video clips with FFmpeg, leaving the originals alone."""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

__version__ = "0.3.0"

MEDIA_EXTENSIONS = {".mp4", ".mov", ".mkv", ".mxf"}
MOV_ONLY = {"pcm", "prores", "dnxhr"}
AS_IS = {"copy", "pcm"}  # profiles that keep the original video
COMMON_RATES = (24, 25, 30, 48, 50, 60, 72, 80, 90, 120, 144)
# Keeps FFmpeg from flashing a console window when the GUI runs on Windows.
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def prepare_packaged_app() -> None:
    """Undo what the packaged app does to its environment before starting FFmpeg."""
    if not getattr(sys, "frozen", False):
        return
    if sys.platform.startswith("linux"):  # else FFmpeg loads this app's libraries
        original = os.environ.pop("LD_LIBRARY_PATH_ORIG", None)
        os.environ.pop("LD_LIBRARY_PATH", None)
        if original:
            os.environ["LD_LIBRARY_PATH"] = original
    # Apps opened from Finder or Explorer often don't get the terminal's PATH.
    extra = [str(Path(sys.executable).parent)]
    if sys.platform == "darwin":
        extra += ["/opt/homebrew/bin", "/usr/local/bin", "/opt/local/bin"]
    elif os.name == "nt" and os.environ.get("LOCALAPPDATA"):
        extra.append(os.path.join(os.environ["LOCALAPPDATA"], "Microsoft", "WinGet", "Links"))
    os.environ["PATH"] = os.pathsep.join([os.environ.get("PATH", "")] + extra)


class Cancelled(Exception):
    """The caller asked for the job to stop."""


class Job:
    """Reports progress and lets another thread stop the work."""

    def __init__(self, on_progress=None):
        self._on_progress = on_progress
        self._process = None
        self.cancelled = False

    def progress(self, label: str, fraction: float) -> None:
        if self._on_progress:
            self._on_progress(label, min(max(fraction, 0.0), 1.0))

    def check(self) -> None:
        if self.cancelled:
            raise Cancelled("Cancelled")

    def cancel(self) -> None:
        self.cancelled = True
        process = self._process
        if process and process.poll() is None:
            process.terminate()


def natural_key(path: Path):
    """Sort by the name people see, with 2 before 10."""
    return [int(part) if part.isdigit() else part.lower()
            for name in (display_name(path), path.name) for part in re.split(r"(\d+)", name)]


def find_recordings(folder: Path) -> list[Path]:
    """Steam recording sessions in a folder, or in the clip folders inside it.

    Steam stores <clip>/video/<session>/ with init-stream0.m4s and numbered chunks.
    """
    found = set()
    for depth in ("", "*/", "*/*/", "*/*/*/"):
        found.update(p.parent.resolve() for p in folder.glob(depth + "init-stream0.m4s"))
    return sorted(found, key=natural_key)


def media_in(folder: Path) -> list[Path]:
    """Steam recordings in a folder or, if there are none, its video files in natural order."""
    return find_recordings(folder) or sorted(
        (p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in MEDIA_EXTENSIONS),
        key=natural_key)


def is_recording(path: Path) -> bool:
    return (path / "init-stream0.m4s").is_file()


def display_name(path: Path) -> str:
    """The clip folder's name for a Steam recording, otherwise the file name."""
    if is_recording(path) and path.parent.name == "video":
        return path.parent.parent.name
    return path.name


def recording_parts(folder: Path, stream: int) -> list[Path]:
    """One stream's files in order, or an empty list if the stream doesn't exist."""
    first = folder / f"init-stream{stream}.m4s"
    if not first.is_file():
        return []
    chunks = {}
    for path in folder.glob(f"chunk-stream{stream}-*.m4s"):
        number = path.stem.rpartition("-")[2]
        if number.isdigit():
            chunks[int(number)] = path
    if not chunks:
        raise ValueError(f"No chunks in the Steam recording {display_name(folder)}")
    numbers = sorted(chunks)
    missing = numbers[-1] - numbers[0] + 1 - len(numbers)
    if missing or any(chunks[n].stat().st_size == 0 for n in numbers):
        raise ValueError(f"The Steam recording {display_name(folder)} has missing or empty chunks. "
                         "If it is still being copied, wait for that to finish")
    return [first] + [chunks[n] for n in numbers]


def recording_length(folder: Path, chunks: int) -> float:
    try:
        text = (folder / "session.mpd").read_text(encoding="utf-8", errors="replace")
    except OSError:
        text = ""
    match = re.search(r'mediaPresentationDuration="PT(?:(\d+)H)?(?:(\d+)M)?(?:([\d.]+)S)?"', text)
    seconds = sum(float(v or 0) * f for v, f in zip(match.groups(), (3600, 60, 1))) if match else 0
    return seconds or chunks * 3.0  # Steam writes three-second chunks


def probe_recording(folder: Path) -> dict:
    """Describe a Steam recording from the first chunk of each stream."""
    streams, count = [], 0
    with tempfile.TemporaryDirectory(prefix="assemble-") as directory:
        for stream in (0, 1):
            parts = recording_parts(folder, stream)
            if parts:
                sample = Path(directory) / f"stream{stream}.mp4"
                join_bytes(parts[:2], sample, Job())
                streams += probe_file(sample, need_video=stream == 0)["streams"]
                count = max(count, len(parts) - 1)
    return {"streams": streams, "format": {"duration": str(recording_length(folder, count))}}


def join_bytes(parts: list[Path], target: Path, job: "Job") -> None:
    with target.open("xb") as output:
        for part in parts:
            job.check()
            with part.open("rb") as source:
                shutil.copyfileobj(source, output, 4 * 1024 * 1024)


def probe(path: Path) -> dict:
    return probe_recording(path) if is_recording(path) else probe_file(path)


def probe_file(path: Path, need_video: bool = True) -> dict:
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-show_streams", "-show_format",
         "-show_entries",
         "stream=codec_type,codec_name,width,height,pix_fmt,time_base,r_frame_rate,avg_frame_rate,start_time,sample_rate,channels,extradata_hash:format=duration",
         "-show_data_hash", "sha256", "-of", "json", str(path)],
        capture_output=True, stdin=subprocess.DEVNULL, text=True, encoding="utf-8",
        errors="replace", creationflags=NO_WINDOW)
    if result.returncode:
        raise ValueError(f"ffprobe failed for {path}: {result.stderr.strip()}")
    data = json.loads(result.stdout)
    if need_video and not any(s.get("codec_type") == "video" for s in data.get("streams", [])):
        raise ValueError(f"No video stream: {path}")
    return data


def steady_rate(stream: dict) -> str:
    """The frame rate to use when converting.

    Steam records at a variable rate and r_frame_rate can claim 120 or 240 for a
    60 fps recording, so prefer the common rate closest to the average.
    """
    def value(text):
        top, _, bottom = (text or "").partition("/")
        try:
            return float(top) / float(bottom or 1)
        except (ValueError, ZeroDivisionError):
            return 0.0
    claimed, average = value(stream.get("r_frame_rate")), value(stream.get("avg_frame_rate"))
    if not average or abs(claimed - average) <= average * 0.02:
        return stream.get("r_frame_rate") or ""
    nearest = min(COMMON_RATES, key=lambda rate: abs(rate - average))
    return f"{nearest}/1" if abs(nearest - average) <= average * 0.08 else f"{average:.3f}"


def signature(data: dict) -> list[tuple]:
    fields = ("codec_type", "codec_name", "width", "height", "pix_fmt",
              "time_base", "sample_rate", "channels", "extradata_hash")
    return [tuple(stream.get(field) for field in fields) + (steady_rate(stream),)
            for stream in data["streams"] if stream.get("codec_type") in ("video", "audio")]


def duration(data: dict) -> float:
    try:
        return float(data["format"]["duration"])
    except (KeyError, TypeError, ValueError):
        return 0.0


def run(command: list[str], label: str, job: Job, seconds: float = 0,
        start: float = 0, share: float = 1) -> None:
    """Run FFmpeg, reporting progress as `share` of the whole job from `start`."""
    print(label, flush=True)
    job.check()
    job.progress(label, start)
    # Errors go to a file so a full pipe can never stall FFmpeg.
    with tempfile.TemporaryFile("w+", encoding="utf-8", errors="replace") as errors:
        with subprocess.Popen(command[:1] + ["-progress", "pipe:1", "-nostats"] + command[1:],
                              stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=errors, text=True,
                              creationflags=NO_WINDOW) as process:
            job._process = process
            if job.cancelled:
                process.terminate()
            for line in process.stdout:
                key, _, value = line.strip().partition("=")
                if key == "out_time_us" and value.isdigit() and seconds > 0:
                    done = min(int(value) / 1_000_000 / seconds, 1)
                    job.progress(label, start + share * done)
        job._process = None
        job.check()
        if process.returncode:
            errors.seek(0)
            tail = "\n".join(errors.read().strip().splitlines()[-12:])
            raise RuntimeError(f"{label} failed (exit {process.returncode}):\n{tail}")


def publish(staged: Path, output: Path) -> None:
    """Move the finished file into place without ever replacing an existing one."""
    try:
        output.hardlink_to(staged)  # exclusive: fails if the output exists
        return
    except FileExistsError:
        raise
    except (OSError, NotImplementedError):
        pass  # exFAT, FAT32 and many network shares have no hard links
    with output.open("xb"):  # exclusive: claims the name, so replacing it below is safe
        pass
    try:
        os.replace(staged, output)
    except BaseException:
        output.unlink(missing_ok=True)
        raise


def manifest_line(path: Path) -> str:
    name = path.resolve().as_posix()
    if "\n" in name or "\r" in name:
        raise ValueError("Media paths cannot contain newlines")
    return "file '" + name.replace("'", "'\\''") + "'"


def transcode_clip(source: Path, target: Path, profile: str, audio: bool,
                   width: int, height: int, frame_rate: str, index: int, count: int,
                   job: Job, seconds: float, start: float, share: float):
    command = ["ffmpeg", "-hide_banner", "-nostdin", "-loglevel", "error", "-n",
               "-i", str(source), "-map", "0:v:0"]
    if audio:
        command += ["-map", "0:a:0"]
    # Every intermediate must have the same frame geometry and cadence for concat.
    command += ["-vf", (f"scale={width}:{height}:force_original_aspect_ratio=decrease,"
                          f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,fps={frame_rate}")]
    if profile == "prores":
        command += ["-c:v", "prores_ks", "-profile:v", "3", "-pix_fmt", "yuv422p10le",
                    "-c:a", "pcm_s16le"]
    elif profile == "dnxhr":
        command += ["-c:v", "dnxhd", "-profile:v", "dnxhr_hq", "-pix_fmt", "yuv422p",
                    "-c:a", "pcm_s16le"]
    else:
        command += ["-c:v", "libx264", "-preset", "medium", "-crf", "18",
                    "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k"]
    if audio:
        # Fill gaps and a late start with silence so sound stays in sync.
        command += ["-af", "aresample=async=1:first_pts=0", "-ar", "48000", "-ac", "2"]
    command += [str(target)]
    run(command, f"Converting clip {index}/{count}: {source.name}",
        job, seconds, start, share)


def mux_recording(folder: Path, target: Path, temp: Path, data: dict, pcm: bool, label: str,
                  job: Job, start: float, share: float) -> None:
    """Rebuild one Steam recording as a normal file without re-encoding the video."""
    print(f"Reading {display_name(folder)}", flush=True)
    job.progress("Reading the recording", start)
    inputs = []
    try:
        for stream in (0, 1):
            parts = recording_parts(folder, stream)
            if parts:
                inputs.append(temp / f"stream{stream}.mp4")
                join_bytes(parts, inputs[-1], job)
        command = ["ffmpeg", "-hide_banner", "-nostdin", "-loglevel", "error", "-n", "-copyts"]
        for path in inputs:
            command += ["-i", str(path)]
        command += ["-map", "0:v:0"] + (["-map", "1:a:0"] if len(inputs) > 1 else [])
        command += ["-c", "copy"] + (["-c:a", "pcm_s16le"] if pcm else [])
        # Sound often starts later than the picture. -copyts keeps that offset; without it
        # FFmpeg starts both at zero and they drift apart. Only a shared offset is removed.
        first = min((float(s.get("start_time") or 0) for s in data["streams"]), default=0)
        if first > 0:
            command += ["-output_ts_offset", f"-{first:.6f}"]
        run(command + [str(target)], label, job, duration(data), start, share)
    finally:
        for path in inputs:
            path.unlink(missing_ok=True)


def assemble(clips: list[Path], output: Path, profile: str = "copy", job: Job | None = None) -> None:
    job = job or Job()
    output = output.resolve()
    if output.suffix.lower() not in {".mov", ".mp4"}:
        raise ValueError("Output must end in .mov or .mp4")
    if profile in MOV_ONLY and output.suffix.lower() != ".mov":
        raise ValueError("PCM audio, ProRes and DNxHR output requires MOV")
    if output.exists():
        raise FileExistsError(f"Output already exists: {output}")
    if not output.parent.is_dir():
        raise ValueError(f"Output directory does not exist: {output.parent}")
    clips = [clip.resolve() for clip in clips]
    if len(clips) < 2 and not (clips and is_recording(clips[0])):
        raise ValueError("Provide at least two clips, or a Steam recording folder")
    if len(set(clips)) != len(clips) or output in clips:
        raise ValueError("Clips must be distinct and must not be the output")
    for clip in clips:
        if not clip.is_file() and not is_recording(clip):
            raise ValueError(f"Clip does not exist: {clip}")
    metadata = []
    for clip in clips:
        job.check()
        metadata.append(probe(clip))
    lengths = [duration(data) for data in metadata]
    total = sum(lengths)
    if profile in AS_IS:
        expected = signature(metadata[0])
        for clip, data in zip(clips[1:], metadata[1:]):
            if signature(data) != expected:
                raise ValueError(f"Stream mismatch in {display_name(clip)}; use a transcode profile")
    else:
        audio_layout = [any(s.get("codec_type") == "audio" for s in d["streams"]) for d in metadata]
        if len(set(audio_layout)) != 1:
            raise ValueError("All clips must either have audio or all have no audio")
        first_video = next(s for s in metadata[0]["streams"] if s["codec_type"] == "video")
        width, height = first_video.get("width"), first_video.get("height")
        frame_rate = steady_rate(first_video)
        if not width or not height or not frame_rate or frame_rate in {"0/0", "0"}:
            raise ValueError("Cannot determine output video dimensions or frame rate")
        if width % 2 or height % 2:
            raise ValueError("First clip must have even dimensions for the selected profile")
    with tempfile.TemporaryDirectory(prefix=".assemble-", dir=output.parent) as directory:
        temp = Path(directory)
        staged = temp / ("assembled" + output.suffix.lower())
        if len(clips) == 1 and profile in AS_IS:
            mux_recording(clips[0], staged, temp, metadata[0], profile == "pcm",
                          "Writing the recording", job, 0, 1)
        else:
            # Shares of the progress bar: rebuilding, converting, then the final join.
            recorded = sum(length for clip, length in zip(clips, lengths) if is_recording(clip))
            rebuild = 0.0 if not recorded else 0.5 if profile in AS_IS else 0.1
            convert = 0.0 if profile in AS_IS else 0.9 - rebuild
            sources, done = [], 0.0
            for index, clip in enumerate(clips, start=1):
                source, length = clip, lengths[index - 1]
                if is_recording(clip):
                    source = temp / f"recording-{index:04}.mov"
                    mux_recording(clip, source, temp, metadata[index - 1], False,
                                  f"Rebuilding recording {index}/{len(clips)}", job,
                                  rebuild * done / (recorded or 1), rebuild * length / (recorded or 1))
                    done += length
                sources.append(source)
            if profile not in AS_IS:
                done = 0.0
                for index, clip in enumerate(sources):
                    length = lengths[index]
                    intermediate = temp / f"clip-{index + 1:04}.mov"
                    transcode_clip(clip, intermediate, profile, audio_layout[0], width, height,
                                   frame_rate, index + 1, len(clips), job, length,
                                   rebuild + convert * done / (total or 1),
                                   convert * length / (total or 1))
                    done += length
                    if clip.parent == temp:
                        clip.unlink()
                    sources[index] = intermediate
            manifest = temp / "clips.ffconcat"
            manifest.write_text("ffconcat version 1.0\n" + "\n".join(
                manifest_line(clip) for clip in sources) + "\n", encoding="utf-8")
            has_audio = any(s.get("codec_type") == "audio" for s in metadata[0]["streams"])
            before = rebuild + convert
            run(["ffmpeg", "-hide_banner", "-nostdin", "-loglevel", "error", "-n",
                 "-f", "concat", "-safe", "0", "-i", str(manifest), "-map", "0:v:0"]
                + (["-map", "0:a:0"] if has_audio else []) + ["-c", "copy"]
                + (["-c:a", "pcm_s16le"] if profile == "pcm" else []) + [str(staged)],
                "Joining clips", job, total, before, 1 - before)
        probe(staged)
        job.check()
        try:
            publish(staged, output)
        except FileExistsError:
            raise FileExistsError(f"Output appeared during processing: {output}") from None
    print(f"Created: {output}", flush=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", action="version", version=f"Media Assembly Tools {__version__}")
    parser.add_argument("output", type=Path)
    parser.add_argument("clips", type=Path, nargs="*", help="clips or Steam recording folders, in order")
    parser.add_argument("--input-dir", type=Path, help="use every recording or clip in a folder")
    parser.add_argument("--profile", choices=("copy", "pcm", "h264", "prores", "dnxhr"), default="copy")
    args = parser.parse_args()
    prepare_packaged_app()
    if bool(args.clips) == bool(args.input_dir):
        parser.error("Use either explicit clips or --input-dir")
    missing = [tool for tool in ("ffmpeg", "ffprobe") if not shutil.which(tool)]
    if missing:
        parser.exit(1, f"error: {' and '.join(missing)} not found. Install FFmpeg first.\n")
    clips = []
    for clip in args.clips:
        clips += (find_recordings(clip) or [clip]) if clip.is_dir() else [clip]
    if args.input_dir:
        if not args.input_dir.is_dir():
            parser.error(f"Input directory does not exist: {args.input_dir}")
        clips = media_in(args.input_dir)
        print("Order: " + ", ".join(display_name(p) for p in clips), flush=True)
    try:
        assemble(clips, args.output, args.profile)
    except (ValueError, FileExistsError, RuntimeError, OSError) as error:
        parser.exit(1, f"error: {error}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
