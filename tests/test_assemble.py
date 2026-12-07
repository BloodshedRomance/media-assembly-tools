import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from assemble import assemble, natural_key, probe


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg required")
class AssemblyTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def clip(self, name, size="64x64", color="red"):
        path = self.root / name
        subprocess.run(
            ["ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "lavfi",
             "-i", f"color=c={color}:s={size}:r=10:d=0.5",
             "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=0.5",
             "-shortest", "-c:v", "mpeg4", "-q:v", "5", "-c:a", "aac", str(path)],
            check=True, capture_output=True)
        return path

    def test_natural_order_and_copy(self):
        clips = [self.clip("clip10.mp4"), self.clip("clip2.mp4", color="blue")]
        clips = sorted(clips, key=natural_key)
        self.assertEqual([p.name for p in clips], ["clip2.mp4", "clip10.mp4"])
        output = self.root / "assembled.mov"
        assemble(clips, output)
        self.assertTrue(output.is_file())
        self.assertGreater(float(probe(output)["format"]["duration"]), 0.8)
        with self.assertRaises(FileExistsError):
            assemble(clips, output)
        self.assertTrue(all(p.exists() for p in clips))

    def test_copy_mismatch_and_transcode(self):
        clips = [self.clip("a.mp4"), self.clip("b.mp4", size="96x64")]
        with self.assertRaisesRegex(ValueError, "Stream mismatch"):
            assemble(clips, self.root / "bad.mov")
        output = self.root / "transcoded.mp4"
        assemble(clips, output, "h264")
        self.assertEqual(probe(output)["streams"][0]["codec_name"], "h264")
        self.assertEqual(probe(output)["streams"][0]["width"], 64)
        self.assertEqual(probe(output)["streams"][0]["height"], 64)
        subprocess.run(["ffmpeg", "-v", "error", "-i", str(output),
                        "-f", "null", "-"], check=True, capture_output=True)

    def test_invalid_inputs_and_collision(self):
        first = self.clip("first.mp4")
        second = self.clip("second.mp4", color="blue")
        with self.assertRaisesRegex(ValueError, "at least two"):
            assemble([first], self.root / "one.mov")
        with self.assertRaisesRegex(ValueError, "does not exist"):
            assemble([first, self.root / "missing.mp4"], self.root / "missing.mov")
        with self.assertRaisesRegex(ValueError, "must be distinct"):
            assemble([first, first], self.root / "duplicate.mov")
        with self.assertRaisesRegex(ValueError, "requires MOV"):
            assemble([first, second], self.root / "invalid.mp4", "prores")
        output = self.root / "existing.mov"
        output.write_bytes(b"keep this file")
        with self.assertRaises(FileExistsError):
            assemble([first, second], output)
        self.assertEqual(output.read_bytes(), b"keep this file")

    def test_prores_mov(self):
        clips = [self.clip("a.mp4"), self.clip("b.mp4", color="blue")]
        output = self.root / "edit.mov"
        assemble(clips, output, "prores")
        self.assertEqual(probe(output)["streams"][0]["codec_name"], "prores")

    def test_dnxhr_mov(self):
        clips = [self.clip("a.mp4", size="1920x1080"),
                 self.clip("b.mp4", size="1920x1080", color="blue")]
        output = self.root / "dnxhr.mov"
        assemble(clips, output, "dnxhr")
        self.assertEqual(probe(output)["streams"][0]["codec_name"], "dnxhd")


if __name__ == "__main__":
    unittest.main()
