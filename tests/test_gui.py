import os
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
try:
    from PySide6.QtWidgets import QApplication
except ImportError:
    QApplication = None

from assemble import Cancelled, Job, assemble, probe, publish


def make_clip(path, size="64x64", seconds=0.5, audio=True):
    command = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "lavfi",
               "-i", f"testsrc=s={size}:r=10:d={seconds}"]
    if audio:
        command += ["-f", "lavfi", "-i", f"sine=sample_rate=48000:duration={seconds}", "-c:a", "aac"]
    subprocess.run(command + ["-c:v", "mpeg4", str(path)], check=True, capture_output=True)
    return path


class Base(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg required")
class EngineTests(Base):
    def test_works_without_hard_links(self):
        clips = [make_clip(self.root / "a.mp4"), make_clip(self.root / "b.mp4")]
        with mock.patch.object(Path, "hardlink_to", side_effect=PermissionError(1, "no links")):
            assemble(clips, self.root / "out.mov")
            self.assertGreater(float(probe(self.root / "out.mov")["format"]["duration"]), 0.8)
            staged, taken = self.root / "staged", self.root / "taken"
            staged.write_bytes(b"new")
            taken.write_bytes(b"keep")
            with self.assertRaises(FileExistsError):
                publish(staged, taken)
        self.assertEqual(taken.read_bytes(), b"keep")

    def test_progress_rises_to_the_end(self):
        seen = []
        clips = [make_clip(self.root / "a.mp4"), make_clip(self.root / "b.mp4")]
        assemble(clips, self.root / "out.mp4", "h264", Job(lambda _label, f: seen.append(f)))
        self.assertEqual(seen, sorted(seen))
        self.assertGreater(seen[-1], 0.89)

    def test_cancel_stops_ffmpeg_and_leaves_nothing(self):
        clips = [make_clip(self.root / "a.mp4", "1280x720", 20),
                 make_clip(self.root / "b.mp4", "1280x720", 20)]
        job = Job()
        job._on_progress = lambda _label, fraction: fraction > 0 and job.cancel()
        with self.assertRaises(Cancelled):
            assemble(clips, self.root / "out.mov", "prores", job)
        self.assertEqual(sorted(p.name for p in self.root.iterdir()), ["a.mp4", "b.mp4"])


@unittest.skipUnless(QApplication and shutil.which("ffmpeg"), "PySide6 and FFmpeg required")
class WindowTests(Base):
    def setUp(self):
        super().setUp()
        import assemble_gui
        self.app = QApplication.instance() or QApplication([])
        self.gui = assemble_gui
        with mock.patch.object(assemble_gui, "QSettings"):
            self.window = assemble_gui.MainWindow()
        self.window.settings.value = lambda _key, default: default
        self.addCleanup(self.window.close)

    def wait(self, condition, seconds=20):
        end = time.monotonic() + seconds
        while not condition():
            self.assertLess(time.monotonic(), end, self.window.status.text())
            self.app.processEvents()
            time.sleep(0.01)

    def add(self, *paths):
        self.window.add_paths(list(paths))
        self.wait(lambda: not self.window.probers)
        self.app.processEvents()

    def names(self):
        return [p.name for p in self.window.clips()]

    def test_join_a_folder_in_natural_order(self):
        for name in ("clip10.mp4", "clip2.mp4"):
            make_clip(self.root / name)
        self.assertFalse(self.window.start_button.isEnabled())
        self.add(self.root)
        self.assertEqual(self.names(), ["clip2.mp4", "clip10.mp4"])
        self.assertTrue(self.window.start_button.isEnabled(), self.window.status.text())
        self.window.start()
        self.wait(lambda: self.window.worker is None)
        self.assertIn("Done", self.window.status.text())
        self.assertTrue((self.root / "assembled.mp4").is_file())
        self.assertFalse(self.window.start_button.isEnabled())

    def test_mismatch_blocks_copy_but_not_conversion(self):
        self.add(make_clip(self.root / "a.mp4"), make_clip(self.root / "b.mp4", "96x64"))
        self.assertFalse(self.window.start_button.isEnabled())
        self.assertIn("don't match", self.window.status.text())
        self.window.radios["prores"].setChecked(True)
        self.assertTrue(self.window.output.text().endswith(".mov"))
        self.assertTrue(self.window.start_button.isEnabled(), self.window.status.text())

    def test_reorder_remove_and_no_duplicates(self):
        paths = [make_clip(self.root / f"{n}.mp4") for n in "abc"]
        self.add(*paths)
        self.add(paths[0])
        self.window.list.topLevelItem(2).setSelected(True)
        self.window.move_clips(-1)
        self.assertEqual(self.names(), ["a.mp4", "c.mp4", "b.mp4"])
        self.window.remove_selected()
        self.assertEqual(self.names(), ["a.mp4", "b.mp4"])

    def test_unreadable_silent_and_existing_files_are_explained(self):
        broken = self.root / "z.mp4"
        broken.write_bytes(b"not video")
        self.add(make_clip(self.root / "a.mp4"), broken)
        self.assertIn("can't be read", self.window.status.text())
        self.window.list.topLevelItem(1).setSelected(True)
        self.window.remove_selected()
        self.add(make_clip(self.root / "quiet.mp4", audio=False))
        self.window.radios["h264"].setChecked(True)
        self.assertIn("some don't", self.window.status.text())
        self.window.list.clear()
        self.add(self.root / "a.mp4", make_clip(self.root / "b.mp4"))
        self.window.output.setText(str(self.root / "a.mp4"))
        self.window.output_edited()
        self.assertIn("already exists", self.window.status.text())


if __name__ == "__main__":
    unittest.main()
