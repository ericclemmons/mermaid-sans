"""What does each pass do to a text?

    python tools/trace.py fonts/MermaidSans.ttf "graph TD; A --> B" show=n.,ed. only=push.*,agree.*

show: only the registers that start like this. only: only the passes with these names (regular expressions).
"""

import json
import re
import sys
from pathlib import Path

import uharfbuzz as hb

path, text = sys.argv[1], sys.argv[2]
options = dict(a.split("=", 1) for a in sys.argv[3:])
show, only = ([x for x in options.get(k, "").split(",") if x] for k in ("show", "only"))
found = Path(__file__).resolve().parent.parent / "build" / f"{Path(path).stem}.json"
names = json.loads(found.read_text()) if found.exists() else {}
font = hb.Font(hb.Face(hb.Blob.from_file_path(path)))
buf = hb.Buffer()
buf.add_str(text)
buf.guess_segment_properties()
last = None


def message(msg):
    global last
    if done := re.match(r"end lookup (\d+)", msg):
        name = names.get(done[1], done[1])
        tape = [font.glyph_to_string(i.codepoint) for i in buf.glyph_infos]
        tape = [g for g in tape if not show or g.startswith(tuple(show))]
        if tape != last and (not only or any(re.fullmatch(x, name) for x in only)):
            print(f"{name:>16}: {' '.join(tape)}")
        last = tape
    return True


buf.set_message_func(message)
hb.shape(font, buf, {})
