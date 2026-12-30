#!/usr/bin/env python3
"""A window for assemble.py: turn Steam recordings or ordered clips into one file."""
import base64
import os
import shutil
import sys
from pathlib import Path

try:
    from PySide6.QtCore import QObject, QSettings, Qt, QThread, QUrl, Signal
    from PySide6.QtGui import QDesktopServices, QIcon, QKeySequence, QPixmap, QShortcut
    from PySide6.QtWidgets import (
        QAbstractItemView, QApplication, QButtonGroup, QFileDialog, QGroupBox, QHBoxLayout,
        QHeaderView, QLabel, QLineEdit, QMainWindow, QMessageBox, QProgressBar, QPushButton,
        QRadioButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)
except ImportError:
    sys.exit("The window needs PySide6. Install it with: python -m pip install PySide6-Essentials")

from assemble import (
    MEDIA_EXTENSIONS, MOV_ONLY, Cancelled, Job, assemble, display_name, duration, is_recording,
    media_in, natural_key, prepare_packaged_app, probe, signature, steady_rate)
from assemble_icon import PNG

APP = "Media Assembly Tools"
PROFILES = (
    ("copy", "Join as is", "Fast, no quality loss. The clips must match."),
    ("pcm", "Join with PCM audio", "Same video, sound that DaVinci Resolve on Linux can read. MOV file."),
    ("prores", "ProRes 422 HQ", "For editing. Large MOV file."),
    ("dnxhr", "DNxHR HQ", "For editing, often used with Avid. Large MOV file."),
    ("h264", "H.264", "For sharing. Smaller file."),
)


def clock(seconds: float) -> str:
    whole = int(round(seconds))
    hours, minutes = whole // 3600, whole // 60 % 60
    return f"{hours}:{minutes:02}:{whole % 60:02}" if hours else f"{minutes}:{whole % 60:02}"


def frame_rate(text: str) -> str:
    top, _, bottom = (text or "").partition("/")
    try:
        return f"{float(top) / float(bottom or 1):.3f}".rstrip("0").rstrip(".") + " fps"
    except (ValueError, ZeroDivisionError):
        return ""


def describe(data: dict) -> tuple[str, str]:
    """Short video and audio descriptions for the clip list."""
    video = next(s for s in data["streams"] if s.get("codec_type") == "video")
    audio = next((s for s in data["streams"] if s.get("codec_type") == "audio"), None)
    parts = [str(video.get("codec_name", "?")).upper(),
             f"{video.get('width', '?')}×{video.get('height', '?')}",
             frame_rate(steady_rate(video))]
    sound = "None"
    if audio:
        channels = {1: "mono", 2: "stereo"}.get(audio.get("channels"),
                                                f"{audio.get('channels', '?')} channels")
        sound = f"{str(audio.get('codec_name', '?')).upper()}, {channels}"
    return " ".join(p for p in parts if p), sound


class Prober(QThread):
    """Reads clip details away from the window."""
    found = Signal(object, object, str)

    def __init__(self, paths, parent=None):
        super().__init__(parent)
        self.paths = paths
        self.stopping = False

    def run(self):
        for path in self.paths:
            if self.stopping:
                return
            try:
                self.found.emit(path, probe(path), "")
            except (ValueError, OSError) as error:
                self.found.emit(path, None, str(error))


class Signals(QObject):
    progress = Signal(str, float)


class Assembler(QThread):
    ended = Signal(str, str)  # "ok", "cancelled" or "error", then a message

    def __init__(self, clips, output, profile, parent=None):
        super().__init__(parent)
        self.clips, self.output, self.profile = clips, output, profile
        self.signals = Signals()
        self.job = Job(self.signals.progress.emit)

    def run(self):
        try:
            assemble(self.clips, self.output, self.profile, self.job)
        except Cancelled:
            self.ended.emit("cancelled", "")
        except Exception as error:  # shown to the user; a thread must not fail silently
            self.ended.emit("error", str(error) or type(error).__name__)
        else:
            self.ended.emit("ok", "")


class ClipList(QTreeWidget):
    dropped = Signal(list)
    reordered = Signal()

    def __init__(self):
        super().__init__()
        self.setHeaderLabels(["Clip", "Length", "Video", "Audio"])
        self.setAccessibleName("Clips, in the order they will be joined")
        self.setRootIsDecorated(False)
        self.setAlternatingRowColors(True)
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setDragDropMode(QAbstractItemView.DragDropMode.DragDrop)
        self.setDefaultDropAction(Qt.DropAction.MoveAction)
        header = self.header()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for column in (1, 2, 3):
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.ResizeToContents)

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            super().dragEnterEvent(event)

    def dragMoveEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            super().dragMoveEvent(event)

    def dropEvent(self, event):
        if event.mimeData().hasUrls():
            self.dropped.emit([Path(u.toLocalFile()) for u in event.mimeData().urls()
                               if u.isLocalFile()])
            event.acceptProposedAction()
        elif event.source() is self:
            super().dropEvent(event)
            self.reordered.emit()

    def paintEvent(self, event):
        super().paintEvent(event)
        if not self.topLevelItemCount():
            from PySide6.QtGui import QPainter
            painter = QPainter(self.viewport())
            painter.setPen(self.palette().placeholderText().color())
            painter.drawText(self.viewport().rect(), Qt.AlignmentFlag.AlignCenter,
                             "Drop a Steam recording folder or video clips here")


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(APP)
        self.resize(820, 640)
        self.settings = QSettings("MediaAssemblyTools", "MediaAssemblyTools")
        self.info: dict[Path, dict | None] = {}
        self.problems: dict[Path, str] = {}
        self.probers: list[Prober] = []
        self.worker: Assembler | None = None
        self.named_by_user = False

        self.list = ClipList()
        self.list.dropped.connect(self.add_paths)
        self.list.reordered.connect(self.refresh)
        self.list.itemSelectionChanged.connect(self.refresh)
        self.add_files_button = self.button("Add &files…", self.pick_files)
        self.add_folder_button = self.button("Add f&older…", self.pick_folder)
        self.up_button = self.button("Move &up", lambda: self.move_clips(-1))
        self.down_button = self.button("Move &down", lambda: self.move_clips(1))
        self.sort_button = self.button("Sort by &name", self.sort_by_name)
        self.remove_button = self.button("&Remove", self.remove_selected)
        QShortcut(QKeySequence.StandardKey.Delete, self.list, self.remove_selected,
                  context=Qt.ShortcutContext.WidgetShortcut)
        tools = QHBoxLayout()
        for item in (self.add_files_button, self.add_folder_button, None, self.up_button,
                     self.down_button, self.sort_button, self.remove_button):
            tools.addStretch() if item is None else tools.addWidget(item)

        self.verdict = QLabel()
        self.verdict.setWordWrap(True)

        self.profiles = QButtonGroup(self)
        formats = QVBoxLayout()
        self.radios = {}
        for number, (key, name, note) in enumerate(PROFILES):
            radio = QRadioButton(f"{name}:  {note}")
            self.radios[key] = radio
            self.profiles.addButton(radio, number)
            formats.addWidget(radio)
        self.radios["copy"].setChecked(True)
        self.profiles.idToggled.connect(lambda _id, on: on and self.profile_changed())
        self.format_box = QGroupBox("Output")
        self.format_box.setLayout(formats)

        self.output = QLineEdit()
        self.output.setAccessibleName("Save the joined file as")
        self.output.setPlaceholderText("Where to save the joined file")
        self.output.textEdited.connect(self.output_edited)
        self.browse_button = self.button("&Browse…", self.pick_output)
        save = QHBoxLayout()
        label = QLabel("&Save as")
        label.setBuddy(self.output)
        for widget in (label, self.output, self.browse_button):
            save.addWidget(widget)

        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        self.open_button = self.button("Show in folder", self.show_result)
        self.start_button = self.button("&Join", self.start)
        self.start_button.setDefault(True)
        self.cancel_button = self.button("Cancel", self.cancel)
        actions = QHBoxLayout()
        actions.addWidget(self.status, 1)
        for widget in (self.open_button, self.cancel_button, self.start_button):
            actions.addWidget(widget)

        page = QWidget()
        layout = QVBoxLayout(page)
        layout.addLayout(tools)
        layout.addWidget(self.list, 1)
        layout.addWidget(self.verdict)
        layout.addWidget(self.format_box)
        layout.addLayout(save)
        layout.addWidget(self.bar)
        layout.addLayout(actions)
        self.setCentralWidget(page)
        self.open_button.hide()
        self.missing = [tool for tool in ("ffmpeg", "ffprobe") if not shutil.which(tool)]
        self.refresh()

    @staticmethod
    def button(text, action):
        button = QPushButton(text)
        button.clicked.connect(lambda _checked=False: action())
        return button

    # --- clips
    def items(self):
        return [self.list.topLevelItem(i) for i in range(self.list.topLevelItemCount())]

    def clips(self) -> list[Path]:
        return [item.data(0, Qt.ItemDataRole.UserRole) for item in self.items()]

    def add_paths(self, paths):
        if self.worker:
            return
        files = []
        for path in paths:
            if path.is_dir():
                files += media_in(path)
            elif path.is_file():
                files.append(path)
        present = set(self.clips())
        fresh = []
        for path in files:
            path = path.resolve()
            if path not in present:
                present.add(path)
                fresh.append(path)
        if len(files) > 1:
            fresh.sort(key=natural_key)
        for path in fresh:
            item = QTreeWidgetItem([display_name(path), "…", "Reading…", ""])
            item.setData(0, Qt.ItemDataRole.UserRole, path)
            item.setToolTip(0, str(path))
            item.setTextAlignment(1, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsDropEnabled)  # reorder, never nest
            self.list.addTopLevelItem(item)
        if fresh:
            self.settings.setValue("folder", str(fresh[0].parent))
            self.info.update(dict.fromkeys(fresh))
            for path in fresh:
                self.problems.pop(path, None)
            if not self.missing:
                prober = Prober(fresh, self)
                prober.found.connect(self.probed)
                prober.finished.connect(lambda p=prober: self.probers.remove(p))
                self.probers.append(prober)
                prober.start()
        elif paths and not files:
            self.say("No Steam recordings or MP4, MOV, MKV or MXF files found there.")
        self.suggest_output()
        self.refresh()

    def probed(self, path, data, problem):
        if data:
            self.info[path] = data
        else:
            self.problems[path] = problem
        self.refresh()

    def pick_files(self):
        kinds = " ".join(f"*{e} *{e.upper()}" for e in sorted(MEDIA_EXTENSIONS))
        names, _ = QFileDialog.getOpenFileNames(self, "Add clips", self.folder(),
                                                f"Video clips ({kinds});;All files (*)")
        self.add_paths([Path(n) for n in names])

    def pick_folder(self):
        name = QFileDialog.getExistingDirectory(self, "Add a Steam recording or a folder of clips", self.folder())
        if name:
            self.add_paths([Path(name)])

    def folder(self) -> str:
        return str(self.settings.value("folder", str(Path.home())))

    def move_clips(self, step):
        rows = sorted((self.list.indexOfTopLevelItem(i) for i in self.list.selectedItems()),
                      reverse=step > 0)
        if not rows or not 0 <= rows[0] + step < self.list.topLevelItemCount():
            return
        for row in rows:
            item = self.list.takeTopLevelItem(row)
            self.list.insertTopLevelItem(row + step, item)
            item.setSelected(True)
        self.refresh()

    def sort_by_name(self):
        items = sorted((self.list.takeTopLevelItem(0) for _ in self.items()),
                       key=lambda i: natural_key(Path(i.text(0))))
        self.list.addTopLevelItems(items)
        self.refresh()

    def remove_selected(self):
        if self.worker:
            return
        for item in self.list.selectedItems():
            self.list.takeTopLevelItem(self.list.indexOfTopLevelItem(item))
        self.refresh()

    # --- output
    def profile(self) -> str:
        return PROFILES[self.profiles.checkedId()][0]

    def profile_changed(self):
        text = self.output.text().strip()
        if text and self.profile() in MOV_ONLY and not text.lower().endswith(".mov"):
            self.output.setText(str(Path(text).with_suffix(".mov")))
        self.refresh()

    def output_edited(self):
        self.named_by_user = bool(self.output.text().strip())
        self.refresh()

    def suggest_output(self):
        clips = self.clips()
        if self.named_by_user or not clips:
            return
        steam = is_recording(clips[0])
        suffix = ".mp4" if steam else clips[0].suffix.lower()
        # Keep results out of Steam's own folders: save beside the clip folder instead.
        folder = clips[0].parent
        if steam and folder.name == "video":
            folder = folder.parent.parent
        name = display_name(clips[0]) if steam and len(clips) == 1 else "assembled"
        if self.profile() in MOV_ONLY or suffix not in {".mov", ".mp4"}:
            suffix = ".mov"
        target, number = folder / f"{name}{suffix}", 2
        while target.exists():
            target, number = folder / f"{name} {number}{suffix}", number + 1
        self.output.setText(str(target))

    def pick_output(self):
        kinds = "MOV video (*.mov)"
        if self.profile() not in MOV_ONLY:
            kinds += ";;MP4 video (*.mp4)"
        name, kind = QFileDialog.getSaveFileName(
            self, "Save the joined file as", self.output.text() or self.folder(), kinds,
            options=QFileDialog.Option.DontConfirmOverwrite)
        if name:
            if Path(name).suffix.lower() not in {".mov", ".mp4"}:
                name += ".mp4" if "mp4" in kind else ".mov"
            self.output.setText(name)
            self.output_edited()

    # --- state
    def mismatched(self) -> list[Path]:
        known = [(p, self.info.get(p)) for p in self.clips() if self.info.get(p)]
        return [p for p, data in known[1:] if signature(data) != signature(known[0][1])]

    def problem(self) -> str:
        """Why the clips can't be joined yet, or an empty string."""
        clips = self.clips()
        if self.missing:
            return (f"{' and '.join(self.missing)} not found. "
                    "Install FFmpeg, then open this window again.")
        if len(clips) < 2 and not (clips and is_recording(clips[0])):
            return "Add a Steam recording, or at least two clips."
        bad = [p for p in clips if p in self.problems]
        if bad:
            return f"{display_name(bad[0])} can't be read. Remove it to continue. {self.problems[bad[0]]}"
        if any(self.info.get(p) is None for p in clips):
            return "Reading the clips…"
        if self.profile() in ("copy", "pcm") and self.mismatched():
            return "These clips don't match, so they can't be joined as is. Pick another output."
        sound = {any(s.get("codec_type") == "audio" for s in self.info[p]["streams"])
                 for p in clips}
        if len(sound) > 1:
            return "Some clips have audio and some don't. Remove the ones that differ."
        text = self.output.text().strip()
        if not text:
            return "Choose where to save the joined file."
        target = Path(text)
        if target.suffix.lower() not in {".mov", ".mp4"}:
            return "The file name must end in .mov or .mp4."
        if self.profile() in MOV_ONLY and target.suffix.lower() != ".mov":
            return "This output needs a name ending in .mov."
        if not target.is_absolute() or not target.parent.is_dir():
            return "That folder doesn't exist."
        if target.exists():
            return f"{target.name} already exists. Pick another name; nothing is ever replaced."
        return ""

    def refresh(self):
        clips, busy, odd = self.clips(), self.worker is not None, set(self.mismatched())
        for item, path in zip(self.items(), clips):
            data = self.info.get(path)
            font = item.font(0)
            font.setBold(path in odd or path in self.problems)
            if data:
                video, audio = describe(data)
                item.setText(1, clock(duration(data)))
                item.setText(2, video + ("  (different)" if path in odd else ""))
                item.setText(3, audio)
            elif path in self.problems:
                item.setText(1, "")
                item.setText(2, "Can't read this file")
                item.setToolTip(2, self.problems[path])
            for column in (0, 2):
                item.setFont(column, font)
        known = [self.info[p] for p in clips if self.info.get(p)]
        if len(known) < 2:
            self.verdict.setText("Clips are joined from top to bottom. Drag them to change the order.")
        else:
            total = clock(sum(duration(d) for d in known))
            count = f"{len(known)} clips, {total} in total. "
            self.verdict.setText(count + (
                f"{len(odd)} {'differs' if len(odd) == 1 else 'differ'} from the first clip, "
                "so convert them with one of the other outputs. The first clip sets the size "
                "and frame rate." if odd else "They all match."))
        chosen = bool(self.list.selectedItems())
        for widget in (self.add_files_button, self.add_folder_button, self.list, self.format_box,
                       self.output, self.browse_button):
            widget.setEnabled(not busy)
        self.sort_button.setEnabled(not busy and len(clips) > 1)
        for widget in (self.up_button, self.down_button, self.remove_button):
            widget.setEnabled(not busy and chosen)
        self.cancel_button.setVisible(busy)
        self.bar.setVisible(busy)
        if busy:
            self.start_button.setEnabled(False)
            return
        problem = self.problem()
        self.start_button.setEnabled(not problem)
        self.say(problem or "Ready.")
        self.open_button.hide()

    def say(self, text):
        self.status.setText(text)

    # --- work
    def start(self):
        if self.worker or self.problem():
            self.refresh()
            return
        self.result = Path(self.output.text().strip())
        self.worker = Assembler(self.clips(), self.result, self.profile(), self)
        self.worker.signals.progress.connect(self.progress)
        self.worker.ended.connect(self.ended)
        self.bar.setValue(0)
        self.refresh()
        self.say("Starting…")
        self.open_button.hide()
        self.worker.start()

    def progress(self, label, fraction):
        if self.worker and not self.worker.job.cancelled:
            self.bar.setValue(int(fraction * 1000))
            self.say(label)

    def cancel(self):
        if self.worker:
            self.say("Cancelling…")
            self.cancel_button.setEnabled(False)
            self.worker.job.cancel()

    def ended(self, outcome, message):
        worker, self.worker = self.worker, None
        worker.wait()
        self.cancel_button.setEnabled(True)
        self.refresh()
        if outcome == "ok":
            self.start_button.setEnabled(False)  # the name is taken now
            self.say(f"Done. Saved {self.result.name}. Your original clips weren't changed.")
            self.open_button.show()
        elif outcome == "cancelled":
            self.say("Cancelled. Nothing was saved.")
        else:
            self.say("That didn't work. Nothing was saved.")
            box = QMessageBox(QMessageBox.Icon.Warning, APP, "The clips couldn't be joined.",
                              QMessageBox.StandardButton.Ok, self)
            box.setInformativeText(message.splitlines()[0])
            if "\n" in message:
                box.setDetailedText(message)
            box.open()

    def show_result(self):
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.result.parent)))

    def closeEvent(self, event):
        if self.worker:
            answer = QMessageBox.question(self, APP, "Clips are still being joined. "
                                          "Stop and close? Nothing will be saved.")
            if answer != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
            if self.worker:
                self.worker.ended.disconnect(self.ended)
                self.worker.job.cancel()
                self.worker.wait()
        for prober in list(self.probers):
            prober.stopping = True
            prober.wait()
        event.accept()


def app_icon() -> QIcon:
    icon = QIcon()
    for data in PNG.values():
        pixmap = QPixmap()
        pixmap.loadFromData(base64.b64decode(data), "PNG")
        icon.addPixmap(pixmap)
    return icon


def main() -> int:
    if os.name != "nt" and sys.platform != "darwin" and not (
            os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")
            or os.environ.get("QT_QPA_PLATFORM")):
        sys.exit("No display found. Use assemble.py on a machine without a desktop.")
    prepare_packaged_app()
    app = QApplication(sys.argv)
    app.setApplicationName(APP)
    app.setWindowIcon(app_icon())
    window = MainWindow()
    window.show()
    window.add_paths([Path(a) for a in app.arguments()[1:]])
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
