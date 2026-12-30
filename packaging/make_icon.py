"""Rebuild icon.png and the icon module from icon.svg. Needs rsvg-convert.

The window's icon is kept in a Python module so it works however the app is installed.
"""
import base64
import subprocess
import textwrap
from pathlib import Path

HERE = Path(__file__).resolve().parent
MODULE = HERE.parent / "assemble_icon.py"


def render(size: int) -> bytes:
    return subprocess.run(["rsvg-convert", "-w", str(size), str(HERE / "icon.svg")],
                          check=True, capture_output=True).stdout


(HERE / "icon.png").write_bytes(render(1024))
lines = ['"""The window icon as PNG data. Made by packaging/make_icon.py; don\'t edit."""', "",
         "PNG = {"]
for size in (16, 22, 32, 48, 64, 128, 256):
    lines.append(f"    {size}: (")
    lines += [f'        "{part}"' for part in textwrap.wrap(base64.b64encode(render(size)).decode(), 88)]
    lines.append("    ),")
MODULE.write_text("\n".join(lines + ["}"]) + "\n", encoding="utf-8")
