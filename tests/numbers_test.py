"""Chrome before 159 mixes up glyphs whose numbers are 32,768 apart, so what the rules look up may not have one above it. See Compiler.looked_up.

    python tests/numbers_test.py
"""

from pathlib import Path

from fontTools.ttLib import TTFont

font = TTFont(Path(__file__).resolve().parent.parent / "fonts" / "MermaidSans.ttf")
number, count = font.getReverseGlyphMap(), font["maxp"].numGlyphs
tables = [getattr(t, "ExtSubTable", t) for look in font["GSUB"].table.LookupList.Lookup for t in look.SubTable]
looked_up = {g for t in tables if t.LookupType in (5, 6) and t.Format == 2 for g in t.Coverage.glyphs}
wrong = [g for g in looked_up if number[g] + 32768 < count]
print(f"{len(looked_up):,} of {count:,} glyphs are looked up by class, {len(wrong):,} of them have an unsafe number")
raise SystemExit(bool(wrong))
