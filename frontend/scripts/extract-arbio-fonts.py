"""Writes the font files embedded in Arbio's guest page mock into public/fonts.

The fonts are Arbio's licensed faces, so public/fonts is git-ignored: the app uses them when the files are
there and falls back to Helvetica Neue when they are not.

Usage: python3 -I scripts/extract-arbio-fonts.py /path/to/guest-reservation-page-mock.html
"""
import base64
import pathlib
import re
import sys

source = pathlib.Path(sys.argv[1]).read_text(encoding="utf-8", errors="replace")
out = pathlib.Path(__file__).resolve().parent.parent / "public" / "fonts"
out.mkdir(parents=True, exist_ok=True)

faces = re.findall(r"@font-face\s*\{([^}]*)\}", source)
for face in faces:
    family = re.search(r'font-family:\s*"([^"]+)"', face)
    data = re.search(r"url\(data:font/(\w+);base64,([A-Za-z0-9+/=]+)\)", face)
    weight = re.search(r"font-weight:\s*([\d ]+)", face)
    style = re.search(r"font-style:\s*(\w+)", face)
    if not family or not data:
        continue
    name = "-".join(filter(None, [
        family.group(1).lower().replace(" ", "-"),
        weight.group(1).strip().replace(" ", "-") if weight else "400",
        style.group(1) if style and style.group(1) != "normal" else None,
    ])) + "." + data.group(1)
    (out / name).write_bytes(base64.b64decode(data.group(2)))
    print(name, re.sub(r"url\(data:[^)]*\)", "url(…)", " ".join(face.split())))
