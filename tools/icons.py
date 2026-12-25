"""Draws the PNG and tray icons again from fifthwheel/static/icon.svg, with a headless Chrome.

Usage: uv run tools/icons.py
"""

import base64
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

STATIC = Path(__file__).parent.parent / "fifthwheel/static"
sys.path.insert(0, str(STATIC.parent.parent / "tests"))
from test_extension import chrome_command

# Apple cuts the corners itself, so that icon has no transparent ones.
PNG = {"icon-192.png": 192, "icon-512.png": 512, "apple-touch-icon.png": 180}
TRAY = {"tray-22.argb": 22, "tray-44.argb": 44}  # raw pixels, as the tray wants them

SCRIPT = """
const image = new Image();
image.onload = () => {
  const out = {};
  for (const [name, size] of Object.entries(SIZES)) {
    const canvas = Object.assign(document.createElement("canvas"), {width: size, height: size});
    const pen = canvas.getContext("2d");
    const edge = name.startsWith("apple") ? size / 12 : 0;
    if (edge) { pen.fillStyle = "#231a2e"; pen.fillRect(0, 0, size, size); }
    pen.drawImage(image, edge, edge, size - 2 * edge, size - 2 * edge);
    if (name.endsWith(".png")) { out[name] = canvas.toDataURL().split(",")[1]; continue; }
    const pixels = pen.getImageData(0, 0, size, size).data;
    let text = "";
    for (let i = 0; i < pixels.length; i += 4)
      text += String.fromCharCode(pixels[i + 3], pixels[i], pixels[i + 1], pixels[i + 2]);
    out[name] = btoa(text);
  }
  document.body.textContent = "[[" + JSON.stringify(out) + "]]";
};
image.src = "data:image/svg+xml;base64,SVG";
"""

svg = base64.b64encode((STATIC / "icon.svg").read_bytes()).decode()
script = SCRIPT.replace("SIZES", json.dumps(PNG | TRAY)).replace("SVG", svg)
with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
    page = Path(folder) / "icons.html"
    page.write_text(f"<!doctype html><body><script>{script}</script>")
    command = chrome_command(folder) or sys.exit("Chrome is not installed")
    result = subprocess.run(
        [*command, "--headless=new", f"--user-data-dir={folder}/profile", "--no-first-run",
         "--virtual-time-budget=5000", "--dump-dom", page.as_uri()],
        capture_output=True, text=True, timeout=60, check=True,
    )  # fmt: skip
drawn = re.search(r"\[\[(.*)\]\]", result.stdout) or sys.exit("Chrome drew nothing")
for name, data in json.loads(drawn[1]).items():
    (STATIC / name).write_bytes(base64.b64decode(data))
    print(name)
