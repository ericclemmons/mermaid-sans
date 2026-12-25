"""Text that isn't a diagram has to stay what it is: the letters that were typed, one after the other.

    python tests/plain_test.py
"""

import sys
from pathlib import Path

import uharfbuzz as hb

FONT = Path(__file__).resolve().parent.parent / "fonts" / "MermaidSans.ttf"
font = hb.Font(hb.Face(hb.Blob.from_file_path(str(FONT))))

PLAIN = """This is an ordinary sentence with a few words in it.
The graph shows that sales went up, and the flowchart on the next page says why.
graph theory is fun. flowchart software costs money.
flowchart
sequenceDiagram
sequenceDiagram is the first word of a sequence diagram in Mermaid.
A sequenceDiagram A->>B: hello isn't one if it's in the middle of a sentence.
sequenceDiagram ->-->U: what is this
sequenceDiagram A->>B: Hạ Long has a letter that is only drawn in flowcharts
In Mermaid, loop, alt and end are keywords, and A->>B: hi is a message; so is B-->>A: hello.
An arrow such as x --> y in the middle of a sentence, or a -> b.
if (a < b && c > d) { return x[i] - 1; }
Příliš žluťoučký kůň úpěl ďábelské ódy – “quoted”, 50% & more…
subgraph and end are words too
https://example.com/a-b?c=d&e=f#g 12:30 2026-12-24 +1 (555) 123-4567""".split("\n")


def visible(text):
    """The glyphs that draw something, and the width of it all."""
    buf = hb.Buffer()
    buf.add_str(text)
    buf.guess_segment_properties()
    hb.shape(font, buf, {})
    names = [font.glyph_to_string(i.codepoint) for i in buf.glyph_infos if font.get_glyph_extents(i.codepoint).width]
    return names, sum(p.x_advance for p in buf.glyph_positions)


glyph = {ch: font.get_nominal_glyph(ord(ch)) for ch in set("".join(PLAIN))}
width = {ch: font.get_glyph_h_advance(g) for ch, g in glyph.items()}
width[" "] = font.get_glyph_h_advance(next(i for i in range(font.face.glyph_count) if font.glyph_to_string(i) == "gap"))  # the space itself has none
wrong = 0
for text in PLAIN:
    found = visible(text)
    if found != ([font.glyph_to_string(glyph[ch]) for ch in text if ch != " "], sum(width[ch] for ch in text)):
        wrong += 1
        print("WRONG", text, "\n   ", found)
print(f"{len(PLAIN)} texts that aren't diagrams, {wrong} wrong")
sys.exit(bool(wrong))
