"""Compares Mermaid Sequence with an ordinary program that reads the same text and works out where everything has to be.

    python tests/sequence_test.py [how many random diagrams] [seed]
    python tests/sequence_test.py diagrams.json      a list of real diagrams instead: how many are drawn as Mermaid understands them?

The font's drawing is taken apart into letters, boxes, lines and arrows, from the outlines of its glyphs where that's possible. The rest of
this file knows nothing about how the font does it.
"""

import json
import math
import random
import re
import subprocess
import sys
from collections import Counter, defaultdict
from functools import lru_cache
from pathlib import Path

import uharfbuzz as hb
from fontTools.ttLib import TTFont

HERE = Path(__file__).resolve().parent.parent
FONT = HERE / "fonts" / "MermaidSequence.ttf"
PARTICIPANTS, LEVELS = 10, 4

# 1. Read. The line breaks are gone, so the reader has to guess where a statement starts, in the same way as the font.

ARROWS = "<<-->> <<->> -->> ->> --) -) --x -x --> ->".split()
SECTIONS = "loop alt opt par critical break rect".split()
MIDDLES = {"else": "alt", "and": "par", "option": "critical"}
KEYWORDS = {*SECTIONS, *MIDDLES, *"participant actor end as autonumber title Title title: Title: accTitle: accDescr: box create activate deactivate destroy".split()}
COLON = r" ?(?::|$)"  # or the end of the text, while somebody is typing


def read(text):
    """The statements in a diagram, given as one line. None if it isn't one."""
    found = re.match(r"[ \u00a0]?sequenceDiagram(?=[ \u00a0;])", text)
    if not found:
        return None
    t = re.sub(r"<br>|<br ?/>|\u00a0", " ", text[found.end():])
    t = re.sub(r" +", " ", t).strip()
    t = re.sub("|".join(map(re.escape, ARROWS)), lambda m: chr(0xE000 + ARROWS.index(m[0])), t)  # an arrow is one character from here on
    arrow, name = "[\ue000-\ue009]", "[^ :;,<>+\ue000-\ue009]+"
    words = [(m.start(), m[0]) for m in re.finditer(r";|[^ ;]+", t)]
    starts = {}  # position: (kind, where the rest begins, ...)

    def alone(m, *groups):
        """Is one of these a keyword, and so not a name? Only if it's a word on its own."""
        for g in groups:
            word = re.compile(r"[^ ;]+").match(t, m.start(g))[0]
            if t[m.start(g) - 1:m.start(g)] in ("", " ", ";") and (word in KEYWORDS or word[:2] == "%%"):
                return True

    for m in re.finditer(rf"(?:(?<=[ ;])|^)({name}) ?({arrow})(?! ?-{COLON}) ?[+-]? ?({name}){COLON}", t):
        if not alone(m, 1, 3):
            starts[m.start()] = ("message", m.end(), m[1], ARROWS[ord(m[2]) - 0xE000], m[3], m[0][-1] == ":")
    for m in re.finditer(rf"(?:(?<=[ ;])|^)[Nn]ote (over|left of|right of) ({name})(?: ?, ?({name}))?((?: ?, ?{name})*){COLON}", t):
        if m[1] == "over" or not m[3]:
            if m[4]:
                return None  # a note over three participants is a mistake
            if not alone(m, *(2, 3)[:1 + bool(m[3])]):
                starts[m.start()] = ("note", m.end(), m[1], [x for x in m.groups()[1:3] if x])

    def over(i):
        """Does a statement end before this word?"""
        return i >= len(words) or words[i][0] in starts or words[i][1] == ";"

    for i, (at, word) in reversed([*enumerate(words)]):
        after = words[i + 1][1] if i + 1 < len(words) else ""
        named = re.fullmatch(name, after) and after not in KEYWORDS and after[:2] != "%%" and (over(i + 2) or words[i + 2][1] == "as")
        aside = after[:1] in ("(", "/")  # as in "either and / or"
        if at in starts:
            continue
        if word in ("participant", "actor") and named:
            starts[at] = ("who", words[i + 1][0] + len(after), word, after)
        elif word in ("activate", "deactivate", "destroy") and named or word in ("title", "title:", "Title", "Title:") and i == 0 or word in ("accTitle:", "accDescr:") or word[:2] == "%%":
            starts[at] = ("hidden", len(t))
        elif word == "create" and after in ("participant", "actor") and words[i + 1][0] in starts:
            starts[at] = ("hidden", len(t))
        elif word == "autonumber" and (over(i + 1) or after[0] in "0123456789"):
            starts[at] = ("count" if over(i + 1) else "hidden", len(t))
        elif word == "end" and over(i + 1):
            starts[at] = ("end", len(t))
        elif word in (*SECTIONS, "box") and not aside and (not over(i + 1) or word == "par" and after):
            starts[at] = ("open", at + len(word), word)
        elif word in MIDDLES and not aside:
            starts[at] = ("between", at + len(word), word)
    stack, box = [], False  # a box round some participants isn't drawn
    for at in sorted(starts):
        kind, _, *more = starts[at]
        if kind == "open" and more[0] == "box" or kind == "end" and box:
            starts[at], box = ("hidden", len(t)), kind == "open"
        elif kind == "open":
            stack.append(more[0])
            box = False
        elif kind == "between" and (not stack or stack[-1] != MIDDLES[more[0]]) or kind == "end" and not stack:
            del starts[at]
        elif kind == "end":
            stack.pop()
    cuts = [*sorted(starts), len(t)]
    if len(cuts) == 1 or t[:cuts[0]].strip(" ;"):
        return None
    out = []
    for at, end in zip(cuts, cuts[1:]):
        kind, begin, *more = starts[at]
        rest = re.sub(arrow, lambda m: ARROWS[ord(m[0]) - 0xE000], re.sub(r"^ ?;.*| ?;? ?$", "", t[begin:end])).strip()
        if kind == "who":
            label = re.match(r"as ([^;].*)", rest)
            out.append((kind, *more, label[1] if label else more[1]))
        else:
            out.append((kind, *more, *([rest] if kind in ("message", "note", "open", "between") else [])))
    return out


# 2. Work out the drawing, in thousandths of the font size.

INNER = [*range(5000, 24001, 1000), *range(26000, 44001, 2000), *range(47000, 62001, 3000)]
MARGIN = [*range(1500, 6001, 500), 7000, 8000, 9000, 10000, 12000, 14000, 17000, 20000, 25000, 30000, 37000, 45000, 54000, 62000]
BOXES = [*range(2000, 16001, 500), *range(17000, 32001, 1000), *range(34000, 62001, 2000)]
HALVES = [*range(1000, 8001, 500), *range(9000, 16001, 1000), *range(18000, 32001, 2000)]
regular, medium = (TTFont(HERE / "src" / "base" / f"Geist-{x}.ttf") for x in ("Regular", "Medium"))


@lru_cache(None)
def width(ch, scale=1.0, font=regular):
    return font["hmtx"][font.getBestCmap()[ord(ch)]][0] * scale


def plain_width(ch):
    """In the finished font. A space has no width there, but the letter before it brings a gap along."""
    return font["hmtx"]["gap" if ch in " \u00a0" else font.getBestCmap()[ord(ch)]][0]


@lru_cache(None)
def units(ch, scale):
    return max(1, round(width(ch, scale) / 50))


def spread(text, scale):
    """Every letter of a label with the way to it, and how wide it is all together."""
    out, x = [], 0
    for i, word in enumerate(text.split()):
        x += units(" ", scale) * bool(i)
        for ch in word:
            out.append((ch, x * 50))
            x += units(ch, scale)
    return out, x


def rough(w):
    return math.ceil(w / 10) * 500


def up(sizes, need):
    return next((x for x in sizes if x >= need), sizes[-1])


def merge(spans, gap=5):
    out = []
    for a, b in sorted(spans):
        if out and a <= out[-1][1] + gap:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return [tuple(x) for x in out]


class Drawing:
    def __init__(self):
        self.letters, self.boxes, self.arrows, self.loops, self.notes, self.numbers = Counter(), Counter(), Counter(), Counter(), Counter(), Counter()
        self.upright, self.level, self.wide = defaultdict(list), defaultdict(list), 0

    def write(self, text, x, y, scale):
        for ch, dx in spread(text, scale)[0]:
            self.letters[ch, x + dx, y] += 1

    def done(self):
        self.upright = {x: merge(v) for x, v in self.upright.items()}
        self.level = {y: merge(v, 400) for y, v in self.level.items()}  # some of them are dashed
        return self


def lead(w):
    """From the middle of a label to where it starts."""
    return -(math.ceil(w % 20 / 2) + w // 20 * 10) * 50


def arrange(statements):
    """The drawing, or None if it's too much for the font."""
    who, labels, kinds = {}, [], []

    def number(name, kind="participant", label=None):
        if name not in who:
            who[name] = len(who)
            labels.append(label or name)
            kinds.append(kind)
        return who[name]

    rows, count, depth = [], None, 0
    for kind, *more in statements:
        if kind == "count":
            count = count or 0
        elif kind == "who":
            number(more[1], more[0], more[2])
        elif kind == "message":
            a, b = number(more[0]), number(more[2])
            count = count + 1 if count is not None and more[3] else count
            rows.append((5, kind, depth, a, b, more[1], more[4], count if more[3] else None))  # the number comes with the colon
        elif kind == "note":
            rows.append((5, kind, depth, more[0], sorted({number(x) for x in more[1]}), more[2]))
        elif kind == "open":
            depth += 1
            rows.append((2, "rect", depth) if more[0] == "rect" else (4, kind, depth, *more))
        elif kind == "between":
            rows.append((4, kind, depth, *more))
        elif kind == "end":
            depth -= 1
            rows.append((2, kind, depth))
        if depth > LEVELS:
            return None
    n, high = len(who), sum(r[0] for r in rows)
    if not n or n > PARTICIPANTS or high > 255:
        return None

    def said(row):
        """How wide what's in a row is: the word of a section and the number of a message come first."""
        if row[1] in ("open", "between"):
            word = math.ceil(sum(width(ch, .8, medium) for ch in row[3]) / 50)
            return word, word + (9 if row[4].split() else 0) + spread(row[4], .88)[1]
        if row[1] == "message" and row[7]:
            return 20, 20 + (6 if row[6].split() else 0) + spread(row[6], .88)[1]
        return 0, spread(row[6] if row[1] == "message" else row[5], .88)[1]

    if any(spread(x, 1)[1] >= 1200 for x in labels) or any(said(r)[1] >= 1200 for r in rows if r[1] not in ("rect", "end")):
        return None

    # How far apart are they?
    box = [up(BOXES, max(3000, rough(spread(x, 1)[1]) + 2200)) for x in labels]
    gaps = [0] * (n + 1)

    def need(i, much, row=False):
        size = up(MARGIN if i in (0, n) and not row else INNER, much)
        gaps[i] = max(gaps[i], up(MARGIN, size) if i in (0, n) else size)

    for i in range(n + 1):
        need(i, sum(up(HALVES, b / 2) for b in box[max(0, i - 1):i + 1]) + 1500 * (0 < i < n))
    for row in rows:
        if row[1] in ("rect", "end"):
            continue
        w = rough(said(row)[1])
        note = up(BOXES, w + 1200)
        if row[1] == "message":
            lo, hi = sorted(row[3:5])
            for i in range(lo + 1, max(hi, lo + 1) + 1):
                need(i, (w + 1300) / (hi - lo) if hi > lo else w + 2400, True)
        elif row[1] == "note" and len(row[4]) > 1:
            lo, hi = row[4]
            for i in range(lo + 1, hi + 1):
                need(i, (w - 200) / (hi - lo), True)
        elif row[1] == "note":
            a = row[4][0]
            for i in {"over": (a, a + 1), "left of": (a,), "right of": (a + 1,)}[row[3]]:
                need(i, note / 2 + 500 if row[3] == "over" else note + 1000, True)
        else:
            for i in range(1, max(n, 2)):
                need(i, (w + 700) / (n - 1) if n > 1 else w + 2200, True)

    if any(row[1] in ("open", "rect") for row in rows):  # more room for the sides of the sections
        gaps[0], gaps[n] = (up(MARGIN, gaps[i] + 500) for i in (0, n))

    d = Drawing()
    x = [32 + sum(gaps[:i + 1]) for i in range(n)]
    d.wide = sum(gaps) + 64
    side = {level: (32 + 376 * (level - 1), d.wide - 32 - 376 * (level - 1)) for level in range(1, LEVELS + 1)}
    bottom = -3750 - high * 500
    for i in range(n):
        w = spread(labels[i], 1)[1]
        for y in (0, bottom):
            actor = kinds[i] == "actor"
            d.boxes["actor" if actor else box[i] + 64, x[i], y] += 1
            d.write(labels[i], x[i] + lead(w), y - 950 * actor, 1)
    y, holes, opened = -1500, defaultdict(list), {}
    for high, kind, depth, *row in rows:
        y -= 500 * high
        if kind == "message":
            a, b, arrow, text, k = row
            first, w = said((high, kind, depth, *row))
            line = "dashed" if "--" in arrow else "solid"
            tip = {">": "none", ">>": "head", ")": "open", "x": "cross"}[arrow.lstrip("<").lstrip("-")]
            tail = "head" if arrow[0] == "<" else "none"
            if a == b:
                start, base = x[a] + 1900, y + 876
                d.loops[x[a], y, line, tip, tail] += 1
            else:
                lo, hi = sorted((a, b))
                middle = (x[lo] + x[hi]) / 2
                start, base = middle + lead(w), y + 1250
                d.arrows[(x[lo], x[hi], y + 782, line, *((tail, tip) if a < b else (tip, tail)))] += 1
                for i in range(lo + 1, hi):
                    if w and abs(x[i] - middle) * 2 <= math.ceil(rough(w) / 1000) * 1000 and x[hi] - x[lo] < 256000:
                        holes[i].append((y + 782, y + 2032))
            if k:
                d.numbers[k, start, base] += 1
                start += (first + 6) * 50
            d.write(text, start, base, .88)
        elif kind == "note":
            place, at, text = row
            w = spread(text, .88)[1]
            size = up(BOXES, rough(w) + 1200)
            if len(at) > 1:
                left, right = x[at[0]] - 700, x[at[1]] + 700
                middle = (x[at[0]] + x[at[1]]) / 2
            else:
                middle = x[at[0]] + {"over": 0, "left of": -1, "right of": 1}[place] * (500 + size / 2)
                left, right = middle - size / 2 - 32, middle + size / 2 + 32
            d.notes[left, right, y] += 1
            d.write(text, middle + lead(w), y + 938, .88)
            for i in range(at[0], at[-1] + 1) if place == "over" else ():
                holes[i].append((y + 344, y + 2156))
        elif kind in ("open", "between"):
            word, text = row
            base = y + (812 if kind == "open" else 688)
            line = y + (1718 if kind == "open" else 1594)
            d.letters[word, side[depth][0] + 400, base] += 1
            d.write(text, side[depth][0] + 400 + (said((high, kind, depth, *row))[0] + 9) * 50, base, .88)
            d.level[line].append(side[depth])
            for i in range(n):
                holes[i].append((y + (500 if kind == "open" else 376), line))
        if kind in ("open", "rect"):
            opened[depth] = y + (1718 if kind == "open" else 468)
            d.level[opened[depth]].append(side[depth])
        if kind == "end":
            d.level[y + 532].append(side[depth + 1])
            for at in side[depth + 1]:
                d.upright[at].append((y + 532, opened[depth + 1]))
            del opened[depth + 1]
    for level, top in opened.items():
        for at in side[level]:
            d.upright[at].append((y, top))
    for i in range(n):
        at = bottom + 1875
        for a, b in sorted(holes[i]):
            d.upright[x[i]].append((at, a))
            at = b
        d.upright[x[i]].append((at, -1125))
    return d.done()


# 3. What does the font draw?

font = TTFont(FONT)
shaper = hb.Font(hb.Face(hb.Blob.from_file_path(FONT)))
outlines, order, layers = font["glyf"], font.getGlyphOrder(), font["COLR"].ColorLayers
colours = [f"#{c.red:02x}{c.green:02x}{c.blue:02x}{c.alpha:02x}" for c in font["CPAL"].palettes[0]]
SOFT = colours.index("#8a8a93ff")
chars = {}
for code, glyph in font.getBestCmap().items():
    chars.setdefault(glyph, chr(code))


@lru_cache(None)
def contours(name):
    """The boxes around the outlines of a glyph, or of the grey lines in it."""
    parts = [layer.name for layer in layers[name] if layer.colorID == SOFT] if name in layers else [name]
    out = []
    for part in parts:
        shape = outlines[part]
        if shape.numberOfContours < 1:
            continue
        points, ends, _ = shape.getCoordinates(outlines)
        start = 0
        for end in ends:
            xs, ys = zip(*points[start:end + 1])
            out.append(tuple(2 * v for v in (min(xs), min(ys), max(xs), max(ys))))
            start = end + 1
    return out


@lru_cache(None)
def extent(name):
    """The box around everything a glyph draws."""
    parts = [layer.name for layer in layers[name]] if name in layers else [name]
    found = [outlines[x] for x in parts if outlines[x].numberOfContours > 0]
    return tuple(2 * v for v in (min(g.xMin for g in found), min(g.yMin for g in found), max(g.xMax for g in found), max(g.yMax for g in found)))


@lru_cache(None)
def visible(name):
    return name in layers or outlines[name].numberOfContours != 0  # -1: made of other glyphs


HEADS = {"0": "none", "t": "head", "x": "cross", "o": "open"}


def drawn(glyphs):
    """The drawing, taken apart. Lines are put together from their pieces."""
    d = Drawing()
    d.wide = 2 * sum(g[4] for g in glyphs)
    lines, notes = defaultdict(list), defaultdict(list)
    for name, _, x, y, _ in glyphs:
        if not visible(name):
            continue
        x, y = 2 * x, 2 * y
        kind, _, rest = name.removeprefix("q_").partition(".")
        if not name.startswith("q_"):
            d.letters[chars.get(name, name), "typed", x, y] += 1
        elif kind in "DEFTBC" and rest[0] == "-" and len(rest) > 1:
            d.letters[rest[1:], x, y] += 1
        elif kind in "DEFTBC" and rest in chars:
            d.letters[chars[rest], x, y] += 1
        elif kind == "badge":
            d.numbers[int(rest), x, y] += 1
        elif kind in ("boxT", "boxB"):
            a, _, b, _ = extent(name)
            d.boxes[b - a, x + (a + b) / 2, y] += 1
        elif kind in ("manT", "manB"):
            d.boxes["actor", x, y] += 1
        elif kind == "line":
            a, _, b, _ = extent(name)
            lines[y].append((x + a, x + b, rest))
        elif kind == "loop":
            d.loops[x, y, {"s": "solid", "d": "dashed"}[rest[0]], HEADS[rest[1]], HEADS[rest[2]]] += 1
        elif kind in ("nb", "cap", "N"):
            a, _, b, _ = extent(name)
            notes[y].append((x + a, x + b))
        if kind in ("nb", "cap", "N", "line", "loop", "badge") or name not in layers:
            continue
        for a, low, b, top in contours(name):  # thin grey lines, and the corners of sections
            if b - a <= 70 or kind[0] in "lz" and top - low > 70:
                at = b - 32 if kind[0] == "z" and b - a > 70 else a + 32
                d.upright[x + at].append((y + low, y + top))
            if top - low <= 70 or kind[0] in "lz" and b - a > 70:
                d.level[y + (low + 32 if kind[1:2] == "Z" else top - 32)].append((x + a, x + b))
    for y, pieces in lines.items():
        pieces.sort()
        touching = all(abs(b[0] - a[1]) <= 700 for a, b in zip(pieces, pieces[1:]))  # a head takes up some of its piece
        style, left, right = {p[2][0] for p in pieces}, pieces[0][2][1], pieces[-1][2][2]
        inside = {p[2][1] for p in pieces[1:]} | {p[2][2] for p in pieces[:-1]}
        good = touching and len(style) == 1 and inside <= {"0"}
        d.arrows[pieces[0][0], pieces[-1][1], y + 782, {"s": "solid", "d": "dashed"}[min(style)] if good else "broken", HEADS[left], HEADS[right]] += 1
    for y, pieces in notes.items():
        for a, b in merge(pieces):
            d.notes[a, b, y] += 1
    return d.done()


def close(a, b, by):
    return abs(a - b) <= by


def compare(want, got):
    """What's different, as a short text. Pieces of lines overlap a little, and letters stand where they should to a few thousandths."""
    def places(counter, by):
        return Counter(tuple(round(v / by) * by if isinstance(v, (int, float)) else v for v in key) for key in counter.elements())

    for name in ("letters", "boxes", "loops", "notes", "numbers"):
        a, b = (places(getattr(x, name), 4) for x in (want, got))
        if a != b:
            return f"{name}: missing {[*(a - b).elements()][:4]}, too many {[*(b - a).elements()][:4]}"
    a, b = (sorted(x.arrows.elements(), key=lambda p: (p[2], p[0] + p[1])) for x in (want, got))
    if len(a) != len(b) or any(p[2:] != q[2:] or not close(p[0], q[0], 90) or not close(p[1], q[1], 90) for p, q in zip(a, b)):
        return f"arrows: {[p for p in a if p not in b][:3]} became {b[:3]}"
    for name, by in (("upright", 60), ("level", 200)):
        a, b = getattr(want, name), getattr(got, name)
        if a.keys() != b.keys():
            return f"{name}: at {sorted(a.keys() - b.keys())[:4]} instead of {sorted(b.keys() - a.keys())[:4]}"
        for at in a:
            if len(a[at]) != len(b[at]) or any(not close(p, q, by) for s, t in zip(a[at], b[at]) for p, q in zip(s, t)):
                return f"{name} at {at}: {a[at][:5]} became {b[at][:5]}"
    if want.wide != got.wide:
        return f"{got.wide} wide instead of {want.wide}"


def shape(texts):
    """Glyphs, with the version of HarfBuzz that Chrome uses and its limit on the work, and how much of that limit they take."""
    out = subprocess.run([HERE / "tools" / "meter", FONT, "-g"], input="\n".join(texts) + "\n", capture_output=True, text=True, check=True).stdout.splitlines()
    for text, head, line in zip(texts, out[::2], out[1::2], strict=True):  # strict, because a run that stops early must not look like a good one
        glyphs = [(name, *map(int, more)) for name, *more in (g.split(",") for g in line.split(";") if g)]  # name, which byte of the text it's from, x, y, width
        yield text, "FAILED" in head, int(re.search(r"\((\d+)%\)", head)[1]), glyphs


def most_from_one(glyphs):
    """How many glyphs has a typed character become, at most?"""
    return max(Counter(g[1] for g in glyphs).values())


def from_blanks(text):
    """What came from a blank and has a width? Safari takes that away, so whatever is after the diagram would be on top of it."""
    buffer = hb.Buffer()
    buffer.add_str(text)
    buffer.guess_segment_properties()
    buffer.cluster_level = hb.BufferClusterLevel.CHARACTERS  # or else what's joined with a blank counts as one, along with all that's next to it
    hb.shape(shaper, buffer, {})
    return [shaper.glyph_to_string(g.codepoint) for g, at in zip(buffer.glyph_infos, buffer.glyph_positions) if at.x_advance and text[g.cluster] in " \u00a0"]


# Two different names can look the same to the font. It should be as rare as this says, so tell which ones they are
MOD = 31


@lru_cache(None)
def table(which):
    x, out = (5, 23, 71)[which], {}
    for glyph in dict.fromkeys(font.getBestCmap().values()):
        if chars[glyph] not in " \u00a0:;,<>+":
            x = (x * 137 + 89) % 1009
            out[glyph] = x % MOD
    return out


def hashed(name):
    out = []
    for which, times in enumerate((3, 11, 17)):
        values = [table(which)[font.getBestCmap()[ord(ch)]] for ch in name]
        v = values[0]
        for x in values[1:]:
            v = (v * times + x + 1) % MOD
        out.append(v)
    return tuple(out)


def names(statements):
    for kind, *more in statements:
        yield from {"message": lambda: more[0:3:2], "note": lambda: more[1], "who": lambda: more[1:2]}.get(kind, tuple)()


def twins(statements):
    found = {*names(statements)}
    return len({hashed(x) for x in found}) < len(found)


# 4. Texts to try

NAMES = "A B C D E U W Alice Bob John Browser Worker D1 KV R2 api db user client server auth-service api.v2 Rate_Limiter origin/eu x1 Queue Cron é".split()
WORDS = ("hello how are you GET /cart 200 OK SELECT * FROM cart 3 rows check cache the a of to is not found 404 (cached) \"quoted\" it's 50% x=1 A&B [ok] {json} v1.2 "
         "token, user@example.com one; - → é ü #1 <b> ok? yes! no... a/b $5 100ms retry-after: end loop alt as over and else option participant actor note Note over left of "
         "-> --> title par box rect activate autonumber break").split(" ")
PLAIN = "hello how are you GET /cart 200 OK SELECT * FROM cart 3 rows check cache the a of to is not found 404 (cached) it's 50% x=1 token user@example.com ok? yes! é ü a/b 100ms".split(" ")


ODD = "end Note as title box loop - -> A,B %% par ;".split()


def random_diagram(rng, plain):
    """(text, statements). plain: only words that can't be taken for something else, so the statements are certain."""
    pool = rng.sample(NAMES if plain or rng.random() < .8 else [*NAMES, *ODD], rng.choice([1, 2, 2, 3, 3, 4, 5, 6, 7, 8, 9, 10, 11]))
    words = PLAIN if plain else WORDS

    def label(most, least=0):
        n = min(rng.randint(least, most), rng.randint(least, most)) if rng.random() < .97 else rng.randint(least, 24)
        return " ".join(rng.choice(words) for _ in range(n))

    def section(most, least):
        """These don't start with a slash or a bracket, as "either and / or" isn't a section."""
        return " ".join([rng.choice(words[:5]), label(most, least)]).strip()

    out, lines, stack, long_names = [], [], [], 14 if rng.random() < .05 else 4
    if rng.random() < .3:
        out.append(("count",))
        lines.append("autonumber")
    box = rng.sample(range(len(pool) + 1), 2) if rng.random() < .1 else ()  # some participants with a box round them, which isn't drawn
    for i, name in enumerate(pool):
        if i in box:
            lines.append("end" if i == max(box) else f"box {section(3, 0)}")
        if rng.random() < .5:
            kind, text = rng.choice(["participant", "participant", "actor"]), label(long_names, 1)
            named = rng.random() < .3
            out.append(("who", kind, name, name if named else text))
            lines.append(f"{kind} {name}" + ("" if named else f" as {text}"))
    if len(pool) in box:
        lines.append("end")
    for _ in range(rng.choice([1, 2, 3, 5, 8, 12, 20, 45])):
        what = rng.random()
        if what < .6:
            a, b = rng.choice(pool), rng.choice(pool)
            arrow = rng.choice(["->>", "->>", "-->>", "-->>", "->", "-->", "-x", "--x", "-)", "--)", "<<->>", "<<-->>"])
            text = label(7)
            out.append(("message", a, arrow, b, True, text))
            gap, sign = rng.choice(["", "", "", " "]), rng.choice(["", "", "", "+", "" if b[0] == "x" else "-"])  # -x is an arrow
            lines.append(f"{a}{gap}{arrow}{gap}{sign}{b}{rng.choice(['', '', ' '])}:{rng.choice([' ', ' ', ''])}{text}")
        elif what < .75:
            place, at = rng.choice(["over", "over", "left of", "right of"]), rng.sample(pool, min(len(pool), rng.choice([1, 2])))
            at = at if place == "over" else at[:1]
            text = label(6)
            out.append(("note", place, at, text))
            lines.append(f"{rng.choice(['Note', 'Note', 'note'])} {place} {rng.choice([',', ', ']).join(at)}: {text}")
        elif what < .85 and (len(stack) < 4 or rng.random() < .1):
            word = rng.choice(SECTIONS)
            text = section(5, 0) if word != "par" or plain or rng.random() < .7 else ""
            stack.append(word)
            out.append(("open", word, text))
            lines.append(f"{word} {text}".strip())
        elif what < .9 and stack and stack[-1] in MIDDLES.values():
            word = {v: k for k, v in MIDDLES.items()}[stack[-1]]
            text = section(4, 0) if rng.random() < .8 else ""
            out.append(("between", word, text))
            lines.append(f"{word} {text}".strip())
        elif what < .97 and stack:
            stack.pop()
            out.append(("end",))
            lines.append("end")
        elif what > .98:
            out.append(("hidden",))
            lines.append(f"{rng.choice(['activate', 'deactivate'])} {rng.choice(pool)}")
    if rng.random() < .7:
        out += [("end",)] * len(stack)
        lines += ["end"] * len(stack)
    text = "sequenceDiagram " + "".join(line + (rng.choice([" ", " ", " ", " ", ";", "; "]) if not plain else " ") for line in lines)
    if not plain and rng.random() < .1:
        text = text.replace(" ", rng.choice(["  ", "\u00a0", "<br/>"]), rng.randint(1, 3))
    if rng.random() < .1 and not plain:
        text = text[:rng.randint(16, len(text))]
    return text.strip(), out


REAL = [s.strip() for s in """
sequenceDiagram
participant B as Browser
participant W as Worker
participant D as D1
B->>W: GET /cart
W->>W: check cache
W->>D: SELECT * FROM cart
D-->>W: 3 rows
W-->>B: 200 OK
===
sequenceDiagram
autonumber
actor U as User
participant S as Site
participant A as Auth server
U->>S: Open /account
S-->>U: 302 to the login page
U->>A: Name and password
alt they match
A-->>U: Code
U->>S: Code
S->>+A: Code and secret
A-->>-S: Access token
S-->>U: 200 OK
else they don't
A-->>U: 401
end
===
sequenceDiagram
participant P as Producer
participant Q as Queue
participant C as Consumer
participant L as Dead letter queue
P-)Q: send(order 17)
loop up to three times
Q->>C: batch of 10
C--xQ: throws
end
Q-)L: order 17
Note over Q,L: Nothing gets lost
===
sequenceDiagram
Alice->>John: Hello John, how are you?
loop HealthCheck
John->>John: Fight against hypochondria
end
Note right of John: Rational thoughts prevail!
John-->>Alice: Great!
John->>Bob: How about you?
Bob-->>John: Jolly good!
===
sequenceDiagram
participant C as Client
participant E as Edge
participant K as KV
participant O as Origin
C->>E: GET /logo.png
critical read from the nearest place
E->>K: get("logo.png")
option it's too slow
E->>O: GET /logo.png
end
par
E-)K: put("logo.png")
and
E-->>C: 200 OK
end
opt the origin is down
rect rgb(240, 240, 240)
O--xE: 522
end
break tell somebody
E-->>C: 503
end
end
deactivate E
""".split("===")]

PROSE = ["This is an ordinary sentence with a few words in it.",
         "sequenceDiagram",
         "sequenceDiagram is the first word of a sequence diagram in Mermaid.",
         "A sequenceDiagram A->>B: hello isn't one if it's in the middle of a sentence.",
         "sequenceDiagrams A->>B: hello",
         "In Mermaid, loop, alt and end are keywords, and A->>B: hi is a message; so is B-->>A: hello.",
         "graph TD; A[Start] --> B{Is it?}; B -->|Yes| C[OK]",
         "flowchart LR A --> B --> C participant A as Alice note over A: x",
         "sequenceDiagram: see the documentation", "sequencediagram A->>B: hello", "x sequenceDiagram A->>B: hello"]


def longest():
    """As much as the font promises: ten participants and 51 messages, with words and without, and a last letter that has a lot to do."""
    ids, rng = "abcdefghij", random.Random(1)
    rows = [f"{a}->>{b}:" for a, b in (rng.sample(ids, 2) for _ in range(51))]
    return [" ".join(["sequenceDiagram", *x]) for x in (
        [*(f"participant {i} as Service {i}" for i in ids), *(f"{row} a few words" for row in rows)], rows, [*(f"participant {i}" for i in ids[:9]), "a->>j"])]


# 5. Compare


def check(text, failed, used, glyphs):
    """What's wrong with the drawing of this text, or None."""
    if failed:
        return "it takes too much work"
    if most_from_one(glyphs) > 128:
        return "a character became more than 128 glyphs, which is too many for Safari"
    if lost := from_blanks(text):
        return f"these come from a blank, so Safari won't give them a width: {lost[:4]}"
    statements = read(text)
    want = statements and arrange(statements)
    got = drawn(glyphs)
    if want:
        return compare(want, got)
    if got.boxes or got.arrows or got.notes or got.upright or any(key[1] != "typed" for key in got.letters):
        return "it should have been left alone"
    if [chars.get(g[0]) for g in glyphs if visible(g[0])] != [ch for ch in text if ch not in " \u00a0"] or sum(g[4] for g in glyphs) != sum(map(plain_width, text)):
        return "it isn't the text as it was typed"


def one_line(source):
    return re.sub(r"\s+", " ", source).strip()


def by_line(source):
    """What Mermaid understands: every statement has a line of its own."""
    source = re.sub(r"^---\n.*?\n---\n", "", source.strip() + "\n", flags=re.S)
    tidy = lambda t: " ".join(re.sub(r"<br ?/?>", " ", t or "").split())  # noqa
    keyword = r"(participant|actor|note|create|destroy|activate|deactivate|title|box|end|%s)\b\s*(?!\s*[-<])" % "|".join([*SECTIONS, *MIDDLES])
    arrow = "|".join(map(re.escape, ARROWS))
    out, stack = [], []
    for line in re.split(r"[\n;]", source):
        line = re.sub(r"^\s*sequenceDiagram\b", "", line).strip()
        if not line or line.startswith("%%"):
            continue
        if (m := re.match(rf"(.+?)\s*({arrow})\s*([+-]?)\s*([^:]+?)\s*(?::\s*(.*))?$", line)) and not re.match(keyword, line, re.I):
            out.append(("message", m[1], m[2], m[4], m[5] is not None, tidy(m[5])))
        elif m := re.match(r"(?:create\s+)?(participant|actor)\s+(.+?)(?:\s+as\s+(.*))?$", line, re.I):
            out.append(("who", m[1].lower(), m[2], tidy(m[3]) or m[2]))
        elif m := re.match(r"note\s+(over|left of|right of)\s+([^:]+?)\s*:\s*(.*)$", line, re.I):
            out.append(("note", m[1].lower(), [x.strip() for x in m[2].split(",")], tidy(m[3])))
        elif m := re.match(rf"({'|'.join([*SECTIONS, *MIDDLES, 'box'])})\b\s*(.*)$", line, re.I):
            word = m[1].lower()
            stack += [word] if word not in MIDDLES else []
            out += [("between" if word in MIDDLES else "open", word, tidy(m[2]))] if word != "box" else []
        elif line.lower() == "end":
            out += [("end",)] if not stack or stack.pop() != "box" else []
        elif line == "autonumber":
            out.append(("count",))
    return out


def same(a, b):
    """Two lists of statements, without the ones that don't show and what a rect says."""
    a, b = ([(kind, *(more[:1] if more[:1] == ["rect"] else more)) for kind, *more in x if kind != "hidden"] for x in (a, b))
    return a == b


def real_ones(path):
    """How many of these diagrams are drawn, and as they were meant? If not, why not?"""
    sources = json.loads(Path(path).read_text())
    known = {chr(code) for code in font.getBestCmap()} | set("\n\t\r")
    texts = [one_line(s) for s in sources]
    why, wrong, most = Counter(), [], 0
    for source, (text, failed, used, glyphs) in zip(sources, shape(texts)):
        if set(source) - known:
            why["has characters that aren't in the font"] += 1
            continue
        problem = check(text, failed, used, glyphs)
        most = max(most, used)
        statements, meant = read(text), by_line(source)
        spaced = any(" " in name for name in names(meant))
        if problem and not (statements and twins(statements)):
            wrong.append(f"{problem}: {text[:200]}")
        if not re.match(r"sequenceDiagram[ ;]", text):
            why["doesn't start with sequenceDiagram"] += 1
        elif not statements:
            why["names with spaces" if spaced else "not read as a diagram"] += 1
        elif not arrange(statements):
            many = len({*names(statements)})
            why[f"more than {PARTICIPANTS} participants" if many > PARTICIPANTS else "too deep, too wide or too long"] += 1
        elif not same(statements, meant):
            why["names with spaces" if spaced else "read differently"] += 1
        else:
            why["drawn as meant"] += 1
    for problem in wrong[:10]:
        print("WRONG", problem)
    print(f"{len(sources)} real diagrams: " + ", ".join(f"{k} {v} ({v / len(sources):.1%})" for k, v in why.most_common()))
    print(f"Compared with the ordinary program: {len(wrong)} wrong. The most work any of them takes is {most}% of the limit.")
    return len(wrong)


if __name__ == "__main__":
    if sys.argv[1:] and not sys.argv[1].isdigit():
        sys.exit(bool(real_ones(sys.argv[1])))
    many, rng = int(sys.argv[1]) if sys.argv[1:] else 4000, random.Random(int(sys.argv[2]) if sys.argv[2:] else 1)
    wrong, texts, tally = [], [], Counter()
    for i in range(many):
        text, meant = random_diagram(rng, i % 2 == 0)
        texts.append(text)
        if i % 2 == 0 and not same(read(text) or [], meant):
            wrong.append(f"the ordinary program itself reads it wrongly: {text[:200]}")
    typed = [one_line(source)[:n] for source in REAL for n in range(1, len(one_line(source)) + 1)]
    most, glyphs = 0, 0
    for i, (text, *found) in enumerate(shape([*texts, *map(one_line, REAL), *longest(), *PROSE, *typed])):
        statements = read(text)
        if statements and twins(statements):
            tally["with two names that look the same to the font"] += 1
            continue
        problem = check(text, *found)
        if problem:
            wrong.append(f"{problem}: {text[:300]}")
        if i < many:
            tally["drawn" if statements and arrange(statements) else "left alone"] += 1
        elif i < many + len(REAL) and not same(statements, by_line(REAL[i - many])):
            wrong.append(f"not read as Mermaid does: {text[:200]}")
        most, glyphs = max(most, found[1]), max(glyphs, most_from_one(found[2]))
    for problem in wrong[:12]:
        print("WRONG", problem)
    print(f"Mermaid Sequence: {many} random diagrams ({', '.join(f'{v} {k}' for k, v in tally.most_common())}), {len(REAL)} real and 3 long ones, {len(PROSE)} texts, "
          f"{len(typed)} keystrokes, at most {most}% of the work limit and {glyphs} glyphs for a character: {len(wrong)} wrong")
    sys.exit(bool(wrong))
