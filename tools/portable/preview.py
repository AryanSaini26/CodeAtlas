"""Render the installed CLI's real --demo transcript as a terminal preview."""

import html
import sys
from pathlib import Path

FRAME = """<!doctype html>
<html lang="en"><meta charset="utf-8"><title>Stratum terminal demo</title>
<style>
*{box-sizing:border-box}
body{margin:0;background:#0a171b;color:#d4e3e4;font:26px/40px 'DejaVu Sans Mono',monospace}
main{margin:40px 46px;border:2px solid #335058;border-radius:20px;
background:#101f24;box-shadow:0 12px 28px #050c1077;overflow:hidden}
header{padding:20px 48px;color:#acc2c9;letter-spacing:1px;border-bottom:2px solid #29444c;
background:#16292e;font-size:22px;display:flex;justify-content:space-between}
b{color:#91e3be}span{color:#87ccf8}strong{color:#eefaf7}i{color:#ff9e94;font-style:normal}
pre{margin:0;font:inherit;padding:30px 48px 36px;white-space:pre}
</style>
<main><header><strong>Stratum</strong><div>Python · Git · SQLite</div></header>
<pre><b>$</b> <strong>stratum-trace --demo</strong>
"""


def render(line: str) -> str:
    line = html.escape(line)
    if line.startswith("STRATUM"):
        return f"<b>{line}</b>"
    if line.lstrip().startswith(("-", "+")):
        tag = "i" if line.strip().startswith("-") else "b"
        return f"<{tag}>{line}</{tag}>"
    return f"<span>{line[:10]}</span>{line[10:]}" if line.strip() else ""


if __name__ == "__main__":
    lines = Path(sys.argv[1]).read_text(encoding="utf-8").splitlines()
    if not lines or len(lines) > 14 or any(len(line) > 75 for line in lines):
        sys.exit("Review the transcript before changing the preview dimensions.")
    preview = FRAME + "\n".join(map(render, lines)) + "</pre></main></html>"
    Path(sys.argv[2]).write_text(preview, encoding="utf-8")
