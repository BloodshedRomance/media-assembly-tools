#!/usr/bin/env python3
"""Assemble ordered media chunks with FFmpeg while preserving all inputs."""
import argparse
import json
import re
import subprocess
import tempfile
from pathlib import Path

MEDIA_EXTENSIONS = {".mp4", ".mov", ".mkv", ".mxf"}


def natural_key(path: Path):
    return [int(part) if part.isdigit() else part.lower()
            for part in re.split(r"(\d+)", path.name)]


def probe(path: Path) -> dict:
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-show_streams", "-show_format",
         "-show_entries",
         "stream=codec_type,codec_name,width,height,pix_fmt,time_base,r_frame_rate,sample_rate,channels,extradata_hash:format=duration",
         "-show_data_hash", "sha256", "-of", "json", str(path)],
        capture_output=True, text=True)
    if result.returncode:
        raise ValueError(f"ffprobe failed for {path}: {result.stderr.strip()}")
    data = json.loads(result.stdout)
    if not any(s.get("codec_type") == "video" for s in data.get("streams", [])):
        raise ValueError(f"No video stream: {path}")
    return data


def signature(data: dict) -> list[tuple]:
    fields = ("codec_type", "codec_name", "width", "height", "pix_fmt",
              "time_base", "r_frame_rate", "sample_rate", "channels", "extradata_hash")
    return [tuple(stream.get(field) for field in fields)
            for stream in data["streams"] if stream.get("codec_type") in ("video", "audio")]


def run(command: list[str], label: str) -> None:
    print(label, flush=True)
    result = subprocess.run(command, capture_output=True, text=True)
    if result.returncode:
        tail = "\n".join(result.stderr.strip().splitlines()[-12:])
        raise RuntimeError(f"{label} failed (exit {result.returncode}):\n{tail}")


def manifest_line(path: Path) -> str:
    name = path.resolve().as_posix()
    if "\n" in name or "\r" in name:
        raise ValueError("Media paths cannot contain newlines")
    return "file '" + name.replace("'", "'\\''") + "'"


def transcode_clip(source: Path, target: Path, profile: str, audio: bool,
                   width: int, height: int, frame_rate: str, index: int, count: int):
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
        command += ["-ar", "48000", "-ac", "2"]
    command += [str(target)]
    run(command, f"Transcoding clip {index}/{count}: {source.name}")


def assemble(clips: list[Path], output: Path, profile: str = "copy") -> None:
    output = output.resolve()
    if output.suffix.lower() not in {".mov", ".mp4"}:
        raise ValueError("Output must end in .mov or .mp4")
    if profile in {"prores", "dnxhr"} and output.suffix.lower() != ".mov":
        raise ValueError("ProRes and DNxHR output requires MOV")
    if output.exists():
        raise FileExistsError(f"Output already exists: {output}")
    if not output.parent.is_dir():
        raise ValueError(f"Output directory does not exist: {output.parent}")
    if len(clips) < 2:
        raise ValueError("Provide at least two clips")
    clips = [clip.resolve() for clip in clips]
    if len(set(clips)) != len(clips) or output in clips:
        raise ValueError("Clips must be distinct and must not be the output")
    for clip in clips:
        if not clip.is_file():
            raise ValueError(f"Clip does not exist: {clip}")
    metadata = [probe(clip) for clip in clips]
    if profile == "copy":
        expected = signature(metadata[0])
        for clip, data in zip(clips[1:], metadata[1:]):
            if signature(data) != expected:
                raise ValueError(f"Stream mismatch in {clip.name}; use a transcode profile")
    else:
        audio_layout = [any(s.get("codec_type") == "audio" for s in d["streams"]) for d in metadata]
        if len(set(audio_layout)) != 1:
            raise ValueError("All clips must either have audio or all have no audio")
        first_video = next(s for s in metadata[0]["streams"] if s["codec_type"] == "video")
        width, height = first_video.get("width"), first_video.get("height")
        frame_rate = first_video.get("r_frame_rate")
        if not width or not height or not frame_rate or frame_rate in {"0/0", "0"}:
            raise ValueError("Cannot determine output video dimensions or frame rate")
        if width % 2 or height % 2:
            raise ValueError("First clip must have even dimensions for the selected profile")
    with tempfile.TemporaryDirectory(prefix=".assemble-", dir=output.parent) as directory:
        temp = Path(directory)
        sources = clips
        if profile != "copy":
            sources = []
            for index, clip in enumerate(clips, start=1):
                intermediate = temp / f"clip-{index:04}.mov"
                transcode_clip(clip, intermediate, profile, audio_layout[0],
                               width, height, frame_rate, index, len(clips))
                sources.append(intermediate)
        manifest = temp / "clips.ffconcat"
        manifest.write_text("ffconcat version 1.0\n" +
                            "\n".join(manifest_line(clip) for clip in sources) + "\n")
        staged = temp / ("assembled" + output.suffix.lower())
        run(["ffmpeg", "-hide_banner", "-nostdin", "-loglevel", "error", "-n",
             "-f", "concat", "-safe", "0", "-i", str(manifest),
             "-map", "0:v:0", * (["-map", "0:a:0"] if any(
                 s.get("codec_type") == "audio" for s in metadata[0]["streams"]) else []),
             "-c", "copy", str(staged)], "Concatenating clips")
        probe(staged)
        if output.exists():
            raise FileExistsError(f"Output appeared during processing: {output}")
        # Link creation is exclusive. A pre-existing output is never replaced.
        output.hardlink_to(staged)
    print(f"Created: {output}", flush=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("clips", type=Path, nargs="*", help="explicit recording order")
    parser.add_argument("--input-dir", type=Path, help="natural-sort supported media in a directory")
    parser.add_argument("--profile", choices=("copy", "h264", "prores", "dnxhr"), default="copy")
    args = parser.parse_args()
    if bool(args.clips) == bool(args.input_dir):
        parser.error("Use either explicit clips or --input-dir")
    clips = args.clips
    if args.input_dir:
        if not args.input_dir.is_dir():
            parser.error(f"Input directory does not exist: {args.input_dir}")
        clips = sorted((p for p in args.input_dir.iterdir()
                        if p.is_file() and p.suffix.lower() in MEDIA_EXTENSIONS), key=natural_key)
        print("Order: " + ", ".join(p.name for p in clips), flush=True)
    try:
        assemble(clips, args.output, args.profile)
    except (ValueError, FileExistsError, RuntimeError, OSError) as error:
        parser.exit(1, f"error: {error}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
