"""Mermaid, laid out by a font.

You write a flowchart in Mermaid. The font reads it, works out which rank every node belongs to, puts each
rank under the one it comes from, and draws the boxes, the arrows and the labels. There is no JavaScript and
no renderer.

It needs the whole diagram in one run of text, so a page must use white-space: nowrap, which turns the
line breaks of the source into spaces. Where that's not possible, in a textarea or an editor, every line
is a small left-to-right diagram of its own.

How it goes, one group of passes each:

 1. read      A state machine tags every character: node name, bracket, label, arrow, arrow label.
 2. names     Every node name is hashed, three ways, one character at a time.
 3. unify     The first unnamed node becomes node 0 and everyone after it compares hashes with it. The ones
              that match are node 0 too. Then the next one becomes node 1, and so on.
 4. ranks     For each node in turn: agree on the highest rank anyone gave it, then push rank + 1 along
              its outgoing arrows, except to nodes that were mentioned earlier. If there are arrows like
              that, see if the node they point to leads back to where they come from. If so it's a loop.
              If not the arrow counts after all, and the nodes after it move on.
 5. places    Count the nodes in each rank and give each one a place in it. Then, rank by rank, move the
              whole rank under the nodes its arrows come from.
 6. labels    Which mention of a node draws its box, and how wide the letters in it are together.
 7. sizes     The widest box says how far apart the columns are. Everyone hears how big the boxes they
              point to are.
 8. draw      Turn all of that into boxes, curves and movers that carry the pen to the right place.

Shapers limit how much work a line of text may cause, so each pass is written to try as few far-apart rules
as it can. compiler.py says what costs what, and tools/cost.py measures it.
"""

import colorsys
import math
import re
import string
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fontvm import *  # noqa
from sequence import Sequence

NODES = 24      # different nodes
RANKS = 12      # how deep
ACROSS = 7      # nodes side by side in one rank
SOURCES = 4     # in A & B & C --> D
SHIFT = 5       # how far a whole rank can move sideways, in half places
FAR = ACROSS - 1 + SHIFT  # so this is as far from the middle as a node can get, in half places
PLACES = 2 * FAR + 1
GROUPS, NESTED = 8, 4   # subgraphs, and how deep they can be inside each other
CLASSES = 8     # classDefs with a fill
EARLY = 10      # words in them that aren't names of nodes, or not yet

IDCHARS = string.ascii_letters + string.digits + "_"
MOD = 43                # names clash about once in 80,000 pairs
MULTIPLIERS = (5, 33, 27)

# Sizes, in thousandths of the font size
UNIT = 50               # label widths are counted in these
FINE = 20               # so many to one coarse step
COARSE = 48             # the longest label, in coarse steps, with all of its lines. What's beyond that isn't shown
WRAP, WRAP_DIAMOND, WRAP_ARROW = 14, 9, 8  # where a long label goes on in the next line. The last one is for those on arrows, left to right
LEADING = 1200          # from line to line
LINE = 78               # arrows
BORDER = 66             # boxes
TALL, PEAK = 1500, 2000  # half the height of a box, and of a diamond or a circle
MIDDLE = 355            # the middle of a line of text, above its baseline
HEAD, HEAD_HALF = 520, 210
KEY, KEY_ROW, KEY_INDENT = 1500, 1650, 1000  # the list of subgraphs: how far below the last box, and from line to line
SIDE, LOW = 1000, 500   # how far to one side an arrow going back runs, top-down and left to right
BESIDE = 250            # from there to a label next to it
SLOPE = 1350            # half the height of a diamond, that far to the side
SWEEPS = (2, 2, 3)      # three arrows that point back can turn out not to be loops. How often to go through the nodes for each

BOX_STEP, BOX_MIN = 400, 2800
COLUMN = [5200, 7200, 9600, 12400, 16400, 21000, 28000]  # the widest box, in classes
BOXES = (COLUMN[-1] - BOX_MIN) // BOX_STEP + 1
DIGIT = 12              # box sizes are passed around as two digits
GAP = 1600              # between boxes side by side, top-down
HOLE = 560              # half the height of the hole an arrow leaves for its label
ROW = [6250, 7500, 7500 + 2 * HOLE]  # from rank to rank, top-down: without labels, with labels, and with some at the start of arrows
BEND = 1500             # how tall the bend in an arrow is
LANE = 2500             # half of the distance between rows, left to right
LABEL = [0, 2600, 5000, 8200, 12000, 16400]  # labels on arrows, in classes, top-down

# Left to right, every rank is as wide as its widest box, and every gap has room for the longest label in it. All of
# this is a multiple of STEP, so where a rank starts can be a number with two digits.
STEP, ONES, HIGH = 400, 16, 40
WIDE = [5200, 6800, 8400, 9600, 10800, 12000, 13200, 14000, 15200, 16400, 21200, 28000]  # the widest box of a rank, in classes
SWING = 2000            # how long the bend is
ROOM = [0, 4000, 6000, 7600, 9600, 14400, 24000]  # labels on arrows, in classes
OVER = 640              # how far above its lane a label is
TAIL = [1200 + x for x in ROOM]  # room for those in front of the box an arrow goes to
LEAD = [0] + [800 + x for x in ROOM[1:]]  # and at the start of an arrow, in front of the bend
LABEL_GAP = 500         # between those side by side, top-down
HOLE_STEP = 400         # and its width, left to right, in steps of this
JOIN = 90               # how far the pieces of an arrow overlap

# Half see-through greys, so the same font works on a light and on a dark page, and nothing goes wrong
# where an engine paints the glyphs of a line in another order than they're written.
COLOURS = "#3b82f6 #f6821f #16a34a #8b5cf6 #ec4899 #0ea5b7 #ca9a04 #e5484d".split()
BLUE, ORANGE, GREEN, VIOLET, PINK, TEAL, YELLOW, RED = range(1, 9)  # and 0 is grey
PALETTES = {
    "grey": dict(fill="#8080881c", edge="#80808ad0"),
    "orange": dict(fill="#f6821f1f", edge="#f6821fe6"),
    "blue": dict(fill="#3b82f61f", edge="#3b82f6d9"),
    "violet": dict(fill="#8b5cf61f", edge="#8b5cf6d9"),
}
for palette in PALETTES.values():  # and one for each subgraph
    for i, colour in enumerate(COLOURS):
        palette |= {f"fill{i + 1}": colour + "26", f"edge{i + 1}": colour + "e0"}

REACH = 64000           # as far as one glyph can carry the pen
START, END = ["dir.td", "dir.lr"], "zz"  # around the diagram. Looking for something that isn't there is expensive, so these say when to stop


def sign(d):
    return f"m{-d}" if d < 0 else str(d)


def near(values):
    """The most likely ones first."""
    return sorted(values, key=lambda v: (abs(v), v))


NAMED = dict(blue=BLUE, lightblue=BLUE, skyblue=BLUE, navy=BLUE, orange=ORANGE, green=GREEN, lightgreen=GREEN, lime=GREEN, purple=VIOLET, violet=VIOLET, pink=PINK, lightpink=PINK,
             teal=TEAL, cyan=TEAL, lightcyan=TEAL, yellow=YELLOW, lightyellow=YELLOW, gold=YELLOW, red=RED, **dict.fromkeys("white black gray grey lightgray lightgrey none transparent".split(), 0))


def nearest(r, g, b):
    """Which of our colours is like this one? Only its hue counts, and only the first digit of each part, from 0 to 15."""
    low, high = min(r, g, b), max(r, g, b)
    if high == low:
        return 0
    if high - low <= 2:  # a pale one, or a very dark one, where one digit isn't enough to tell. So take what people mostly use
        if r == b > g:
            return VIOLET
        if g == b > r:
            return BLUE
        if r == g > b:
            return ORANGE if high - low == 1 else YELLOW
    hue = colorsys.rgb_to_hsv(r / 15, g / 15, b / 15)[0]
    ours = [colorsys.rgb_to_hsv(*(int(x[i:i + 2], 16) / 255 for i in (1, 3, 5)))[0] for x in COLOURS]
    return 1 + min(range(len(ours)), key=lambda i: min(abs(ours[i] - hue), 1 - abs(ours[i] - hue)))


# 1. Read


def transitions():
    """{(state, kind of character): [(kinds of the next characters, next state), ...]}"""
    table = {}
    kinds = "ID SP LB RB LP RP LC RC PI DA EQ DO GT LT SC AM CO QU SL TI AT OT K0 K1 K2 K3 K4 K5 K6".split()

    def go(state, special, default):
        special = dict(special)
        for k in ("K0", "K1", "K2", "K3", "K4", "K5", "K6"):  # a keyword is only one where a node could start
            special.setdefault(k, special.get("ID", default))
        for kind in kinds:
            to = special.get(kind, default)
            table[state, kind] = to if isinstance(to, list) else [((), to)]

    # A word on its own isn't a node, or every title and comment would be full of them. So i is a name that nothing
    # points to so far, I is one that belongs to an arrow. After it, and after spaces, comes n or N, and after an & in
    # a list a or A. In t a name has to follow. The pass called links turns the small ones into big ones where
    # there's a bracket or an arrow behind them, and the rest is no name.
    outside = dict(ID="i", DA="w1", EQ="w1", LT="w0", PI="p", CO="k1", K0="n0", K1="n1", K2="n2", K3="s0", K4="c4", K5="c5", K6="c6")
    go("o", outside, "o")
    go("n", {**outside, "SP": "n", "AM": "a"}, "o")
    go("N", {**outside, "SP": "N", "AM": "A"}, "o")
    go("a", {**outside, "SP": "a"}, "o")
    go("A", {**outside, "ID": "I", "SP": "t"}, "o")
    go("t", {**outside, "ID": "I", "SP": "t"}, "o")
    go("k1", {**outside, "CO": "k2"}, "o")
    go("k2", {**outside, "CO": "k"}, "o")
    go("k", {**outside, "ID": "cu", "SP": "N"}, "o")         # :::class
    dashed = lambda state: [(("ID",), state), ((), "w1")]  # noqa
    go("cu", {**outside, "ID": "cu", "SP": "N", "DA": dashed("cu"), "AM": "A"}, "o")
    # Colours. ns, nt: a node in a list after style or class. cd: the name of a class after classDef. cu, cv: the same after ::: or class.
    # sb, sa: the space in front of the fill and so on, and all of that.
    for n, name, after in (("4", "ns", "sb"), ("5", "cd", "sb"), ("6", "nt", "e6")):
        go(f"c{n}", {"ID": f"c{n}", "SP": f"d{n}"}, "o")
        go(f"d{n}", {"SP": f"d{n}", "ID": name}, "o")
        go(name, {"ID": name, "DA": [(("ID",), name), ((), "o")], "OT": f"d{n}", "SP": after}, "o")
    go("e6", dict(SP="e6", ID="cv"), "o")
    go("cv", {**outside, "ID": "cv", "SP": "n", "DA": dashed("cv")}, "o")
    go("sb", dict(SP="sb", SC="o"), "sa")
    go("sa", dict(SP="o", SC="o"), "sa")
    go("c", {**outside, "RB": "c", "RP": "c", "RC": "c", "QU": "c", "SL": "c", "SP": "N", "AM": "A"}, "o")
    for name, after, listed in (("i", "n", "a"), ("I", "N", "A")):
        go(name, dict(ID=name, LB="oR", GT="oR", LP=[(("RP",), "o"), ((), "oU")], LC="oD", EQ="w1", LT="w0", AM=listed, CO="k1", PI="p", SP=after, AT=[(("LC",), "g0"), ((), "o")],
                      DA=[(("DA",), "w1"), (("DO",), "w1"), (("ID",), name), ((), "o")]), "o")  # names can have dashes in them
    go("g0", dict(LC="g1"), "o")                               # @{ shape: rect, label: "Text" }. Only the label counts
    go("g1", dict(QU="qA", RC="c"), "g1")
    go("qA", dict(QU="g1", SP="qA", TI="qA"), "mA")
    go("mA", dict(QU="g1", TI=[(("QU",), "g1"), ((), "mA")]), "mA")
    go("w0", dict(DA="w1", EQ="w1"), "o")                      # <-->
    go("w1", dict(DA="w2", EQ="w2", DO="w2", GT="w3", ID="i"), "o")
    go("w2", dict(DA="w3", EQ="w3", DO="w2", GT="w3", PI="p", SP="x", QU="xq"), "f")  # --text-->
    go("w3", dict(DA="w3", EQ="w3", DO="w3", GT="w3", PI="p", ID="I", SP="t"), "o")
    for state in ("y", "yh"):                                  # the arrow after its text, and its head
        go(state, dict(DA="y", EQ="y", DO="y", GT="yh", PI="p", ID="I", SP="t"), "o")
    go("p", dict(QU="pq", SP="p", PI="t"), "e")
    go("pq", dict(QU="p", SP="pq", TI="pq"), "eq")             # in quotes, where a | is just text
    go("eq", dict(SP=[(("QU", "PI"), "pq"), ((), "eq")], QU=[(("PI",), "p"), (("SP", "PI"), "p"), ((), "eq")], TI=[(("QU",), "pq"), ((), "eq")]), "eq")
    go("e", dict(PI="t", QU=[(("PI",), "p"), (("SP", "PI"), "p"), ((), "e")], SP=[(("PI",), "p"), ((), "e")]), "e")
    dash_text = dict(DA=[(("DA",), "y"), ((), "f")], EQ=[(("EQ",), "y"), ((), "f")], DO=[(("DA",), "y"), ((), "f")])
    go("x", {**dash_text, "SP": "x", "QU": "xq"}, "f")        # text on an arrow is about to start
    ends = [*[(("SP", *arrow), "x") for arrow in (("DA", "DA"), ("EQ", "EQ"), ("DO", "DA"))], (("DA", "DA"), "x"), (("EQ", "EQ"), "x"), (("DO", "DA"), "x")]
    go("xq", dict(QU="x", SP="xq", TI="xq"), "fq")             # the same in quotes
    go("fq", dict(QU=[*ends, ((), "fq")], TI=[(("QU",), "xq"), ((), "fq")]), "fq")
    go("f", {**dash_text, "SP": [(("DA", "DA"), "x"), (("EQ", "EQ"), "x"), (("DO", "DA"), "x"), ((), "f")],
             "QU": [*ends, ((), "f")]}, "f")
    # o: a bracket has opened. l: in the label. q and m are the same after a quote, where brackets are just text.
    blank = lambda x, close: [((close,), f"l{x}"), ((), f"o{x}")]  # noqa: [ ] is a box with a space in it
    go("oR", dict(LB="oB", LP="oY", QU="qR", SL="oT", SP=blank("R", "RB"), RB="c"), "lR")
    go("oU", dict(LB="oS", LP="oC", QU="qU", SP=blank("U", "RP"), RP="c"), "lU")
    go("oD", dict(LC="oX", QU="qD", SP=blank("D", "RC"), RC="c"), "lD")
    closers = dict(R=("RB",), U=("RP",), D=("RC",), S=("RB", "RP"), C=("RP", "RP"), Y=("RP", "RB"),
                   X=("RC", "RC"), B=("RB", "RB"), T=("SL", "RB"))
    for shape, close in closers.items():
        inside, quoted = f"l{shape}", f"m{shape}"
        if shape in "SCYXBT":
            go(f"o{shape}", {"QU": f"q{shape}", close[0]: "c", "SP": blank(shape, close[0])}, inside)
        over = [((end,), "c") for end in (close[0], *(["RB"] if shape == "T" else []))]
        go(f"q{shape}", dict(QU=[*over, ((), quoted)], SP=[(("QU",), quoted), ((), f"q{shape}")], TI=f"q{shape}"), quoted)
        go(quoted, dict(QU=[*over, (("SP", close[0]), "c"), ((), quoted)], SP=[(("QU", close[0]), "c"), ((), quoted)], TI=[(("QU", close[0]), "c"), ((), quoted)]), quoted)
        first = [((close[1],), "c"), ((), inside)] if len(close) == 2 else [((), "c")]
        before = [((close[0], *close[1:]), "c"), ((), inside)]
        go(inside, {"RB": "c", close[0]: first, "QU": before, "SP": before} if shape == "T" else {close[0]: first, "QU": before, "SP": before}, inside)
    # The rest of a keyword, and the words after it that belong to it, such as the two after classDef.
    go("n0", dict(ID="n0"), "o")
    go("n1", dict(ID="n1", SP="z1"), "o")
    go("n2", dict(ID="n2", SP="z2"), "o")
    go("z2", dict(SP="z2", QU="zq"), "v2")
    go("v2", dict(SP="z1", LB="zb", QU="zq"), "v2")
    go("z1", dict(SP="z1", QU="zq"), "v1")
    go("v1", dict(SP=[(("LB",), "v1"), (("QU",), "v1"), ((), "o")], LB="zb", QU="zq", SC="o"), "v1")
    go("zq", dict(QU="v1"), "zq")
    go("zb", dict(RB="v1"), "zb")
    # A subgraph and its title. t: shows. s: doesn't. Without brackets or quotes it's all the words up to the first one that
    # turns out to be a node, but in a line of text nobody can see where that is yet. So vi and vw are like i and n.
    go("s0", dict(ID="s0", SP="s1"), "o")
    go("s1", dict(SP="s1", QU="s3", LB="s2", SC="o"), "ti")
    go("ti", dict(SP=[(("LB",), "s4"), ((), "tw")], LB="s2", SC="o"), "ti")
    go("s2", dict(SP="s2", QU="s5", RB="s9"), "tt")
    go("s3", dict(QU="s9"), "tr")
    go("s4", dict(LB="s2"), "o")
    go("s5", dict(QU="s9"), "tu")
    go("s9", {**outside, "RB": "s9", "QU": "s9"}, "o")
    go("tt", dict(RB="s9"), "tt")
    go("tr", dict(QU="s9"), "tr")
    go("tu", dict(QU=[(("RB",), "s9"), (("SP", "RB"), "s9"), ((), "tu")]), "tu")
    signs = dict(LP="ti", RP="ti", SL="ti", CO="ti", DO="ti")
    go("tw", {**outside, **signs, "ID": "vi", "SP": "tw", "AM": "ti", "DA": [(("SP",), "ti"), ((), "w1")]}, "o")
    go("vw", {**outside, **signs, "ID": "vi", "SP": "vw", "AM": "va", "DA": [(("SP",), "ti"), ((), "w1")]}, "o")
    go("va", {**outside, "ID": "vi", "SP": "va"}, "o")         # Research & Development, or a list of nodes
    go("vi", {**{kind: table["i", kind] for kind in kinds}, "ID": "vi", "SP": "vw", "CO": [(("CO",), "k1"), ((), "ti")], "SL": "ti", "DO": "ti", "OT": "ti",
              "DA": [(("DA",), "w1"), (("DO",), "w1"), (("ID",), "vi"), ((), "o")]}, "o")
    return kinds, table


SHAPES = "RUDSCYXBT"
TALLER = dict(zip("RUSYXBDT", "12345678"))  # the same with more lines in them, so taller, or for a diamond wider
SHORTER = {tall: x for x, tall in TALLER.items()}
ALL_SHAPES = [*SHAPES, *SHORTER]
OPEN, INSIDE = [*[f"o{x}" for x in SHAPES], "g0"], [*[f"{kind}{x}" for kind in "lm" for x in SHAPES], "mA"]
STATES = "o i I n N a A t w0 w1 w2 w3 y yh".split() + OPEN + INSIDE + [f"q{x}" for x in SHAPES] + "g1 qA c p pq e eq x xq f fq k k1 k2 n0 n1 n2 z2 v2 z1 v1 zq zb s0 s1 s2 s3 s4 s5 s9 ti tw tt tr tu vi vw va c4 c5 c6 d4 d5 d6 ns nt e6 cd cu cv sb sa".split()
ON_ARROWS = ["e", "eq", "f", "fq"]
TITLE = ["ti", "tt", "tr", "tu", "vi", "va", "vt"]
BREAKS = ["<br/>", "<br />", "<br>", "</br>", "<BR/>", "<BR>", "\\n"]
TAGS = [f"<{slash}{x}>" for x in ("b", "i", "u", "em", "strong", "code", "small", "sub", "sup") for slash in ("", "/")] + ["**"]
CODES = {"&amp;": "&", "&lt;": "<", "&gt;": ">", "&quot;": '"', "&nbsp;": " ", "#amp;": "&", "#lt;": "<", "#gt;": ">", "#quot;": '"', "&apos;": "'",
         **{f"&{name};": ch for name, ch in dict(rarr="→", larr="←", uarr="↑", darr="↓", ndash="–", mdash="—", middot="·", bull="•", hellip="…", times="×", ge="≥", le="≤", ne="≠").items()},
         **{f"{start}{ord(ch)};": ch for start in ("#", "&#") for ch in "#()[]{}|\"'"}}
KEYWORDS = dict(subgraph=3, classDef=5, style=4, linkStyle=2, click=2, direction=1, end=0)
KEYWORDS["class"] = 6


# 2. Names


def hash_tables():
    """A scrambled number for every character, different in each of the three hashes."""
    tables = []
    for seed in (735, 653, 357):
        scrambled, x = [], seed
        for _ in IDCHARS:
            x = (x * 137 + 89) % 1009
            scrambled.append(x % MOD)
        tables.append(dict(zip(IDCHARS, scrambled)))
    return tables


def step(which, v, x):
    return (v * MULTIPLIERS[which] + x + 1) % MOD


def name_hash(name):
    out = []
    for which, table in enumerate(hash_tables()):
        v = table[name[0]]
        for ch in name[1:]:
            v = step(which, v, table[ch])
        out.append(v)
    return tuple(out)


# 8. Shapes. Every box is drawn round its own middle.


def box_width(shape, width):
    """How wide the box round a label has to be."""
    extra = dict(R=2200, B=2600, U=2200, Y=2200, S=2700, X=3000, T=2200)
    if shape == "D":
        return width * 1.25 + 2500
    if shape == TALLER["D"]:
        return width * 1.9 + 2200
    if shape == "C":  # a circle, as tall as a diamond, or a pill if the label is longer
        return 2 * PEAK if width + 1500 <= 2 * PEAK else width + 2700
    return width + extra[SHORTER.get(shape, shape)] + (500 if shape in (TALLER["S"], TALLER["X"]) else 0)


def label_room(width, ranks):
    """How far apart the columns have to be for a label on an arrow that goes down so many ranks. If it passes some,
    its lane can be halfway between two columns. If it goes back up, its label is to the right of it."""
    if ranks < 0:
        return SIDE + BESIDE + width + 250
    return width * (2 if ranks > 1 else 1) + LABEL_GAP


def box_index(shape, width):
    return min(BOXES - 1, max(0, math.ceil((box_width(shape, width) - BOX_MIN) / BOX_STEP)))


CIRCLE = box_index("C", 0)


def box_layers(shape, index):
    w = (BOX_MIN + index * BOX_STEP) / 2
    h, b = PEAK if shape in SHORTER else TALL, BORDER
    shape = SHORTER.get(shape, shape)
    if shape == "D":
        slope = math.hypot(w, PEAK) / w * b
        side = math.hypot(w, PEAK) / PEAK * b
        outer, inner = [(-w, 0), (0, PEAK), (w, 0), (0, -PEAK)], [(-w + side, 0), (0, PEAK - slope), (w - side, 0), (0, -PEAK + slope)]
        return [(poly(*inner), "fill"), (union(poly(*outer), poly(*inner, hole=True)), "edge")]
    if shape == "X":
        k = 700
        outer = [(-w, 0), (-w + k, h), (w - k, h), (w, 0), (w - k, -h), (-w + k, -h)]
        inner = [(-w + b * 1.1, 0), (-w + k + b * .5, h - b), (w - k - b * .5, h - b), (w - b * 1.1, 0),
                 (w - k - b * .5, -h + b), (-w + k + b * .5, -h + b)]
        return [(poly(*inner), "fill"), (union(poly(*outer), poly(*inner, hole=True)), "edge")]
    if shape == "T":  # it leans, and is as wide as the others halfway up
        lean, up = 300, b * math.hypot(2 * h, 600) / (2 * h)
        outer = [(-w - lean, -h), (-w + lean, h), (w + lean, h), (w - lean, -h)]
        slant = lambda y: y / h * lean  # noqa
        inner = [(-w + slant(-h + b) + up, -h + b), (-w + slant(h - b) + up, h - b), (w + slant(h - b) - up, h - b), (w + slant(-h + b) - up, -h + b)]
        return [(poly(*inner), "fill"), (union(poly(*outer), poly(*inner, hole=True)), "edge")]
    if shape == "Y":
        lid = 330

        def can(inset, hole=False):
            x, top, low, r = w - inset, h - lid, -h + lid, lid - inset
            path = [("m", (-x, low)), ("l", (-x, top)),
                    ("c", (-x, top + r * K), (-x * (1 - K), top + r), (0, top + r)),
                    ("c", (x * (1 - K), top + r), (x, top + r * K), (x, top)), ("l", (x, low)),
                    ("c", (x, low - r * K), (x * (1 - K), low - r), (0, low - r)),
                    ("c", (-x * (1 - K), low - r), (-x, low - r * K), (-x, low))]
            return lambda pen: run(pen, backwards(path) if hole else path)

        top, x, r = h - lid, w - b, lid
        rim = bezier((-x, top), (-x, top - r * K), (-w * (1 - K), top - r), (0, top - r), 10)
        rim += bezier((0, top - r), (w * (1 - K), top - r), (x, top - r * K), (x, top), 10)[1:]
        return [(can(b), "fill"), (union(can(0), can(b, True), stroke(rim, b)), "edge")]
    r = dict(R=250, B=60, U=750, S=h, C=PEAK)[shape]
    if shape == "C":
        w = h = r
    parts = [ring(-w, -h, w, h, r, b)]
    if shape == "B":
        parts += [rect(-w + 380, -h + b, -w + 380 + b, h - b), rect(w - 380 - b, -h + b, w - 380, h - b)]
    return [(rect(-w + b, -h + b, w - b, h - b, r - b), "fill"), (union(*parts), "edge")]


THICK = dict(s=LINE, d=LINE, t=LINE * 2.2, n=LINE)
DASH = dict(d=(330, 230))


def ink(points, kind):
    return stroke(points, THICK[kind], DASH.get(kind))


def swing(points, kind):
    """A Bézier curve, through four points."""
    return ink(bezier(*points, 26), kind) if kind in DASH else curve(*points, THICK[kind])


def head(x, y, dx, dy, kind):
    """An arrow head with its tip at (x, y), pointing along (dx, dy)."""
    if kind == "n":
        return lambda pen: None
    big = 1.25 if kind == "t" else 1
    back, half = HEAD * big, HEAD_HALF * big
    return poly((x, y), (x - dx * back - dy * half, y - dy * back + dx * half),
                (x - dx * back + dy * half, y - dy * back - dx * half))


def every_letter():
    """All that Geist has for Latin text, with accents and signs. A character that isn't in the font, or that belongs to another
    script, is drawn in a run of its own, and that cuts the diagram in two."""
    from fontTools import unicodedata
    known = map(chr, TTFont(BASE / "Geist-Regular.ttf").getBestCmap())
    return "".join(ch for ch in known if ch in "  " or unicodedata.script(ch) in ("Latn", "Zyyy") and unicodedata.category(ch)[0] not in "CZM")


class Mermaid:
    def __init__(self, family="Mermaid Sans"):
        self.vm = VM(family, base="sans", chars=every_letter(), about="Mermaid flowcharts and sequence diagrams, laid out by the font.", units=500, palettes=PALETTES)
        self.splits = []

    # Helpers

    def copy(self, glyph, scale, dx):
        """A letter that refers to another one, which takes less room than drawing it again."""
        return lambda pen: pen.addComponent(glyph, (scale, 0, 0, scale, round(dx), 0))

    def regs(self, names):
        for name in names:
            self.vm.glyph(name, mark=True)

    def highest(self, name, registers, both=True):
        """registers: lists of glyphs, one for each value from 0 up. Each copy gets the highest value in the text,
        or without both, the highest up to there."""
        size = len(registers[0])
        at = lambda v: [r[v] for r in registers]  # noqa
        upto = lambda v: [g for x in range(v + 1) for g in at(x)]  # noqa
        see = [*(g for r in registers for g in r), *START, END]
        raised = lambda y: (" ".join(r[x] for r in registers for x in range(y)), " ".join(r[y] for r in registers for x in range(y)))  # noqa
        rules = [f"ignore sub {c([*upto(x), *START])} {c(at(x))}';" for x in range(size)]
        rules += ["sub {} [{}]' by [{}];".format(c(at(y)), *raised(y)) for y in range(1, size)]
        self.vm.lookup(name, rules, see=see, far=True)
        if both:
            rules = [f"rsub {c(at(x))}' {c([*upto(x), END])} by {c(at(x))};" for x in range(size)]
            rules += ["rsub [{}]' {} by [{}];".format(raised(y)[0], c(at(y)), raised(y)[1]) for y in range(1, size)]
            self.vm.lookup(f"{name}_b", rules, see=see)

    def spread(self, name, unset, values, both=True):
        """Every copy that isn't set takes the value of the nearest one before it that is, then of the nearest one
        after it. unset: a glyph. values: glyphs, the most likely first."""
        see = [unset, *values, *START, END]
        self.vm.lookup(name, [f"ignore sub {c([unset, *START])} {unset}';", *[f"sub {v} {unset}' by {v};" for v in values]], see=see, far=True)
        if both:
            self.vm.lookup(f"{name}_b", [f"rsub {unset}' {c([unset, END])} by {unset};", *[f"rsub {unset}' {v} by {v};" for v in values]], see=see)

    def carry(self, name, dx, dy):
        """A mover, of any length. One glyph can't move the pen very far, so a long one becomes several."""
        goes = math.ceil(max(abs(dx), abs(dy)) / REACH)
        if goes <= 1:
            return self.vm.mover(name, dx, dy)
        self.vm.glyph(name, mark=True)
        part = self.vm.mover(f"{name}.part", 2 * round(dx / goes / 2), 2 * round(dy / goes / 2))
        self.splits.append(f"sub {name} by {' '.join([part] * goes)};")
        return name

    def piece(self, name, draw, dx, dy):
        """Something drawn at the pen, which then moves on."""
        if max(abs(dx), abs(dy)) > REACH:  # too long to draw, but whatever comes next still has to be in the right place
            return self.carry(name, dx, dy)
        self.vm.glyph(name, draw)
        self.vm.anchors[name] = (round(dx), round(dy))
        return name

    def straight(self, name, first, rest, times, kind, hole=None):
        """A straight line that overlaps what comes before and after it a little: one piece, first long, and then so
        many of another, rest long. Both are (dx, dy). hole: from where to where there's nothing in the first one."""
        parts = []
        for i, (dx, dy) in enumerate((first, rest)):
            length, ux, uy = abs(dx or dy), (dx > 0) - (dx < 0), (dy > 0) - (dy < 0)
            part = f"{name}.part{i}"
            parts.append(part)
            if part in self.vm.hmtx.metrics:
                continue
            lines = [(-JOIN, hole[0]), (hole[1], length + JOIN)] if hole and i == 0 else [(-JOIN, length + JOIN)]
            self.piece(part, union(*[ink([(a * ux, a * uy), (b * ux, b * uy)], kind) for a, b in lines if b - a > JOIN]), dx, dy)
        if not times:
            return parts[0]
        whole = f"{name}.{times}"
        self.vm.glyph(whole, mark=True)
        self.splits.append(f"sub {whole} by {' '.join([parts[0], *[parts[1]] * times])};")
        return whole

    def back(self, dx):
        """Movers to the left are shared, as many go equally far."""
        name = f"back.{round(dx)}"
        return name if name in self.vm.hmtx.metrics else self.carry(name, -dx, 0)

    # The program

    def build(self, sequence=True):
        if sequence:  # first, so that nothing in here ever sees the text of a sequence diagram
            Sequence().program(self.vm)
        others = set(self.vm.anchors)
        self.header()
        self.read()
        self.names()
        self.unify()
        self.lists()
        self.ranks()
        self.loops()
        self.order()
        self.places()
        self.spans()
        self.boxes()
        self.measure()
        self.columns_()
        self.normalise()
        self.sizes()
        self.lanes()
        self.spots_for_labels()
        self.widths()
        self.draw_nodes()
        self.draw_labels()
        fronts = set(self.vm.anchors) - others
        self.draw_arrows()
        self.room()
        # A box is never next to a letter, nor an arrow to any of those
        boxes = {x for x in fronts if x.startswith("box.")}
        letters = {x for x in fronts if x.startswith(("L.", "L_.", "E.", "E_.", "rw.", "at.", "sw.", "kt.", "kr.", "newline"))}
        labels = {x for x in fronts if x.startswith(("hw.", "hl.", "cx.", "up2", "up3"))}
        self.vm.chains = [fronts - boxes, fronts - letters, set(self.vm.anchors) - others - boxes - letters - labels, *([others] if others else [])]
        self.vm.lookup("splits", self.splits)
        self.vm.quiet_spaces()
        return self.vm

    def header(self):
        """The header sets the direction and disappears. It has to say which one, or every sentence that starts with
        "graph" would be a diagram."""
        vm, g = self.vm, self.vm.g
        self.typed = vm.letters
        typed = c(self.typed)
        self.hid = hid = vm.glyph("hid")  # a character that has been read and leaves nothing behind
        vm.anchors[hid] = (0, 0)
        vm.lookup("hide", f"sub {typed} by {hid};", run=False)
        self.dirs = vm.reg("dir", ["td", "lr"])
        for d in self.dirs.states:
            vm.lookup(f"say_{d}", f"sub {typed} by dir.{d};", run=False)
        rules = [f"ignore sub {c(x for x in self.typed if x not in vm.blanks)} [{g('f')} {g('g')}]';"]
        for word in ("flowchart", "graph"):
            hidden = " ".join(f"{x}' lookup hide" for x in vm.gs(word))
            first, *rest = vm.gs(word)
            for code, d in (("TD", "td"), ("TB", "td"), ("BT", "td"), ("LR", "lr"), ("RL", "lr")):
                a, b = vm.gs(code)
                rules.append(f"ignore sub {first}' {' '.join(rest)} space {a} {b} {c(vm.gs(IDCHARS))};")
                rules.append(f"sub {hidden} space' lookup hide {a}' lookup say_{d} {b}' lookup hide;")
        vm.lookup("header", rules)

    def read(self):
        """A register q after each character: first the kind of character it is, then the state it leaves us in.
        It becomes qa once it's clear that this is a diagram."""
        vm, g = self.vm, self.vm.g
        kinds, table = transitions()
        self.q = q = vm.reg("q", [*STATES, *kinds])
        # j: in a name that shows. g: in one that has a label, so doesn't. In subgraphs, lo: a word on its own, which might be a
        # node. um: a space after that. uv: it isn't one. tx: the name of the subgraph itself. vt: a space in a title.
        self.qa = qa = vm.reg("qa", [*STATES, "j", "g", "lo", "um", "uv", "tx", "vt"])
        which = dict(ID=vm.gs(IDCHARS), SP=["space", self.hid], LB="[", RB="]", LP="(", RP=")", LC="{", RC="}", PI="|",
                     DA="-", EQ="=", DO=".", GT=">", LT="<", SC=";", AM="&", CO=":", QU='"', SL=[g("/"), g("\\")], TI="`", AT="@")
        which = {k: v if isinstance(v, list) else [g(v)] for k, v in which.items()}
        # Pieces of HTML become one glyph. If this turns out not to be a diagram they're taken apart again.
        self.breaks, self.tags = [f"br{i}" for i in range(len(BREAKS))], [f"tag{i}" for i in range(len(TAGS))]
        self.codes = {f"code{i}": g(ch) for i, ch in enumerate(CODES.values())}
        whole = dict(zip([*self.breaks, *self.tags, *self.codes], [*BREAKS, *TAGS, *CODES]))
        for x in whole:
            vm.glyph(x)
        self.typed = [*self.typed, *whole]
        which["SP"] += [*self.breaks, *(x for x, ch in self.codes.items() if ch == g(" "))]
        which["AM"] += [x for x, ch in self.codes.items() if ch == g("&")]
        known = {x for v in which.values() for x in v}
        which["OT"] = [x for x in self.typed if x not in known]
        vm.lookup("html", [f"sub {' '.join(vm.gs(text))} by {x};" for x, text in sorted(whole.items(), key=lambda t: -len(t[1]))])
        vm.lookup("tape", [f"sub {x} by {x} q.{k};" for k, xs in which.items() for x in xs])
        rules = [f"sub [q.DA q.EQ q.DO] {c(vm.gs('-=.'))} [q.DA q.EQ q.DO] {c(vm.gs('xo'))} q.ID' [space {g('|')}] by q.GT;"]  # --x and --o are arrows too
        for word, n in KEYWORDS.items():
            first, *rest = vm.gs(word)
            rest = " ".join(f"{x} q.ID" for x in rest)
            marked = f"{first} q.ID' {rest}"
            rules += [f"ignore sub {c(f'q.{k}' for k in kinds if k not in ('SP', 'SC'))} {marked};",
                      f"sub {marked} [space {g(';')}] by q.K{n};"]
            if n == 0:
                rules += [f"ignore sub {marked} {c(self.typed)};", f"sub {marked} by q.K{n};"]
        vm.lookup("keywords", rules, see=q.set, letters=True)
        anything = c([*self.typed, self.hid])
        rules = [f"sub {c(self.dirs.set)} {anything} q.SP' by q.o;"]
        order = {s: i for i, s in enumerate("o i mR lR lU lD I n N t c oR e f w1 w2 w3".split())}
        for (state, kind), options in sorted(table.items(), key=lambda x: order.get(x[0][0], 99)):
            for ahead, to in options:
                look = " ".join(f"{anything} q.{a}" for a in ahead)
                rules.append(f"sub q.{state} {anything} q.{kind}' {look} by q.{to};")
        rules += [f"sub q.{kind}' by q.{to};" for kind in kinds for ahead, to in table["o", kind] if not ahead]
        vm.lookup("read", rules, see=[*q.set, *self.dirs.set], letters=True)
        # Without a header it's still one if it starts with a node and then an arrow, but not if there's a second word in
        # between. qb: could be. qb.s: a space before the first word.
        asleep, awake, maybe = ([f"{x}.{s}" for s in STATES] for x in ("q", "qa", "qb"))
        self.regs([*maybe, "qb.s", "qb.pre"])  # qb.pre: --- or %% at the very start
        a, b, u = " ".join(asleep), " ".join(awake), " ".join(maybe)
        first, dashes = f"{vm.g('%')} q.o' {vm.g('%')}", f"{vm.g('-')} q.w1' {vm.g('-')} {c(q.set)} {vm.g('-')}"
        seq, *rest = vm.gs("sequenceDiagram")  # one that couldn't be drawn isn't a flowchart either
        no_flowchart = f"ignore sub {seq} q.i' {' '.join(f'{x} q.i' for x in rest)};"
        vm.lookup("maybe", [f"sub [{' '.join(self.dirs.set)} {b}] {anything} [{a}]' by [{b}];", f"sub qb.pre {anything} [{a}]' by qb.pre;", f"sub qb.s {first} by qb.pre;", f"sub qb.s {dashes} by qb.pre;", f"sub [qb.w2 qb.w3 qb.y] {g('>')} [q.w3 q.yh]' by [qa.w3 qa.yh];",
                            f"ignore sub [qb.o qb.n qb.c qb.N] {anything} q.i';", f"sub qb.s {anything} q.o' by qb.s;", f"sub [{u} qb.s] {anything} [{a}]' by [{u}];",
                            f"ignore sub [{a} {b}] {anything} [q.i q.o q.w1]';", f"sub {first} by qb.pre;", f"sub {dashes} by qb.pre;", no_flowchart, "sub [q.i q.o]' by [qb.i qb.s];"],
                  see=[*asleep, *awake, *maybe, "qb.s", "qb.pre", *self.dirs.set], letters=True)
        see = [*asleep, *awake, *maybe, "qb.s", "qb.pre", *self.dirs.set]
        vm.lookup("wake", f"sub [{' '.join(self.dirs.set)} {b}] [{a} {u} qb.s qb.pre]' by [{b} {b} qa.o qa.o];", see=see)
        vm.lookup("wake_back", f"rsub [{u} qb.s qb.pre]' [{b}] by [{b} qa.o qa.o];", see=[x for x in see if x not in self.dirs.set])
        for x, text in whole.items():
            vm.lookup(f"undo_{x}", f"sub {x} by {' '.join(vm.gs(text))};", run=False)
        vm.lookup("undo", [f"sub {x}' lookup undo_{x} [{a} {u} qb.s qb.pre];" for x in whole], see=[*asleep, *maybe, "qb.s", "qb.pre"], letters=True)
        self.regs(["av1", "av2", END])  # at the very end of the text, for the room the whole diagram takes
        vm.lookup("mk_end", [f"sub {x} by {x} av1 av2 {END};" for x in awake], run=False)
        vm.lookup("end", [f"ignore sub {c(awake)}' {c(awake)};", f"sub {c(awake)}' lookup mk_end;"], see=awake)
        self.ed = ed = vm.reg("ed", "sdtnSDT")  # an arrow: solid, dotted, thick, no head. Big: with a head at both ends
        for kind in ed.states:
            vm.lookup(f"mk_ed_{kind}", [f"sub qa.{w} by qa.{w} ed.{kind};" for w in ("w2", "w3")], run=False)
        gt, dash, dot, equal = vm.gs(">-.=")
        q, arrow, any_typed = c(qa.set), c([gt, dash, dot, equal]), c(self.typed)
        rules, body, first = [f"ignore sub qa.w3' {arrow} qa.w3;"], c([dash, dot, equal]), f"{g('<')} qa.w0"
        rules += [f"sub {first} {dash} qa.w1 {dot} qa.w2 {dash} {q} {gt} qa.w3' lookup mk_ed_D;", f"sub {dot} {q} {dash} {q} {gt} qa.w3' lookup mk_ed_d;"]
        for longer in ("", f"{body} qa.w3"):
            rules += [f"sub {first} {x} qa.w1 {x} qa.w2 {longer} {gt} qa.w3' lookup mk_ed_{kind};" for x, kind in ((equal, "T"), (dash, "S"))]
        rules += [f"sub {equal} {q} {gt} qa.w3' lookup mk_ed_t;", f"sub {gt} qa.w3' lookup mk_ed_s;", "sub qa.w3' lookup mk_ed_n;"]
        for last, kind in ((dot, "d"), (equal, "t"), (dash, "s")):  # and with text
            text = f"{any_typed} {c(qa[x] for x in ('x', 'xq', 'f'))}"
            rules += [f"sub {first} {body} qa.w1 {last} qa.w2' lookup mk_ed_{kind.upper()} {text};", f"sub {last} qa.w2' lookup mk_ed_{kind} {text};"]
        vm.lookup("arrows", rules, see=qa.set, letters=True)
        dashes = [" ".join(["qa.y"] * i) for i in (1, 2, 3, 4)]
        vm.lookup("no_head", [*[f"ignore sub {c(ed.set)}' {x} qa.yh;" for x in dashes], f"sub {c(ed.set)}' qa.y by ed.n;"], see=[*ed.set, "qa.y", "qa.yh"])  # A -- text --- B
        # Which words are names? From the right, as that's where the arrow or the bracket is.
        opened, i, n = c(qa[x] for x in OPEN), "[qa.i qa.vi]", "[qa.n qa.vw]"
        vm.lookup("links", [f"rsub {i}' qa.I by qa.I;", f"rsub {i}' [qa.N qa.A {opened[1:]} by qa.I;", f"rsub {i}' qa.w1 [qa.w2 qa.w3 qa.x qa.xq] by qa.I;", f"rsub {i}' qa.w0 qa.w1 by qa.I;", f"rsub {i}' qa.k1 qa.k2 by qa.I;",
                            f"rsub {n}' [qa.N qa.A] by qa.N;", f"rsub {n}' qa.w1 [qa.w2 qa.w3 qa.x qa.xq] by qa.N;", f"rsub {n}' qa.w0 qa.w1 by qa.N;",
                            "rsub [qa.a qa.va]' [qa.I qa.A] by qa.A;", "rsub qa.w2' qa.f by qa.x;"], see=qa.set)
        self.regs(["amp"])
        vm.lookup("mk_amp", "sub qa.A by qa.A amp;", run=False)
        vm.lookup("amps", f"sub {c(which['AM'])} qa.A' lookup mk_amp;", see=["qa.A"], letters=True)
        self.nest()
        vm.lookup("linked", "sub [qa.i qa.I] by [qa.o qa.i];")
        # Everything after this has to walk past what's between the registers it looks at, so clear away what's been read
        jk = vm.glyph("jk", mark=True)
        self.fills()
        needed = {"ns", "nt", "cd", "cu", "cv", "i", "p", "x", "j", "g", "lo", "um", "tx", "tw", "vw", *TITLE, *ON_ARROWS, *INSIDE}
        done = [qa[x] for x in qa.states if x not in needed]
        vm.lookup("to_junk", f"sub {c(done)} by {jk};", run=False)
        vm.lookup("junk", f"sub {c([*self.typed, self.hid])}' lookup hide {c(done)}' lookup to_junk;", see=qa.set, letters=True)
        vm.lookup("sweep", [f"sub {x} {jk} by {x};" for x in (self.hid, *self.dirs.set)])
        for i in (1, 2):
            vm.lookup(f"sweep{i}", [f"sub {' '.join([self.hid] * n)} by {self.hid};" for n in (9, 6, 5, 4, 3, 2)])

    def fills(self):
        """fv.3: here's a fill that looks like colour 3. fc.3 is the same, but in front of everything a style or a classDef says. fc.u: it doesn't say any."""
        vm = self.vm
        C = range(len(COLOURS) + 1)
        self.fc, self.fv = vm.reg("fc", C), vm.reg("fv", C)
        vm.lookup("mk_fc", "sub qa.sb by qa.sb fc.u;", run=False)
        vm.lookup("fill_ahead", "sub qa.sb' lookup mk_fc qa.sa;", see=["qa.sb", "qa.sa"])
        digits = [c({vm.g(f"{v:x}"), vm.g(f"{v:X}")}) for v in range(16)]
        any_digit = c(x for d in digits for x in d.strip("[]").split())
        spelled = lambda word: " ".join(f"{x} qa.sa" for x in vm.gs(word))  # noqa
        # Number the digits, find out whether there are three or six, and look at the first one for each part
        at, parts = [f"fv.at{i}" for i in range(1, 7)], [f"fv.{x}" for x in "RGB"]
        value = {(x, v): f"{x}{v}" for x in parts for v in range(16)}
        table = {}  # {what the last part makes of it: [the first two]}
        for r in range(16):
            for g in range(16):
                table.setdefault(tuple(nearest(r, g, b) for b in range(16)), []).append((r, g))
        rows = [f"fv.r{i}" for i in range(len(table))]
        self.regs([*at, *parts, *value.values(), *rows])
        vm.lookup("fill_named", [f"sub {spelled('ill:')} {spelled(name)[:-6]} qa.sa' by fv.{x};" for name, x in sorted(NAMED.items(), key=lambda t: -len(t[0]))], see=["qa.sa"], letters=True)
        vm.lookup("fill_digits", [f"sub {spelled('ill:#')} {any_digit} qa.sa' by {at[0]};", *[f"sub {x} {any_digit} qa.sa' by {y};" for x, y in zip(at, at[1:])]], see=["qa.sa", *at], letters=True)
        for name, some in (("short", at[:3]), ("long", at[::2])):
            for x, y in zip(some, parts):
                vm.lookup(f"fill_{name}_{y[-1]}", f"sub {x} by {y};", run=False)
        call = lambda name, x, y: f"{x}' lookup fill_{name}_{y}"  # noqa
        vm.lookup("fill_long", [f"sub {call('long', at[0], 'R')} {at[1]}' {call('long', at[2], 'G')} {at[3]}' {call('long', at[4], 'B')} {at[5]}';", f"ignore sub {at[0]}' {at[1]} {at[2]} {at[3]};",
                                f"sub {call('short', at[0], 'R')} {call('short', at[1], 'G')} {call('short', at[2], 'B')};"], see=at)
        vm.lookup("fill_values", [f"sub {digits[v]} {x}' by {value[x, v]};" for x in parts for v in range(16)], see=parts, letters=True)
        vm.lookup("fill_first", [f"sub {value[parts[0], r]} {value[parts[1], g]}' by {row};" for row, firsts in zip(rows, table.values()) for r, g in firsts], see=[*value.values()])
        vm.lookup("fill_last", [f"sub {row} {c(value[parts[2], b] for b in range(16) if colours[b] == x)}' by {self.fv[x]};" for row, colours in zip(rows, table) for x in dict.fromkeys(colours)], see=[*rows, *value.values()])
        vm.lookup("fill_done", [*[f"sub {x} by qa.sa {x};" for x in self.fv.set], f"sub {c([*at, *parts, *value.values(), *rows])} by qa.sa;"])
        vm.lookup("fill_back", [f"rsub fc.u' {self.fv[x]} by {self.fc[x]};" for x in C], see=[*self.fc.all, *self.fv.set])

    def classes(self):
        """What colour do the nodes in a style, a class or in front of ::: get? nc.u: not known yet. The names of classes are compared with each classDef
        in turn, a bit like in unify, but as it can be before them or after them, it's done in both directions."""
        vm, E = self.vm, self.E
        cd, nc, cm, fc, C = self.cd, self.nc, self.cm, self.fc, range(len(COLOURS) + 1)
        vm.lookup("styled", "sub gr.u' nc.u by jk;", see=["gr.u", "nc.u"])  # it isn't in a subgraph because of that
        vm.lookup("def_colour", [f"rsub cd.u' [{fc[x]} {cd[x]}] by {cd[x]};" for x in C], see=[*cd.all, *fc.all])
        A, B, C_ = (self.hashes[x][""] for x in "ABC")
        a, b, e = (E[x][""] for x in "ABC")
        name = c([*cd.all, "cu.u"])
        turn = lambda x, y: (f"[{' '.join(x)}]", f"[{' '.join(y)}]")  # noqa
        vm.lookup("class_names", ["sub {}' {} {} {} by {};".format(turn(A, a)[0], c(B), c(C_), name, turn(A, a)[1]), "sub {}' {} {} by {};".format(turn(B, b)[0], c(C_), name, turn(B, b)[1]),
                                  "sub {}' {} by {};".format(turn(C_, e)[0], name, turn(C_, e)[1])], see=[*A, *B, *C_, *cd.all, "cu.u", "id.u", "id.l"])
        whole = {x: [g for gs in E[x].values() for g in gs] for x in "ABC"}
        for j in range(CLASSES):
            vm.lookup(f"def{j}", [f"ignore sub {c([*cd.set, *cm.set])} {c(cd.set)}';", "sub {}' by {};".format(*turn(cd.set, cm.set))], see=[*cd.set, *cm.set])
            every = [*whole["A"], *whole["B"], *whole["C"], *cd.all, *cm.set, "cu.u", "cu.on"]
            vm.lookup(f"def_key{j}", ["sub {}' {} {} {} by {};".format(turn(a, 0 or a)[0], c(b), c(e), c(cm.set), turn(a, E["A"]["k"])[1]), "sub {}' {} {} by {};".format(turn(b, b)[0], c(e), c(cm.set), turn(b, E["B"]["k"])[1]),
                                      "sub {}' {} by {};".format(turn(e, e)[0], c(cm.set), turn(e, E["C"]["k"])[1])], see=every)
            for before, x in ((None, "A"), ("A", "B"), ("B", "C")):
                live, key, hit, miss = E[x][""], E[x]["k"], E[x]["h"], E[x]["t" if x == "A" else ""]
                if before:
                    vm.lookup(f"def_next{x}{j}", "sub {} {}' by {};".format(c(E[before]["h"]), *turn(live, E[x]["c"])), see=[*whole[before], *whole[x]])
                    live = E[x]["c"]
                vm.lookup(f"def_test{x}{j}_b", [*[f"rsub {live[v]}' {key[v]} by {hit[v]};" for v in range(MOD)], "rsub {}' {} by {};".format(turn(live, live)[0], c(key), turn(live, miss)[1])], see=[*live, *key])
                vm.lookup(f"def_test{x}{j}", [*[f"sub {key[v]} {live[v]}' by {hit[v]};" for v in range(MOD)], "sub {} {}' by {};".format(c(key), *turn(live, miss))], see=[*live, *key])
            vm.lookup(f"def_hit{j}", f"sub {c(E['C']['h'])} cu.u' by cu.on;", see=[*whole["C"], *cd.all, *cm.set, "cu.u"])
            vm.lookup(f"def_use{j}_b", [f"rsub cu.on' {cm[x]} by {nc[x]};" for x in C], see=["cu.on", *cm.set])
            vm.lookup(f"def_use{j}", [f"sub {cm[x]} cu.on' by {nc[x]};" for x in C], see=["cu.on", *cm.set])
            back = {y: z for x in "ABC" for kind in ("t", "h") for y, z in zip(E[x].get(kind, []), E[x][""])} | {y: "jk" for x in "ABC" for y in E[x]["k"]} | dict.fromkeys(cm.set, "jk")
            vm.lookup(f"def_done{j}", "sub {} by {};".format(*turn(back, back.values())))
        vm.lookup("node_colour", [f"rsub nc.u' [{fc[x]} {nc[x]}] by {nc[x]};" for x in C], see=[*nc.all, *fc.all, "cu.u"])
        names = c(qa for qa in ("qa.ns", "qa.nt", "qa.cd", "qa.cu", "qa.cv"))
        vm.lookup("class_junk", f"sub {c(self.typed)}' lookup hide {names}' lookup to_junk;", see=self.qa.set, letters=True)
        vm.lookup("class_done", f"sub {c([*a, *b, *e, *cd.all, 'cu.u', 'nc.u', *fc.all, *self.fv.set])} by jk;")
        vm.lookup("class_sweep", [f"sub {self.hid} {' '.join(['jk'] * n)} by {self.hid};" for n in (12, 8, 4, 3, 2, 1)])
        vm.lookup("class_sweep2", [f"sub {' '.join([self.hid] * n)} by {self.hid};" for n in (12, 9, 6, 4, 3, 2)])

    def nest(self):
        """Where subgraphs start and end. so.2.3: here starts number 3, inside another one. si.1.2: something has ended, and now
        we're in number 2 again, which isn't inside any other. The ones that are too many are all number 0, and have no colour
        and no title."""
        vm, qa = self.vm, self.qa
        G, D = range(GROUPS + 1), range(1, NESTED + 1)
        starts, ends = ({(d, g): f"{x}.{d}.{g}" for d in D for g in G} for x in ("so", "si"))
        numbers, left = [f"sg.n{g}" for g in G], [f"se.{d}" for d in range(NESTED + 1)]
        self.regs(["sg.u", "sg.e", *numbers, *starts.values(), *ends.values(), *left])
        # {(which, where): register}, where the last number of where is the subgraph, and there are as many as it's deep
        self.sg = {**{(x, (None,) * (d - 1) + (g,)): name for x, names in (("so", starts), ("si", ends)) for (d, g), name in names.items()}, ("si", ()): left[0]}
        sg = self.sg
        vm.lookup("mk_sg", ["sub qa.s0 by qa.s0 sg.u;", "sub qa.n0 by qa.n0 sg.e;"], run=False)
        vm.lookup("subgraphs", ["sub qa.s0' lookup mk_sg qa.s1;", "ignore sub qa.n0' qa.n0;", "sub qa.n0' lookup mk_sg;"], see=qa.set)
        vm.lookup("number", [*[f"sub {numbers[g]} sg.u' by {numbers[(g + 1) % len(G) if g else 0]};" for g in [*G[1:], 0]], f"sub sg.u' by {numbers[1]};"], see=["sg.u", *numbers])
        rules = []
        for d in range(NESTED + 1):
            here = c([left[d], *(starts[d, g] for g in G if d)])
            rules += [f"sub {here} [{' '.join(numbers)}]' by [{' '.join(starts[min(d + 1, NESTED), g] for g in G)}];", f"sub {here} sg.e' by {left[max(0, d - 1)]};"]
        vm.lookup("deep", [*rules, f"sub [{' '.join(numbers)}]' by [{' '.join(starts[1, g] for g in G)}];", f"sub sg.e' by {left[0]};"], see=[*numbers, "sg.e", *starts.values(), *left])
        for d in D:
            vm.lookup(f"again_in{d}", [f"sub [{starts[d, g]} {ends[d, g]}] {left[d]}' by {ends[d, g]};" for g in G], see=[left[d], *(x[d, g] for x in (starts, ends) for g in G)])
        open_ = c([*starts.values(), *ends.values()])
        vm.lookup("title_or_not", "rsub [qa.vi qa.vw]' [qa.n0 qa.s0 qa.lo qa.um] by [qa.lo qa.um];", see=qa.set)  # words right before the end are more likely nodes
        vm.lookup("title_name", "rsub qa.ti' [qa.s2 qa.s4 qa.tx] by qa.tx;", see=qa.set)
        vm.lookup("lone", f"sub [qa.lo {open_[1:]} qa.i' by qa.lo;", see=["qa.i", "qa.lo", *sg.values()])

    def names(self):
        """h holds a hash of the name so far. There are three of them, one after the other, and A, B and C keep
        what they come to. Two names only clash if all three do."""
        vm, qa = self.vm, self.qa
        self.ids = ids = vm.gs(IDCHARS)
        h = self.h = vm.reg("h", range(MOD))
        anything = c([*self.typed, self.hid])
        # v: not matched yet. t: compared with this one. c: about to be. h: matches. k: the one to compare with.
        self.hashes = {}
        for x in "ABC":
            self.regs([f"{x}.u", *[f"{x}.{v}{kind}" for v in range(MOD) for kind in ["", *("thk" if x == "A" else "chk")]]])
            self.hashes[x] = {kind: [f"{x}.{v}{kind}" for v in range(MOD)] for kind in ["", *"tchk"]}
        # 3d: where node 3 comes first. 3l: a word on its own in a subgraph that is node 3. l: one that may be a node. w, lw: there are subgraphs
        self.id = vm.reg("id", ["me", *range(NODES), *[f"{k}d" for k in range(NODES)], "l", *[f"{k}l" for k in range(NODES)], "w", "lw", "no", *[f"{k}{x}" for x in ("h", "dh", "t") for k in range(NODES)], "mt"])
        lone = ["qa.lo", "qa.ti", "qa.tx"]
        styled, defined, used = ["qa.ns", "qa.nt"], ["qa.cd"], ["qa.cu", "qa.cv"]
        named = ["qa.i", *lone, *styled, *defined, *used]
        colours = range(len(COLOURS) + 1)
        self.cd, self.nc, self.cm = vm.reg("cd", colours), vm.reg("nc", colours), vm.reg("cm", colours)
        self.regs(["cu.u", "cu.on"])
        self.E = {x: {kind: [f"e{x}.{v}{kind}" for v in range(MOD)] for kind in ["", *("thk" if x == "A" else "chk")]} for x in "ABC"}
        self.regs([g for sets in self.E.values() for gs in sets.values() for g in gs])
        tables = [{v: [i for ch, i in zip(IDCHARS, ids) if t[ch] == v] for v in range(MOD)} for t in hash_tables()]
        live = {x: self.hashes[x][""] for x in "ABC"}
        for number, x in enumerate("ABC"):
            letters = {v: c(xs) for v, xs in tables[number].items() if xs}
            if number == 0:
                for v in letters:
                    vm.lookup(f"add_h{v}", [f"sub {x} by {x} h.{v};" for x in named], run=False)
                vm.lookup("chars", [f"sub {xs} {c(named)}' lookup add_h{v};" for v, xs in letters.items()], see=named, letters=True)
                vm.lookup("mk_name", [f"sub {y} by {y} A.u B.u C.u id.u;" for y in h.set], run=False)
                vm.lookup("mk_lone", [f"sub {y} by {y} A.u B.u C.u id.l;" for y in h.set], run=False)
                for what, more in (("styled", "id.l nc.u"), ("defined", "cd.u"), ("used", "cu.u")):
                    vm.lookup(f"mk_{what}", [f"sub {y} by {y} A.u B.u C.u {more};" for y in h.set], run=False)
                vm.lookup("name_ends", [f"ignore sub {c(h.set)}' {anything} {c(named)};", f"sub {c(lone)} {c(h.set)}' lookup mk_lone;",
                                         *[f"sub {c(some)} {c(h.set)}' lookup mk_{what};" for what, some in (("styled", styled), ("defined", defined), ("used", used))], f"sub {c(h.set)}' lookup mk_name;"],
                          see=[*h.set, *qa.set], letters=True)
            else:
                vm.lookup(f"spell{x}", [f"sub {xs} {c(named)} {c(h.set)}' by h.{v};" for v, xs in letters.items()], see=[*named, *h.set], letters=True)
            # The first letter of a name has nothing to add to
            vm.lookup(f"fold{x}", [f"ignore sub {c(['A.u', *live['A']])} {c(h.set)}';"] + [f"sub h.{v} h.{w}' by h.{step(number, v, w)};" for w in letters for v in range(MOD)],
                      see=[*h.set, "A.u", *live["A"]])
            before = {"A": "", "B": c(live["A"]), "C": f"{c(live['A'])} {c(live['B'])}"}[x]
            vm.lookup(f"keep{x}", [f"sub h.{v} {before} {x}.u' by {x}.{v};" for v in range(MOD)],
                      see=[*h.set, "A.u", *live["A"], *live["B"], "B.u", "C.u"], flat=True)
        # gr.2: this is in the second subgraph
        groups, sg = range(GROUPS + 1), self.sg
        self.regs([f"gr.{g}" for g in ("u", *groups)])
        seen = c([*sg.values(), "id.w", "id.lw", "nc.u", "cu.u"])
        vm.lookup("groups_ahead", f"rsub [id.u id.l]' {seen} by [id.w id.lw];", see=["id.u", "id.l", "id.w", "id.lw", "nc.u", "cu.u", *sg.values()])
        vm.lookup("groups_before", f"sub {seen} [id.u id.l]' by [id.w id.lw];", see=["id.u", "id.l", "id.w", "id.lw", "nc.u", "cu.u", *sg.values()])
        vm.lookup("mk_gr", ["sub id.w by id.u gr.u;", "sub id.lw by id.l gr.u;"])
        self.classes()
        inner = {g: c(["gr.%d" % g, *(name for (_, x), name in sg.items() if (x[-1] if x else 0) == g)]) for g in groups}
        vm.lookup("in_group", [*[f"sub {inner[g]} gr.u' by gr.{g};" for g in groups], "sub gr.u' by gr.0;"], see=[*(f"gr.{g}" for g in ("u", *groups)), *sg.values()])

    def lists(self):
        """A & B --> C & D is four arrows. The ones that aren't written out are added here, between nodes that have been
        copied from elsewhere: A & B --> (C A -->) C & (B --> D A -->) D."""
        vm, ed, N = self.vm, self.ed, range(NODES)
        I = range(1, SOURCES + 1)  # noqa: E741
        # id.3s1: copy this one, the last one before the arrow. id.3s2: the one before that. id.o0: a copy of the next one after this. cp: that was a copy
        names = [f"id.{k}{d}" for k in N for d in ("", "d")]
        flagged = {i: [f"{x}s{i}" for x in names] for i in I}
        self.regs([*(g for gs in flagged.values() for g in gs), *(f"id.o{i}" for i in (0, *I)), "cp", "ed.o", "list.1", *(f"{x}.{n}" for x in ("list", "from") for n in I if n > 1)])
        arrow, name, every_list = c(ed.set), c(names), [f"list.{n}" for n in I]
        linked = c(["amp", *every_list])
        vm.lookup("list", f"sub {c([*ed.set, 'list.1'])} {name} amp' by list.1;", see=[*ed.set, *names, "amp", "list.1"])
        for n in I[1:]:
            vm.lookup(f"mk_from{n}", [f"sub {x} by {x} from.{n};" for x in ed.set], run=False)
        vm.lookup("from", [f"sub {f'{name} {linked} ' * (n - 1)}{name} {arrow}' lookup mk_from{n};" for n in reversed(I[1:])], see=[*ed.set, *names, "amp", "list.1"])
        vm.lookup("list_from", [f"sub [from.{n} list.{n}] list.1' by list.{n};" for n in I[1:]], see=[*ed.set, *(f"from.{n}" for n in I[1:]), *every_list])
        rest = f"{linked} {name} "
        vm.lookup("source", [f"sub [{' '.join(names)}]' {rest * (i - 1)}{arrow} by [{' '.join(flagged[i])}];" for i in I], see=[*names, *(g for i in I for g in flagged[i]), "amp", *every_list, *ed.set])
        node = lambda i: f"id.o{i} cp"  # noqa
        more = lambda n: " ".join(f"{node(0)} {node(i)} ed.o" for i in range(2, n + 1))  # noqa
        vm.lookup("unroll", [*[f"sub list.{n} by {node(1)} ed.o {more(n)};" for n in I], *[f"sub from.{n} by {more(n)};" for n in I[1:]]])
        alike = lambda k, *kinds: c(f"id.{k}{d}{x}" for d in ("", "d") for x in kinds)  # noqa
        every = ["", *(f"s{i}" for i in I)]
        seen = ["id.o0", *names, *(g for i in I for g in flagged[i])]
        first = {k: c(f"id.{k}d{x}" for x in every) for k in N}
        vm.lookup("copy0", [r for n in range(SOURCES - 1) for k in N for after in ["id.o0 " * n] for r in (
            f"sub id.{k}d id.o0' {after}{first[k]} by id.{k};", f"sub id.o0' {after}{first[k]} by id.{k}d;", f"sub id.o0' {after}{alike(k, *every)} by id.{k};")], see=seen)
        vm.lookup("not_first", [f"sub id.{k}d {f'id.{k} ' * n}{first[k]}' by {c(f'id.{k}{x}' for x in every)};" for n in range(SOURCES - 1) for k in N], see=seen)  # the copy is in front of it
        for i in I:
            vm.lookup(f"copy{i}", [f"sub {alike(k, f's{i}')} id.o{i}' by id.{k};" for k in N], see=[f"id.o{i}", *flagged[i]])
        vm.lookup("sources", [f"sub [{' '.join(flagged[i])}] by [{' '.join(names)}];" for i in I])
        vm.lookup("copy_arrow", [f"sub {x} ed.o' by {x};" for x in ed.set], see=[*ed.set, "ed.o"])

    def unify(self):
        """Give each name a number, in the order they come. In each round only the first one without a number is a k,
        and as every other one stops being visible once it's been compared, they all look straight at it."""
        vm = self.vm
        H, ids = self.hashes, self.id
        whole = {x: [g for kind, gs in H[x].items() for g in gs if g in vm.hmtx.metrics] for x in "ABC"}
        A, B, C = (c(whole[x]) for x in "ABC")
        self_names = [g for x in "ABC" for g in whole[x]]
        to = lambda x, before, after: f"[{' '.join(g for b in before for g in H[x][b])}]", lambda x, before, after: f"[{' '.join(H[x][after] * len(before))}]"  # noqa
        for k in range(NODES):
            vm.lookup(f"pick{k}", ["ignore sub [id.u id.me] id.u';", "sub id.u' by id.me;"], see=["id.u", "id.me"])
            rules = []
            for x, behind, live in (("A", f"{B} {C}", ["", "t", "h"]), ("B", C, ["", "h"]), ("C", "", ["", "h"])):
                rules.append(f"sub {to[0](x, live, 'k')}' {behind} id.me by {to[1](x, live, 'k')};")
                rules.append(f"sub {to[0](x, live[1:], '')}' {behind} [id.u id.l] by {to[1](x, live[1:], '')};")
            vm.lookup(f"key{k}", rules, see=[*whole["A"], *whole["B"], *whole["C"], *ids.all])
            vm.lookup(f"testA{k}", [r for v in range(MOD) for r in (f"sub A.{v}k A.{v}' by A.{v}h;", f"sub A.{v}' by A.{v}t;")], see=[*H["A"]["k"], *H["A"][""]])
            for x, y in ("AB", "BC"):
                vm.lookup(f"next{y}{k}", f"sub {c(H[x]['h'])} [{' '.join(H[y][''])}]' by [{' '.join(H[y]['c'])}];", see=[*whole[x], *whole[y]])
                vm.lookup(f"test{y}{k}", [r for v in range(MOD) for r in (f"sub {y}.{v}k {y}.{v}c' by {y}.{v}h;", f"sub {y}.{v}c' by {y}.{v};")], see=[*H[y]["k"], *H[y]["c"]])
            vm.lookup(f"name{k}", [f"sub {c(H['C']['h'])} [id.u id.l]' by [id.{k} id.{k}l];", f"sub id.me' by id.{k}d;"], see=[*whole["C"], *ids.all])
        # Someone may have put a node in a subgraph before saying what it is. So each word that isn't a name yet has a look
        # at what comes after it. h: this is the one it means. t: it's the name of a subgraph with a title, that an arrow goes
        # to. The title goes into a box, as if this was a node with a label, so then this is where the node comes first.
        found = {f"id.{k}{d}": f"id.{k}{d}h" for k in range(NODES) for d in ("", "d")}
        named = c(found)
        E = self.E
        plain = {x: [E[x][""][int(re.match(r"\w\.(\d+)", g)[1])] for g in whole[x]] for x in "ABC"}
        awake = lambda x: f"[{' '.join(whole[x])}]' {{}} by [{' '.join(plain[x])}];"  # noqa
        before = c(["id.l", *(g for x in "ABC" for g in E[x][""])])
        vm.lookup("early", [*["sub " + awake(x).format(f"{behind} id.l") for x, behind in (("A", f"{B} {C}"), ("B", C), ("C", ""))], *[f"sub {before} " + awake(x).format("") for x in "ABC"]],
                  see=[*(g for x in "ABC" for g in (*whole[x], *E[x][""])), "id.l"])
        H, whole = E, {x: [g for gs in E[x].values() for g in gs] for x in "ABC"}
        A, B, C = (c(whole[x]) for x in "ABC")
        for j in range(EARLY):
            vm.lookup(f"early{j}", ["ignore sub [id.l id.me] id.l';", "sub id.l' by id.me;"], see=["id.l", "id.me"])
            rules = []
            for x, behind, live in (("A", f"{B} {C}", ["", "t", "h"]), ("B", C, ["", "h"]), ("C", "", ["", "h"])):
                rules.append(f"sub {to[0](x, live, 'k')}' {behind} id.me by {to[1](x, live, 'k')};")
                rules.append(f"sub {to[0](x, [*live[1:], 'k'], '')}' {behind} {named} by {to[1](x, [*live[1:], 'k'], '')};")
            vm.lookup(f"early_key{j}", rules, see=[*whole["A"], *whole["B"], *whole["C"], *ids.all])
            vm.lookup(f"early_testA{j}", [r for v in range(MOD) for r in (f"sub eA.{v}k eA.{v}' by eA.{v}h;", f"sub eA.{v}' by eA.{v}t;")], see=[*H["A"]["k"], *H["A"][""]])
            for x, y in ("AB", "BC"):
                vm.lookup(f"early_next{y}{j}", f"sub {c(H[x]['h'])} [{' '.join(H[y][''])}]' by [{' '.join(H[y]['c'])}];", see=[*whole[x], *whole[y]])
                vm.lookup(f"early_test{y}{j}", [r for v in range(MOD) for r in (f"sub e{y}.{v}k e{y}.{v}c' by e{y}.{v}h;", f"sub e{y}.{v}c' by e{y}.{v};")], see=[*H[y]["k"], *H[y]["c"]])
            vm.lookup(f"early_hit{j}", f"sub {c(H['C']['h'])} [{' '.join(found)}]' by [{' '.join(found.values())}];", see=[*whole["C"], *ids.all])
            vm.lookup(f"early_kind{j}", "sub qa.tx id.me' by id.mt;", see=["qa.tx", "qa.ti", "qa.lo", "id.me"])
            vm.lookup(f"early_name{j}", [*[f"sub [id.me id.mt]' [id.{k}h id.{k}dh] by [id.{k}l id.{k}t];" for k in range(NODES)], "sub [id.me id.mt]' by id.no;"], see=["id.me", "id.mt", *found.values()])
            vm.lookup(f"early_done{j}", [*[f"sub id.{k}t [id.{k}h id.{k}dh]' by id.{k};" for k in range(NODES)], f"sub [{' '.join(found.values())}]' by [{' '.join(found)}];"], see=[*found.values(), *(f"id.{k}t" for k in range(NODES))])
        vm.lookup("used", f"sub {c([*self.h.set, *self_names, *whole['A'], *whole['B'], *whole['C']])} by jk;")
        vm.lookup("sweep_names", [f"sub {x} {jk} by {x};" for x in ("qa.i", "qa.lo", "qa.ti", "qa.tx") for jk in ("jk jk jk jk", "jk")])
        self.members()

    def members(self):
        """gk.3.2: node 3 is in subgraph 2. That's the first one that mentions it. And which words belong to the titles?"""
        vm, qa = self.vm, self.qa
        N, G = range(NODES), range(GROUPS + 1)
        self.gk = gk = {(k, g): f"gk.{k}.{g}" for k in N for g in G}
        self.regs(gk.values())
        vm.lookup("member", [f"sub [id.{k} id.{k}d id.{k}l id.{k}t] gr.{g}' by {gk[k, g]};" for k in N for g in G], see=[*self.id.all, *(f"gr.{g}" for g in G)], flat=True)
        for k in N:
            mine = [gk[k, g] for g in G]
            vm.lookup(f"home{k}", [f"ignore sub {c([mine[0], *START])} {c(mine)}';", *[f"sub {x} {c(mine)}' by {x};" for x in mine[1:]]], see=[*mine, *START])
            vm.lookup(f"home{k}_b", [f"rsub {mine[0]}' {c([mine[0], END])} by {mine[0]};", *[f"rsub {mine[0]}' {x} by {x};" for x in mine[1:]]], see=[*mine, END])
        # sk.3.2: its colour is number 2, whatever subgraph it's in
        colours = range(len(COLOURS) + 1)
        self.sk = sk = {(k, x): f"sk.{k}.{x}" for k in N for x in colours}
        self.regs(sk.values())
        vm.lookup("painted", [f"sub [id.{k} id.{k}d id.{k}l id.{k}t] {self.nc[x]}' by {sk[k, x]};" for k in N for x in colours], see=[*self.id.all, *self.nc.set], flat=True)
        for k in N:
            mine, new = [gk[k, g] for g in G], [sk[k, x] for x in colours]
            vm.lookup(f"paint{k}", [f"ignore sub {c([*mine, *START])} {c(mine)}';", *[f"sub {x} {c(mine)}' by {x};" for x in new]], see=[*mine, *new, *START])
            vm.lookup(f"paint{k}_b", ["rsub [{0}]' {1} by [{0}];".format(" ".join(mine), c([*mine, END])), *[f"rsub {c(mine)}' {x} by {x};" for x in new]], see=[*mine, *new, END])
        lone = ["id.l", "id.no", *(f"id.{k}l" for k in N)]
        # The title of a subgraph that an arrow goes to is the label of a box
        plain = c(f"id.{k}{d}" for k in N for d in ("", "d"))
        vm.lookup("title_box", [f"sub qa.tx [{' '.join(f'id.{k}l' for k in N)}]' by [{' '.join(f'id.{k}' for k in N)}];", f"sub [{' '.join(f'id.{k}t' for k in N)}]' by [{' '.join(f'id.{k}d' for k in N)}];"],
                  see=["qa.tx", "qa.ti", "qa.lo", *self.id.all])
        vm.lookup("title_label", [f"sub qa.tx {plain} [qa.tt qa.tu]' by qa.lR;", "sub qa.lR [qa.tt qa.tu]' by qa.lR;"], see=["qa.tx", "qa.tt", "qa.tu", "qa.lR", "qa.i", *self.id.all])
        vm.lookup("title_node", f"rsub qa.tx' [qa.i {plain[1:]} by qa.i;", see=["qa.tx", "qa.i", *self.id.all])
        vm.lookup("no_node", "rsub qa.lo' [id.l id.no qa.uv] by qa.uv;", see=["qa.lo", "qa.um", "qa.uv", *lone])
        words = ["qa.ti", "qa.tw", "qa.vi", "qa.vw", "qa.va"]
        vm.lookup("more_title", [f"sub {c(words)} {c(self.typed)} qa.uv' by qa.vi;", f"sub qa.vi {c(self.typed)} qa.um' by qa.vw;"], see=[*words, "qa.lo", "qa.um", "qa.uv"], letters=True)
        vm.lookup("title_spaces", f"sub [qa.tw qa.vw]' {c(self.typed)} [qa.vi qa.va qa.ti] by qa.vt;", see=[*words, "qa.lo", "qa.um", "qa.uv"], letters=True)
        vm.lookup("lone_done", f"sub {c([*lone, *self.nc.set, *(f'gr.{g}' for g in G)])} by jk;")

    def ranks(self):
        """n.3.2 is node 3, in rank 2. Going through the nodes in the order they were written settles every arrow
        that goes forward in one sweep."""
        vm, qa = self.vm, self.qa
        N, R = range(NODES), range(RANKS)
        self.n = n = {(k, r): f"n.{k}.{r}" for k in N for r in R}
        self.regs(n.values())
        self.rank = {r: c(n[k, r] for k in N) for r in R}
        o = self.o = {(r, i): f"o.{r}.{i}" for r in R for i in ["n", *range(ACROSS)]}
        self.regs(["o.u", *o.values()])
        vm.lookup("first", [f"sub id.{k}d by n.{k}.0 o.u;" for k in N])
        vm.lookup("others", [f"sub id.{k} by n.{k}.0;" for k in N])
        ed = self.ed
        for k in N:
            if k:
                self.highest(f"agree{k}", [[n[k, r] for r in R]])
            if k < NODES - 1:
                rules = []
                for r in R[:-1]:
                    behind = [(j, x) for j in range(k + 1, NODES) for x in range(r + 1)]
                    rules.append(f"sub {n[k, r]} {c(ed.set)} [{' '.join(n[j, x] for j, x in behind)}]' by [{' '.join(n[j, r + 1] for j, x in behind)}];")
                vm.lookup(f"push{k}", rules, see=[*n.values(), *ed.set], flat=True, far=True)

    def loops(self):
        """bb goes after an arrow that points back. All of this only happens if there is one: M is n for diagrams
        with such an arrow, and N is a node that can be reached from where it points."""
        vm, n, ed = self.vm, self.n, self.ed
        N, R = range(NODES), range(RANKS)
        node = lambda glyphs, k: [glyphs[k, r] for r in R]  # noqa
        bb = self.bb = vm.reg("bb", ["on", "loop", "late"])
        M, X = {i: f"M{g[1:]}" for i, g in n.items()}, {i: f"N{g[1:]}" for i, g in n.items()}
        self.regs([*M.values(), *X.values()])
        turn = lambda a, b, keep=lambda k, r: True: (f"[{' '.join(g for i, g in a.items() if keep(*i))}]", f"[{' '.join(b[i] for i in a if keep(*i))}]")  # noqa
        arrow = c(ed.set)
        vm.lookup("mk_bb", [f"sub {x} by {x} bb.u;" for x in ed.set], run=False)
        vm.lookup("back", [f"sub {n[i, a]} {arrow}' lookup mk_bb {c(n[j, b] for j in range(i) for b in range(a + 1))};" for i in N if i for a in R], see=[*n.values(), *ed.set], flat=True)

        def wake(name, by, before, after):
            """If there's any of these, every node changes."""
            a, b = turn(before, after)
            see = [by, *before.values(), *after.values()]
            vm.lookup(name, f"sub {c([by, *after.values()])} {a}' by {b};", see=see)
            vm.lookup(f"{name}_b", f"rsub {a}' {c([by, *after.values()])} by {b};", see=see)

        wake("anyone", "bb.u", n, M)
        for i, sweeps in enumerate(SWEEPS):
            vm.lookup(f"next{i}", ["ignore sub [bb.on bb.u] bb.u';", "sub bb.u' by bb.on;"], see=["bb.u", "bb.on"])
            vm.lookup(f"target{i}", "sub bb.on {}' by {};".format(*turn(M, X)), see=["bb.on", *M.values(), *X.values()], flat=True)
            for go in range(sweeps):
                if go:  # An arrow that turned out to be late takes us back to an earlier node, so go through them all again
                    vm.lookup(f"jump{i}.{go}", ["sub {} {} {} {}' by {};".format(c(node(X, k)), arrow, on, *turn(M, X, lambda j, r: j < k)) for k in N if k for on in ("", "bb.late")],
                              see=[*M.values(), *X.values(), *ed.set, *bb.all], flat=True)
                for k in N:
                    a, b = turn(M, X, lambda j, r: j == k)
                    see = [*node(M, k), *node(X, k)]
                    vm.lookup(f"reach{i}.{go}.{k}", f"sub {c(node(X, k))} {a}' by {b};", see=see)
                    vm.lookup(f"reach{i}.{go}.{k}_b", f"rsub {a}' {c(node(X, k))} by {b};", see=see)
                    if k < NODES - 1:
                        vm.lookup(f"flow{i}.{go}.{k}", "sub {} {} {}' by {};".format(c(node(X, k)), arrow, *turn(M, X, lambda j, r: j > k)), see=[*M.values(), *X.values(), *ed.set], flat=True)
            vm.lookup(f"loop{i}", [f"sub {c(X.values())} bb.on' by bb.loop;", "sub bb.on' by bb.late;"], see=[*M.values(), *X.values(), "bb.on"])
            vm.lookup(f"clear{i}", "sub {} by {};".format(*turn(X, M)))
        wake("late", "bb.late", M, X)
        see = [*X.values(), *ed.set, *bb.all]
        for i in range(3):
            for k in N:
                self.highest(f"again{i}.{k}", [node(X, k)])
                if i < 2:
                    rules = []
                    for r in R[:-1]:
                        for late in ("", "bb.late"):
                            rules.append("sub {} {} {} {}' by [{}];".format(X[k, r], arrow, late, c(X[j, x] for j in N if j != k for x in range(r + 1)),
                                                                          " ".join(X[j, r + 1] for j in N if j != k for x in range(r + 1))))
                    vm.lookup(f"lift{i}.{k}", rules, see=see, flat=True, far=True)
        vm.lookup("asleep", ["sub {} by {};".format(*turn(x, n)) for x in (X, M)])

    def order(self):
        """o.2.n is a node of rank 2 that isn't numbered yet, o.2.0 is the first of that rank, oc.2.0.3 the first of
        three, and rel.5.0.3 says that node 5 is that one."""
        vm, n, o = self.vm, self.n, self.o
        N, R = range(NODES), range(RANKS)
        oc = {(r, i, m): f"oc.{r}.{i}.{m}" for r in R for m in range(1, ACROSS + 1) for i in range(m)}
        self.regs(oc.values())
        vm.lookup("roll", [f"sub {self.rank[r]} o.u' by {o[r, 'n']};" for r in R], see=[*n.values(), "o.u"])
        for r in R:
            mine = [o[r, i] for i in ["n", *range(ACROSS)]]
            vm.lookup(f"count{r}", [f"sub {c(START)} {o[r, 'n']}' by {o[r, 0]};", *[f"sub {o[r, i]} {o[r, 'n']}' by {o[r, min(i + 1, ACROSS - 1)]};" for i in range(ACROSS)],
                                    f"sub {o[r, 'n']}' by {o[r, 0]};"], see=[*mine, *START])
            rules = [f"rsub {o[r, i]}' {END} by {oc[r, i, i + 1]};" for i in range(ACROSS)]
            rules += [f"rsub {o[r, i]}' {c(oc[r, j, m] for j in range(m))} by {oc[r, i, m]};" for i in range(ACROSS) for m in range(i + 2, ACROSS + 1)]
            vm.lookup(f"total{r}", rules, see=[*mine, *[oc[r, i, m] for m in range(1, ACROSS + 1) for i in range(m)], END])
        self.offsets = near(range(1 - ACROSS, ACROSS))
        spots = self.spots = [(i, m) for m in range(1, ACROSS + 1) for i in range(m)]
        rel = {(k, x): f"rel.{k}.u" if x == "u" else f"rel.{k}.{x[0]}.{x[1]}" for k in N for x in ["u", *spots]}
        # Everything the next stages need, for each mention of a node
        shifts = self.shifts = near(range(-SHIFT, SHIFT + 1))
        self.c0 = c0 = {(r, v, kind): f"c.{r}.{v if v == 'u' else sign(v)}{kind}" for r in R for v in ["u", *shifts] for kind in (["", "l", "F"] if v != "u" else [""])}
        self.f0 = f0 = {(r, v): f"f.{r}.{v if v == 'u' else sign(v)}" for r in R for v in ["u", *shifts]}
        self.s = s = {v: f"s.{v if v == 'u' else sign(v)}" for v in ["u", *range(-FAR, FAR + 1)]}
        self.m = m = vm.reg("m", range(PLACES))
        self.rel = rel
        self.regs([*rel.values(), *c0.values(), *f0.values(), *s.values()])
        vm.lookup("mk_place", [f"sub {n[k, r]} by {n[k, r]} {c0[r, 'u', ''] if r else c0[0, 0, 'F']} {f0[r, 'u']} {rel[k, 'u']} s.u m.u;" for k in N for r in R])
        vm.lookup("relative", [f"sub [{' '.join(rel[k, 'u'] for k in N)}]' {c(oc[r, i, m] for r in R)} by [{' '.join(rel[k, (i, m)] for k in N)}];" for i, m in spots],
                  see=[*rel.values(), *oc.values()])
        for k in N:
            self.spread(f"tell{k}", rel[k, "u"], [rel[k, x] for x in spots], both=False)

    def places(self):
        """Rank by rank: the first and the last arrow that come in say where the rank should be, which is halfway
        between the nodes they come from. c is where the middle of the rank is, f remembers the first arrow."""
        vm, ed, c0, f0, s, rel = self.vm, self.ed, self.c0, self.f0, self.s, self.rel
        N, R, shifts = range(NODES), range(RANKS), self.shifts
        clamp = lambda v: max(-SHIFT, min(SHIFT, v))  # noqa
        self.f1 = f1 = {(r, v): f"f1.{r}.{sign(v)}" for r in R for v in shifts}
        self.regs(f1.values())
        every_rel = {d: c(rel[k, (i, m)] for k in N for i, m in self.spots if 2 * i - (m - 1) == d) for d in self.offsets}
        for v in shifts:
            vm.lookup(f"last_{sign(v)}", [f"sub {c0[r, 'u', '']} by {c0[r, v, '']};" for r in R], run=False)
            vm.lookup(f"first_{sign(v)}", [f"sub {f0[r, 'u']} by {f0[r, v]};" for r in R], run=False)
        for r in R:
            final = [c0[r, v, "F"] for v in shifts]
            if r:
                live = [c0[r, v, ""] for v in shifts]
                vm.lookup(f"arrive{r}", [f"sub {s[v]} {c(ed.set)} {c0[r, 'u', '']}' lookup last_{sign(clamp(v))} {f0[r, 'u']}' lookup first_{sign(clamp(v))};"
                                         for v in range(-FAR, FAR + 1)], see=[*s.values(), *ed.set, *c0.values(), *f0.values()], flat=True)
                mine, first = [f0[r, v] for v in shifts], {v: f1[r, v] for v in shifts}
                vm.lookup(f"first{r}", [f"ignore sub {c([*mine, *first.values()])} {c(mine)}';", f"sub [{' '.join(mine)}]' by [{' '.join(first[v] for v in shifts)}];"], see=[*mine, *first.values()])
                vm.lookup(f"last{r}", [f"ignore sub {c(live)}' {c(live)};", f"sub [{' '.join(live)}]' by [{' '.join(c0[r, v, 'l'] for v in shifts)}];"], see=live)
                unset = [c0[r, v, kind] for v in ["u", *shifts] for kind in ("", "l") if (r, v, kind) in c0]
                mean = lambda a, b: c0[r, (a + b) // 2 if a + b >= 0 else -((-a - b) // 2), "F"]  # noqa
                ends = [c0[r, v, "l"] for v in shifts]
                vm.lookup(f"mean{r}", [r_ for a in shifts for b in shifts for r_ in (f"sub {first[b]} {c0[r, a, 'l']}' by {mean(a, b)};", f"sub {c0[r, a, 'l']}' {first[b]} by {mean(a, b)};")],
                          see=[*first.values(), *ends], flat=True)
                see = [*unset, *final]
                vm.lookup(f"forth{r}", [f"ignore sub {c([*unset, *START])} {c(unset)}';", *[f"sub {x} {c(unset)}' by {x};" for x in final]], see=[*see, *START], far=True)
                vm.lookup(f"back{r}", [f"rsub {c(unset)}' {c([*unset, END])} by {c(unset)};", *[f"rsub {c(unset)}' {x} by {x};" for x in final]], see=[*see, END])
                vm.lookup(f"nowhere{r}", f"sub {c0[r, 'u', '']} by {c0[r, 0, 'F']};")  # if no arrow comes in, which shouldn't happen
            vm.lookup(f"put{r}", [f"sub {c0[r, v, 'F']} {every_rel[d]} s.u' by {s[v + d]};" for v in shifts for d in self.offsets],
                      see=[*c0.values(), *rel.values(), *s.values()], flat=True)
        self.tidy("places", c0.values(), self.n.values())

    def tidy(self, name, used, after, most=1):
        """These have been used. All they'd still do is make the way longer for everyone who comes after."""
        self.vm.lookup(f"used_{name}", f"sub {c(used)} by jk;")
        self.vm.lookup(f"sweep_{name}", [f"sub {x} {'jk ' * k}by {x};" for k in range(most, 0, -1) for x in after], see=[*after, "jk"])

    def spans(self):
        """If this goes top-down, s.3 becomes S.3, so that everyone knows. And how far does each arrow go?"""
        vm, s, n = self.vm, self.s, self.n
        A, R = range(-FAR, FAR + 1), range(RANKS)
        self.S = S = {v: f"S.{sign(v)}" for v in A}
        self.regs(S.values())
        vm.lookup("way", f"sub {c(['dir.td', *S.values()])} [{' '.join(s[v] for v in A)}]' by [{' '.join(S.values())}];", see=[*self.dirs.set, *s.values(), *S.values()])
        # es.3.F: three half places to the right, sideways first. L: sideways last, as it's going towards the middle.
        self.es = es = {(d, way): f"es.{sign(d)}.{way}" for d in range(1 - PLACES, PLACES) for way in "FL"}
        self.er = er = {d: f"er.{sign(d)}" for d in range(1 - RANKS, RANKS)}
        self.gg = vm.reg("gg", range(2 * len(LABEL) - 1))  # the longest label, in classes. From 4 on: and some are at the start of their arrow
        self.gc = vm.reg("gc", [*range(len(COLUMN)), *[f"l{i}" for i in range(len(COLUMN))]])  # l: of a box that's alone in its rank
        self.lg = vm.reg("lg", range(LABEL[-1] // HOLE_STEP + 2))
        self.regs(["es.u", "er.u", *es.values(), *er.values(), "pa.u", "hm.u", "mx.u", "ga", "gb", "gy", "rt", "za", "zb"])
        self.bk = bk = vm.glyph("bk")  # the end of a chain: the pen goes back to the line
        vm.anchors[bk] = None
        vm.lookup("mk_arrow", [f"sub {x} by {x} er.u es.u pa.u hm.u mx.u lg.u gg.u gc.u;" for x in self.ed.set])
        vm.lookup("down", [f"sub {self.rank[a]} er.u' {self.rank[b]} by {er[b - a]};" for a in R for b in R], see=[*n.values(), "er.u"], flat=True)
        vm.lookup("across", [f"sub [{s[a]} {S[a]}] es.u' [{s[b]} {S[b]}] by {es[b - a, 'F' if abs(b) > abs(a) else 'L']};" for a in A for b in A],
                  see=[*s.values(), *S.values(), "es.u"], flat=True)

    def lanes(self):
        """An arrow that passes other ranks takes a lane without boxes in it. pa.2.4: it passes ranks 2 to 4. Each of
        those tells it where its last box is. hm keeps the highest of them, and mx whether they were all in even
        places, all in odd ones, or both."""
        vm, p, P, es, er, rel, size = self.vm, self.p, self.P, self.es, self.er, self.rel, self.size
        A, R, N, D = range(PLACES), range(RANKS), range(NODES), range(1 - PLACES, PLACES)
        passed = R[1:-1]
        # at.2.3: the last node of rank 2 is in place 3. The others are two places apart, so they're all in odd ones.
        # aw.2.3: there's only one, and it's too wide for its place, so this is where it ends.
        at, aw = ({(r, h): f"{x}.{r}.{h}" for r in R for h in A} for x in ("at", "aw"))
        self.regs([*at.values(), *aw.values()])
        old = {r: [self.f0[r, v] for v in ["u", *self.shifts]] + [self.f1[r, v] for v in self.shifts] for r in R}
        vm.lookup("is_rank", [f"sub {self.rank[r]} {c(old[r])}' by {at[r, 0]};" for r in R],
                  see=[*self.n.values(), *(g for gs in old.values() for g in gs)], flat=True)
        whole = f"[{' '.join(at[r, 0] for r in R)}]"
        vm.lookup("last_place", [f"sub {whole}' {c(rel[k, (i, m)] for k in N for i, m in self.spots if m - 1 - i == more)} [{p[x]} {P[x]}] by [{' '.join(at[r, min(PLACES - 1, x + 2 * more)] for r in R)}];"
                                 for x in A for more in range(ACROSS)], see=[*(at[r, 0] for r in R), *rel.values(), *p.values(), *P.values()])
        vm.lookup("too_wide", [f"sub [{' '.join(at.values())}]' {c(P.values())} {c(size[1, k, v] for k in N for v in range(DIGIT) if v // 3 == more)} by [{' '.join(aw[r, min(PLACES - 1, h + more)] for r, h in at)}];"
                               for more in range(1, DIGIT // 3)], see=[*at.values(), *P.values(), *p.values(), *(size[1, k, v] for k in N for v in ["u", *range(DIGIT)])])
        pa = {(lo, hi): f"pa.{lo}.{hi}" for lo in passed for hi in passed if lo <= hi}
        hm, HM = ({h: f"{x}.{h if h == 'u' else sign(h)}" for h in ["u", *A]} for x in ("hm", "HM"))
        mx, MX = ({h: f"{x}.{h}" for h in "u01x"} for x in ("mx", "MX"))
        self.regs([*pa.values(), *HM.values(), *MX.values(), *[g for x in (hm, mx) for i, g in x.items() if i != "u"]])
        vm.lookup("passes", [f"sub {c(x[a, h] for x in (at, aw) for h in A)} {er[d]} pa.u' by {pa[min(a, a + d) + 1, max(a, a + d) - 1]};" for a in R for d in er if abs(d) > 1 and a + d in R],
                  see=[*at.values(), *aw.values(), *er.values(), "pa.u"], flat=True)
        change = lambda name, before, after: vm.lookup(name, f"sub [{' '.join(before)}] by [{' '.join(after)}];", run=False)  # noqa
        change("look_hm", hm.values(), HM.values())
        change("look_mx", mx.values(), MX.values())
        change("keep_hm", HM.values(), hm.values())
        for y in A:
            vm.lookup(f"raise_{sign(y)}", f"sub {c(HM.values())} by {hm[y]};", run=False)
        seen = {y: {MX[x]: mx[y if x in ("u", y) else "x"] for x in "u01x"} for y in "01x"}
        for y in seen:
            change(f"seen_{y}", seen[y], seen[y].values())
        below = lambda y: c(HM[h] for h in ["u", *A] if h == "u" or h < y)  # noqa
        for r in passed:
            here = {**{y: c(at[r, h] for h in A if str(h % 2) == y) for y in "01"}, "x": c(aw[r, h] for h in A)}
            every = [x[r, h] for x in (at, aw) for h in A]
            vm.lookup(f"look{r}", f"sub {c(g for (lo, hi), g in pa.items() if lo <= r <= hi)} {c(hm.values())}' lookup look_hm {c(mx.values())}' lookup look_mx;",
                      see=[*pa.values(), *hm.values(), *mx.values(), *HM.values(), *MX.values()], flat=True)
            vm.lookup(f"lane{r}", [*[f"sub {x[r, y]} {below(y)}' lookup raise_{sign(y)} {c(MX.values())}' lookup seen_{y % 2 if x is at else 'x'};" for y in A for x in (at, aw)],
                                   *[f"sub {here[y]} {c(HM.values())}' lookup keep_hm {c(MX.values())}' lookup seen_{y};" for y in seen]],
                      see=[*every, *HM.values(), *MX.values()], far=True)
            vm.lookup(f"lane{r}_m", [f"rsub [{' '.join(seen[y])}]' {here[y]} by [{' '.join(seen[y].values())}];" for y in seen], see=[*every, *MX.values()])
            vm.lookup(f"lane{r}_h", [f"rsub {c(HM.values())}' {c([*HM.values(), END])} by {c(HM.values())};", *[f"rsub {below(y)}' [{at[r, y]} {aw[r, y]}] by {hm[y]};" for y in A],
                                     f"rsub [{' '.join(HM.values())}]' {c(every)} by [{' '.join(hm.values())}];"], see=[*every, *HM.values(), END])
        vm.lookup("looked", [f"sub [{' '.join(HM.values())}] by [{' '.join(hm.values())}];", f"sub {c(MX.values())} by mx.x;"])
        rh = {h: f"rh.{sign(h)}" for h in D}  # the same, counted from where the arrow starts
        t1, t2 = {d: f"t1.{sign(d)}" for d in D}, {d: f"t2.{d if isinstance(d, str) else sign(d)}" for d in [*D, "first", "last"]}
        self.rh, self.t1, self.t2 = rh, t1, t2
        self.regs([*rh.values(), *t1.values(), *t2.values()])
        vm.lookup("count_from", [f"sub [{p[a]} {P[a]}] {hm[h]}' by {rh[h - a]};" for a in A for h in A], see=[*p.values(), *P.values(), *(hm[h] for h in A)])
        # t1: so many half places aside first, then along the lane, then t2 half places. If the first turn or the
        # last one is all there is, t2 says so.
        aside = lambda ds, ways="FL": c(es[d, w] for d in ds for w in ways)  # noqa
        even, odd, waiting, same = [d for d in D if d % 2 == 0], [d for d in D if d % 2], c(pa.values()), "[mx.0 mx.1]"
        high = {x: c(rh[h] for h in D if h >= 0 and h % 2 == x) for x in (0, 1)}

        def detour(d, way):
            """Round a box, and still towards where it's going."""
            one = 1 if d >= 0 else -1
            return one if not d or way == "L" else d - one

        rules = [f"sub {waiting}' {c(rh[h] for h in D if h < 0)} by {t1[0]};",  # all the boxes are to the left of where it starts
                 *[f"sub {aside([d])} {waiting}' {c(rh[h] for h in range(d))} by {t1[d]};" for d in D if d > 0],  # or of where it ends
                 f"sub {aside(odd)} {waiting}' {high[1]} {same} by {t1[0]};", f"sub {aside(even, 'L')} {waiting}' {high[1]} {same} by {t1[0]};",
                 *[f"sub {aside([d], 'F')} {waiting}' {high[1]} {same} by {t1[d]};" for d in even],
                 *[f"sub {aside([d])} {waiting}' {high[0]} {same} by {t1[d]};" for d in odd],
                 *[f"sub {aside([d], way)} {waiting}' {high[0]} {same} by {t1[detour(d, way)]};" for d in even for way in "FL"],
                 *[f"sub {waiting}' {rh[h]} by {t1[min(h + 1, PLACES - 1)]};" for h in D if h >= 0], f"sub {waiting}' by {t1[0]};"]
        vm.lookup("first_turn", rules, see=[*es.values(), *pa.values(), *rh.values(), "mx.0", "mx.1", "mx.x"])
        turns = {(d, detour(d, way)) for d in even for way in "FL"} | {(d, o) for o in D if o > 0 for d in D if d < o}
        found = "[mx.0 mx.1 mx.x]"
        vm.lookup("second_turn", [f"sub {c(es.values())} {t1[0]} {found}' by t2.last;", *[f"sub {aside([d])} {t1[d]} {found}' by t2.first;" for d in D if d],
                                  *[f"sub {aside([d])} {t1[o]} {found}' by {t2[d - o]};" for d, o in sorted(turns) if o and o != d and d - o in t2]],
                  see=[*es.values(), *t1.values(), "mx.0", "mx.1", "mx.x"], flat=True)

    def columns_(self):
        """The box that fits each label. Then the widest one decides how far apart the columns are. Top-down, a box
        that has a rank to itself isn't in anyone's way, so it doesn't count unless they all have."""
        vm, sp, bw, gc, t, lb, rel, bq, S = self.vm, self.sp, self.bw, self.gc, self.t, self.lb, self.rel, self.bq, [*self.S.values()]
        N, B, C = range(NODES), range(BOXES), range(len(COLUMN))
        self.columns, self.pitch = C, [w + GAP for w in COLUMN]
        self.fits = fits = {(x, v): box_index(x, v * UNIT) for x in ALL_SHAPES for v in t.states}
        group = {(x, b): c(t[v] for v in t.states if fits[x, v] == b) for x in ALL_SHAPES for b in sorted({fits[x, v] for v in t.states})}
        vm.lookup("size_lines", [f"sub sp.{x} bw.u' {bq[q]} by bw.{box_index(x, q * BOX_STEP)};" for x in ALL_SHAPES for q in range(BOXES)], see=[*sp.all, *bw.all, *bq], flat=True)
        vm.lookup("size", [f"sub sp.{x} bw.u' {ts} by bw.{b};" for (x, b), ts in group.items()], see=[*sp.all, *bw.all, *t.set], flat=True)
        vm.lookup("size_bare", [f"sub {ts} {self.d} bw.u' by bw.{b};" for (x, b), ts in group.items() if x == "R"], see=[*t.set, "lb.u", *lb.values(), *bw.all], flat=True)
        column = [min(i for i, w in enumerate(COLUMN) if BOX_MIN + b * BOX_STEP <= w) for b in B]
        fit = {i: c(bw[b] for b in B if column[b] == i) for i in C}
        lone = c(rel[k, (0, 1)] for k in N)
        e, er = self.e, self.er
        fits_label = lambda v, d: min([i for i, w in enumerate(self.pitch) if label_room(v * UNIT, d) <= w] or [len(COLUMN) - 1])  # noqa
        rules = []
        for d, kind in ((0, c(er[d] for d in (0, 1))), (2, c(er[d] for d in er if d > 1)), (-1, c(er[d] for d in er if d < 0))):
            for i in C:
                if fitting := [e[v] for v in e.states if fits_label(v, d) == i]:
                    rules.append(f"sub {c(S)} {c(bw.all)} {c(gc.all)} {kind} gc.u' {c(fitting)} by gc.{i};")
        vm.lookup("class_label", rules, see=[*S, *self.s.values(), *bw.all, *gc.all, *er.values(), *e.set])
        vm.lookup("class", [*[f"sub {lone} {c(S)} {fit[i]} gc.u' by gc.l{i};" for i in C], *[f"sub {fit[i]} gc.u' by gc.{i};" for i in C], "sub gc.u' by gc.l0;"],
                  see=[*rel.values(), *S, *bw.all, *gc.all], flat=True)
        self.highest("column", [[*[gc[f"l{i}"] for i in C], *[gc[i] for i in C]]])
        vm.lookup("all_lone", [f"sub gc.l{i} by gc.{i};" for i in C])

    def normalise(self):
        """Count places from the leftmost node, as p.3, or P.3 if this goes top-down. A box that's wider than its
        column takes up more of them."""
        vm, s, S, m, n, bw, gc = self.vm, self.s, self.S, self.m, self.n, self.bw, self.gc
        A = range(-FAR, FAR + 1)
        N, R, P = range(NODES), range(RANKS), range(PLACES)
        more = {}  # (how many places, column): boxes
        for i in self.columns:
            for b in range(BOXES):
                extra = math.ceil((BOX_MIN + b * BOX_STEP + GAP) / self.pitch[i]) - 1
                if extra > 0:
                    more.setdefault((extra, i), []).append(bw[b])
        limit = PLACES - 1
        vm.lookup("left", [*[f"sub {S[v]} m.u' {c(bs)} gc.{i} by {m[min(limit, max(0, x - v))]};" for (x, i), bs in more.items() for v in A],
                           *[f"sub [{s[v]} {S[v]}] m.u' by {m[max(0, -v)]};" for v in A], "sub m.u' by m.0;"],
                  see=[*s.values(), *S.values(), *m.all, *bw.all, *gc.set], flat=True)
        most = FAR + max(x for x, _ in more)
        self.highest("leftmost", [[m[v] for v in range(most + 1)]])
        self.p, self.P = {v: f"p.{v}" for v in P}, {v: f"P.{v}" for v in P}
        self.regs([*self.p.values(), *self.P.values()])
        vm.lookup("place", [f"sub {x[v]}' {m[w]} by {y[min(limit, v + w)]};" for x, y in ((s, self.p), (S, self.P)) for v in A for w in range(most + 1) if v + w >= 0],
                  see=[*s.values(), *S.values(), *m.all])
        # The last place that's used, and the last rank
        self.wide, self.deep = {v: f"wide.{v}" for v in P}, {v: f"deep.{v}" for v in R}
        self.wideT, self.deepT = {v: f"wideT.{v}" for v in P}, {v: f"deepT.{v}" for v in R}
        self.regs([*self.wide.values(), *self.deep.values(), *self.wideT.values(), *self.deepT.values()])
        both = [*self.p.values(), *self.P.values()]
        vm.lookup("right", [*[f"sub {self.P[v]} {c(m.all)}' {c(bs)} gc.{i} by {m[min(limit, v + x)]};" for (x, i), bs in more.items() for v in P],
                            *[f"sub [{self.p[v]} {self.P[v]}] {c(m.all)}' by {m[v]};" for v in P]], see=[*both, *m.all, *bw.all, *gc.set], flat=True)
        self.highest("rightmost", [[m[v] for v in P]], both=False)
        vm.lookup("wide", [f"sub m.{v} av1' by wide.{v};" for v in P], see=[*m.all, "av1"], flat=True)
        vm.lookup("rank", [f"sub {self.rank[r]} {c(m.all)}' by {m[r]};" for r in R], see=[*n.values(), *m.all])
        self.highest("deepest", [[m[v] for v in R]])
        vm.lookup("deepest_rank", [f"sub m.{r} av2' by deep.{r};" for r in R], see=[*m.all, "av2"], flat=True)
        ends = [*self.wide.values(), *self.deep.values()], [*self.wideT.values(), *self.deepT.values()]
        vm.lookup("ends", f"sub {c([*self.P.values(), *ends[1]])} [{' '.join(ends[0])}]' by [{' '.join(ends[1])}];", see=[*both, *ends[0], *ends[1]])

    def boxes(self):
        """Which mention of a node draws its box: the first one with a label, or else the very first."""
        vm, qa, n = self.vm, self.qa, self.n
        N, R = range(NODES), range(RANKS)
        lb = self.lb = {(k, x): f"lb.{k}.{x}" for k in N for x in "uLadyc"}
        self.sp, self.bw = sp, bw = vm.reg("sp", ALL_SHAPES), vm.reg("bw", range(BOXES))
        size = self.size = {(i, k, v): f"y{i}.{k}.{v}" for i in (1, 2) for k in N for v in ["u", *range(DIGIT)]}
        self.regs(["lb.u", *lb.values(), *size.values()])
        vm.lookup("mk_box", "sub m.u by m.u lb.u sp.u bw.u gc.u gg.u;")
        labels = [qa[x] for x in INSIDE]
        vm.lookup("shape", [f"sub sp.u' [qa.l{x} qa.m{x}{' qa.mA' if x == 'R' else ''}] by sp.{x};" for x in SHAPES], see=[*sp.all, *labels])
        node = {k: c(n[k, r] for r in R) for k in N}
        vm.lookup("whose", [rule for k in N for rule in (f"sub {node[k]} lb.u' sp.u cp by {lb[k, 'c']};", f"sub {node[k]} lb.u' sp.u by {lb[k, 'u']};", f"sub {node[k]} lb.u' by {lb[k, 'L']};")],
                  see=[*n.values(), *sp.all, "lb.u", "cp"])
        for k in N:
            mine = {x: lb[k, x] for x in "uLady"}
            vm.lookup(f"newest{k}", f"rsub {mine['L']}' [{mine['L']} {mine['y']}] by {mine['y']};", see=[mine["L"], mine["y"]])
            vm.lookup(f"ahead{k}", f"rsub {mine['u']}' [{mine['L']} {mine['a']}] by {mine['a']};", see=list(mine.values()))
            vm.lookup(f"draws{k}", [f"sub [{mine['L']} {mine['y']}] {mine['u']}' by {mine['y']};",
                                    f"ignore sub {c(mine.values())} {mine['u']}';", f"sub {mine['u']}' by {mine['d']};"], see=list(mine.values()), far=True)
        self.L, self.d = c(lb[k, "L"] for k in N), c(lb[k, "d"] for k in N)
        every_lb = ["lb.u", *lb.values()]
        vm.lookup("again", f"sub {c(lb[k, 'y'] for k in N)} {c(sp.set)}' by sp.u;", see=[*sp.all, *every_lb])
        vm.lookup("bare", [f"rsub qa.i' [qa.j {self.d[1:]} by qa.j;", f"rsub qa.i' [qa.g {self.L[1:]} by qa.g;"], see=["qa.i", "qa.j", "qa.g", *every_lb])
        self.regs(["xa", "xb", "yy", "xc", "bx", "hw", "xo", "ua", "ub", "uy", "uo", "us", "ul", "uq", "xr", "hl", "hr", "rl", "rr", "kt.u", "kr.u", *(f"kr.n{i}" for i in range(GROUPS)), "sw.u", *(f"bx.{g + 1}" for g in range(GROUPS))])
        vm.lookup("mk_front", [f"sub {x} by xa xb yy xc bx hw {x};" for x in self.ids], run=False)
        vm.lookup("fronts", [f"ignore sub [qa.g qa.j] {c(self.ids)}';", f"sub {c(self.ids)}' lookup mk_front [qa.g qa.j];"], see=qa.set, letters=True)
        vm.lookup("mk_text", [f"sub {x} by xa xb yy xo hw {x};" for x in self.typed], run=False)
        words = self.words = c(qa[x] for x in ON_ARROWS)
        vm.lookup("texts", [f"ignore sub {words} {c(self.typed)}';", f"sub {c(self.typed)}' lookup mk_text {words};"], see=qa.set, letters=True)
        title = c(qa[x] for x in TITLE)
        vm.lookup("mk_title", [f"sub {x} by kt.u kr.u sw.u hl {x};" for x in self.typed], run=False)
        vm.lookup("titles", [f"ignore sub {title} {c(self.typed)}';", f"sub {c(self.typed)}' lookup mk_title {title};"], see=qa.set, letters=True)

    def measure(self):
        """Letters that will show become label letters, L.x in a box and E.x on an arrow, each with two counters after
        it, that add up how wide the label is so far. The rest vanish. A space has no width of its own, for
        Safari's sake (see quiet_spaces), so the letter before it is wider."""
        vm, qa = self.vm, self.qa
        labels = [qa[x] for x in INSIDE]
        self.regs(["st.L", "st.E"])
        title, named = c(qa[x] for x in TITLE), {k: g for k, g in self.sg.items() if k[1] and k[1][-1]}
        vm.lookup("show_t", f"sub [st.E {c(named.values())[1:]} {title}' by st.E;", see=["st.E", *(qa[x] for x in TITLE), *self.sg.values()])
        vm.lookup("show_e", f"rsub {self.words}' {c(['st.E', *self.n.values()])} by st.E;", see=[*(qa[x] for x in ON_ARROWS), "st.E", *self.n.values()])  # if it leads somewhere
        vm.lookup("show", [f"sub [st.L {self.L[1:]} {c(labels)}' by st.L;", "sub qa.j' by st.L;"],
                  see=["lb.u", *self.lb.values(), *labels, "qa.j", "st.L"])
        width, into = {}, {}
        chars = {x: ch for ch, x in reversed(vm.cmap.items())}
        blanks = {*vm.blanks, *self.breaks, *(x for x, ch in self.codes.items() if ch in vm.blanks)}
        chars |= {x: chars[ch] for x, ch in self.codes.items()} | {x: "" for x in (*self.breaks, *self.tags)}
        gap = max(1, round(vm.space / UNIT))
        for kind, scale in (("L", 1), ("E", .88)):
            for spaced in ("", "_"):
                table = {}
                for x, ch in chars.items():
                    real = vm.w(vm.g(ch)) * scale if ch and x not in blanks else 0
                    w = max(1, round(real / UNIT)) if real else 0
                    draw = self.copy(vm.g(ch), scale, (w * UNIT - real) / 2) if real else None
                    table[x] = y = vm.glyph(f"{kind}{spaced}.{x}", draw, (w + (gap if spaced else 0)) * UNIT)
                    width[y] = w + (gap if spaced else 0)
                into[kind, spaced] = table
                vm.follow(table.values())
                vm.lookup(f"to_{kind}{spaced}", f"sub [{' '.join(table)}] by [{' '.join(table.values())}];", run=False)
        typed, blank, spaces, hard = c(self.typed), c(blanks), c(blanks - {*self.breaks}), c(self.breaks)
        solid = c(x for x in self.typed if x not in blanks)
        vm.lookup("letters", [f"sub {solid}' lookup to_L st.L {spaces} st.L {hard};", f"sub {solid}' lookup to_L_ st.L {spaces} st.L;", f"sub {typed}' lookup to_L st.L;",
                              f"sub {solid}' lookup to_E_ st.E {blank} st.E;", f"sub {typed}' lookup to_E st.E;", f"sub {typed}' lookup hide {c(qa.set)};"],
                  see=["st.L", "st.E", *qa.set], letters=True)
        shown = {kind: [y for (k, _), table in into.items() if k == kind for y in table.values()] for kind in "LE"}
        every = c([*shown["L"], *shown["E"]])
        by_width = {}
        for x, w in width.items():
            by_width.setdefault(w, []).append(x)
        mf = {(f, k): f"mf.{f}.{k}" for f in range(FINE) for k in (0, 1, 2)}
        mc = vm.reg("mc", range(COARSE))
        self.regs(mf.values())
        for w in by_width:
            vm.lookup(f"add_w{w}", [f"sub st.{kind} by mf.{w % FINE}.{w // FINE} mc.u;" for kind in "LE"], run=False)
        vm.lookup("weigh", [f"sub {c(xs)} [st.L st.E]' lookup add_w{w};" for w, xs in by_width.items()], see=["st.L", "st.E"], letters=True)
        # mf.7.1: seven, and carry one
        rules = [f"sub {c(mf[f, k] for k in (0, 1, 2))} {every} {mf[w, k]}' by {mf[(f + w) % FINE, k + (f + w) // FINE]};"
                 for w in range(FINE) for k in (0, 1) for f in range(FINE)]
        vm.lookup("fine", rules, see=mf.values(), letters=True)
        carry = [c(mf[f, k] for f in range(FINE)) for k in (0, 1, 2)]
        vm.lookup("coarse", [*[f"sub mc.{m} {every} {carry[k]} mc.u' by mc.{min(COARSE - 1, m + k)};" for m in range(COARSE) for k in (0, 1, 2)],
                             *[f"sub {carry[k]} mc.u' by mc.{k};" for k in (0, 1, 2)]], see=[*mf.values(), *mc.all], letters=True)
        vm.lookup("cut_registers", f"sub {c([*mf.values(), mc[COARSE - 1]])} by jk;", run=False)
        vm.lookup("cut_letter", f"sub {every} by {self.hid};", run=False)
        vm.lookup("cut", [f"sub {every}' lookup cut_letter {c(mf.values())}' lookup cut_registers {mc[COARSE - 1]}' lookup cut_registers;"], see=[*mf.values(), *mc.set], letters=True)
        self.t, self.e = t, e = vm.reg("t", range(COARSE * FINE)), vm.reg("e", range(COARSE * FINE))
        total = lambda m, f: min(COARSE * FINE - 1, m * FINE + f)  # noqa
        self.lines(into, shown, mf, mc, total)

    def lines(self, into, shown, mf, mc, total):
        """Break long labels. So far each letter knows how far it is from the start of the label. A line can end after
        a word, wb, has to end at a <br>, wk, and ends at the end, we. In front of each word it says which line this is
        and where it started, ws.2.13, and wn is the same where a new one starts. The breaks belong to the letter in
        front of the space, since Safari doesn't let anything that comes from a space move the pen. Labels on arrows only
        get more than one line left to right, where the row is tall enough: xO, wl.2.13 and wo.2.13 are xo, ws and wn for those."""
        vm, sp, t, e = self.vm, self.sp, self.t, self.e
        M, digits = range(COARSE), c(mf.values())
        wb, wk, we = ([f"{x}.{m}" for m in M] for x in ("wb", "wk", "we"))
        second, second_new = [f"ws.2.{m}" for m in M], [f"wn.2.{m}" for m in M]
        thin, thin_new = [f"wl.2.{m}" for m in M], [f"wo.2.{m}" for m in M]
        states, new = ["ws.u", "ws.1", "ws.D", "ws.3", *second, "wl.1", *thin], ["wn.3", *second_new, *thin_new]
        self.regs([*wb, *wk, *we, *states, *new, "nl", "ng", "xO"])
        vm.lookup("sideways", f"sub xo' {c(self.s.values())} by xO;", see=["xo", *self.s.values(), *self.S.values()])
        vm.lookup("mk_wb", [f"sub mc.{m} by wb.{m} ws.u;" for m in M], run=False)
        vm.lookup("mk_wk", [f"sub mc.{m} by wk.{m} ws.u;" for m in M], run=False)
        vm.lookup("mk_we", [f"sub mc.{m} by we.{m};" for m in M], run=False)
        spaced, breaks, label = c(x for k in "LE" for x in into[k, "_"].values()), c(into[k, ""][x] for k in "LE" for x in self.breaks), c([*shown["L"], *shown["E"]])
        vm.lookup("stops", [f"sub {spaced} {digits} {c(mc.set)}' lookup mk_wb {label};", f"sub {breaks} {digits} {c(mc.set)}' lookup mk_wk {label};",
                            f"ignore sub {c(mc.set)}' {label};", f"sub {label} {digits} {c(mc.set)}' lookup mk_we;"], see=[*mf.values(), *mc.set], letters=True)
        upto = lambda m: c(x[v] for x in (wb, wk, we) for v in range(min(COARSE, m + 1)))  # noqa: what comes next ends there at most
        soft, stop, others = c(wb), c([*wb, *wk]), c(x for x in sp.all if x != "sp.D")
        rules = []
        for before, wide, state in ((others, WRAP, "ws.1"), ("ws.1", WRAP, "ws.1"), ("sp.D", WRAP_DIAMOND, "ws.D"), ("ws.D", WRAP_DIAMOND, "ws.D"), ("xO", WRAP_ARROW, "wl.1"), ("wl.1", WRAP_ARROW, "wl.1")):
            rules.append(f"sub {before} {soft} ws.u' {upto(wide)} by {state};")
            rules += [f"sub {before} {stop} ws.u' by wn.3;"] if state == "ws.D" else [f"sub {before} [{wb[m]} {wk[m]}] ws.u' by {(thin_new if state == 'wl.1' else second_new)[m]};" for m in M]
        for old, fresh, wide in ((second, second_new, WRAP), (thin, thin_new, WRAP_ARROW)):
            rules += [f"sub [{old[m]} {fresh[m]}] {soft} ws.u' {upto(m + wide)} by {old[m]};" for m in M]
        rules += [f"sub {c([*second, *second_new, *thin, *thin_new])} {stop} ws.u' by wn.3;", f"sub [ws.3 wn.3] {stop} ws.u' by ws.3;"]
        vm.lookup("wrap", rules, see=[*sp.all, *wb, *wk, *we, *states, *new, "xo", "xO", "hl"])
        # How wide is each line? That's where it ends minus where the one before it did, and minus a space
        F = range(FINE)
        lf, lg, lm, df, dm = [f"lf.{f}" for f in F], [f"lh.{f}" for f in F], [f"lm.{m}" for m in M], {(f, b): f"df.{f}.{b}" for f in F for b in (0, 1, 2)}, [f"dm.{m}" for m in M]
        self.regs([*lf, *lg, *lm, *df.values(), *dm])
        at = {f: c(mf[f, k] for k in (0, 1, 2)) for f in F}
        vm.lookup("line_f", [r for f in F for r in (f"sub {at[f]}' {soft} {c(new)} by {lg[f]};", f"sub {at[f]}' {c(wk)} {c(new)} by {lf[f]};", f"sub {at[f]}' {c(we)} by {lf[f]};")],
                  see=[*mf.values(), *wb, *wk, *we, *states, *new])
        vm.lookup("new_line", [f"sub {soft} {c(new)}' by ng;", f"sub {c(wk)} {c(new)}' by nl;"], see=[*wb, *wk, *states, *new])
        vm.lookup("line_m", [f"sub [{' '.join([*wb, *wk])}]' [nl ng] by [{' '.join([*lm, *lm])}];", f"sub [{' '.join(we)}]' by [{' '.join(lm)}];"], see=[*wb, *wk, *we, *states, "nl", "ng"])
        gap = max(1, round(vm.space / UNIT))
        less = lambda d: df[d % FINE, -(d // FINE)]  # noqa
        ends = [*[(x, f, 0) for f, x in enumerate(lf)], *[(x, f, gap) for f, x in enumerate(lg)]]
        differ = lambda a: "[{}]' by [{}]".format(" ".join(x for x, f, g in ends), " ".join(less(f - g - a) for x, f, g in ends))  # noqa
        first, second = differ(0).split("' ")
        vm.lookup("minus_f", [f"rsub [hw hl] {first}' {second};", *["rsub [{} {}] {}' {};".format(lf[a], lg[a], *differ(a).split("' ")) for a in F], f"rsub {first}' {second};"], see=[*lf, *lg, *df.values(), "hw", "hl"])
        vm.lookup("minus_m", [f"rsub [hw hl] [{' '.join(lm)}]' by [{' '.join(dm)}];", *["rsub {} [{}]' by [{}];".format(lm[a], " ".join(lm[a:]), " ".join(dm[:COARSE - a])) for a in M], f"rsub [{' '.join(lm)}]' by [{' '.join(dm)}];"], see=[*lm, *dm, "hw", "hl"])
        vm.lookup("borrow", ["sub {} [{}]' by [{}];".format(c(df[f, b] for f in F), " ".join(dm[b:]), " ".join(dm[:COARSE - b])) for b in (1, 2)], see=[*df.values(), *dm])
        vm.lookup("sum", [f"sub {c(df[f, b] for b in (0, 1, 2))} {dm[m]}' by t.{total(m, f)};" for f in F for m in M], see=[*df.values(), *dm])
        vm.lookup("sum_e", f"sub {c(shown['E'])} [{' '.join(t.set)}]' by [{' '.join(e.set)}];", see=t.set, letters=True)
        # After each line the pen goes back to the middle, and at the end to the start of everything
        BQ = range(BOXES)
        bq = self.bq = [f"bq.{q}" for q in BQ]  # the box it needs, in labels of more than one line
        self.regs([*bq, "rw", "rc", "rb", "ra"])
        steps = {x: bq[min(BOXES - 1, math.ceil(x * UNIT / BOX_STEP))] for x in t.states}
        vm.lookup("mk_line", [f"sub {k}.{x} by {k}.{x} {steps[x]} rw;" for k in "te" for x in t.states], run=False)
        vm.lookup("mk_last", [f"sub {k}.{x} by {k}.{x} {steps[x]} rw rc rb ra {self.bk};" for k in "te" for x in t.states], run=False)
        vm.lookup("mk_only", [f"sub {x} by {x} rw rc rb ra {self.bk};" for x in [*t.set, *e.set]], run=False)
        long = c([*t.set, *e.set])
        vm.lookup("mk_back", [f"sub {long}' lookup mk_line [nl ng];", f"sub [nl ng] {long}' lookup mk_last;", f"sub {long}' lookup mk_only;"], see=[*t.set, *e.set, "nl", "ng"])
        vm.lookup("mk_start", ["sub nl by nl hw;", "sub ng by ng hw;"])
        vm.lookup("widest", [f"rsub [{' '.join(bq)}]' {c([*bq, 'av1'])} by [{' '.join(bq)}];", *[f"rsub {c(bq[:q])}' [nl ng] {bq[q]} by {bq[q]};" for q in BQ if q]], see=[*bq, "nl", "ng", "av1"])  # most have one line
        vm.lookup("taller", [f"sub sp.{x}' [nl ng]{' [nl ng]' if x not in 'DY' else ''} by sp.{y};" for x, y in {**TALLER, "C": TALLER["S"]}.items()], see=[*sp.all, "nl", "ng", "xO"])
        vm.lookup("sideways_back", "sub xO by xo;")
        self.regs(["u2", "u3"])
        for n in (2, 3):
            vm.mover(f"up{n}", 0, LEADING * (n - 1) / 2)
            vm.mover(f"up{n}.all", 0, LEADING * (n - 1))
            vm.lookup(f"mk_up{n}", f"sub hw by u{n} hw;", run=False)
        vm.lookup("ups", ["ignore sub [nl ng] hw';", "sub hw' lookup mk_up3 [nl ng] hw [nl ng];", "sub hw' lookup mk_up2 [nl ng];"], see=["hw", "nl", "ng", "rc"])
        vm.mover("newline", 0, MIDDLE - LEADING)
        vm.mover("newline.gap", -gap * UNIT, MIDDLE - LEADING)
        # What's been used only makes the way longer for everyone who comes after
        vm.lookup("used_up", f"sub {c([*mf.values(), *mc.set, *wb, *wk, *states, *df.values()])} by jk;")
        vm.lookup("sweep_letters", [f"sub {x} jk jk by {x};" for x in [*shown["L"], *shown["E"]]])

    def sizes(self):
        """Room for the longest label on an arrow, and the size of the boxes at the ends of each arrow."""
        vm, sp, bw, gg, e, lg, lb = self.vm, self.sp, self.bw, self.gg, self.e, self.lg, self.lb
        N, B = range(NODES), range(BOXES)
        def room(v):
            return min([i for i, w in enumerate(LABEL) if i and v * UNIT + 500 <= w] or [len(LABEL) - 1])
        def hole(v):
            return min(lg.states[-1], math.ceil((v * UNIT + 400) / HOLE_STEP))
        n = [*self.n.values()]
        widest = lambda f: {i: c(x) for i in range(BOXES + 9) if (x := [b for q, b in enumerate(self.bq) if f(q * BOX_STEP // UNIT) == i])}  # noqa: if there's more than one line
        vm.lookup("hole", [*[f"sub lg.u' {c(e.set)} {bs} by lg.{i};" for i, bs in widest(hole).items()],
                           *[f"sub lg.u' {c(e[v] for v in e.states if hole(v) == i)} by lg.{i};" for i in lg.states if any(hole(v) == i for v in e.states)], "sub lg.u' by lg.0;"], see=[*lg.all, *e.set, *n, *self.bq])
        self.widest = widest
        vm.lookup("long", [*[f"sub gg.u' {c(e[v] for v in e.states if room(v) == i)} by gg.{i};" for i in range(1, len(LABEL))], "sub gg.u' by gg.0;"], see=[*gg.all, *e.set, *n, *self.sg.values()])
        self.highest("longest", [gg.set[:len(LABEL)]])
        # Everyone who mentions a node hears how big its box is. Top-down that's 1 if it's a tall one, 2 if it's a pointed
        # one, plus 3 for each half place it needs on top of its own.
        size, P, p = self.size, [*self.P.values()], [*self.p.values()]
        for i in (1, 2):
            vm.lookup(f"mk_size{i}", [f"sub {lb[k, x]} by {lb[k, x]} {' '.join(size[j, k, 'u'] for j in range(1, i + 1))};" for k in N for x in "uLadyc"], run=False)
        known = c(lb.values())
        vm.lookup("mk_size", [f"sub {c(P)} {known}' lookup mk_size1;", f"sub {known}' lookup mk_size2;"], see=[*P, *p, *lb.values()])
        first, second = (" ".join(size[i, k, "u"] for k in N) for i in (1, 2))
        told = lambda i, v: " ".join(size[i, k, v] for k in N)  # noqa
        draws = c(lb[k, x] for k in N for x in "Ld")
        more = {}  # (half places, column): boxes
        for i in self.columns:
            for b in B:
                more.setdefault((max(0, math.ceil((BOX_MIN + b * BOX_STEP + 400) / self.pitch[i]) - 1), i), []).append(bw[b])
        pointed, high = c(["sp.D", f"sp.{TALLER['D']}"]), c(f"sp.{x}" for y, x in TALLER.items() if y != "D")
        vm.lookup("say1", [*[f"sub {c(P)} {draws} [{first}]' {shape} {c(bs)} gc.{i} by [{told(1, 3 * min(x, DIGIT // 3 - 1) + kind)}];" for (x, i), bs in more.items() if x for kind, shape in ((2, pointed), (1, high), (0, c(sp.all)))],
                           *[f"sub {c(P)} {draws} [{first}]' {shape} by [{told(1, kind)}];" for shape, kind in ((pointed, 2), (f"sp.C bw.{CIRCLE}", 2), (high, 1))], f"sub {c(P)} {draws} [{first}]' by [{told(1, 0)}];",
                           *[f"sub {draws} [{first}]' {c(sp.all)} {c(bw[b] for b in B if b // DIGIT == v)} by [{told(1, v)}];" for v in sorted({b // DIGIT for b in B})]],
                  see=[*P, "lb.u", *lb.values(), *(size[1, k, v] for k in N for v in ["u", *range(DIGIT)]), *sp.all, *bw.all, *self.gc.set])
        vm.lookup("say2", [f"sub {c(p)} {draws} [{second}]' {c(bw[b] for b in B if b % DIGIT == v)} by [{told(2, v)}];" for v in range(DIGIT)],
                  see=[*p, "lb.u", *lb.values(), *(size[2, k, v] for k in N for v in ["u", *range(DIGIT)]), *bw.all, *P])
        for k in N:
            self.spread(f"hear1.{k}", size[1, k, "u"], [size[1, k, v] for v in range(DIGIT)])
            self.spread(f"hear2.{k}", size[2, k, "u"], [size[2, k, v] for v in range(DIGIT)])

    def spots_for_labels(self):
        """Where the label of an arrow goes. If it passes other ranks it's in its lane, unless another arrow from the
        same box takes that one too. Otherwise it's right above the box it points to, unless others point there as well,
        so that it could be about any of them. Then it's at the start, if that's the only arrow that starts there.
        If there's no good place left it's at the start too. Arrows that go past a label leave a hole for it."""
        vm, n, er, lg, gg, rh, t1 = self.vm, self.n, self.er, self.lg, self.gg, self.rh, self.t1
        N, R = range(NODES), range(RANKS)
        # tk.3: its label is above node 3. tK.3: that, to the left of an arrow going up from there. tl.3: in its lane.
        # tz.3: at its start. tw.3: that, to the left of an arrow coming up to there. tn.3: it has none. tB, tZ, tW and tH
        # are the last four, with a hole for the label above node 3.
        tk, tK, tl, tz, tw, tn, tB, tZ, tW, tH, tm = (one_each := [{k: f"{x}.{k}" for k in N} for x in "tk tK tl tz tw tn tB tZ tW tH tm".split()])
        # Until that's clear: tk.3.1 has a label and comes from node 1. ts: others go to node 3 too. tS: and others leave
        # node 1 too. tm: there's another one in its lane, so it goes above the box if there's nothing there yet. tw: at its
        # start, next to one coming up. tu.3.1: goes up from node 1 to node 3.
        pairs = {x: {(k, j): f"{x}.{k}.{j}" for k in N for j in N if j != k} for x in ("tk", "tl", "tm", "tn", "ts", "tS", "tw", "tu")}
        tu = {j: f"tu.{j}" for j in N}
        self.regs([g for x in [*one_each, tu, *pairs.values()] for g in x.values()])
        glyphs = lambda *xs: [g for x in xs for g in x.values()]  # noqa
        self.here, self.hole, self.inlane, self.late, self.leftish = glyphs(tk, tK), glyphs(tB, tZ, tW, tH), glyphs(tl, tB), glyphs(tz, tZ, tw, tW), glyphs(tK)
        self.tk = [*glyphs(tk, tK, tl, tz, tw, tn, tB, tZ, tW, tH, tu, pairs["tu"]), "hm.u", *rh.values()]
        slot, labelled, any_ = c(["hm.u", *rh.values()]), c(lg[i] for i in lg.states if i), c(gg.set)
        node = {k: c(n[k, r] for r in R) for k in N}
        rules = []
        for k in N:
            rules += [f"sub er.1 {slot}' {labelled} {any_} {node[k]} by {tk[k]};", f"sub {c(er[d] for d in er if d > 1)} {slot}' {labelled} {any_} {node[k]} by {tl[k]};",
                      f"sub {c(er[d] for d in er if d > 0)} {slot}' lg.0 {c(gg[i] for i in range(1, len(LABEL)))} {node[k]} by {tn[k]};"]
        vm.lookup("arrives_at", rules, see=[*er.values(), "hm.u", *rh.values(), *lg.all, *gg.set, *n.values()])
        vm.lookup("up_from", [f"sub {node[j]} | {c(er[d] for d in er if d < 0)} {slot}' by {tu[j]};" for j in N], see=[*n.values(), *er.values(), "hm.u", *rh.values()], flat=True)
        vm.lookup("up_to", ["sub [{}]' {} by [{}];".format(" ".join(tu[j] for j in N if j != k), node[k], " ".join(pairs["tu"][k, j] for j in N if j != k)) for k in N], see=[*n.values(), *tu.values()])
        turn = lambda x, y, j: (f"[{' '.join(x[k] for k in N if k != j)}]", f"[{' '.join(pairs[y][k, j] for k in N if k != j)}]")  # noqa
        vm.lookup("starts_at", ["sub {} | {}' by {};".format(node[j], *turn(x, y, j)) for j in N for x, y in ((tk, "tk"), (tl, "tl"), (tn, "tn"))], see=[*n.values(), *glyphs(tk, tl, tn)], flat=True)
        into = lambda k, *kinds: [pairs[x][k, j] for x in kinds for j in N if j != k]  # noqa
        out_of = lambda j, *kinds: [pairs[x][k, j] for x in kinds for k in N if j != k]  # noqa
        for name, those, alone, not_alone, others in (("shared", into, "tk", "ts", ("tl", "tn")), ("several", out_of, "ts", "tS", ("tk", "tl", "tn"))):
            for k in N:
                every, a, b = those(k, alone, not_alone, *others), " ".join(those(k, alone)), " ".join(those(k, not_alone))
                vm.lookup(f"{name}{k}", f"sub {c(every)} [{a}]' by [{b}];", see=every)
                vm.lookup(f"{name}{k}_b", f"rsub [{a}]' {c(every)} by [{b}];", see=every)
        for k in N:
            vm.lookup(f"taken{k}", f"sub {c(into(k, 'tS'))} [{' '.join(into(k, 'tS'))}]' by [{' '.join(into(k, 'ts'))}];", see=into(k, "tS"))
        for j in N:  # labels at the start of arrows from j, and an arrow that comes up to j
            see, up, a, b = [*out_of(j, "ts", "tw"), *into(j, "tu")], c(into(j, "tu")), " ".join(out_of(j, "ts")), " ".join(out_of(j, "tw"))
            vm.lookup(f"next_to_up{j}", f"sub {up} [{a}]' by [{b}];", see=see)
            vm.lookup(f"next_to_up{j}_b", f"sub [{a}]' {up} by [{b}];", see=see)
        # tj.1.2: an arrow from node 1 whose lane is two half places aside. tq: and so does another one.
        tj, tq = ({(j, o): f"{x}.{j}.{sign(o)}" for j in N for o in t1} for x in ("tj", "tq"))
        self.regs([*tj.values(), *tq.values()])
        lanes = lambda x, j: f"[{' '.join(t1[o] if x is t1 else x[j, o] for o in t1)}]"  # noqa
        vm.lookup("lane_from", [f"sub {node[j]} | {c(er[d] for d in er if d > 1)} {lanes(t1, j)}' by {lanes(tj, j)};" for j in N], see=[*n.values(), *er.values(), *t1.values()], flat=True)
        for j in N:
            vm.lookup(f"same_lane{j}", [r for o in t1 for r in (f"sub [{tj[j, o]} {tq[j, o]}] {tj[j, o]}' by {tq[j, o]};", f"sub {tj[j, o]}' {tj[j, o]} by {tq[j, o]};")], see=[x[j, o] for x in (tj, tq) for o in t1])
        vm.lookup("not_there", f"sub {c(tq.values())} [{' '.join(pairs['tl'].values())}]' by [{' '.join(pairs['tm'].values())}];", see=glyphs(tj, tq, pairs["tl"]), flat=True)
        vm.lookup("lane_back", [f"sub {lanes(x, j)} by {lanes(t1, j)};" for x in (tj, tq) for j in N])
        vm.lookup("decide", [f"sub {c(into(k, *x.split()))} by {y[k]};" for x, y in (("tk tS", tk), ("ts", tz), ("tw", tw), ("tl", tl), ("tm", tm), ("tn", tn)) for k in N])
        for k in N:
            vm.lookup(f"free{k}", f"rsub {tm[k]}' {tk[k]} by {tl[k]};", see=[tk[k], tm[k]])
            vm.lookup(f"claim{k}", [f"sub {tk[k]} {tm[k]}' by {tl[k]};", f"sub {tm[k]}' by {tk[k]};"], see=[tk[k], tm[k]])
            up, see = c(out_of(k, "tu")), [*out_of(k, "tu"), tk[k], tK[k]]
            vm.lookup(f"leftish{k}", f"sub {up} {tk[k]}' by {tK[k]};", see=see, flat=True)
            vm.lookup(f"leftish{k}_b", f"sub {tk[k]}' {up} by {tK[k]};", see=see)
            before, after = f"[{tn[k]} {tl[k]} {tz[k]} {tw[k]}]", f"[{tH[k]} {tB[k]} {tZ[k]} {tW[k]}]"
            by, see = f"[{tk[k]} {tK[k]} {after[1:]}", [x[k] for x in (tk, tK, tl, tz, tw, tn, tB, tZ, tW, tH)]
            vm.lookup(f"leave{k}", f"sub {by} {before}' by {after};", see=see)
            vm.lookup(f"leave{k}_b", f"rsub {before}' {by} by {after};", see=see)
        low, high = (f"[{' '.join(xs)}]" for xs in (gg.set[1:len(LABEL)], gg.set[len(LABEL):]))
        vm.lookup("room_ahead", f"sub {any_} {c(self.late)} {low}' by {high};", see=[*gg.all, *self.late])
        self.highest("rooms_ahead", [gg.set])
        for a, b in dict(xa="ua", xb="ub", yy="uy").items():
            vm.lookup(f"up_{a}", f"sub {a} by {b};", run=False)
        for b in ("uo", "us", "ul", "uq", "xr"):
            vm.lookup(f"up_{b}", f"sub xo by {b};", run=False)
        move = "xa' lookup up_xa xb' lookup up_xb yy' lookup up_yy xo' lookup"
        vm.lookup("turn", [f"sub {c(er[d] for d in er if d < 0)} {move} up_uo;", f"sub er.0 {move} up_us;", f"sub {c(self.inlane)} {move} up_ul;", f"sub {c(self.late)} {move} up_uq;",
                           f"sub {c(self.leftish)} xa xb yy xo' lookup up_xr;"],
                  see=[*er.values(), *self.inlane, *self.late, *self.leftish, "xa", "xb", "yy", "xo", "xc"], flat=True)
        # More than one line: in the middle of the arrow, or all of them above it, or below
        vm.lookup("raise", ["sub ul [u2 u3]' by [up2.all up3.all];", "sub [uo us] [u2 u3]' by [jk jk];", "sub [u2 u3]' by [up2 up3];"], see=["ul", "uo", "us", "xo", "xr", "uq", "xc", "u2", "u3"])

    def widths(self):
        """Left to right. The start of the text keeps the books: a list of all ranks that hears how wide each of them is, and
        how much room there has to be for labels after it, and then adds up where each one starts. Whatever has to go there
        asks for that number. xh.3.2 and xl.3.5: rank 3 starts 2 * 16 + 5 steps from the left. cw.3.1: how wide it is.
        gt.3.2: the room for labels in the gap after it, behind the bends. gl.3.2: in front of them."""
        vm, n, bw, gc, e, rank = self.vm, self.n, self.bw, self.gc, self.e, self.rank
        R, B, I, J, last = range(RANKS), range(BOXES), range(len(WIDE)), range(1, len(ROOM)), RANKS - 1
        every_n, every_p, every_P = [*n.values()], [*self.p.values()], [*self.P.values()]
        xh, xl = ({(r, v): f"{x}.{r}.{v}" for r in R for v in (["u", *range(size)] if r else [0])} for x, size in (("xh", HIGH), ("xl", ONES)))
        bh, bl = ({(r, v): f"{x}.{r}.{v}" for r in R if r for v in range(size)} for x, size in (("bh", HIGH), ("bl", ONES)))
        cw, cv = ({(r, i): f"{x}.{r}.{i}" for r in R for i in ["u", *I]} for x in ("cw", "cv"))  # cv: at a box, which is where it comes from
        gt, gl = ({(r, j): f"{x}.{r}.{j}" for r in R[:-1] for j in ["u", *J]} for x in ("gt", "gl"))
        self.xh, self.xl, self.cw, self.gt, self.gl = xh, xl, cw, gt, gl
        self.wide_as = {i: c(cw[r, i] for r in R) for i in I}
        self.tail_of, self.lead_of = ({j: c([*([n] if not j else []), *(x[r, j or "u"] for r in R[:-1])]) for j in (0, *J)} for x, n in ((gt, "gt.n"), (gl, "gl.n")))
        weight = lambda i, j, k: (WIDE[i] + SWING + TAIL[j] + LEAD[k]) // STEP  # noqa
        w = {weight(i, j, k): None for i in I for j in (0, *J) for k in (0, *J)}
        w = {x: f"w.{x}" for x in sorted(w)}
        b1, b0 = [f"b1.{h}" for h in range(HIGH)], {(v, x): f"b0.{v}{x}" for v in range(ONES) for x in ("", "c")}  # c: carry one
        self.regs([*(g for group in (xh, xl, bh, bl, cw, cv, gt, gl, w, b0) for g in group.values()), *b1, "b1.u", "b0.u", "w.u", "nh", "gt.n", "gl.n"])
        first = lambda x, r: x[r, "u"] if r else x[0, 0]  # noqa

        vm.lookup("mk_pen", [f"sub {x} by {x} ga gb gy rt za zb {self.bk};" for x in gc.all], run=False)
        vm.lookup("pens", f"sub {c(self.lg.set)} {c(self.gg.all)} {c(gc.all)}' lookup mk_pen;", see=[*self.lg.all, *self.gg.all, *gc.all], flat=True)

        # The books start before anyone who'll need them. gt.n, gl.n: there are no labels, or none at the start of an arrow
        low, high = c(self.gg.set[1:len(LABEL)]), c(self.gg.set[len(LABEL):])
        kinds = {0: self.gg[0], 1: low, 2: high}
        gaps = lambda kind, r, q: (gt[r, "u"] if kind else "gt.n", gl[q, "u"] if kind == 2 else "gl.n")  # noqa
        books = {(kind, deep): [x for r in range(deep + 1) for x in ("b1.u", "b0.u", *(["w.u", cw[r, "u"], *gaps(kind, r, r)] if r < deep else [cw[r, "u"]]))] for kind in kinds for deep in R}
        self.regs(["bo.u", *(f"{x}.{deep}.{kind}" for kind, deep in books for x in ("bo", "bp", "bq"))])
        vm.lookup("mk_books", ["sub dir.lr by dir.lr bo.u;", "sub xa by bo.u xa;", *[f"sub {x} by {x} bo.u;" for x in every_p]], run=False)
        start = [*self.dirs.set, "xa", *every_p, *every_P]
        vm.lookup("books", ["sub dir.lr' lookup mk_books;", f"ignore sub {c(start)} {c(['xa', *every_p])}';", f"sub {c(['xa', *every_p])}' lookup mk_books;"], see=start)
        vm.lookup("how_many", [f"sub bo.u' {self.m[deep]} {kinds[kind]} by bo.{deep}.{kind};" for kind, deep in books], see=["bo.u", *self.m.all, *self.gg.set])
        vm.lookup("two_books", [f"sub bo.{deep}.{kind} by bp.{deep}.{kind} bq.{deep}.{kind};" for kind, deep in books])  # as Safari doesn't take more than 64 glyphs at a time
        vm.lookup("all_books", [f"sub {x}.{deep}.{kind} by {' '.join(some)};" for (kind, deep), book in books.items() for x, some in (("bp", book[:len(book) // 2]), ("bq", book[len(book) // 2:]))])

        # Everyone who needs to know something about a rank
        here, near_n = c(every_p), [*every_n, *every_p, *every_P]
        for a, x in (("xa", xh), ("xb", xl)):
            vm.lookup(f"go_{x[0, 0][:2]}", [f"sub {a}' {b} {rank[r]} {here} by {first(x, r)};" for b in ("", a) for r in R], see=[a, *near_n])
        later = lambda r: min(r + 1, last)  # noqa: a label in a lane sits in front of the first rank that it passes
        for a, x in (("ua", xh), ("ub", xl)):
            vm.lookup(f"up_{x[0, 0][:2]}", [rule for r in R for rule in (f"sub {rank[r]} {here} {a}' ul by {first(x, later(r))};", f"sub {rank[r]} {here} {a}' by {first(x, r)};")],
                      see=[a, "ul", *near_n], flat=True)
        for g in R[:-1]:
            vm.lookup(f"mk_gt{g}", [f"sub {x} by {x} {gt[g, 'u']};" for x in ("xo", "xr", "uo", "ul")], run=False)
            vm.lookup(f"mk_gl{g}", f"sub uq by uq {cw[g, 'u']} {gl[g, 'u']};", run=False)
        vm.lookup("gap_ahead", [f"sub [xo xr]' lookup mk_gt{r - 1} {rank[r]} {here};" for r in R[1:]], see=["xo", "xr", *near_n])
        vm.lookup("gap_behind", [*[f"sub {rank[r]} {here} uo' lookup mk_gt{r - 1};" for r in R[1:]], *[rule for r in R[:-1] for rule in (f"sub {rank[r]} {here} ul' lookup mk_gt{r};", f"sub {rank[r]} {here} uq' lookup mk_gl{r};")]],
                  see=["uo", "ul", "uq", *near_n], flat=True)
        fits = lambda v: min([j for j in J if v * UNIT + 500 <= ROOM[j]] or [J[-1]])  # noqa
        own = {j: c(x) for j in J if (x := [e[v] for v in e.states if fits(v) == j])}
        for x in (gt, gl):
            before, after = lambda: [x[r, "u"] for r in R[:-1]], lambda j: [x[r, j] for r in R[:-1]]  # noqa
            vm.lookup(f"own_{x[0, 'u'][:2]}", [*[f"sub [{' '.join(before())}]' hw {c(e.set)} {bs} by [{' '.join(after(j))}];" for j, bs in self.widest(lambda v: fits(v - BOX_STEP // UNIT // 2)).items()],
                                               *[f"sub [{' '.join(before())}]' hw {es} by [{' '.join(after(j))}];" for j, es in own.items()]], see=[*(g[r, "u"] for g in (gt, gl, cw) for r in R[:-1]), "gt.n", "gl.n", "hw", *e.set, *self.bq])
        # In two steps, first where from and then where to: 48 lookups rather than 432, as a font only has room for so many
        self.regs([f"ga.{a}.{kind}" for a in R for kind in kinds])
        between = lambda a, b, kind: gaps(kind, max(a, b) - 1, min(a, b)) if a != b else ["gt.n", "gl.n"]  # noqa
        for b in R:
            vm.lookup(f"mk_ga_to{b}", [f"sub ga.{a}.{kind} by {' '.join([cw[min(a, b), 'u'], *between(a, b, kind), first(xh, a)])};" for a in R for kind in kinds], run=False)
        for a in R:
            for kind in kinds:
                vm.lookup(f"mk_ga_from{a}.{kind}", f"sub ga by ga.{a}.{kind};", run=False)
            vm.lookup(f"mk_za{a}", f"sub za by nh {first(xh, a)} {first(xl, a)};", run=False)
        some = c(self.gg.set)
        vm.lookup("arrow_from", [f"sub {rank[a]} {here} {some} {kinds[kind]} ga' lookup mk_ga_from{a}.{kind} lookup mk_ga_to{b} {rank[b]};" for kind in kinds for a in R for b in R], see=["ga", *near_n, *self.gg.set], flat=True)
        vm.lookup("arrow_from2", [f"sub {rank[a]} {here} gb' by {first(xl, a)};" for a in R], see=["gb", *near_n], flat=True)
        vm.lookup("arrow_to", [f"sub za' lookup mk_za{b} {rank[b]} {here};" for b in R], see=["za", *near_n])
        column = [min(i for i in I if BOX_MIN + b * BOX_STEP <= WIDE[i]) for b in B]
        vm.lookup("boxes_in", [f"sub {rank[r]} {here} {c(bw[b] for b in B if column[b] == i)} {c(gc.all)}' by {cv[r, i]};" for r in R for i in I], see=[*near_n, *bw.all, *gc.all], flat=True)
        vm.lookup("mk_room", [f"sub {self.deep[r]} by {self.deep[r]} {first(xh, r)} {first(xl, r)} {cw[r, 'u']};" for r in R])

        # The widest and the longest
        for r in R:
            self.highest(f"wide{r}", [[x[r, i] for i in ("u", *I)] for x in (cw, cv)])
        for x, name in ((gt, "tails"), (gl, "leads")):
            for r in R[:-1]:
                self.highest(f"{name}{r}", [[x[r, j] for j in ("u", *J)]])

        # Add them up
        nothing = ["gt.n", "gl.n"]
        vm.lookup("weigh_rank", [f"sub w.u' {c(cw[r, i] for r in R[:-1])} {self.tail_of[j]} {self.lead_of[k]} by {w[weight(i, j, k)]};" for i in I for j in (0, *J) for k in (0, *J)],
                  see=["w.u", *cw.values(), *gt.values(), *gl.values(), *nothing])
        any0, low, carried = c(b0.values()), {v: c([b0[v, ""], b0[v, "c"]]) for v in range(ONES)}, [c(b0[v, x] for v in range(ONES)) for x in ("", "c")]
        by_low, by_high = ({q: c(g for x, g in w.items() if f(x) == q) for q in sorted({f(x) for x in w})} for f in (lambda x: x % ONES, lambda x: x // ONES))
        vm.lookup("add_ones", [*[f"sub {low[v]} {ws} b0.u' by {b0[(v + q) % ONES, 'c' if v + q >= ONES else '']};" for v in range(ONES) for q, ws in by_low.items()], f"sub b0.u' by {b0[0, '']};"],
                  see=["b0.u", *b0.values(), "w.u", *w.values()])
        vm.lookup("add_high", [*[f"sub {b1[h]} {any0} {ws} b1.u' {carried[x]} by {b1[min(HIGH - 1, h + q + x)]};" for h in range(HIGH) for q, ws in by_high.items() for x in (0, 1)], f"sub b1.u' by {b1[0]};"],
                  see=["b1.u", *b1, *b0.values(), "w.u", *w.values()])
        whose = {r: c(cw[r, i] for i in ("u", *I)) for r in R}
        vm.lookup("books_high", [f"sub {b1[h]}' {any0} {whose[r]} by {bh[r, h]};" for h in range(HIGH) for r in R[1:]], see=[*b1, *b0.values(), *cw.values()])
        vm.lookup("books_ones", [f"sub {low[v]}' {whose[r]} by {bl[r, v]};" for v in range(ONES) for r in R[1:]], see=[*b0.values(), *cw.values()])
        for r in R[1:]:  # and tell everyone. Most ranks are about 13 em from the last one, so try that first
            for x, b, values in ((xh, bh, sorted(range(HIGH), key=lambda h: abs(h - 2 * r))), (xl, bl, range(ONES))):
                vm.lookup(f"tell_{x[0, 0][:2]}{r}", [f"sub {c([x[r, v], b[r, v]])} {x[r, 'u']}' by {x[r, v]};" for v in values], see=[g for (q, _), g in (*x.items(), *b.items()) if q == r])

    # 8. Draw. Fronts and arrows are chains: movers carry the pen out to where something is, and back again.

    def draw_nodes(self):
        vm, n, P, p, gc, gg, bw, sp, t, e, lb = self.vm, self.n, self.P, self.p, self.gc, self.gg, self.bw, self.sp, self.t, self.e, self.lb
        N, R, S = range(NODES), range(RANKS), range(PLACES)
        columns, pitch = self.columns, self.pitch
        self.gaps = gaps = range(2 * len(LABEL) - 1)
        self.tail = {i: i - len(LABEL) + 1 if i >= len(LABEL) else i for i in gaps}  # the class of the longest label
        self.tall = tall = {0: gg[0], 1: c(gg.set[1:len(LABEL)]), 2: c(gg.set[len(LABEL):])}  # rows are taller if arrows have labels
        ways = self.ways = {}  # name: (dx, dy)
        for i in columns:
            ways |= {f"tx.{i}.{s}": (pitch[i] * (s + 1) / 2, 0) for s in S}
        ways |= {f"ty.{i}.{r}": (0, MIDDLE - ROW[i] * r) for i in tall for r in R}
        ways |= {f"ly.{s}": (0, MIDDLE - LANE * s) for s in S}
        ways |= {f"cx.{b}": ((BOX_MIN + b * BOX_STEP) / 2, 0) for b in range(BOXES)}
        # Where a label sits, from the middle of the box it belongs to
        ways["at.down"] = (0, ROW[1] - PEAK - BEND - HOLE)
        ways["at.left"] = (SIDE - BESIDE, ways["at.down"][1])
        ways["at.up"] = (SIDE + BESIDE, (TALL + ROW[1] - PEAK - BEND - 2 * HOLE) / 2)
        ways["at.same"] = (0, -PEAK - 900)
        for j, long in enumerate(TAIL):
            ways[f"at.ahead.{j}"] = (-(long + HEAD) / 2, 0)
            ways[f"at.behind.{j}"] = (-long / 2, -1500)
            for d in self.t1:
                ways[f"at.over.{j}.{sign(d)}"] = (-long / 2, OVER - d * LANE)
            for i, wide in enumerate(WIDE):
                ways[f"at.out.{i}.{j}"] = (wide + LEAD[j] / 2, 0)
        ways["at.side"] = (0, -2300)
        for deep in range(NESTED):
            ways |= {f"sw.{g + 1}.{deep}": (KEY_INDENT * deep + 900, 0) for g in range(GROUPS)}
        ways["at.start"] = (0, -PEAK - HOLE)
        ways["at.startL"] = (SIDE - BESIDE, -PEAK - HOLE)
        for i in columns:
            for d in self.t1:
                for t in (1, 2):  # further down if there are labels right below the boxes
                    ways[f"at.lane.{i}.{sign(d)}.{t}"] = (d * pitch[i] / 2, -PEAK - BEND - HOLE - 2 * HOLE * (t == 2))
        for name, (dx, dy) in ways.items():
            if name.startswith("sw."):  # a sample of the colour
                _, g, deep = name.split(".")
                x = KEY_INDENT * int(deep)
                vm.glyph(name, paint=[(rect(x + 50, -270, x + 590, 270, 100), f"fill{g}"), (ring(x, -320, x + 640, 320, 150, BORDER), f"edge{g}")])
                vm.anchors[name] = (dx, dy)
            else:
                self.carry(name, dx, dy)
            vm.glyph(f"m_{name}", mark=True)  # stands for it until everything has been worked out
        self.r = {name: self.back(dx) for name, (dx, dy) in ways.items() if dx}
        every_n, every_P, every_p = [*n.values()], [*P.values()], [*p.values()]
        either = c([*every_P])
        # A label on an arrow has the front of the box after it in between, with the same registers
        vm.lookup("go_tx", [f"sub xa' {x} {P[s]} gc.{i} by m_tx.{i}.{s};" for x in ("", "xa") for i in columns for s in S], see=["xa", *every_P, *every_p, *gc.all])
        vm.lookup("go_ty", [f"sub yy' {x} {self.rank[r]} {either} {tall[i]} by m_ty.{i}.{r};" for x in ("", "yy") for i in tall for r in R], see=["yy", *every_n, *every_P, *every_p, *gg.all])
        every = c(every_p)
        vm.lookup("go_ly", [f"sub yy' {x} {p[s]} by m_ly.{s};" for x in ("", "yy") for s in S], see=["yy", *every_p, *every_P])
        vm.lookup("go_cx", [f"sub xc' {every} bw.{b} by m_cx.{b};" for b in range(BOXES)], see=["xc", *every_p, *every_P, *bw.all])
        boxes = {}
        for x, b in sorted({(x, b) for (x, _), b in self.fits.items()} | {(x, box_index(x, q * BOX_STEP)) for x in ALL_SHAPES for q in range(BOXES)}):
            shape = "S" if x == "C" and b != CIRCLE else x
            name = f"box.{shape}.{b}"
            if name not in vm.hmtx.metrics:
                vm.anchors[vm.glyph(name, paint=box_layers(shape, b))] = (0, 0)
            boxes[x, b] = name
        G = range(1, GROUPS + 1)
        for name in dict.fromkeys(boxes.values()):  # the same in the colour of a subgraph
            for g in G:
                vm.anchors[vm.glyph(f"{name}.t{g}", paint=[(part, f"{kind}{g}") for (part, _), kind in zip(vm.layers[name], ("fill", "edge"))])] = (0, 0)
        vm.lookup("tint", [f"sub bx' {c(x[k, g] for x in (self.gk, self.sk) for k in N)} by bx.{g};" for g in G], see=["bx", *self.gk.values(), *self.sk.values()])
        bx, tinted = c(["bx", *(f"bx.{g}" for g in G)]), lambda name: c([name, *(f"{name}.t{g}" for g in G)])  # noqa
        vm.lookup("box", [*[f"sub {bx}' sp.{x} bw.{b} by {tinted(name)};" for (x, b), name in boxes.items()],
                          *[f"sub {bx}' sp.u bw.{b} by {tinted(name)};" for (x, b), name in boxes.items() if x == "R"]], see=["bx", *(f"bx.{g}" for g in G), *sp.all, *bw.all])
        self.key()

    def key(self):
        """Below the diagram, a list of the subgraphs with their colours. Those inside another one are further to the right."""
        vm, sg, R, S = self.vm, self.sg, range(RANKS), range(PLACES)
        places = {}
        for (_, x), name in sg.items():
            if x and x[-1]:
                places.setdefault((x[-1], len(x) - 1), []).append(name)
        for g in range(1, GROUPS + 1):
            vm.mover(f"kr.{g}", 0, -KEY_ROW * (g - 1))
        vm.lookup("key_colours", [f"sub {c(names)} sw.u' by m_sw.{g}.{deep};" for (g, deep), names in places.items()], see=["sw.u", *sg.values()])
        rows = [f"kr.n{i}" for i in range(GROUPS)]
        vm.lookup("key_count", [*[f"sub {a} kr.u' by {b};" for a, b in zip(rows, rows[1:])], f"sub kr.u' by {rows[0]};"], see=["kr.u", *rows])
        vm.lookup("key_rows", [f"sub {row} by kr.{i + 1};" for i, row in enumerate(rows)])
        down, right = {r: f"kt.T{r}" for r in R}, {v: f"kt.L{v}" for v in S}
        self.regs([*down.values(), *right.values()])
        vm.lookup("key_last", [*[f"sub kt.u' {self.deepT[r]} by {down[r]};" for r in R], *[f"sub kt.u' {self.wide[v]} by {right[v]};" for v in S]], see=["kt.u", *self.deepT.values(), *self.wide.values()])
        vm.lookup("key_top", [f"rsub kt.u' {x} by {x};" for x in (*down.values(), *right.values())], see=["kt.u", *down.values(), *right.values()])
        for t in self.tall:
            for r in R:
                self.carry(f"kt.{t}.{r}", 0, MIDDLE - ROW[t] * r - PEAK - KEY)
        # How tall are the rows? Any mention of a node knows, but there may be another title in between
        rows = {t: [vm.glyph(f"m_kt.{t}.{r}", mark=True) for r in R] for t in self.tall}
        by = lambda t: "[{}]' {{}} by [{}];".format(" ".join(down.values()), " ".join(rows[t]))  # noqa
        see = [*down.values(), *self.gg.set, *(g for gs in rows.values() for g in gs)]
        vm.lookup("key_rows_b", ["rsub " + by(t).format(c([*gg[1:-1].split(), *rows[t]] if gg[0] == "[" else [gg, *rows[t]])) for t, gg in self.tall.items()], see=see)
        vm.lookup("key_rows_f", ["sub {} {}".format(c([*gg[1:-1].split(), *rows[t]] if gg[0] == "[" else [gg, *rows[t]]), by(t).format("")) for t, gg in self.tall.items()], see=see)
        vm.lookup("key_down", [f"sub {rows[t][r]} by kt.{t}.{r};" for t in self.tall for r in R])
        vm.lookup("key_right", [f"sub {right[v]} by {self.vm.mover(f'kt.R{v}', 0, MIDDLE - LANE * v - PEAK - KEY)};" for v in S])

    def draw_labels(self):
        """Labels on arrows. The rules above have already sent the ones that go forward to the node they point to."""
        vm, n, P, p, gc, gg = self.vm, self.n, [*self.P.values()], [*self.p.values()], self.gc, self.gg
        R, S, columns = range(RANKS), range(PLACES), self.columns
        every_n = [*n.values()]
        td, lr = c(P), c(p)
        vm.lookup("up_tx", [f"sub P.{s} {c(gc.set)} gc.{i} ua' by m_tx.{i}.{s};" for i in columns for s in S], see=["ua", *P, *p, *gc.all], flat=True)
        vm.lookup("up_ty", [f"sub {self.rank[r]} {td} {c(gg.set)} {self.tall[i]} uy' by m_ty.{i}.{r};" for i in (1, 2) for r in R], see=["uy", *every_n, *P, *p, *gg.all], flat=True)
        vm.lookup("up_ly", [f"sub p.{s} uy' by m_ly.{s};" for s in S], see=["uy", *p, *P], flat=True)
        t1, tails, leads = self.t1, self.tail_of, self.lead_of
        classes = [*self.gt.values(), *self.gl.values(), *self.cw.values(), "gt.n", "gl.n"]
        vm.lookup("offset_lr", [*[f"sub {x}' {tails[j]} by m_at.{where}.{j};" for j in tails for x, where in (("[xo xr]", "ahead"), ("uo", "behind"))],
                                *[f"sub uq' {wide} {leads[k]} by m_at.out.{i}.{k};" for i, wide in self.wide_as.items() for k in leads if k]], see=["xo", "xr", "uo", "ul", "uq", *classes])
        vm.lookup("offset_over", [f"sub {t1[d]} {c([*self.gt.values(), 'gt.n'])} ul' {tails[j]} by m_at.over.{j}.{sign(d)};" for d in t1 for j in tails], see=[*t1.values(), "ul", *self.gt.values(), "gt.n"], flat=True)
        vm.lookup("offset", f"sub xo' {td} by m_at.down;", see=["xo", *P, *p])
        e = self.e
        wide = c(e[v] for v in e.states if v * UNIT / 2 > SIDE - BESIDE)
        vm.lookup("offset_left", [f"sub xr' {wide} {td} by m_at.left;", f"sub xr' {c(e.set)} {td} by m_at.down;"], see=["xr", *P, *p, *e.set])
        vm.lookup("offset_up", [f"sub {td} uo' by m_at.up;", f"sub {td} us' by m_at.same;", f"sub {lr} us' by m_at.side;"], see=["uo", "us", *P, *p])
        known, late = c(gg.set), c(self.late)
        vm.lookup("offset_lane", [f"sub {td} {c(gc.set)} {known} | {t1[d]} {self.tall[t]} gc.{i} ul' by m_at.lane.{i}.{sign(d)}.{t};" for i in columns for d in t1 for t in (1, 2)],
                  see=["ul", *P, *p, *gc.set, *gg.set, *t1.values()], flat=True)
        leftish = c(x for x in self.late if x[:2] in ("tw", "tW"))
        vm.lookup("offset_start", [f"sub {td} {c(gc.set)} {known} | {leftish} {known} {c(gc.set)} uq' {wide} by m_at.startL;", f"sub {td} {c(gc.set)} {known} | {late} {known} {c(gc.set)} uq' by m_at.start;"],
                  see=["uq", *self.late, *P, *p, *gc.set, *gg.set, *e.set], flat=True)
        for register, kinds in (("ra", ("tx.",)), ("rc", ("cx.", "at.", "sw."))):
            names = [x for x in self.ways if x.startswith(kinds)]
            vm.lookup(f"back_{register}", [f"sub m_{x} {register}' by {self.r[x]};" for x in names if x in self.r], see=[register, *[f"m_{x}" for x in names]], flat=True)
        for register, x, size, unit in (("ra", self.xh, HIGH, ONES * STEP), ("rb", self.xl, ONES, STEP)):
            vm.lookup(f"back_{x[0, 0][:2]}", [f"ignore sub hl {register}';", *[f"sub {c(x[r, v] for r in R[1:])} {register}' by {self.back(v * unit)};" for v in range(1, size)]],
                      see=[register, "hl", *x.values()], flat=True)  # hl: a title starts at the left edge
        self.regs(["deepU"])
        vm.lookup("beside_room", f"sub m_at.up {c(self.deepT.values())}' by deepU;", see=["m_at.up", *self.deepT.values()], flat=True)
        # From there to where the text starts, and back. Next to an arrow that goes up it starts or ends there.
        vm.lookup("beside", ["sub m_at.up hw' by hl;", "sub [m_at.left m_at.startL] hw' by hr;"], see=["m_at.up", "m_at.left", "m_at.startL", "hw"], flat=True)
        vm.lookup("beside_back", ["sub hl rw' by rl;", "sub hr rw' by rr;"], see=["hl", "hr", "hw", "rw"], flat=True)
        t = self.t
        halves = {x: math.ceil(x / 2) for x in t.states}
        for h in sorted(set(halves.values())):
            vm.mover(f"hw.{h}", -h * UNIT, -MIDDLE)
        vm.mover("hl.0", 0, -MIDDLE)
        vm.mover("rr.0", 0, 0)
        # The way back is the other half. To go all the way it takes both.
        rests = {x: x - halves[x] for x in t.states}
        for h in range(max(halves.values()) + 1):
            vm.mover(f"rw.{h}", -h * UNIT, 0)
        self.regs(["rl1", "rl2", "hr1", "hr2"])
        vm.lookup("newlines", ["sub nl by newline;", "sub ng by newline.gap;"])
        vm.lookup("both", ["sub rl by rl1 rl2;", "sub hr by hr1 hr2;"])
        group = {h: c(r[x] for r in (t, e) for x in t.states if halves[x] == h) for h in sorted(set(halves.values()))}
        rest = {h: c(r[x] for r in (t, e) for x in t.states if rests[x] == h) for h in sorted(set(rests.values()))}
        vm.lookup("half", [*[f"sub [hw hr2]' {xs} by hw.{h};" for h, xs in group.items()], *[f"sub hr1' hr2 {xs} by rw.{h};" for h, xs in rest.items()], "sub hl' by hl.0;"],
                  see=["hw", "hl", "hr1", "hr2", *t.set, *e.set])
        vm.lookup("back_w", [*[f"sub {xs} [rw rl1]' by rw.{h};" for h, xs in rest.items()], f"sub {c(e.set)} rr' by rr.0;"], see=["rw", "rl1", "rr", *t.set, *e.set], flat=True)
        vm.lookup("back_w2", [f"sub {xs} rl2' by rw.{h};" for h, xs in group.items()], see=["rl2", *t.set, *e.set], flat=True)
        vm.lookup("go", f"sub [{' '.join(f'm_{x}' for x in self.ways)}] by [{' '.join(self.ways)}];")

    def draw_arrows(self):
        """An arrow is a chain of pieces, each one starting where the last one ended. Its route says which pieces,
        then each piece looks up its size."""
        vm, piece = self.vm, self.piece
        ed, er, es, gc, gg, lg, size = self.ed, self.er, self.es, self.gc, self.gg, self.lg, self.size
        N, R, S, columns, pitch, tall = range(NODES), range(RANKS), range(PLACES), self.columns, self.pitch, self.tall
        cw, gt, gl, wides, tails, leads_ = self.cw, self.gt, self.gl, self.wide_as, self.tail_of, self.lead_of
        P, p, n = [*self.P.values()], [*self.p.values()], [*self.n.values()]
        aside = lambda ds, ways="FL": c(es[d, w] for d in ds for w in ways)  # noqa
        sideways = [d for d in range(1 - PLACES, PLACES) if d]
        t1, t2, D = self.t1, self.t2, range(1 - PLACES, PLACES)
        anywhere, first, last, between = c(["mx.u", *t2.values()]), "t2.first", "t2.last", c(t2[d] for d in D)
        late, anything = c(self.late), c(self.tk)
        routes = [  # going top-down or not, ranks, sideways, where the label is, lane, pieces
            (P, [1], aside([0, *sideways]), anything, anywhere, "stub bend tip"),
            (P, [-1], aside([0, *sideways]), anything, anywhere, "ustub ubend utip"),
            (P, [0], aside(sideways), anything, anywhere, "stubD dip duck"),
            (p, [1], aside([0, *sideways]), anything, anywhere, "out line lead sway nib"),
            (p, [-1], aside([0, *sideways]), anything, anywhere, "lstub lsway llead lnib home"),
            (p, [0], aside(sideways), anything, anywhere, "out line hook lnib home"),
            ([*P, *p], [0], aside([0]), anything, anywhere, "loop")]
        for way, ranks, start, turn, go, short, end in (
                (P, R[2:], "stub", "bend", "run", "runB", "tip"), (P, [-r for r in R[2:]], "ustub", "ubend", "urun", "urunB", "utip"),
                (p, R[2:], "out line lead", "sway", "fq f0 f1", "fQ f0 f1", "nib"), (p, [-r for r in R[2:]], "lstub", "lsway", "fq lf0 lf1", "fQ lf0 lf1", "llead lnib home")):
            routes += [(way, ranks, aside([0, *sideways]), anything, first, f"{start} {turn} {go} {end}"),
                       (way, ranks, aside([0, *sideways]), anything, last, f"{start} {go + 'A' if way is P else go} {turn} {end}"),
                       (way, ranks, aside([0, *sideways]), anything, between, f"{start} {turn}1 {short} {turn}2 {end}")]
        kinds = dict.fromkeys(x for *_, pieces in routes for x in pieces.split())
        k = {x: vm.glyph(f"k_{x}", mark=True) for x in kinds}
        for i, (*_, pieces) in enumerate(routes):
            vm.lookup(f"route{i}", f"sub rt by {' '.join(k[x] for x in pieces.split())};", run=False)
        vm.lookup("route", [f"sub {c(way)} {c(er[r] for r in ranks)} {across} {label} {lane} rt' lookup route{i};" for i, (way, ranks, across, label, lane, _) in enumerate(routes)],
                  see=[*P, *p, *er.values(), "er.u", *es.values(), "es.u", *self.tk, "mx.u", *t2.values(), "rt"], flat=True)
        lined = "sdt"
        once, twice = lambda kind: f"ed.{kind}", lambda kind: f"ed.{kind.upper()}"  # noqa
        any_of = lambda kind: "ed.n" if kind == "n" else f"[ed.{kind} ed.{kind.upper()}]"  # noqa
        of = lambda kind: "[ed.s ed.S ed.n]" if kind == "s" else any_of(kind)  # noqa: without a head it's the same line
        up_to = {"s": PLACES, "d": 8, "t": 4}  # longer ones are drawn solid
        real = lambda kind, d: kind if abs(d) <= up_to[kind] else "s"  # noqa
        every_size = [*size.values()]
        flat, upright, pointed = (c(size[1, x, v] for x in N for v in range(DIGIT) if v % 3 == kind) for kind in range(3))
        peaked = f"[{upright[1:-1]} {pointed[1:]}"

        # Top-down
        brief = lambda kind: "s" if kind == "d" else kind  # noqa: too short for dashes
        low = -PEAK - 2 * HOLE  # where all bends start if there are labels at the start of some arrows
        vm.mover("stub0", 0, -PEAK)
        vm.mover("stub0.late", 0, low)
        rules = []
        for kind in lined:  # with a head at this end too
            back = HEAD * .8
            up = head(0, -TALL, 0, 1, kind), head(0, -PEAK, 0, 1, kind)
            piece(f"stub2.{kind}", union(up[0], ink([(0, -TALL - back), (0, -PEAK - JOIN)], brief(kind))), 0, -PEAK)
            piece(f"stub2.{kind}.late", union(up[0], ink([(0, -TALL - back), (0, -PEAK)], brief(kind))), 0, low)
            piece(f"stub2.{kind}.far", union(up[0], ink([(0, -TALL - back), (0, low - JOIN)], kind)), 0, low)
            piece(f"stub02.{kind}", up[1], 0, -PEAK)
            piece(f"stub02.{kind}.late", up[1], 0, low)
            piece(f"stub02.{kind}.far", union(up[1], ink([(0, -PEAK - back), (0, low - JOIN)], kind)), 0, low)
            two = twice(kind)
            rules += [f"sub {peaked} {tall[2]} {two} {late} {tall[2]} k_stub' by stub02.{kind}.late;", f"sub {tall[2]} {two} {late} {tall[2]} k_stub' by stub2.{kind}.late;",
                      f"sub {peaked} {tall[2]} {two} {tall[2]} k_stub' by stub02.{kind}.far;", f"sub {two} {tall[2]} k_stub' by stub2.{kind}.far;",
                      f"sub {peaked} {tall[2]} {two} {tall[2]} k_stubD' by stub02.{kind};", f"sub {two} {tall[2]} k_stubD' by stub2.{kind};",
                      f"sub {peaked} {two} [k_stub k_stubD]' by stub02.{kind};", f"sub {two} [k_stub k_stubD]' by stub2.{kind};"]
        for kind in lined:
            piece(f"stub.{kind}", ink([(0, -TALL), (0, -PEAK - JOIN)], brief(kind)), 0, -PEAK)
            piece(f"stub.{kind}.late", ink([(0, -TALL), (0, -PEAK)], brief(kind)), 0, low)
            piece(f"stub.{kind}.far", ink([(0, -TALL), (0, low - JOIN)], kind), 0, low)
            piece(f"stub0.{kind}.far", ink([(0, -PEAK), (0, low - JOIN)], kind), 0, low)
            rules += [f"sub {peaked} {tall[2]} {of(kind)} {late} {tall[2]} k_stub' by stub0.late;", f"sub {tall[2]} {of(kind)} {late} {tall[2]} k_stub' by stub.{kind}.late;",
                      f"sub {peaked} {tall[2]} {of(kind)} {tall[2]} k_stub' by stub0.{kind}.far;", f"sub {of(kind)} {tall[2]} k_stub' by stub.{kind}.far;",
                      f"sub {peaked} {tall[2]} {of(kind)} {tall[2]} k_stubD' by stub0;", f"sub {of(kind)} {tall[2]} k_stubD' by stub.{kind};",
                      f"sub {peaked} {of(kind)} [k_stub k_stubD]' by stub0;", f"sub {of(kind)} [k_stub k_stubD]' by stub.{kind};"]
        vm.lookup("stubs", rules, see=[*(size[1, x, v] for x in N for v in ["u", *range(DIGIT)]), *ed.set, *self.late, *gg.set[len(LABEL):], "k_stub", "k_stubD"])

        def bend(dx, h, kind):
            reach = h * .78
            return swing([(0, 0), (0, -reach), (dx, -h + reach), (dx, -h)], kind) if dx else ink([(0, 0), (0, -h)], kind)

        for up in ("", "u"):
            rules, sides = [], ([], [])
            for i in columns:
                for d in range(1 - PLACES, PLACES):
                    dx, h = d * pitch[i] / 2, BEND
                    for kind in lined:
                        name = f"{up}bend.{real(kind, d)}.{i if d else 0}.{sign(d)}"
                        if name not in vm.hmtx.metrics:
                            line = bend(-dx if up else dx, h, real(kind, d))
                            piece(name, shift(line, dx, h) if up else line, dx, h if up else -h)
                        rules.append(f"sub {of(kind)} {aside([d])} gc.{i} k_{up}bend' by {name};")
                        for j, turn in enumerate((t1, t2)):
                            sides[j].append(f"sub {of(kind)} {turn[d]} gc.{i} k_{up}bend{j + 1}' by {name};")
            for x, some, turn in (("", rules, [*es.values(), "es.u"]), ("1", sides[0], t1.values()), ("2", sides[1], t2.values())):
                vm.lookup(f"{up}bends{x}", some, see=[*ed.set, *gc.set, *turn, f"k_{up}bend{x}"], flat=True)
        rules, holed = [], []
        for t in tall:
            for m in range(1, RANKS - 1):
                for kind in lined:
                    for up, way in (("", 1), ("u", -1)):
                        for short in ("", "A", "B"):  # A: the arrow goes straight on, so there's no bend above it
                            name = f"{up}run{short}.{kind}.{t}"
                            first, rest = (0, -way * (ROW[t] - (BEND if short == "B" else 0))), (0, -way * ROW[t])
                            rules.append(f"sub {of(kind)} {er[way * (m + 1)]} {tall[t]} k_{up}run{short}' by {self.straight(name, first, rest, m - 1, kind)};")
                            if t and not up:
                                start = BEND if short == "A" else 0
                                holed.append(f"sub {of(kind)} {er[m + 1]} {c(self.inlane)} {tall[t]} k_run{short}' by {self.straight(f'{name}.hole', first, rest, m - 1, kind, hole=(start, start + 2 * HOLE))};")
        vm.lookup("runs", [*holed, *rules], see=[*ed.set, *gg.all, *er.values(), "er.u", *self.inlane, *[f"k_{up}run{x}" for up in ("", "u") for x in ("", "A", "B")]], flat=True)
        rules = []
        holes, no_holes = c([*self.here, *self.hole]), c(x for x in self.tk if x not in self.here and x not in self.hole)
        rows = {0: tall[0], 1: c(gg.set[1:])}  # from here on up it's the same
        for t in rows:
            for kind in "sdtn":
                back = HEAD * .8 if kind != "n" else 0
                for high, ends in enumerate((flat, peaked)):
                    length = ROW[t] - PEAK - BEND - (PEAK if high else TALL)
                    for hole in range(t + 1):
                        start = 2 * HOLE if hole else 0
                        name = f"tip.{kind}.{t}.{high}.{hole}"
                        piece(name, union(ink([(0, -start if hole else JOIN), (0, -max(start, length - back) - 1)], kind), head(0, -length, 0, -1, kind)), 0, -length)
                        rules.append(f"sub {any_of(kind)} {holes if hole else no_holes} {rows[t]} k_tip' {ends} by {name};")
        every_size1 = [size[1, x, v] for x in N for v in ["u", *range(DIGIT)]]
        vm.lookup("tips", rules, see=[*ed.set, *self.tk, *gg.all, "k_tip", *every_size1], flat=True)
        # Up again, to one side
        stubs, tips = [], []
        for kind in "sdtn":
            for at, (ends, box) in enumerate(((pointed, SLOPE), (upright, PEAK), ("", TALL))):
                for t in rows:
                    top, name = ROW[t] - PEAK - BEND, f"ustub.{kind}.{t}.{at}"
                    for two in ("", "2")[:2 if kind != "n" else 1]:
                        start = box + HEAD * .8 if two else box
                        piece(f"{name}{two}", union(ink([(SIDE, start), (SIDE, max(start, top) + JOIN)], kind), *([head(SIDE, box, 0, -1, kind)] if two else [])), SIDE, top)
                        stubs.append(f"sub {ends} {rows[t]} {twice(kind) if two else once(kind)} {rows[t]} k_ustub' by {name}{two};")
                for far in (1, 0):
                    rise = PEAK - box + 2 * HOLE * far
                    line = ink([(0, -JOIN), (0, rise - HEAD * .8 if kind != "n" else rise)], kind if far else brief(kind))
                    piece(f"utip.{kind}.{at}.{far}", union(line, head(0, rise, 0, 1, kind)), -SIDE, rise)
                    tips.append(f"sub {any_of(kind)} {tall[2] if far else c(gg.set)} k_utip' {ends} by utip.{kind}.{at}.{far};")
        vm.lookup("ustubs", stubs, see=[*every_size1, *ed.set, *gg.all, "k_ustub"])
        vm.lookup("utips", tips, see=[*every_size1, *ed.set, *gg.all, "k_utip"])
        rules = []
        for i in columns:
            for d in range(1, 11):
                for s in (1, -1):
                    dx = s * d * pitch[i] / 2
                    piece(f"dip.{i}.{sign(s * d)}", union(swing([(0, 0), (0, -950), (dx, -950), (dx, 0)], "s"), ink([(0, JOIN), (0, 0)], "s"), ink([(dx, JOIN), (dx, 0)], "s")), dx, 0)
                    rules.append(f"sub {aside([s * d])} gc.{i} k_dip' by dip.{i}.{sign(s * d)};")
        vm.lookup("dips", rules, see=[*gc.all, *es.values(), "k_dip"])
        rise = PEAK - TALL
        piece("duck", union(ink([(0, 0), (0, rise - HEAD * .8)], "s"), head(0, rise, 0, 1, "s")), 0, 0)
        piece("loop", union(swing([(-700, -TALL), (-700, -TALL - 1500), (700, -TALL - 1500), (700, -TALL - HEAD * .8)], "s"), head(700, -TALL, 0, 1, "s")), 0, 0)
        vm.lookup("ducks", "sub [k_duck k_loop] by [duck loop];")

        # Left to right
        for i, w in enumerate(WIDE):
            vm.mover(f"out.{i}", w, 0)
            vm.mover(f"home.{i}", -w, 0)
        vm.lookup("outs", [r for i, some in wides.items() for r in (f"sub {some} k_out' by out.{i};", f"sub {some} k_home' by home.{i};")], see=[*cw.values(), "k_out", "k_home"])
        lines, nibs = [], []
        wide = lambda b: BOX_MIN + b * BOX_STEP  # noqa
        digits = lambda b: (c(size[1, x, b // DIGIT] for x in N), c(size[2, x, b % DIGIT] for x in N))  # noqa
        for length in sorted({w - wide(b) for w in WIDE for b in range(BOXES) if wide(b) <= w}):
            for kind in lined:
                piece(f"line.{kind}.{length}", ink([(-length, 0), (JOIN, 0)], kind) if length else None, 0, 0)
                piece(f"line2.{kind}.{length}", union(head(-length, 0, -1, 0, kind), *([ink([(-length + HEAD * .8, 0), (JOIN, 0)], kind)] if length > HEAD else [])), 0, 0)
            for kind in "sdtn":
                stop = -max(length - (HEAD * .8 if kind != "n" else 0), 0)
                piece(f"lnib.{kind}.{length}", union(ink([(JOIN, 0), (stop - 1, 0)], kind if length > HEAD else "s"), head(-length, 0, -1, 0, kind)), 0, LOW)
            for i, w in enumerate(WIDE):
                for b in range(BOXES):
                    if w - wide(b) == length:
                        one, two = digits(b)
                        lines += [f"sub {one} {two} {twice(kind)} {wides[i]} k_line' by line2.{kind}.{length};" for kind in lined]
                        lines += [f"sub {one} {two} {of(kind)} {wides[i]} k_line' by line.{kind}.{length};" for kind in lined]
                        nibs += [f"sub {any_of(kind)} {wides[i]} k_lnib' {one} {two} by lnib.{kind}.{length};" for kind in "sdtn"]
        vm.lookup("lines", lines, see=[*every_size, *ed.set, *cw.values(), "k_line"], flat=True)
        vm.lookup("lnibs", nibs, see=[*every_size, *ed.set, *cw.values(), "k_lnib"], flat=True)
        rules, sides, hooks = [], ([], []), []
        for d in range(1 - PLACES, PLACES):
            y = -d * LANE
            for kind in lined:
                name = f"sway.{real(kind, d)}.{sign(d)}"
                if name not in vm.hmtx.metrics:
                    reach = SWING * .62
                    path, draw = ([(0, 0), (reach, 0), (SWING - reach, y), (SWING, y)], swing) if d else ([(0, 0), (SWING, 0)], ink)
                    piece(name, draw(path, real(kind, d)), SWING, y)
                    piece(f"l{name}", draw([(-px, py) for px, py in path], real(kind, d)), -SWING, y)
                for left in ("", "l"):
                    rules.append(f"sub {of(kind)} {aside([d])} k_{left}sway' by {left}{name};")
                    for j, turn in enumerate((t1, t2)):
                        sides[j].append(f"sub {of(kind)} {turn[d]} k_{left}sway{j + 1}' by {left}{name};")
            if d and abs(d) <= 10:
                piece(f"hook.{sign(d)}", union(swing([(0, 0), (1500, 0), (1500, y), (0, y)], "s"), ink([(-JOIN, 0), (0, 0)], "s"), ink([(-JOIN, y), (0, y)], "s")), 0, y - LOW)
                hooks.append(f"sub {aside([d])} k_hook' by hook.{sign(d)};")
        vm.lookup("sways", rules, see=[*ed.set, *es.values(), "es.u", "k_sway", "k_lsway"])
        for j, turn in enumerate((t1, t2)):
            vm.lookup(f"sways{j + 1}", sides[j], see=[*ed.set, *turn.values(), f"k_sway{j + 1}", f"k_lsway{j + 1}"])
        vm.lookup("hooks", hooks, see=[*es.values(), "k_hook"])
        self.far()
        nibs, stubs, leads = [], [], [f"sub {leads_[0]} [k_lead k_llead]' by lead0;"]

        def line(start, end, hole, room, kind):
            """Straight on, with a hole in the middle of the room there is."""
            half = min(hole * HOLE_STEP, room - 100) / 2
            if not hole:
                return [ink([(start, 0), (end, 0)], kind)]
            pieces = [ink([(start, 0), (room / 2 - half, 0)], kind), ink([(room / 2 + half, 0), (end, 0)], kind)]
            return pieces if room / 2 - half >= 60 else pieces[1:]

        for j, length in enumerate(TAIL):
            widest = min(lg.states[-1], ROOM[j] // HOLE_STEP + 1) if j else 0
            for kind in "sdtn":
                back = HEAD * .8 if kind != "n" else 0
                piece(f"lstub.{kind}.{j}", ink([(0, -LOW), (-length - JOIN, -LOW)], kind), -length, -LOW)
                stubs.append(f"sub {once(kind)} {tails[j]} k_lstub' by lstub.{kind}.{j};")
                if kind != "n":
                    piece(f"lstub2.{kind}.{j}", union(head(0, -LOW, 1, 0, kind), ink([(-HEAD * .8, -LOW), (-length - JOIN, -LOW)], kind)), -length, -LOW)
                    stubs.append(f"sub {twice(kind)} {tails[j]} k_lstub' by lstub2.{kind}.{j};")
                for hole in range(widest + 1):
                    piece(f"nib.{kind}.{j}.{hole}", union(*line(-JOIN, length - back + 1, hole, length - HEAD, kind), head(length, 0, 1, 0, kind)), length, 0)
                nibs += [f"sub {any_of(kind)} {c(self.here)} lg.{hole} {tails[j]} k_nib' by nib.{kind}.{j}.{hole};" for hole in range(1, widest + 1)]
                if j:
                    nibs.append(f"sub {any_of(kind)} {c(self.hole)} {c(lg.set)} {tails[j]} k_nib' by nib.{kind}.{j}.{widest};")
                nibs.append(f"sub {any_of(kind)} {no_holes} {c(lg.set)} {tails[j]} k_nib' by nib.{kind}.{j}.0;")
                if j:
                    room = LEAD[j]
                    for hole in range(widest + 1):
                        piece(f"lead.{kind}.{j}.{hole}", union(*line(-JOIN, room + JOIN, hole, room, kind)), room, 0)
                    piece(f"llead.{kind}.{j}", ink([(JOIN, 0), (-room - JOIN, 0)], kind), -room, 0)
                    leads += [f"sub {any_of(kind)} {late} lg.{hole} {leads_[j]} k_lead' by lead.{kind}.{j}.{hole};" for hole in range(1, widest + 1)]
                    leads += [f"sub {any_of(kind)} {c(x for x in self.tk if x not in self.late)} {c(lg.set)} {leads_[j]} k_lead' by lead.{kind}.{j}.0;", f"sub {any_of(kind)} {anything} {c(lg.set)} {leads_[j]} k_llead' by llead.{kind}.{j};"]
        vm.mover("lead0", 0, 0)
        vm.lookup("nibs", nibs, see=[*ed.set, *lg.all, *gt.values(), "gt.n", *self.tk, "k_nib"], flat=True)
        vm.lookup("leads", leads, see=[*ed.set, *lg.all, *gl.values(), "gl.n", *self.tk, "k_lead", "k_llead"])
        vm.lookup("lstubs", stubs, see=[*ed.set, *gt.values(), "gt.n", "k_lstub"])

        # Out to the box it starts from, and home from the box it ends at
        td, lr = c(P), c(p)
        vm.lookup("from_tx", [f"sub P.{s} {c(gc.set)} gc.{i} ga' by tx.{i}.{s};" for i in columns for s in S], see=[*P, *p, *(gc[i] for i in columns), "ga"], flat=True)
        vm.lookup("from_ty", [f"sub {self.rank[r]} {td} {c(gg.set)} {tall[i]} gy' by ty.{i}.{r};" for i in tall for r in R], see=[*n, *P, *p, *gg.all, "gy"], flat=True)
        vm.lookup("from_ly", [f"sub p.{s} gy' by ly.{s};" for s in S], see=[*p, *P, "gy"], flat=True)
        vm.lookup("home_tx", [f"sub za' P.{s} gc.{i} by {self.r[f'tx.{i}.{s}']};" for i in columns for s in S], see=["za", *P, *p, *gc.all])
        # Left to right those are numbers. nh: this one is to go back
        xh, xl = self.xh, self.xl
        digits = [(xh, "high", ONES * STEP), (xl, "ones", STEP)]
        for x, name, unit in digits:
            to = {v: self.back(v * unit) for v in sorted({v for _, v in x if v not in ("u", 0)})}
            vm.lookup(f"home_{name}", f"sub [{' '.join(x.values())}] by [{' '.join(to.get(v, 'jk') for _, v in x)}];", run=False)
            to = {v: self.room_glyph(f"room_{name}.{v}", v * unit) for v in sorted({v for _, v in x if v != "u"})}
            vm.lookup(f"end_{name}", f"sub [{' '.join(x.values())}] by [{' '.join(to.get(v, 'jk') for _, v in x)}];", run=False)
        to = {i: self.room_glyph(f"room_w.{i}", w) for i, w in enumerate(WIDE)}
        vm.lookup("end_wide", f"sub [{' '.join(cw.values())}] by [{' '.join(to.get(i, 'jk') for _, i in cw)}];", run=False)
        vm.lookup("homes", f"sub nh {c(xh.values())}' lookup home_high {c(xl.values())}' lookup home_ones;", see=["nh", *xh.values(), *xl.values()], flat=True)
        vm.lookup("end_lr", f"sub {c(self.deep.values())} {c(xh.values())}' lookup end_high {c(xl.values())}' lookup end_ones {c(cw.values())}' lookup end_wide;", see=[*self.deep.values(), *xh.values(), *xl.values(), *cw.values()], flat=True)
        for x, name, unit in digits:
            to = {v: self.carry(f"go_{name}.{v}", v * unit, 0) for v in sorted({v for _, v in x if v not in ("u", 0)})}
            vm.lookup(f"go_{name}", f"sub [{' '.join(x.values())}] by [{' '.join(to.get(v, 'jk') for _, v in x)}];")

    def far(self):
        """Left to right, the straight part of an arrow that passes other ranks. How long is it? That's from where one rank
        starts to where the other one does, minus what's already been drawn at both ends. f0 and f1 are the digits, l is for
        arrows that go back."""
        vm, ed, xh, xl, cw, gt, gl = self.vm, self.ed, self.xh, self.xl, self.cw, self.gt, self.gl
        R, at_ends = range(RANKS), lambda i, j, k: (WIDE[i] + LEAD[k] + SWING + TAIL[j]) // STEP  # noqa
        swing = SWING // STEP
        fq = {x: f"fq.{x}" for x in sorted({at_ends(i, j, k) + more for i in self.wide_as for j in self.tail_of for k in self.lead_of for more in (0, swing)})}
        # f0.3.1: three, and take one from the next digit
        ones, high = ({(s, v, w): f"{s}f0.{v}.{w}" for s in ("", "l") for v in range(ONES) for w in (0, 1, 2)}, {(s, h): f"{s}f1.{h}" for s in ("", "l") for h in range(HIGH)})
        self.regs([*fq.values(), *ones.values(), *high.values()])
        vm.lookup("at_ends", [f"sub {self.wide_as[i]} {self.tail_of[j]} {self.lead_of[k]} {q}' by {fq[at_ends(i, j, k) + more]};" for k in self.lead_of for j in self.tail_of for i in self.wide_as for q, more in (("k_fq", 0), ("k_fQ", swing))],
                  see=[*cw.values(), *gt.values(), *gl.values(), "gt.n", "gl.n", "k_fq", "k_fQ"])
        both = lambda x, v: c(g for (_, w), g in x.items() if w == v)  # noqa
        vm.lookup("far_ones", [f"sub {both(xl, a)} k_{s}f0' {both(xl, b)} by {ones[s, (b - a if not s else a - b) % ONES, int((b < a) if not s else (a < b))]};" for a in range(ONES) for b in range(ONES) for s in ("", "l")],
                  see=[*xl.values(), "k_f0", "k_lf0"])
        by_ones, by_high = ({q: c(g for x, g in fq.items() if f(x) == q) for q in sorted({f(x) for x in fq})} for f in (lambda x: x % ONES, lambda x: x // ONES))
        vm.lookup("far_less", [f"sub {some} {ones[s, v, w]}' by {ones[s, (v - q) % ONES, w + (v < q)]};" for q, some in by_ones.items() for v in range(ONES) for w in (0, 1) for s in ("", "l")], see=[*fq.values(), *ones.values()])
        vm.lookup("far_high", [f"sub {both(xh, a)} k_{s}f1' {both(xh, b)} by {high[s, abs(b - a)]};" for a in range(HIGH) for b in range(HIGH) for s in ("", "l") if (b >= a if not s else a >= b)], see=[*xh.values(), "k_f1", "k_lf1"])
        vm.lookup("far_borrow", [f"sub {some} {c(ones[s, v, w] for s in ('', 'l') for v in range(ONES))} [{' '.join(high[s, h] for s in ('', 'l') for h in range(q + w, HIGH))}]' by [{' '.join(high[s, h - q - w] for s in ('', 'l') for h in range(q + w, HIGH))}];"
                                 for q, some in by_high.items() for w in (0, 1, 2)], see=[*fq.values(), *ones.values(), *high.values()])
        of = lambda kind: "[ed.s ed.S ed.n]" if kind == "s" else f"[ed.{kind} ed.{kind.upper()}]"  # noqa
        for name, digits, unit, most in (("low", {(s, v): c(ones[s, v, w] for w in (0, 1, 2)) for s in ("", "l") for v in range(ONES)}, STEP, ONES), ("high", high, ONES * STEP, HIGH)):
            rules = []
            for kind in "sdt":
                for s, way in (("", 1), ("l", -1)):
                    for v in range(1, most):
                        length, whole = v * unit, 10 * ONES * STEP
                        times, rest = divmod(length - 1, whole)  # so many long ones, after one of up to that length
                        parts = [f"{s}far.{kind}.{x}" for x in [rest + 1, *[whole] * times]]
                        for part in dict.fromkeys(parts):
                            if part not in vm.hmtx.metrics:
                                x = int(part.rsplit(".", 1)[1])
                                self.piece(part, ink([(-JOIN * way, 0), ((x + JOIN) * way, 0)], kind), x * way, 0)
                        if times:
                            name_ = vm.glyph(f"{s}fars.{kind}.{length}", mark=True)
                            self.splits.append(f"sub {name_} by {' '.join(parts)};")
                        else:
                            name_ = parts[0]
                        rules.append(f"sub {of(kind)} {digits[s, v]}' by {name_};")
            vm.lookup(f"far_{name}_piece", rules, see=[*ed.set, *(ones if name == "low" else high).values()])

    def room(self):
        """The whole diagram's width goes at the very end, so the page knows how much room it takes."""
        vm, gc, gg = self.vm, self.gc, self.gg
        wide, wideT, deep, deepT = self.wide, self.wideT, self.deep, self.deepT
        columns, gaps, R, S = self.columns, self.gaps, range(RANKS), range(PLACES)
        blank = vm.glyph("nothing")
        for i in columns:
            for s in S:
                self.room_glyph(f"roomT.{i}.{s}", self.pitch[i] * (s + 2) / 2 + SIDE)
        for i in columns:
            for j, w in enumerate(LABEL):
                self.room_glyph(f"roomU.{i}.{j}", max(0, w - self.pitch[i] / 2))
        ends = [*wide.values(), *wideT.values(), *deep.values(), *deepT.values(), "deepU"]
        vm.lookup("room", [f"sub gc.{i} {wideT[s]}' by roomT.{i}.{s};" for i in columns for s in S], see=[*gc.all, *ends], flat=True)
        vm.lookup("room2", [f"sub gc.{i} gg.{j} deepU' by roomU.{i}.{self.tail[j]};" for i in columns for j in gaps], see=[*gg.all, *gc.set, "deepU"], flat=True)
        vm.lookup("no_room", f"sub {c(ends)} by {blank};")

    def room_glyph(self, name, width):
        """Advances are 16 bits too, and some engines think they're signed."""
        goes = math.ceil(width / REACH)
        if goes <= 1:
            return self.vm.glyph(name, adv=width)
        self.vm.glyph(name, mark=True)
        part = self.vm.glyph(f"{name}.part", adv=width / goes)
        self.splits.append(f"sub {name} by {' '.join([part] * goes)};")
        return name


def build(stem, sequence=True, **options):
    vm = Mermaid(**options).build(sequence)
    vm.save(stem)
    return vm


if __name__ == "__main__":
    import time
    start = time.time()
    vm = build(Path(__file__).resolve().parent.parent / "fonts" / "MermaidSans")
    print(f"{len(vm.order)} glyphs, {len(vm.program)} passes, {vm.subtables} subtables, {vm.ttf.stat().st_size // 1024} KB, "
          f"{vm.ttf.with_suffix('.woff2').stat().st_size // 1024} KB woff2, chains of {' and '.join(str(len(x)) for x in vm.chains)} glyphs, {time.time() - start:.0f}s")
