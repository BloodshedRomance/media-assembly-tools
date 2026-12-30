# Builds the window and the assemble-media command into one folder.
# Run from the repository root: pyinstaller --noconfirm packaging/app.spec
import re
import sys
from pathlib import Path

ROOT = Path(SPECPATH).parent
VERSION = re.search(r'__version__ = "([^"]+)"', (ROOT / "assemble.py").read_text(encoding="utf-8"))[1]
ICON = str(ROOT / "packaging" / "icon.png")

gui = Analysis([str(ROOT / "assemble_gui.py")], pathex=[str(ROOT)],
               datas=[(ICON, "packaging"), (str(ROOT / "LICENSE"), ".")],
               excludes=["tkinter", "PySide6.QtQml", "PySide6.QtQuick", "PySide6.QtNetwork"])
cli = Analysis([str(ROOT / "assemble.py")], pathex=[str(ROOT)], excludes=["tkinter", "PySide6"])
gui_exe = EXE(PYZ(gui.pure), gui.scripts, exclude_binaries=True, name="MediaAssemblyTools",
              console=False, icon=ICON if sys.platform != "linux" else None)
cli_exe = EXE(PYZ(cli.pure), cli.scripts, exclude_binaries=True, name="assemble-media", console=True)
files = COLLECT(gui_exe, gui.binaries, gui.datas, cli_exe, cli.binaries, cli.datas,
                name="MediaAssemblyTools")
if sys.platform == "darwin":
    app = BUNDLE(files, name="Media Assembly Tools.app", icon=ICON, version=VERSION,
                 bundle_identifier="io.github.bloodshedromance.media-assembly-tools",
                 info_plist={"NSHighResolutionCapable": True})
