"""Mermaid sequence diagrams, laid out by a font.

You write a sequence diagram in Mermaid. The font reads it, finds out who takes part, moves the participants far enough
apart for the longest text between two of them, and draws a row for every message, note and section.

It needs the whole diagram in one run of text, so a page must use white-space: nowrap, which turns the line breaks of the
source into spaces. So the font has to find out by itself where a statement starts.

How it goes, one group of passes each:

 1. header    Nothing happens to a text that doesn't start with sequenceDiagram. If it does, its letters become letters of
              our own, so none of the other passes ever looks at anybody else's text.
 2. words     Arrows and keywords become one glyph each. They may still be words in a message.
 3. starts    From right to left: an arrow counts if a word and a colon come next, "loop" counts if some text does, and so on.
 4. sections  How deep is each section, and does every else belong to an alt?
 5. read      From left to right: which letters are in a name, and which ones show?
 6. people    Every name is hashed three ways, and equal hashes get the same small number: the participant.
 7. labels    What do the boxes say, and how wide is every label?
 8. rows      How far down is each row?
 9. decide    If it can't be drawn, every letter goes back to what was typed.
10. gaps      Every row and every box says how far apart it needs the participants to be. The widest wins, and all rows hear of it.
11. pieces    Each row is spelled out as a chain of pieces that starts at the left edge and comes back to it: the lifelines
              from left to right, the arrow back, then the label. Each piece takes its width from the gap it belongs to.
12. holes     Which lifelines run through the words on an arrow? Those get a hole there.
13. finish    The kind of arrow, the sides of the sections, notes, and all the ways the pen has to go without drawing.
14. boxes     Every letter of a participant's name is drawn twice, at the top and at the bottom.

Sequence().program(vm) adds all of it to a VM that can have other programs as well. It has to come first, and the VM needs units=500, because
two participants can be 62 em apart. Everything it makes is called q_ something.
"""

import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fontvm import *  # noqa

PARTS = 10       # different participants
LEVELS = 4       # sections inside sections
LETTERS = ASCII + EXTRA + "".join(map(chr, range(0x100, 0x180)))  # every letter costs 14 glyphs, so rarer ones aren't drawn
NUMBERS = 51     # as many messages fit under each other, and they can be numbered
MOD = 31         # names are hashed three times, modulo this
MULTIPLIERS = (3, 11, 17)

ARROWS = {"sh": "->>", "dh": "-->>", "sn": "->", "dn": "-->", "sx": "-x", "dx": "--x", "so": "-)", "do": "--)", "sb": "<<->>", "db": "<<-->>"}
WHO = {"part": "participant", "actor": "actor"}
NOTES = {"over": "note over", "Over": "Note over", "left": "note left of", "Left": "Note left of", "right": "note right of", "Right": "Note right of"}
OPENS = {x: x for x in "loop alt opt par critical break rect".split()}
MIDS = {"else": "alt", "and": "par", "option": "critical"}  # and which section they belong to
HIDES = {"box": "box", "auto": "autonumber", "title": "title", "Title": "Title", "titlec": "title:", "Titlec": "Title:", "accTitle": "accTitle:", "accDescr": "accDescr:",
         "comment": "%%", "create": "create", "act": "activate", "deact": "deactivate", "destroy": "destroy"}
WORDS = {**WHO, **NOTES, **OPENS, **{x: x for x in MIDS}, "end": "end", "as": "as", **HIDES}
BREAKS = {"br": "<br>", "brs": "<br/>", "brx": "<br />"}  # these are blanks

# Sizes, in thousandths of the font size. Those the pen moves by have to be even, as the finished font has half as many units.
# At 16 pixels everything is on a grid of 8, and thin lines are on whole pixels.
UNIT, FINE, COARSE = 50, 20, 60  # label widths are counted in units, as two digits
STEP, DIGIT = 500, 16            # heights are counted in steps, as two digits
ROW = {"message": 5, "start": 4, "else": 4, "end": 2, "rect": 2}  # how high each kind of row is, in steps
TOP = -1500             # where the first row starts, from the baseline of the names at the top
BOTTOM = -3750          # the baseline of the names at the bottom, if there were no rows
MIDDLE, TALL = 375, 1500  # the middle of those boxes above that baseline, and half their height
LINE, BORDER, THIN = 78, 66, 64  # arrows, boxes, and lifelines and sections
HEAD, HEAD_HALF = 520, 210
DASH = (330, 230)
SMALL = .88             # words on arrows
ARROW, WORDS_AT = 782, 1250  # an arrow above the bottom of its row, and the words on it
HOLE = 2032             # the top of a hole in a lifeline behind such words. The arrow is the bottom
LOOP_LOW, LOOP_HIGH, LOOP_WIDE = 656, 1718, 1500  # a message to oneself
LOOP_WORDS = (1900, 876)
NOTE_LOW, NOTE_HIGH, NOTE_WORDS = 344, 2156, 938
CAP = 700               # a note over two participants ends that far beyond them
BESIDE = 500            # a note next to a participant starts that far from its line
FOLD = 380              # the corner of a note
BAND, BAND_LOW, BAND_WORDS = 1718, 500, 812     # the top of a section, the bottom of the bar at its top, the words in it
SPLIT, SPLIT_LOW, SPLIT_WORDS = 1594, 376, 688  # the same for an else, with a dashed line on top
FOOT, RECT_TOP = 532, 468  # the bottom line of a section, and the top line of a rect
JOIN = 45               # how far the pieces of a line overlap, on both sides
HALF = 32               # half a pixel
MAN_WORDS = -950        # the name of an actor is that much lower than in a box
BADGE = 480             # half the size of a message's number
INNER = [*range(5000, 24001, 1000), *range(26000, 44001, 2000), *range(47000, 62001, 3000)]  # from one participant to the next
MARGIN = [*range(1500, 6001, 500), 7000, 8000, 9000, 10000, 12000, 14000, 17000, 20000, 25000, 30000, 37000, 45000, 54000, 62000]  # to the edge
FRAMED = 500            # that much more to the edge if there are sections, as their sides go around the boxes
GAPS = sorted({*INNER, *MARGIN})
BOXES = [*range(2000, 16001, 500), *range(17000, 32001, 1000), *range(34000, 62001, 2000)]  # how wide a box or a note can be
HALVES = [*range(1000, 8001, 500), *range(9000, 16001, 1000), *range(18000, 32001, 2000)]  # half of that, rounded up
LEAST, BETWEEN = 3000, 1500  # how wide a participant's box is at least, and the room between two of them

# Half see-through greys, as in mermaid.py. The one for lifelines and sections isn't, as their pieces overlap.
PALETTES = {
    "grey": dict(fill="#8080881c", edge="#80808ad0"),
    "orange": dict(fill="#f6821f1f", edge="#f6821fe6"),
    "blue": dict(fill="#3b82f61f", edge="#3b82f6d9"),
    "violet": dict(fill="#8b5cf61f", edge="#8b5cf6d9"),
}
SOFT = "#8a8a93"


def hash_table(which, chars):
    """A scrambled number for every character, different in each of the three hashes."""
    x, table = (5, 23, 71)[which], {}
    for ch in chars:
        x = (x * 137 + 89) % 1009
        table[ch] = x % MOD
    return table


def hash_step(which, v, x):
    return (v * MULTIPLIERS[which] + x + 1) % MOD


def inset(level):
    """How far from the edge the side of a section is, if it's inside level - 1 others."""
    return HALF + 376 * (level - 1)


def fits(sizes, need):
    """The number of the smallest size that's enough, or of the biggest one."""
    return next((i for i, w in enumerate(sizes) if w >= need), len(sizes) - 1)


def gap_for(need, margin=False):
    sizes = MARGIN if margin else INNER
    return GAPS.index(sizes[fits(sizes, need)])


def note_for(width):
    return fits(BOXES, width + 1200)


def needs(kind, across, width):
    """How wide each of the gaps an arrow, a note or a section goes across has to be, if its label has this width."""
    note = BOXES[note_for(width)]
    return dict(m=(width + 1300) / max(across, 1), s=width + LOOP_WORDS[0] + 500, o=note / 2 + 500, O=(width + 1200 - 2 * CAP) / max(across, 1),
                l=note + 2 * BESIDE, A=(width + 700) / max(across, 1), B=width + 2200)[kind]


class Sequence:
    # Helpers

    def regs(self, names):
        names = list(names)
        for name in names:
            self.vm.glyph(name, mark=True)
        return names

    def turn(self, before, after):
        """The two halves of a rule that swaps each glyph of one list for the one in the other: sub [..]' by [..]"""
        return f"[{' '.join(before)}]", f"[{' '.join(after)}]"

    def swap(self, name, table):
        """A lookup to use from rules, which swaps glyphs."""
        a, b = self.turn(table, table.values())
        return self.vm.lookup(name, f"sub {a} by {b};", run=False)

    def add(self, name, before, *more):
        """A lookup to use from rules, which puts registers after any of these glyphs."""
        return self.vm.lookup(name, f"sub {c(before)} by {c(before)} {' '.join(more)};", run=False)

    def piece(self, name, draw, dx=0, paint=None):
        """Something drawn at the pen, which then moves on."""
        self.vm.glyph(name, None if paint else draw, paint=paint)
        self.vm.anchors[name] = (round(dx), 0)
        return name

    def ink(self, name, draw, dx=0):
        """The same in the colour of the text. It's a colour glyph that consists of itself, because Chrome moves the lines in small ordinary
        glyphs to whole pixels but not those in big ones, and then the parts of an arrow don't line up."""
        self.piece(name, draw, dx)
        self.vm.paint(name, [(name, TEXT)])
        return name

    def tidy(self, name, marks):
        """These registers have done their job. Safari doesn't draw a character that has become more than 128 glyphs, so make them few."""
        self.vm.lookup(name, f"sub {c(marks)} by q_jk;")
        self.vm.lookup(f"{name}_swept", [f"sub {' '.join(['q_jk'] * n)} by q_jk;" for n in (14, 9, 6, 4, 3, 2)])

    # The program

    def program(self, vm, until=None):
        self.vm = vm
        self.colours()
        for part in (self.header, self.words, self.starts, self.sections, self.read, self.numbers, self.names, self.people, self.labels, self.rows, self.measure,
                     self.heights, self.decide, self.kinds, self.gaps, self.widest, self.pieces, self.sizes, self.holes, self.arrows, self.sides, self.notes,
                     self.movers, self.boxes):
            part()
            if part.__name__ == until:
                break
        return vm

    def colours(self):
        """Take the colours of the font this goes into if it has them. The palettes may belong to someone else, so work on a copy."""
        vm = self.vm
        vm.palettes = {name: dict(p) for name, p in vm.palettes.items()}
        self.paint = {}
        for name, colour in {**PALETTES["grey"], "soft": SOFT}.items():
            self.paint[name] = name if name in vm.colours and name != "soft" else f"q_{name}"
            if self.paint[name] not in vm.colours:
                vm.colours[self.paint[name]] = len(vm.colours)
                for p in vm.palettes.values():
                    p[self.paint[name]] = colour

    # 1. Header

    def header(self):
        """Letters are kept apart by what they are. o: as typed. d: in a word before a colon. l: in one before a comma. s: in the word before an
        arrow. w: in a word before a statement. e: in the last word. n: in a name. E: shows, on a message or a note. P: shows, in a box."""
        vm, g = self.vm, self.vm.g
        typed = self.typed = [x for x in vm.letters if x in {vm.cmap.get(ch) for ch in LETTERS}]
        rare = [x for x in vm.letters if x not in typed]
        blank, solid = c(sorted(vm.blanks)), c(x for x in typed if x not in vm.blanks)
        self.regs(["q_on"])
        first, *rest = vm.gs("sequenceDiagram")
        vm.lookup("q_head", f"sub {' '.join([first, *rest])} by q_on;", see=[], letters=True, run=False)
        vm.lookup("q_header", [*[f"ignore sub {solid} {gap} {first}';" for gap in ("", blank, f"{blank} {blank}")],
                               f"sub {first}' lookup q_head {' '.join(rest)} [{blank[1:-1]} {g(';')}];"], see=[], letters=True)
        self.letters = [*(x for x in typed if x not in vm.blanks), "space", *BREAKS]
        self.own = {kind: {x: vm.glyph(f"q_{kind}.{x}") for x in self.letters} for kind in "odlswen"}
        o = self.own["o"]
        self.blank = [o[x] for x in ("space", *BREAKS)]
        self.solid = [x for x in self.letters if o[x] not in self.blank]
        self.idchars = [x for x in self.solid if x not in vm.gs(":;,<>+")]
        a, b = self.turn(typed, [o["space" if x in vm.blanks else x] for x in typed])
        vm.lookup("q_take", f"sub {c(['q_on', *o.values()])} {a}' by {b};", see=["q_on"], letters=True)
        if rare:  # one of those anywhere, and everything goes back to what was typed
            back = {v: k for k, v in o.items() if k in typed}
            vm.lookup("q_rare", f"rsub [{' '.join(back)}]' {c(vm.letters)} by [{' '.join(back.values())}];", see=["q_on"], letters=True)
            vm.lookup("q_rare_head", f"sub q_on by {' '.join([first, *rest])};", run=False)
            vm.lookup("q_not", f"sub q_on' lookup q_rare_head {c(vm.letters)};", see=["q_on"], letters=True)

    def spell(self, text):
        """Our own letters for a word, as they were typed."""
        return [self.own["o"][x] for x in self.vm.gs(text)]

    # 2. Words

    def words(self):
        """Arrows and keywords become one glyph each: q_k.loop could be the start of a loop."""
        vm, o = self.vm, self.own["o"]
        vm.lookup("q_breaks", [f"sub {' '.join(self.spell(s))} by {o[x]};" for x, s in BREAKS.items()], see=[], letters=True)
        self.too_many = {f"q_too.{x}": s for x, s in {"space": " ", **BREAKS}.items()}  # one blank is enough
        self.regs(self.too_many)
        vm.lookup("q_one_gap", "sub {} {}' by {};".format(c(self.blank), *self.turn(self.blank, self.too_many)), see=[], letters=True)
        self.spelled = {f"q_ar.{k}": s for k, s in ARROWS.items()} | {f"q_k.{k}": s for k, s in WORDS.items()}  # glyphs that stand for more than one letter
        self.regs(self.spelled)
        vm.lookup("q_arrows", [f"sub {' '.join(self.spell(s))} by q_ar.{k};" for k, s in ARROWS.items()], see=[], letters=True)
        vm.lookup("q_word", [f"sub {' '.join(self.spell(s))} by q_k.{k};" for k, s in WORDS.items()], see=[], letters=True, run=False)
        arrows = [f"q_ar.{k}" for k in ARROWS]
        rules = [f"ignore sub {c([*arrows, *(o[x] for x in self.solid if x != vm.g(';'))])} {c(self.spell(s)[0] for s in WORDS.values())}';"]
        for k, s in sorted(WORDS.items(), key=lambda x: -len(x[1])):
            first, *rest = self.spell(s)
            word = f"{first}' lookup q_word {' '.join(rest)}"
            rules += [f"sub {word} {c([*self.blank, o['semicolon']])};", f"ignore sub {first}' {' '.join(rest)} {c([*arrows, *o.values()])};"] * (k != "comment") + [f"sub {word};"]
        vm.lookup("q_words", rules, see=arrows, letters=True)
        self.regs(["q_eot"])  # the end of the text, in front of the last blank: what comes from a blank has no width in Safari, and this gets the width of it all
        solid = [x for x in [*o.values(), *self.spelled] if x not in self.blank]
        self.add("q_mk_eot", solid, "q_eot")
        vm.lookup("q_end", [*[f"ignore sub {c(solid)}' {gap} {c(solid)};" for gap in ("", c(self.blank))], f"sub {c(solid)}' lookup q_mk_eot;"], see=self.spelled, letters=True)

    # 3. Starts

    def starts(self):
        """Where does a statement start? An arrow counts if what's after it is a word and a colon, a keyword if something fitting comes next.
        K: it does count. x: it doesn't. One rule after the other, each asking about the letters or the words after it."""
        vm, own = self.vm, self.own
        o, ids, blank = own["o"], self.idchars, c(self.blank)
        colon, semi, comma, plus = (o[x] for x in vm.gs(":;,+"))
        real = self.real = {k: f"q_K.{k}" for k in [*WORDS, "count"] if k not in ("as", *MIDS)}
        self.regs([*real.values(), *(f"q_AR.{k}" for k in ARROWS), *(f"q_x.{k}" for k in [*OPENS, *MIDS, "box"])])
        self.spelled |= {x: WORDS.get(k, "autonumber") for k, x in real.items()} | {f"q_x.{k}": WORDS[k] for k in [*OPENS, *MIDS, "box"]} | {f"q_AR.{k}": s for k, s in ARROWS.items()}
        plain = [o[x] for x in ids]
        of = {k: [own[k][x] for x in ids] for k in "dlswe"}
        d, l, s, w, e = (c(of[k]) for k in "dlswe")  # noqa: E741
        dst, known = c([*of["d"], *of["e"]]), c([*of["w"], *of["e"]])
        arrow, hyphen, sign = c(f"q_AR.{k}" for k in ARROWS), vm.g("-"), c([plus, o[vm.g("-")]])  # A->>+B
        start = c([*of["s"], *real.values(), *(f"q_k.{k}" for k in MIDS)])  # what a statement can start with
        rules = []

        def letter(kind, *nexts):
            before, after = self.turn(plain, of[kind])
            rules.extend(f"rsub {before}' {n} by {after};" for n in nexts)

        def word(k, *nexts, to=None, back=""):
            rules.extend(f"rsub {back} q_k.{k}' {n} by {to or real[k]};" for n in nexts)

        letter("d", d)
        letter("s", s)
        letter("w", w)
        letter("e", e)
        letter("l", l)
        letter("d", colon, f"{blank} {colon}")
        letter("s", arrow, f"{blank} {arrow}")
        letter("w", f"{blank} {start}", semi, f"{blank} {semi}", f"{blank} q_k.as")
        letter("e", "q_eot")
        letter("l", *(f"{a} {comma} {b} {c([*of['d'], *of['l'], *of['e']])}" for a in ("", blank) for b in ("", blank)))
        before, after = self.turn([f"q_ar.{k}" for k in ARROWS], [f"q_AR.{k}" for k in ARROWS])
        rules += [f"rsub {before}' {gap} [{own['d'][hyphen]} {own['e'][hyphen]}] {n} by {before};" for gap in ("", blank) for n in (f"[{blank[1:-1]} {colon} q_eot]",)]  # A->>-
        for back in (c(plain), f"{c(plain)} {blank}"):
            rules += [f"rsub {back} {before}' {n} by {after};" for n in (dst, f"{blank} {dst}", f"{plus} {dst}", f"{blank} {plus} {dst}", f"{sign} {blank} {dst}", f"{blank} {sign} {blank} {dst}")]
        for k in (*WHO, "act", "deact", "destroy"):
            word(k, f"{blank} {known}")
        for k in NOTES:
            word(k, f"{blank} {dst}", *[f"{blank} {l}"] * (k in ("over", "Over")))
        over = (f"{blank} {start}", semi, f"{blank} {semi}", "q_eot")  # nothing else in this statement
        word("auto", *over, to=real["count"])
        word("auto", f"{blank} {c(own[k][x] for k in 'odlwe' for x in vm.gs('0123456789'))}")  # starts at another number, so don't count
        word("end", *over)
        word("create", f"{blank} {c(real[k] for k in WHO)}")
        for k in ("title", "Title", "titlec", "Titlec"):
            word(k, "", back=f"q_on {blank}")
        for k in ("accTitle", "accDescr", "comment"):
            word(k, "")
        aside = f"{blank} {c(own[k][x] for k in 'odlwe' for x in vm.gs('(/'))}"
        for k in MIDS:
            word(k, aside, to=f"q_x.{k}")
        for k in [*OPENS, "box"]:
            word(k, aside, *(over if k != "par" else ["q_eot"]), to=f"q_x.{k}")  # some write nothing after par
            word(k, "")
        vm.lookup("q_starts", rules, see=["q_on", "q_eot", *self.spelled], letters=True)
        # A name in front of an arrow has to be a whole word. In "x,A->>B: hello" it isn't, so that's no message
        unread, before = [f"q_ar.{k}" for k in ARROWS], c([*plain, *(o[x] for x in vm.gs(":,<>+")), *(f"q_ar.{k}" for k in ARROWS), real["comment"]])
        rules = ["sub {} {}' by {};".format(before, *self.turn(of["s"], plain))]
        rules += ["sub {} {}' by {};".format(back, *self.turn([f"q_AR.{k}" for k in ARROWS], unread)) for back in (c(plain), f"{c(plain)} {blank}")]
        vm.lookup("q_whole_words", rules, see=[*unread, *(f"q_AR.{k}" for k in ARROWS), real["comment"]], letters=True)

    # 4. Sections

    def sections(self):
        """How deep is each section, and which one does every end and every else belong to? K.loop.2: a loop inside something else. What turns
        out not to be a keyword goes back to being letters."""
        vm, real = self.vm, self.real
        deep = range(1, LEVELS + 2)  # one level too many means that we don't draw it
        opened = self.opened = {(k, d): f"q_K.{k}.{d}" for k in OPENS for d in deep}
        closed = self.closed = {d: f"q_K.end.{d}" for d in deep}
        between = self.between = {(k, d): f"q_K.{k}.{d}" for k in MIDS for d in deep}
        mid = {(k, d): f"q_m.{k}.{d}" for k in MIDS for d in deep}
        self.regs([*opened.values(), *closed.values(), *mid.values(), *between.values(), "q_x.end", "q_K.quiet"])
        starts, mids, end = [real[k] for k in OPENS], [f"q_k.{k}" for k in MIDS], real["end"]
        vm.lookup("q_boxed", f"sub {real['box']} {end}' by q_K.quiet;", see=[real["box"], *starts, end, "q_K.quiet"])  # a box round some participants isn't drawn
        into = {d: [opened[k, d] for k in OPENS] for d in deep}
        at = {d: c([*into[d], *([closed[d + 1]] if d + 1 in deep else [])]) for d in deep}  # what leaves us d levels deep
        rules = ["sub {} {}' by {};".format(at[d], *self.turn(starts, into[min(d + 1, LEVELS + 1)])) for d in deep] + ["sub {}' by {};".format(*self.turn(starts, into[1]))]
        rules += [f"sub {at[d]} {end}' by {closed[d]};" for d in deep] + [f"sub {end}' by q_x.end;"]
        vm.lookup("q_depth", rules, see=[*starts, end, *opened.values(), *closed.values()])
        rules = ["sub {} {}' by {};".format(at[d], *self.turn(mids, [mid[k, d] for k in MIDS])) for d in deep]
        rules += ["sub {}' by {};".format(*self.turn(mids, [f"q_x.{k}" for k in MIDS]))]
        vm.lookup("q_mids", rules, see=[*opened.values(), *closed.values(), *mids])
        for d in deep:
            rules = [f"sub {c([opened[MIDS[k], d], between[k, d]])} {mid[k, d]}' by {between[k, d]};" for k in MIDS]
            rules += ["sub {}' by {};".format(*self.turn([mid[k, d] for k in MIDS], [f"q_x.{k}" for k in MIDS]))]
            vm.lookup(f"q_belongs{d}", rules, see=[*into[d], *(x[k, d] for x in (mid, between) for k in MIDS)])
        self.spelled |= {"q_x.end": "end", "q_K.quiet": "end"} | {x: x.split(".")[1] for x in [*opened.values(), *closed.values(), *between.values()]}
        self.marks = [x for x in self.spelled if x.startswith("q_K.") and x not in (*starts, end)]  # all that can start a statement now, apart from names
        no = [x for x in self.spelled if x[:4] in ("q_x.", "q_ar", "q_k.") and x not in ("q_k.as", *mids)]
        vm.lookup("q_words_back", [f"sub {x} by {' '.join(self.spell(self.spelled[x]))};" for x in no])

    # 5. Read

    def read(self):
        """Names become n, what shows becomes E, and everything else stays what it is."""
        vm, own = self.vm, self.own
        o, ids, blank = own["o"], self.idchars, c(self.blank)
        self.label_letters()
        self.regs(["q_c", "q_as"])
        self.spelled |= {"q_c": ":", "q_as": "as"}
        semi, comma, colon = (o[x] for x in vm.gs(";,:"))
        E, n = {x: own["E"][x] for x in self.letters}, own["n"]
        some = lambda kinds, xs, to=None: [to[x] if to else own[k][x] for k in kinds for x in xs if k == "o" or x in ids]  # noqa
        name = lambda kinds: self.turn(some(kinds, ids), some(kinds, ids, n))  # noqa
        shows = lambda xs: self.turn(some("odlwe", xs), some("odlwe", xs, E))  # noqa
        shown, named = c(E.values()), c(n.values())
        head = c(["q_c", "q_as", *(x for (k, d), x in self.opened.items() if k != "rect"), *self.between.values()])
        arrow, notes, who = c(f"q_AR.{k}" for k in ARROWS), c(f"q_K.{k}" for k in NOTES), c(f"q_K.{k}" for k in WHO)
        next_one = c([*(own["s"][x] for x in ids), *self.marks, "q_eot"])
        over = (next_one, f"{blank} {next_one}")
        rules = [f"ignore sub {shown} {semi}' {after};" for after in over] + [f"ignore sub {head} {gap} {semi}';" for gap in ("", blank)]
        rules += ["sub {} {}' by {};".format(shown, *shows(self.letters))]
        rules += ["sub {}' by {};".format(*name("s"))]
        rules += ["sub {} {}' by {};".format(named, *name("dlwe"))]
        rules += ["sub {} {} {}' by {};".format(head, gap, *shows(self.solid)) for gap in ("", blank)]
        rules += ["sub {} {} {}' by {};".format(who, blank, *name("we"))]
        hyphen = vm.g("-")
        rules += [f"ignore sub {arrow} {gap} {c(some('de', [hyphen]))}';" for gap in ("", blank)]
        sign = c([o[vm.g("+")], *some("odlwe", [hyphen])])
        rules += ["sub {} {} {}' by {};".format(arrow, gap, *name("de")) for gap in ("", blank, sign, f"{blank} {sign}", f"{sign} {blank}", f"{blank} {sign} {blank}")]
        rules += ["sub {} {} {}' by {};".format(notes, blank, *name("dle"))]
        rules += ["sub {} {} {}' by {};".format(named, gap, *name("dle")) for gap in (comma, f"{comma} {blank}", f"{blank} {comma}", f"{blank} {comma} {blank}")]
        rules += [f"sub {named} {gap} {colon}' by q_c;" for gap in ("", blank)]
        rules += [f"ignore sub {named} {blank} q_k.as' {after};" for after in ("q_eot", semi, f"{blank} {semi}", f"{blank} {next_one}")]
        rules += [f"sub {named} {blank} q_k.as' by q_as;"]
        rules += [f"sub {back} q_k.as' by {' '.join(E[x] for x in vm.gs('as'))};" for back in (shown, f"{head} {blank}")]
        vm.lookup("q_read", rules, see=["q_eot", "q_c", "q_as", "q_k.as", *self.marks, *(f"q_AR.{k}" for k in ARROWS)], letters=True)

    def label_letters(self):
        """Letters that show: E on a message or a note, and F with a space after it. P and Q are the same for the box of a participant. The word a
        section starts with is part of its label, and so is the number of a message. If they have a space after them that wasn't typed, that's D.
        A width is a whole number of units, for adding up."""
        vm, own = self.vm, self.own
        own["D"] = {}
        self.chars = {x: ch for ch, x in reversed(vm.cmap.items())}
        self.width = {}
        for plain, spaced, scale in (("E", "F", SMALL), ("P", "Q", 1)):
            gap = max(1, round(vm.space * scale / UNIT))
            own[plain], own[spaced] = {}, {}
            for x in self.letters:
                real = vm.w(x) * scale if x in self.solid else 0
                w = max(1, round(real / UNIT)) if real else 0
                draw = vm.outline(self.chars[x], scale=scale, dx=(w * UNIT - real) / 2) if real and plain == "E" else None
                for kind, more in ((plain, 0), (spaced, gap)):
                    if x != "space" or not more:
                        own[kind][x] = y = vm.glyph(f"q_{kind}.{x}", draw, (w + more) * UNIT if plain == "E" else 0)
                        self.width[y] = w + more
        for k in ["-n", *(f"-{k}" for k in [*OPENS, *MIDS] if k != "rect")]:
            word, x = [], 0
            for ch in k[1:] if k != "-n" else "":
                word.append(vm.outline(ch, "Medium", scale=.8, dx=x))
                x += vm.outline_width(ch, "Medium") * .8
            w, more = (math.ceil(x / UNIT), 9) if word else (2 * BADGE // UNIT + 1, 6)
            for kind, w in (("E", w), ("F", w + more), ("D", w + more)):
                own[kind][k] = y = vm.glyph(f"q_{kind}.{k}", union(*word) if word else None, w * UNIT)
                self.width[y] = w
        on_row = [y for k in "DEF" for y in own[k].values() if self.width[y]]
        self.shown = on_row, [y for k in "PQ" for y in own[k].values() if self.width[y]]
        vm.follow(on_row)

    def numbers(self):
        """autonumber: from there on every message gets a number, in front of what it says."""
        vm, arrows, N = self.vm, [f"q_AR.{k}" for k in ARROWS], range(1, NUMBERS + 1)
        no = {k: f"q_no.{k}" for k in ["u", *N]}
        self.regs(["q_cm", "q_cn", *no.values()])
        self.spelled |= {"q_cm": ":", "q_cn": ":"}
        vm.lookup("q_colons", f"sub {c(arrows)} q_c' by q_cm;", see=[*arrows, "q_c", "q_cm"])
        vm.lookup("q_counted", f"sub [{self.real['count']} q_cn] q_cm' by q_cn;", see=[self.real["count"], "q_cm", "q_cn"])
        vm.lookup("q_number", f"sub q_cn by q_cn {no['u']} {self.own['E']['-n']};")
        vm.lookup("q_count", [*[f"sub {no[k]} {no['u']}' by {no[min(k + 1, NUMBERS)]};" for k in N], f"sub {no['u']}' by {no[1]};"], see=no.values())
        self.badges = no

    # 6. People

    def names(self):
        """Every name is hashed, three ways, one character at a time."""
        vm, n = self.vm, self.own["n"]
        h = vm.reg("q_h", range(MOD))
        self.hashes = [vm.reg(f"q_h{i}", range(MOD)) for i in (1, 2, 3)]
        tables = [hash_table(i, self.idchars) for i in range(3)]
        vm.lookup("q_chars", [f"sub {n[x]} by {n[x]} {h[tables[0][x]]};" for x in self.idchars])
        self.add("q_mk_name", h.set, *(r.u for r in self.hashes))
        vm.lookup("q_name_ends", [f"ignore sub {c(h.set)}' {c(n.values())};", f"sub {c(h.set)}' lookup q_mk_name;"], see=[*h.set, *(f"q_AR.{k}" for k in ARROWS)], letters=True)
        first, done = self.hashes[0], []
        for i, r in enumerate(self.hashes):
            if i:
                same = {v: c(n[x] for x in self.idchars if tables[i][x] == v) for v in set(tables[i].values())}
                vm.lookup(f"q_spell{i}", [f"sub {xs} {c(h.set)}' by {h[v]};" for v, xs in same.items()], see=h.set, letters=True)
            vm.lookup(f"q_fold{i}", [f"ignore sub {c(first.all)} {c(h.set)}';", *[f"sub {h[v]} {h[w]}' by {h[hash_step(i, v, w)]};" for w in h.states for v in h.states]], see=[*h.set, *first.all])
            vm.lookup(f"q_keep{i}", [f"sub {h[v]} {' '.join(c(x.set) for x in done)} {r.u}' by {r[v]};" for v in h.states], see=[*h.set, *(g for x in self.hashes for g in x.all)], flat=True)
            done.append(r)
        self.regs(["q_jk"])  # junk: a register that has done its job
        vm.lookup("q_hashed", f"sub {c(h.set)} by q_jk;")
        vm.lookup("q_drop", [f"sub {x} q_jk by {x};" for x in n.values()])

    def number(self, name, before, after, first=None):
        """Registers with equal values get the same small number, in the order they come. A pass for a value that isn't there costs nothing.
        before: glyphs, one for each value. after: glyphs for each number, the last one for everything over the limit. first: glyphs for
        the first of each kind, if that has to be known."""
        vm, sizes, many = self.vm, range(len(before)), range(PARTS + 1)
        new = [f"{name}.{v}new" for v in sizes]
        known = {(v, k): f"{name}.{v}.{k}" for v in sizes for k in many}
        begun = {(v, k): f"{name}.{v}.{k}f" if first else known[v, k] for v in sizes for k in many}
        self.regs(dict.fromkeys([*new, *known.values(), *begun.values()]))
        for v, x in enumerate(before):
            vm.lookup(f"{name}.first{v}", [f"ignore sub {c([x, new[v]])} {x}';", f"sub {x}' by {new[v]};"], see=[x, new[v]])
        rules = ["sub {} {}' by {};".format(c(begun[v, k] for v in sizes), *self.turn(new, [begun[v, min(k + 1, PARTS)] for v in sizes])) for k in many]
        vm.lookup(f"{name}.count", [*rules, "sub {}' by {};".format(*self.turn(new, [begun[v, 0] for v in sizes]))], see=[*new, *begun.values()])
        for v, x in enumerate(before):
            vm.lookup(f"{name}.same{v}", [f"sub {c([known[v, k], begun[v, k]])} {x}' by {known[v, k]};" for k in many], see=[x, *(g[v, k] for g in (known, begun) for k in many)])
        swap = {begun[v, k]: first[k] for v in sizes for k in many} if first else {}
        swap |= {known[v, k]: after[k] for v in sizes for k in many}
        vm.lookup(f"{name}.done", "sub {} by {};".format(*self.turn(swap, swap.values())))

    def people(self):
        """Which participant is each name? Equal hashes mean equal names, so number them one hash after the other, always putting what's known so
        far together with the next one. id.2f: the first mention of the third participant."""
        vm, many = self.vm, range(PARTS + 1)
        small = [self.regs(f"q_i{i}.{k}" for k in many) for i in (1, 2, 3)]
        for i, r in enumerate(self.hashes):
            self.number(f"q_n{i + 1}", r.set, small[i])
        pairs = [self.regs(f"q_p{i}.{k}" for k in range(PARTS * PARTS)) for i in (1, 2)]
        middle = self.regs(f"q_i4.{k}" for k in many)
        everyone = [*range(PARTS), "x"]  # x: one too many
        id_ = self.id = {f"{k}{f}": f"q_id.{k}{f}" for f in ("", "f") for k in everyone}
        self.regs(id_.values())
        last = [id_[f"{k}"] for k in everyone], [id_[f"{k}f"] for k in everyone]
        for left, right, both, name, after in ((small[0], small[1], pairs[0], "q_n4", (middle,)), (middle, small[2], pairs[1], "q_n5", last)):
            vm.lookup(f"{name}.pair", [f"sub {left[i]} {right[j]} by {both[i * PARTS + j] if PARTS not in (i, j) else id_['x']};" for i in many for j in many])
            self.number(name, both, *after)

    # 7. Labels

    def labels(self):
        """The box of a participant says what comes after its first mention with "as", or else that name itself. What a later one says is hidden."""
        vm, own, id_, blank = self.vm, self.own, self.id, c(self.blank)
        E, P, n, s, blanks = own["E"], own["P"], own["n"], own["s"], [x for x in self.letters if x not in self.solid]
        firsts = c(x for k, x in id_.items() if k.endswith("f"))
        alias = self.regs(["q_as.P", "q_as.R", "q_as.H"])
        self.spelled |= {x: "as" for x in alias}
        vm.lookup("q_alias", [f"sub q_K.actor {firsts} q_as' by q_as.R;", f"sub {firsts} q_as' by q_as.P;", "sub q_as' by q_as.H;"], see=["q_K.part", "q_K.actor", *id_.values(), "q_as"])
        shown = c(E.values())
        rules = [f"ignore sub {shown} {shown}';"]
        for to, start in ((P, "[q_as.P q_as.R]"), (s, "q_as.H")):
            a, b = self.turn([E[x] for x in self.solid], [to[x] for x in self.solid])
            gap, wide = self.turn([E[x] for x in blanks], [to[x] for x in blanks])
            rules += [f"sub {start} {blank} {a}' by {b};", f"sub {c(to.values())} {a}' by {b};", f"sub {c(to.values())} {gap}' {shown} by {wide};"]
        vm.lookup("q_alias_text", rules, see=alias, letters=True)
        a, b = self.turn([n[x] for x in self.idchars], [P[x] for x in self.idchars])
        vm.lookup("q_own_name", [f"rsub {a}' {firsts} {blank} [q_as.P q_as.R] by {a};", f"rsub {a}' {firsts} by {b};", f"rsub {a}' {c(P.values())} by {b};"], see=[*id_.values(), *alias], letters=True)
        self.regs(["q_fr.u", "q_fa.u"])  # fr: in front of what a box says. fa: the same for an actor
        vm.lookup("q_mk_front", [f"sub {x} by q_fr.u {x};" for x in P.values()], run=False)
        vm.lookup("q_fronts", [f"ignore sub {c(P.values())} {c(P.values())}';", f"sub {c(P.values())}' lookup q_mk_front;"], see=id_.values(), letters=True)
        vm.lookup("q_actors", f"sub [q_K.actor q_as.R] {blank} q_fr.u' by q_fa.u;", see=["q_K.actor", "q_as.R", "q_fr.u"], letters=True)

    def rows(self):
        """Everything that takes a row gets the registers for one: yl and yh for where it is, dp for how many sections it's in, r for what's in it,
        nn for how many participants there are."""
        vm, id_ = self.vm, self.id
        self.yh, self.TL, self.TH = (vm.reg(name, [*range(DIGIT), *x]) for name, x in (("q_yh", "x"), ("q_TL", ""), ("q_TH", "x")))  # x: too far down
        self.regs(["q_dp.u", "q_r.u", "q_nn.u", *(f"q_yl.h{h}" for h in sorted({*ROW.values()})), "q_NN.u"])
        row = lambda kind: f"q_yl.h{ROW[kind]} q_yh.u q_dp.u q_r.u q_nn.u"  # noqa
        ids, arrows, notes, ends = c(id_.values()), [f"q_AR.{k}" for k in ARROWS], [f"q_K.{k}" for k in NOTES], "[q_c q_eot]"
        self.add("q_mk_row", id_.values(), row("message"))
        self.regs(["q_bad"])
        self.add("q_mk_bad", id_.values(), "q_bad")
        vm.lookup("q_rows", [f"sub {c(arrows)} {ids}' lookup q_mk_row;", f"sub {c(notes)} {ids} {ids} {ids}' lookup q_mk_bad;", f"sub {c(notes)} {ids} {ids}' lookup q_mk_row {ends};", f"sub {c(notes)} {ids}' lookup q_mk_row {ends};"],
                  see=[*arrows, *notes, *id_.values(), "q_c", "q_eot"])
        E = self.own["E"]
        rules = [f"sub {x} by {x} {row('rect') if k == 'rect' else row('start')} {E.get(f'-{k}', '')};" for (k, d), x in self.opened.items()]
        rules += [f"sub {x} by {x} {row('else')} {E[f'-{k}']};" for (k, d), x in self.between.items()]
        rules += [f"sub {x} by {x} {row('end')};" for x in self.closed.values()]
        vm.lookup("q_section_rows", rules)
        vm.lookup("q_total", "sub q_eot by q_TL.u q_TH.u q_NN.u;")

    def measure(self):
        """How wide is each label? mf is the last digit and what to carry, mc the first digit. tf, tm: both, after the last letter. lw: the width in
        rough steps. t: the end of a label on a row, pt: in a box."""
        vm, own = self.vm, self.own
        words = [x for x in own["E"] if x[0] == "-"]
        self.swap("q_part", {own[a][x]: own[b][x] for a, b, xs in (("E", "F", BREAKS), ("P", "Q", BREAKS), ("E", "D", words)) for x in xs})
        vm.lookup("q_merge", [f"sub {own[a][x]} {own[a]['space']} by {own[b][x]};" for a, b in ("EF", "PQ") for x in self.solid]
                  + [f"sub {own['E'][x]} {own['o']['space']} by {own['F'][x]};" for x in words], see=[], letters=True, run=False)
        rules = []
        for k in "EP":
            solid = c(x for x in own[k].values() if self.width[x])
            rules += [f"sub {solid}' lookup q_merge {own[k]['space']}' {solid};", f"sub {solid} {c(own[k][x] for x in BREAKS)}' lookup q_part {solid};"]
        first, letter = c(own["E"][x] for x in words), c(own["E"][x] for x in self.solid)
        rules += [f"sub {first}' lookup q_merge {own['o']['space']}' {letter};", f"sub {first}' lookup q_part {letter};", f"sub {first}' lookup q_part {c(own['o'][x] for x in BREAKS)} {letter};"]
        vm.lookup("q_spaces", rules, see=["q_nn.u"], letters=True)
        F, carries = range(FINE), range(8)
        mf = {(f, k): f"q_mf.{f}.{k}" for f in F for k in carries}
        cc, mc, tm = self.regs(f"q_cc.{k}" for k in carries), vm.reg("q_mc", [*range(COARSE), "x"]), vm.reg("q_tm", [*range(COARSE), "x"])
        tf, lw = vm.reg("q_tf", F), vm.reg("q_lw", range(2 * COARSE + 1))
        self.tf, self.tm, self.lw = tf, tm, lw
        self.regs([*mf.values(), "q_t.u", "q_pt.u"])
        on_row, in_box = self.shown
        letters, every = c([*on_row, *in_box]), c(mf.values())
        vm.lookup("q_weigh", [f"sub {x} by {x} {mf[self.width[x] % FINE, self.width[x] // FINE]};" for x in [*on_row, *in_box]])
        rules = ["sub {} {} {}' by {};".format(c(mf[f, k] for k in carries), letters, *self.turn([mf[w, k] for k in carries[:-1]], [mf[(f + w) % FINE, k + (f + w) // FINE] for k in carries[:-1]])) for w in F for f in F]
        apart = [*mf.values(), *self.id.values(), "q_nn.u"]  # two names are next to each other in A->>B, and so are the label of a message and a section after it
        vm.lookup("q_fine", rules, see=apart, letters=True)
        for name, end in (("row", "q_t.u"), ("box", "q_pt.u")):
            vm.lookup(f"q_mk_{name}_end", [f"sub {x} by {cc[k] if k else ''} {tf[f]} {tm.u} {lw.u} {end};" for (f, k), x in mf.items()], run=False)
        vm.lookup("q_ends", [f"ignore sub {every}' {letters};", f"sub {c(on_row)} {every}' lookup q_mk_row_end;", f"sub {c(in_box)} {every}' lookup q_mk_box_end;"], see=apart, letters=True)
        vm.lookup("q_mk_empty", f"sub q_nn.u by q_nn.u {tf[0]} {tm.u} {lw.u} q_t.u;", run=False)
        colons = ["q_c", "q_cm", "q_cn"]
        gaps = ["", *(f"{a} {c(colons)} {b}" for a in ("", c(self.blank)) for b in ("", c(self.blank)))]
        vm.lookup("q_no_label", [*[f"ignore sub q_nn.u' {gap} {c(on_row)};" for gap in gaps], "sub q_nn.u' lookup q_mk_empty;"], see=["q_nn.u", *colons], letters=True)
        vm.lookup("q_carry", [f"sub {x} by {cc[k] if k else 'q_jk'};" for (f, k), x in mf.items()])
        begin = ["q_r.u", "q_fr.u", "q_fa.u"]
        rules = [f"sub {c(begin)} {cc[k]}' by {mc[k]};" for k in carries[1:]] + [f"sub {c(begin)} {tm.u}' by {tm[0]};"]
        for m in mc.states:
            rules += [f"sub {mc[m]} {cc[k]}' by {mc[m + k if m != 'x' and m + k < COARSE else 'x']};" for k in carries[1:]] + [f"sub {mc[m]} {tm.u}' by {tm[m]};"]
        vm.lookup("q_coarse", rules, see=[*begin, *cc, *mc.all, *tm.all])
        steps = {0: tf[0], 1: c(tf[f] for f in range(1, 11)), 2: c(tf[f] for f in range(11, FINE))}
        vm.lookup("q_rough", [f"sub {fs} {tm[m]} {lw.u}' by {lw[2 * m + more]};" for m in range(COARSE) for more, fs in steps.items()], see=[*tf.set, *tm.all, *lw.all], flat=True)
        vm.lookup("q_measured", f"sub {c([*cc, *mc.all])} by q_jk;")
        vm.lookup("q_drop_measured", [f"sub {x} {junk} by {x};" for x in [*on_row, *in_box] for junk in ("q_jk q_jk", "q_jk")])

    # 8. Rows

    def heights(self):
        """Where is the bottom of each row? yl and yh are two digits of the sum of the heights so far. TL and TH: of all of them. dp: in how many
        sections is it? The line where one ends counts as outside of it."""
        vm, D, depths = self.vm, range(DIGIT), range(LEVELS + 2)
        yl = self.yl = {(v, k): f"q_yl.{v}{k}" for v in D for k in ("", "c")}  # c: carry one
        yh, TL, TH = self.yh, self.TL, self.TH
        self.regs([*yl.values(), *(f"q_dp.{d}" for d in depths)])
        heights = sorted({*ROW.values()})
        rules = []
        for v in D:
            before = c([yl[v, ""], yl[v, "c"]])
            rules += [f"sub {before} q_yl.h{h}' by {yl[(v + h) % DIGIT, 'c' if v + h >= DIGIT else '']};" for h in heights] + [f"sub {before} q_TL.u' by {TL[v]};"]
        rules += [f"sub q_yl.h{h}' by {yl[h, '']};" for h in heights] + [f"sub q_TL.u' by {TL[0]};"]
        vm.lookup("q_low", rules, see=[*(f"q_yl.h{h}" for h in heights), *yl.values(), *TL.all])
        stay, more = c([yl[v, ""] for v in D] + TL.set), c(yl[v, "c"] for v in D)
        rules = []
        for a in yh.states:
            up = "x" if a == "x" or a + 1 == DIGIT else a + 1
            rules += [f"sub {yh[a]} {stay} q_yh.u' by {yh[a]};", f"sub {yh[a]} {more} q_yh.u' by {yh[up]};", f"sub {yh[a]} {stay} q_TH.u' by {TH[a]};"]
        rules += [f"sub {more} q_yh.u' by {yh[1]};", f"sub q_yh.u' by {yh[0]};", f"sub q_TH.u' by {TH[0]};"]
        vm.lookup("q_high", rules, see=[*yh.all, *TH.all, *yl.values(), *TL.set])
        sections = [*self.opened.items(), *self.between.items()]
        rules = [f"sub {c([f'q_dp.{d}', *(x for (k, e), x in sections if e == d), *(x for e, x in self.closed.items() if e == d + 1)])} q_dp.u' by q_dp.{d};" for d in depths]
        vm.lookup("q_inside", [*rules, "sub q_dp.u' by q_dp.0;"], see=["q_dp.u", *(f"q_dp.{d}" for d in depths), *(x for k, x in sections), *self.closed.values()])

    # 9. Decide

    def decide(self):
        """Is this really a diagram, and one that can be drawn? If not, everything goes back to the letters that were typed. If so, letters that have
        been read and don't show leave as little as possible behind."""
        vm, own, id_ = self.vm, self.own, self.id
        self.regs(["q_go"])
        begin = c([*own["n"].values(), *own["P"].values(), *self.marks])
        semi, blank = own["o"][vm.g(";")], c(self.blank)
        gaps = [c([*self.blank, semi]), f"{blank} {semi}", f"{semi} {blank}", f"{blank} {semi} {blank}"]
        vm.lookup("q_first", [f"rsub q_on' {gap} {begin} by q_go;" for gap in gaps], see=["q_on", "q_k.as", *self.marks], letters=True)
        bad = ["q_bad", id_["x"], id_["xf"], self.tm["x"], self.yh["x"], self.TH["x"], *(x for (k, d), x in [*self.opened.items(), *self.between.items()] if d > LEVELS), self.closed[LEVELS + 1]]
        vm.lookup("q_refuse", f"rsub q_go' {c(bad)} by q_on;", see=["q_go", *bad])
        vm.lookup("q_nobody", f"rsub q_go' {c(self.TL.set)} by q_on;", see=["q_go", id_["0f"], *self.TL.set])
        self.give_back()
        hid = vm.glyph("q_hid")
        vm.anchors[hid] = (0, 0)
        gone = [x for k in "odlswen" for x in own[k].values()] + [x for k in "EP" for x in own[k].values() if not self.width[x]]
        vm.lookup("q_hide", f"sub {c(gone)} by {hid};")
        for i in (1, 2, 3):  # only direct neighbours, as HarfBuzz ties the registers between two letters that become one to that one
            vm.lookup(f"q_sweep{i}", [f"sub {' '.join([hid] * n)} by {hid};" for n in (9, 6, 5, 4, 3, 2)])

    def give_back(self):
        """What was each of our glyphs? Registers are nothing, so they become junk, which nothing looks at."""
        vm = self.vm
        marks = [x for x in vm.order if x.startswith("q_") and vm.kind[x] == 3 and x not in ("q_on", "q_jk", "q_go")]
        spelled = self.spelled | self.too_many
        typed = {x: vm.gs(spelled[x]) if x in spelled else ["q_jk"] for x in marks}
        for kind, table in self.own.items():
            for x, y in table.items():
                letter = [] if x[0] == "-" else vm.gs(BREAKS[x]) if x in BREAKS else [x]
                typed[y] = letter + ([vm.g(" ")] if kind in "FQ" and x not in BREAKS else []) or ["q_jk"]
        back = c(["q_on", "q_jk", *self.typed])
        one = {x: y[0] for x, y in typed.items() if len(y) == 1}
        rules = ["sub {} {}' by {};".format(back, *self.turn(one, one.values()))] + [f"sub {back} {x}' by {' '.join(y)};" for x, y in typed.items() if len(y) > 1]
        vm.lookup("q_give_back", rules, see=["q_on", "q_jk", *marks], letters=True)
        vm.lookup("q_head_back", f"sub q_on by {' '.join(vm.gs('sequenceDiagram'))};")

    # 10. Gaps

    def kinds(self):
        """What's in each row, as one glyph: m.0.2 is a message from the first participant to the third. s: to oneself. o, l, g: a note over, left of or
        right of one. O: a note over several. A, E, R, Z: a section starts, goes on, is a rect, ends. Then the same after its label."""
        vm, id_, K = self.vm, self.id, range(PARTS)
        who = {k: c([id_[f"{k}"], id_[f"{k}f"]]) for k in K}
        arrows, over, left, right = [f"q_AR.{k}" for k in ARROWS], "[q_K.over q_K.Over]", "[q_K.left q_K.Left]", "[q_K.right q_K.Right]"
        self.codes = [f"{x}.{a}" for x in "solg" for a in K] + [f"m.{a}.{b}" for a in K for b in K if a != b] + [f"O.{a}.{b}" for a in K for b in K if a < b] + [*"AERZ"]
        r, t = ({x: f"q_{y}.{x}" for x in self.codes} for y in "rt")
        self.r, self.t = r, t
        self.regs([*r.values(), *t.values()])
        rules = [f"sub {who[a]} {c(arrows)} {who[b]} q_r.u' by {r[f's.{a}' if a == b else f'm.{a}.{b}']};" for a in K for b in K]
        for a in K:
            rules += [f"sub {over} {who[a]} {who[b]} q_r.u' by {r[f'o.{a}' if a == b else f'O.{min(a, b)}.{max(a, b)}']};" for b in K]
            rules += [f"sub {side} {who[a]} q_r.u' by {r[f'{x}.{a}']};" for side, x in ((over, "o"), (left, "l"), (right, "g"))]
        marks = {"A": [x for (k, d), x in self.opened.items() if k != "rect"], "R": [x for (k, d), x in self.opened.items() if k == "rect"], "E": [*self.between.values()], "Z": [*self.closed.values()]}
        rules += [f"sub {c(xs)} q_r.u' by {r[x]};" for x, xs in marks.items()]
        vm.lookup("q_what", rules, see=[*id_.values(), *arrows, *(f"q_K.{k}" for k in NOTES), *(x for xs in marks.values() for x in xs), "q_r.u"], flat=True)
        vm.lookup("q_what_ends", [f"sub {r[x]} q_t.u' by {t[x]};" for x in self.codes], see=[*r.values(), "q_t.u"], flat=True)
        # How many participants are there? The last one who's new knows.
        NN, nn = {k: f"q_NN.{k}" for k in range(1, PARTS + 1)}, {k: f"q_nn.{k}" for k in range(1, PARTS + 1)}
        self.NN, self.nn = NN, nn
        self.regs([*NN.values(), *nn.values()])
        vm.lookup("q_many", [f"sub {id_[f'{k}f']} q_NN.u' by {NN[k + 1]};" for k in K], see=["q_NN.u", *(id_[f"{k}f"] for k in K)], flat=True)
        vm.lookup("q_many_back", [f"rsub q_nn.u' [{NN[k]} {nn[k]}] by {nn[k]};" for k in sorted(NN, key=lambda k: abs(k - 4.4))], see=["q_nn.u", *NN.values(), *nn.values()])

    def crossing(self, code, n):
        """What kind of room does this row need if there are n participants, and which gaps does it go across?"""
        kind, *who = code.split(".")
        who = [int(a) for a in who]
        if kind in "mO":
            return f"{kind}{max(who) - min(who)}", range(min(who) + 1, max(who) + 1)
        if kind in "sg":
            return dict(s="s0", g="l0")[kind], [who[0] + 1]
        if kind in "lo":
            return f"{kind}0", [who[0], who[0] + 1][:2 if kind == "o" else 1]
        if kind in "AE":
            return (f"A{n - 1}", range(1, n)) if n > 1 else ("B0", [1])
        return "none", []

    def gaps(self):
        """How far apart does each row need the participants to be? g.2.x: this row needs room between the second and the third. In gap 0 that's room on
        the left, and after the last participant it's on the right. nk: the kind of need, nd: how much. Boxes need room as well: hl and hr
        are half the width of one, for the box before it and the one after it."""
        vm, lw, N, V, I, K = self.vm, self.lw, range(1, PARTS + 1), range(len(GAPS)), range(PARTS + 1), range(PARTS)  # noqa: E741
        kinds = [*(f"{x}{k}" for x in "mOA" for k in range(1, PARTS)), "s0", "o0", "l0", "B0"]
        nk, nd = self.nk, self.nd = {k: f"q_nk.{k}" for k in [*kinds, "none"]}, vm.reg("q_nd", V)
        g = self.g = {(i, v): f"q_g.{i}.{v}" for i in I for v in ["u", "x", "m", "M", *V]}  # u: nothing. x: what nd says. m: the same, at the edge. M: that has other sizes
        self.G = {(i, v): f"q_G.{i}.{v}" for i in I for v in V}
        whole = {(x, n): f"q_R.{x}.{n}" for x in self.codes for n in N if all(int(a) < n for a in x.split(".")[1:])}
        self.parts = {(x, n): f"q_S.{x}.{n}" for x, n in whole}
        self.regs([*nk.values(), *g.values(), *self.G.values(), *whole.values(), *self.parts.values(), "q_ndP.u", "q_ndT.u"])
        vm.lookup("q_whole", [f"sub {self.r[x]} {self.nn[n]} by {y};" for (x, n), y in whole.items()])
        rules = []
        for (x, n), y in whole.items():
            kind, across = self.crossing(x, n)
            rules.append(f"sub {y} by {nk[kind]} {nd.u} {' '.join(g[i, 'u' if i not in across else 'M' if i in (0, n) else 'x'] for i in range(n + 1))} {self.parts[x, n]};")
        vm.lookup("q_carriers", rules)
        hl, hr = self.hl, self.hr = vm.reg("q_hl", range(len(HALVES))), vm.reg("q_hr", range(len(HALVES)))
        fr, fp = ({(x, k): f"q_{y}{x}.{k}" for x in ("fr", "fa") for k in K} for y in ("", "p"))
        self.fp = fp
        self.regs([*fr.values(), *fp.values(), *(f"q_wt.{n}" for n in N)])
        before = {k: c([fr["fr", k], fr["fa", k]]) for k in K}
        vm.lookup("q_front_number", [r for x in ("fr", "fa") for r in [f"sub {before[k]} q_{x}.u' by {fr[x, k + 1]};" for k in K[:-1]] + [f"sub q_{x}.u' by {fr[x, 0]};"]], see=["q_fr.u", "q_fa.u", *fr.values()])
        vm.lookup("q_front_carriers", [f"sub {y} by {hl.u} q_ndP.u {' '.join(g[i, 'u'] for i in range(k))} {g[k, 'x' if k else 'm']} {hr.u} {fp[x, k]};" for (x, k), y in fr.items()])
        vm.lookup("q_total_carriers", [f"sub {y} by q_ndT.u {g[n, 'm']} {' '.join(self.G[i, 0] for i in range(n + 1))} q_wt.{n};" for n, y in self.NN.items()])
        sizes = {}
        for v in lw.states:
            sizes.setdefault(fits(HALVES, BOXES[self.box_for(v)] / 2), []).append(lw[v])
        for name, h in (("left", hl), ("right", hr)):
            vm.lookup(f"q_half_{name}", [f"sub {h.u}' {c(vs)} by {h[i]};" for i, vs in sizes.items()], see=[h.u, *lw.set])
        rules = [f"sub {hr[a]} {hl[b]} q_ndP.u' by {nd[gap_for(HALVES[a] + HALVES[b] + BETWEEN)]};" for a in sizes for b in sizes]
        rules += [f"sub {hl[b]} q_ndP.u' by {nd[gap_for(HALVES[b], True)]};" for b in sizes] + [f"sub {hr[a]} q_ndT.u' by {nd[gap_for(HALVES[a], True)]};" for a in sizes]
        vm.lookup("q_neighbours", rules, see=[*hl.all, *hr.all, "q_ndP.u", "q_ndT.u"], flat=True)
        rules = []
        for k in kinds:
            sizes = {}
            for v in lw.states:
                sizes.setdefault(gap_for(needs(k[0], int(k[1:]), v * STEP)), []).append(lw[v])
            rules += [f"sub {nk[k]} {nd.u}' {c(vs)} by {nd[i]};" for i, vs in sizes.items()]
        vm.lookup("q_needs", rules, see=[*nk.values(), *nd.all, *lw.set], flat=True)
        for v in V:
            self.swap(f"q_set_need{v}", {g[i, x]: g[i, v] for i in I for x in "xm"} | {g[i, "M"]: g[i, gap_for(GAPS[v], True)] for i in I})
        waiting = [g[i, x] for i in I for x in "xmM"]
        vm.lookup("q_cross", [f"sub {nd[v]} {' '.join([f'{c(waiting)}{chr(39)} lookup q_set_need{v}'] * many)};" for v in V for many in range(PARTS, 0, -1)], see=[*nd.set, *waiting], flat=True)

    def widest(self):
        """The widest need for each gap wins. It ends up in G, at the end of the text, and from there goes back to every row: f.2.17."""
        vm, V, I, g, G = self.vm, range(len(GAPS)), range(PARTS + 1), self.g, self.G  # noqa: E741
        f = self.f = {(i, v): f"q_f.{i}.{v}" for i in I for v in V}
        self.regs(f.values())
        for i in I:
            at = [[g[i, v], G[i, v]] for v in V]
            rules = [f"ignore sub {c(z for y in at[:x + 1] for z in y)} {c(at[x])}';" for x in V]
            rules += ["sub {} {}' by {};".format(c(at[y]), *self.turn([z for x in at[:y] for z in x], at[y] * y)) for y in V[1:]]
            vm.lookup(f"q_widest{i}", rules, see=[z for x in at for z in x], far=True)
        at, marks, ends = [c(G[i, v] for v in V) for i in I], [*self.opened.values()], [f"q_wt.{n}" for n in range(1, PARTS + 1)]
        self.swap("q_more", {G[i, v]: G[i, gap_for(GAPS[v] + FRAMED, True)] for i in I for v in V if GAPS[v] in MARGIN})
        rules = [f"sub {c(marks)} {at[0]}' lookup q_more {' '.join(f'{x}{chr(39)}' for x in at[1:n])} {at[n]}' lookup q_more {ends[n - 1]};" for n in range(1, PARTS + 1)]
        vm.lookup("q_framed", rules, see=[*marks, *G.values(), *ends])
        for i in I:
            mine = [g[i, v] for v in ["u", *V]]
            vm.lookup(f"q_hear{i}", [f"rsub {c(mine)}' [{G[i, v]} {f[i, v]}] by {f[i, v]};" for v in V], see=[*mine, *(x[i, v] for x in (G, f) for v in V)])
        vm.lookup("q_heard", "sub {} by {};".format(*self.turn(G.values(), [f[i] for i in G])))

    def box_for(self, v):
        """The box for a participant's label of this rough width."""
        return fits(BOXES, max(LEAST, v * STEP + 2200))

    # 11. Pieces. Those called .2 are as wide as the third gap.

    def pieces(self):
        """Spell out every row. Cells draw the lifeline on their left and move across a gap. L and N are an arrow and a note above a gap, from right to left.
        r and l go half a gap to the right or left, b goes back a whole one. S and B do the same as r and b, but for them somebody's counting."""
        vm, V, I = self.vm, range(len(GAPS)), range(PARTS + 1)  # noqa: E741
        self.cells = ("c", "k", "o", "a", "e", "t", "d")
        self.lines = ("L1R", "L1L", "LR", "Lr", "LM", "LL", "Ll")  # what's at the end: R, L the head, r, l the other end. 1: there's only this one
        self.lefts, self.rights = [f"l{x}" for x in "PAERZ"], [f"z{x}" for x in "PNAERZ"]
        kinds = [*self.cells, *self.lines, "N", "r", "l", "S", "B", "b", "go", "w", *self.lefts, *self.rights]
        p = self.unset = {(x, i): f"q_p.{x}.{i}" for x in kinds for i in I}
        self.regs([*p.values(), *(f"q_{x}.u" for x in ("hf", "hm", "rf", "rm", "bf", "bm", "loop", "nb", "nr", "nR", "nl", "nL", "in", "out", "ww", "sg")),
                   "q_bxT.fr", "q_bxT.fa", "q_bxB.fr", "q_bxB.fa"])
        self.Hh, self.Hl = vm.reg("q_Hh", range(DIGIT)), vm.reg("q_Hl", range(DIGIT))
        vm.glyph("q_bk")  # the end of a chain: the pen goes back to the baseline
        vm.anchors["q_bk"] = None
        for name, dx, dy in (("m", 0, WORDS_AT), ("s", *LOOP_WORDS), ("n", 0, NOTE_WORDS)):
            vm.mover(f"q_up.{name}", dx, dy)
            vm.mover(f"q_dn.{name}", -dx, -dy)
        self.note_ends()
        vm.lookup("q_row_pieces", [f"sub {y} by {' '.join(self.row_start(x, n))};" for (x, n), y in self.parts.items()])
        vm.lookup("q_row_end_pieces", [f"sub {y} by {' '.join(self.row_end(x))};" for x, y in self.t.items()])
        # A participant: the box at the top, the one at the bottom, and what it says
        rules = [f"sub {y} by {' '.join(p['go', i] for i in range(k + 1))} q_bxT.{x} q_Hh.u q_Hl.u q_bxB.{x} q_bk q_hf.u q_hm.u;" for (x, k), y in self.fp.items()]
        vm.lookup("q_box_pieces", rules)
        pt = self.regs(f"q_pt.{k}" for k in range(PARTS))
        vm.lookup("q_box_ends", [f"sub {p['go', k]} q_pt.u' by {y};" for k, y in enumerate(pt)], see=["q_pt.u", *(p["go", k] for k in range(PARTS))], flat=True)
        vm.lookup("q_box_end_pieces", [f"sub {y} by q_rf.u q_rm.u {' '.join(self.home(k))};" for k, y in enumerate(pt)])
        vm.lookup("q_room", [f"sub q_wt.{n} by {' '.join(p['w', i] for i in range(n + 1))};" for n in range(1, PARTS + 1)])

    def home(self, a):
        """From participant a to the left edge."""
        return [*(self.unset["b", i] for i in range(a, -1, -1)), "q_bk"]

    def row_start(self, code, n):
        """A row with n participants, up to its label."""
        p, (kind, *who) = self.unset, code.split(".")
        who = [int(a) for a in who]
        lo, hi = (min(who), max(who)) if who else (0, n - 1)
        cell = {"A": "a", "E": "e", "R": "t", "Z": "d"}.get(kind, "c")
        cells = [cell] * (n + 1)  # the one that draws the lifeline of participant 2 is number 3
        for i in range(lo, hi + 1) if kind in "oO" else range(lo + 1, hi) if kind == "m" else ():
            cells[i + 1] = "o" if kind in "oO" else "k"
        side = kind if kind in "AERZ" else "P"
        out = [p[f"l{side}", 0], *(p[cells[i], i] for i in range(1, n)), p["zN" if cells[n] == "o" else f"z{side}", n]]
        out += [p["b", i] for i in range(n - 1, hi, -1)]
        across = range(lo + 1, hi + 1)
        words = ["q_hf.u", "q_hm.u"]
        if kind in "AERZ":
            return [*out, *self.home(n - 1)[:-1], *(["q_in.u"] if kind in "AE" else [])]
        if kind == "m":
            right = who[1] == hi
            lines = ["LR" if right else "Lr", *["LM"] * (hi - lo - 2), "Ll" if right else "LL"] if hi - lo > 1 else ["L1R" if right else "L1L"]
            return [*out, *(p[x, i] for x, i in zip(lines, reversed(across))), *(p["r", i] for i in across), "q_up.m", *words]
        if kind == "O":
            return [*out, "q_cap.R", *(p["N", i] for i in reversed(across)), "q_cap.L", *(p["r", i] for i in across), "q_up.n", *words]
        if kind == "s":
            return [*out, "q_loop.u", "q_up.s"]
        return [*out, *{"g": ["q_nr.u"], "l": ["q_nl.u"], "o": []}[kind], "q_nb.u", "q_up.n", *words]

    def row_end(self, code):
        """A row from the end of its label back to the left edge. An arrow over several gaps first goes to its right end, and on the way back it looks
        which lifelines are behind its label."""
        p, (kind, *who) = self.unset, code.split(".")
        who = [int(a) for a in who]
        lo, hi = (min(who), max(who)) if who else (0, 0)
        after, back = ["q_rf.u", "q_rm.u"], ["q_bf.u", "q_bm.u"]
        if kind in "RZ":
            return ["q_jk", "q_bk"]
        if kind in "AE":
            return [*back, *after, "q_out.u", "q_bk"]
        if kind == "m" and hi - lo > 1:
            seen = [x for i in range(hi, lo, -1) for x in (p["B", i], "q_sg.u")][:-1]
            return [*after, "q_dn.m", "q_ww.u", *(p["S", i] for i in range(lo + 1, hi + 1)), *seen, *self.home(lo)]
        if kind in "mO":
            return [*after, f"q_dn.{'m' if kind == 'm' else 'n'}", *(p["l", i] for i in range(hi, lo, -1)), *self.home(lo)]
        if kind == "s":
            return [*back, *after, "q_dn.s", *self.home(lo)]
        return [*after, "q_dn.n", *{"g": ["q_nR.u"], "l": ["q_nL.u"], "o": []}[kind], *self.home(lo)]

    def sizes(self):
        """Every piece gets the width of its gap."""
        vm, V, I = self.vm, range(len(GAPS)), range(PARTS + 1)  # noqa: E741
        sized = self.sized = {}
        self.inner, self.margin = [v for v in V if GAPS[v] in INNER], [v for v in V if GAPS[v] in MARGIN]
        for v in V:
            w = GAPS[v]
            sized["w", v] = vm.glyph(f"q_w.{v}", adv=w)
            sized["b", v], sized["go", v] = vm.mover(f"q_b.{v}", -w), vm.mover(f"q_go.{v}", w)
            if v in self.inner:
                for x, layers in self.cell_layers(w, ROW).items():
                    sized[x, v] = self.piece(f"q_{x}.{v}", None, w, paint=layers)
                for x, dx in dict(r=w / 2, l=-w / 2, S=w / 2, B=-w).items():
                    sized[x, v] = vm.mover(f"q_{x}.{v}", dx)
                sized["N", v] = self.piece(f"q_N.{v}", None, -w, paint=[(rect(-w, NOTE_LOW + BORDER, 0, NOTE_HIGH - BORDER), self.paint["fill"]), (union(
                    flat(-w - JOIN, JOIN, NOTE_LOW + BORDER / 2, BORDER), flat(-w - JOIN, JOIN, NOTE_HIGH - BORDER / 2, BORDER)), self.paint["soft"])])
                sized |= {(x, v): vm.glyph(f"q_{x}.{v}", mark=True) for x in self.lines}
            if v in self.margin:
                sized |= {(x, v): vm.glyph(f"q_{x}.{v}", mark=True) for x in [*self.lefts, *self.rights]}
                sized["b0", v], sized["go0", v] = vm.mover(f"q_b0.{v}", -w - HALF), vm.mover(f"q_go0.{v}", w + HALF)
                sized["w0", v] = vm.glyph(f"q_w0.{v}", adv=w + 2 * HALF)
        for v in V:
            to = {(x, i): sized.get((f"{x}0" if x in ("b", "go", "w") and not i else x, v)) for x, i in self.unset}
            self.swap(f"q_size{v}", {self.unset[k]: y for k, y in to.items() if y})
        for i in I:
            mine = [y for (x, j), y in self.unset.items() if j == i]
            vm.lookup(f"q_sizes{i}", [f"sub {self.f[i, v]} {' '.join([f'{c(mine)}{chr(39)} lookup q_size{v}'] * many)};" for v in V for many in range(5, 0, -1)], see=[*(self.f[i, v] for v in V), *mine], flat=True)
        self.tidy("q_used", [*self.f.values(), *self.nk.values(), *self.nd.all, *self.hl.set, *self.hr.set])

    def cell_layers(self, w, row):
        """What each kind of cell draws. The height of a row is all lifeline, apart from holes."""
        soft, high = self.paint["soft"], {k: h * STEP + JOIN for k, h in row.items()}
        life = lambda *spans: union(*[rect(-THIN / 2, a, THIN / 2, b) for a, b in spans])  # noqa
        full, across = high["message"], (-JOIN, w + JOIN)
        return dict(
            c=[(life((-JOIN, full)), soft)],
            k=[(life((-JOIN, ARROW), (HOLE, full)), soft)],
            o=[(life((-JOIN, NOTE_LOW), (NOTE_HIGH, full)), soft)],
            a=[(rect(0, BAND_LOW, w, BAND), self.paint["fill"]), (union(life((-JOIN, BAND_LOW), (BAND, high["start"])), flat(*across, BAND)), soft)],
            e=[(rect(0, SPLIT_LOW, w, SPLIT), self.paint["fill"]), (union(life((-JOIN, SPLIT_LOW), (SPLIT, high["else"])), dashes(0, w, SPLIT)), soft)],
            t=[(union(life((-JOIN, high["rect"])), flat(*across, RECT_TOP)), soft)],
            d=[(union(life((-JOIN, high["end"])), flat(*across, FOOT)), soft)])

    # 12. Holes

    def holes(self):
        """Is a lifeline behind the words on an arrow that goes across it? With P the way from the left end of the arrow to the lifeline and T the whole
        way, 2P - T says how far off the middle it is. That's T at the right end, and every gap on the way back takes off twice its width.
        So count: up for S, down for B. All in ems, as a digit up to 16 and a signed one. ww, sg: half the label's width, for comparing."""
        vm, lw, D, S = self.vm, self.lw, range(16), range(-16, 16)
        name = lambda s: f"m{-s}" if s < 0 else str(s)  # noqa
        al, rl = {x: f"q_al.{x}" for x in D}, {(x, k): f"q_rl.{x}.{k}" for x in D for k in (0, 1)}
        ah, rh = {x: f"q_ah.{name(x)}" for x in range(-8, 4)}, {s: f"q_rh.{name(s) if s != 'x' else s}" for s in [*S, "x"]}
        ww, sg = ({v: f"q_{x}.{v}" for v in range(COARSE + 1)} for x in ("ww", "sg"))
        self.regs([*al.values(), *rl.values(), *ah.values(), *rh.values(), *ww.values(), *sg.values()])
        vm.lookup("q_half_width", [f"sub {c(lw[x] for x in (2 * v - 1, 2 * v) if x >= 0)} q_ww.u' by {ww[v]};" for v in ww], see=["q_ww.u", *lw.set], flat=True)
        change = {self.sized[x, v]: GAPS[v] // 1000 * times for v in self.inner for x, times in (("S", 1), ("B", -2))}
        vm.lookup("q_changes", [f"sub {x} by {x} {al[d % 16]} {ah[d // 16]};" for x, d in change.items()])
        rules = ["sub {} {}' by {};".format(c([rl[a, 0], rl[a, 1]]), *self.turn([al[x] for x in D], [rl[(a + x) % 16, (a + x) // 16] for x in D])) for a in D]
        vm.lookup("q_sum_low", [*rules, "sub {}' by {};".format(*self.turn(al.values(), [rl[x, 0] for x in D]))], see=[*al.values(), *rl.values(), *ww.values()])
        total = lambda s: rh[s] if s in S else rh["x"]  # noqa
        rules = []
        for carry in (0, 1):
            add = c(rl[x, carry] for x in D)
            rules += ["sub {} {} {}' by {};".format(rh[s], add, *self.turn(ah.values(), [total(s + x + carry) if s != "x" else rh["x"] for x in ah])) for s in rh]
            rules += ["sub {} {}' by {};".format(add, *self.turn(ah.values(), [total(x + carry) for x in ah]))]
        vm.lookup("q_sum_high", rules, see=[*rl.values(), *ah.values(), *rh.values(), *ww.values()])
        vm.lookup("q_pass_width", [f"sub [{ww[v]} {sg[v]}] q_sg.u' by {sg[v]};" for v in ww], see=["q_sg.u", *ww.values(), *sg.values()])
        there = self.piece("q_seg", None, paint=[(rect(-THIN / 2, ARROW - JOIN, THIN / 2, HOLE + JOIN), self.paint["soft"])])
        rules = [f"sub [{rl[d % 16, 0]} {rl[d % 16, 1]}] {rh[d // 16]} {c(sg[v] for v in sg if v >= max(1, abs(d)))}' by q_jk;" for d in near(range(-COARSE, COARSE + 1))]
        vm.lookup("q_behind", [*rules, f"sub {c(sg.values())}' by {there};"], see=[*rl.values(), *rh.values(), *sg.values()])
        vm.lookup("q_summed", f"sub {c([*rl.values(), *rh.values(), *ww.values()])} by q_jk;")
        vm.lookup("q_drop_summed", [f"sub {x} q_jk q_jk by {x};" for x in change])

    # 13. Finish

    def arrows(self):
        """The kind of arrow is at the start of the row, and then come up to seven pieces of its line."""
        vm = self.vm
        look = {k: (k[0], {"h": "t", "b": "t", "n": "0", "x": "x", "o": "o"}[k[1]], "t" if k[1] == "b" else "0") for k in ARROWS}  # line, head, other end
        ends = {"L1R": "rh", "L1L": "hr", "LR": "0h", "Lr": "0r", "LM": "00", "LL": "h0", "Ll": "r0"}  # left, right: h the head, r the other end
        made = {}
        for k, (line, head_, other) in look.items():
            swap = {}
            for x, sides in ends.items():
                left, right = ({"h": head_, "r": other, "0": "0"}[s] for s in sides)
                for v in self.inner:
                    if (line, left, right, v) not in made:
                        made[line, left, right, v] = self.ink(f"q_line.{line}{left}{right}.{v}", arrow_line(GAPS[v], line, left, right), -GAPS[v])
                    swap[self.sized[x, v]] = made[line, left, right, v]
            self.swap(f"q_as_{k}", swap)
            if f"q_loop.{line}{head_}{other}" not in vm.hmtx.metrics:
                self.ink(f"q_loop.{line}{head_}{other}", loop(line, head_, other))
        todo = c(self.sized[x, v] for x in ends for v in self.inner)
        marks = [f"q_AR.{k}" for k in ARROWS]
        rules = [f"sub q_AR.{k} {' '.join([f'{todo}{chr(39)} lookup q_as_{k}'] * many)};" for many in range(PARTS - 1, 0, -1) for k in ARROWS]
        vm.lookup("q_styles", rules, see=[*marks, *todo[1:-1].split()], flat=True)
        vm.lookup("q_loops", [f"sub q_AR.{k} q_loop.u' by q_loop.{''.join(look[k])};" for k in ARROWS], see=[*marks, "q_loop.u"], flat=True)

    def sides(self):
        """The left and the right end of a row: the sides of the sections it's in, and the ends of the lines across. And where the words of a section are."""
        vm, soft, fill = self.vm, self.paint["soft"], self.paint["fill"]
        depths = [f"q_dp.{d}" for d in range(LEVELS + 2)]
        for side, kinds in (("l", self.lefts), ("z", self.rights)):
            rules = []
            for x in kinds:
                for d in range(LEVELS + 1):
                    if x[1] in "AER" and d == 0 or x[1] == "Z" and d == LEVELS:
                        continue
                    names = []
                    for v in self.margin:
                        name, w = f"q_{x}.{d}.{v}", GAPS[v]
                        layers = edge_layers(side, x[1], d, w + HALF, soft, fill)
                        dx = w + HALF if side == "l" else 0
                        names.append(self.piece(name, None, dx, paint=layers) if layers else vm.mover(name, dx))
                    rules.append("sub q_dp.{} {}' by {};".format(d, *self.turn([self.sized[x, v] for v in self.margin], names)))
            vm.lookup(f"q_sides_{side}", rules, see=[*depths, *(self.sized[x, v] for x in kinds for v in self.margin)], flat=True)
        for d in range(1, LEVELS + 1):
            for name, words in (("A", BAND_WORDS), ("E", SPLIT_WORDS)):
                vm.mover(f"q_in{name}.{d}", inset(d) + 400, words)
                vm.mover(f"q_out{name}.{d}", -inset(d) - 400, -words)
                self.swap(f"q_words_{name}{d}", {"q_in.u": f"q_in{name}.{d}", "q_out.u": f"q_out{name}.{d}"})
        marks = {x: f"{'E' if k in MIDS else 'A'}{d}" for (k, d), x in [*self.opened.items(), *self.between.items()] if d <= LEVELS and k != "rect"}
        vm.lookup("q_section_words", [f"sub {x} q_in.u' lookup q_words_{y} q_out.u' lookup q_words_{y};" for x, y in marks.items()], see=[*marks, "q_in.u", "q_out.u"], flat=True)

    def note_ends(self):
        """The ends of a note over several participants. What's between is made for each gap."""
        fill, soft, b, lo, hi = self.paint["fill"], self.paint["soft"], BORDER, NOTE_LOW, NOTE_HIGH
        self.piece("q_cap.R", None, paint=[(poly((0, lo + b), (CAP - b, lo + b), (CAP - b, hi - FOLD), (CAP - FOLD, hi - b), (0, hi - b)), fill),
                                           (union(flat(-JOIN, CAP, lo + b / 2, b), flat(-JOIN, CAP - FOLD, hi - b / 2, b), rect(CAP - b, lo, CAP, hi - FOLD), corner(CAP, hi)), soft)])
        self.piece("q_cap.L", None, paint=[(rect(-CAP + b, lo + b, 0, hi - b), fill), (union(flat(-CAP, JOIN, lo + b / 2, b), flat(-CAP, JOIN, hi - b / 2, b), rect(-CAP, lo, -CAP + b, hi)), soft)])

    def notes(self):
        """A note at one participant is as wide as its label. nr, nl: from the lifeline to the middle of a note next to it. nR, nL: and back."""
        vm, lw = self.vm, self.lw
        sizes = {}
        for v in lw.states:
            sizes.setdefault(note_for(v * STEP), []).append(lw[v])
        for b in sizes:
            w = BOXES[b]
            self.piece(f"q_nb.{b}", None, paint=note_layers(w + 2 * HALF, self.paint["fill"], self.paint["soft"]))
            vm.mover(f"q_nr.{b}", BESIDE + w / 2)
            vm.mover(f"q_nl.{b}", -BESIDE - w / 2)
        ahead, behind = ("q_nb", "q_nr", "q_nl"), {"q_nR": "q_nl", "q_nL": "q_nr"}
        for x in ahead:
            vm.lookup(x, [f"sub {x}.u' {c(vs)} by {x}.{b};" for b, vs in sizes.items()], see=[f"{x}.u", *lw.set])
        vm.lookup("q_note_back", [f"sub {c(vs)} {x}.u' by {y}.{b};" for b, vs in sizes.items() for x, y in behind.items()], see=[*(f"{x}.u" for x in behind), *lw.set], flat=True)

    def movers(self):
        """From the middle of an arrow or a note to where its label starts, back to the middle from where it ends, and down to the row."""
        vm, tf, tm = self.vm, self.tf, self.tm
        for f in range(FINE):
            vm.mover(f"q_hf.{f}", -math.ceil(f / 2) * UNIT)
            vm.mover(f"q_rf.{f}", (math.ceil(f / 2) - f) * UNIT)
        for m in range(COARSE):
            vm.mover(f"q_hm.{m}", -m * FINE * UNIT / 2)
        vm.lookup("q_half_fine", [f"sub q_hf.u' {tf[f]} by q_hf.{f};" for f in tf.states], see=["q_hf.u", *tf.set])
        vm.lookup("q_half_coarse", [f"sub q_hm.u' {tm[m]} by q_hm.{m};" for m in range(COARSE)], see=["q_hm.u", *tm.set])
        for waits, reg, to in (("q_bf.u", tf, "q_hf"), ("q_bm.u", tm, "q_hm"), ("q_rf.u", tf, "q_rf"), ("q_rm.u", tm, "q_hm")):
            vm.lookup(f"{waits[:-2]}_back", [f"sub {reg[x]} {waits}' by {to}.{x};" for x in reg.states if x != "x"], see=[waits, *reg.set], flat=True)
        for v in range(DIGIT):
            vm.mover(f"q_ml.{v}", 0, TOP - v * STEP)
            vm.mover(f"q_mh.{v}", 0, -v * DIGIT * STEP / 2)  # it takes two of these, as one can't go that far
        vm.lookup("q_down", [f"sub [{self.yl[v, '']} {self.yl[v, 'c']}] by q_ml.{v};" for v in range(DIGIT)])
        vm.lookup("q_far_down", [f"sub {self.yh[v]} by q_mh.{v} q_mh.{v};" for v in range(DIGIT)])
        for k in range(1, NUMBERS + 1):
            self.ink(f"q_badge.{k}", self.badge(k))
        vm.lookup("q_badges", [f"sub {self.badges[k]} by q_badge.{k};" for k in range(1, NUMBERS + 1)])

    def badge(self, k):
        """The number of a message: a disc with holes for the digits, so it suits any colour."""
        vm, size = self.vm, .66 if k < 10 else .56
        widths = [vm.outline_width(ch, "Medium") * size for ch in str(k)]
        x, y = BADGE + UNIT / 2, 310
        digits = [cut_out(vm.outline(ch, "Medium", scale=size, dx=x - sum(widths) / 2 + sum(widths[:i]), dy=y - 355 * size)) for i, ch in enumerate(str(k))]
        return union(disc(x, y, BADGE), *digits)

    # 14. Boxes

    def boxes(self):
        """Every letter in a box is drawn, then the pen goes all the way down and draws it again. Hh, Hl: how far down that is."""
        vm, own, lw, D = self.vm, self.own, self.lw, range(DIGIT)
        fill, edge, soft = (self.paint[x] for x in ("fill", "edge", "soft"))
        sizes = {}
        for v in lw.states:
            sizes.setdefault(self.box_for(v), []).append(lw[v])
        for where in "TB":
            self.piece(f"q_man{where}", None, paint=man_layers(where, edge, soft))
            for b in sizes:
                self.piece(f"q_box{where}.{b}", None, paint=box_layers(BOXES[b] + 2 * HALF, where, fill, edge, soft))
        Hh, Hl = self.Hh, self.Hl
        vm.lookup("q_bottom_high", [f"rsub q_Hh.u' [{Hh[v]} {self.TH[v]}] by {Hh[v]};" for v in D], see=[*Hh.all, *self.TH.set])
        vm.lookup("q_bottom_low", [f"rsub q_Hl.u' [{Hl[v]} {self.TL[v]}] by {Hl[v]};" for v in D], see=[*Hl.all, *self.TL.set])
        self.regs(["q_dy.u", "q_dy.0", "q_dy.1"])  # is it the name of an actor? Then it's a bit lower
        rules = []
        for x in self.solid:
            real, w = vm.w(x), self.width[own["P"][x]]
            draw = vm.outline(self.chars[x], dx=(w * UNIT - real) / 2)
            top = self.piece(f"q_T.{x}", draw)
            for kind, bottom in (("P", "q_B"), ("Q", "q_C")):
                y = own[kind][x]
                vm.glyph(f"{bottom}.{x}", draw, self.width[y] * UNIT)
                vm.anchors[f"{bottom}.{x}"] = None
                rules.append(f"sub {y} by q_dy.u {top} {Hh.u} {Hl.u} {bottom}.{x};")
        for x in BREAKS:
            y = own["Q"][x]
            vm.anchors[vm.glyph(f"q_C.{x}", None, self.width[y] * UNIT)] = None
            rules.append(f"sub {y} by q_jk q_C.{x};")
        vm.lookup("q_twice", rules)
        vm.lookup("q_whose", [f"sub [q_dy.{i} q_bxT.{x}] q_dy.u' by q_dy.{i};" for i, x in enumerate(("fr", "fa"))], see=["q_dy.u", "q_dy.0", "q_dy.1", "q_bxT.fr", "q_bxT.fa"])
        for name, reg in (("high", Hh), ("low", Hl)):
            vm.lookup(f"q_letters_{name}", [f"sub {reg[v]} {reg.u}' by {reg[v]};" for v in D], see=reg.all)
        for b in sizes:
            self.swap(f"q_to_box{b}", {"q_bxT.fr": f"q_boxT.{b}", "q_bxB.fr": f"q_boxB.{b}"})
        vm.lookup("q_boxes", [f"sub q_bxT.fr' lookup q_to_box{b} q_bxB.fr' lookup q_to_box{b} {c(vs)};" for b, vs in sizes.items()], see=["q_bxT.fr", "q_bxB.fr", *lw.set])
        vm.lookup("q_men", "sub [q_bxT.fa q_bxB.fa] by [q_manT q_manB];")
        shift = {f"q_dy.{i}": vm.mover(f"q_shift.{i}", 0, dy) for i, dy in enumerate((0, MAN_WORDS))}
        for v in D:
            vm.mover(f"q_Hz.{v}", 0, BOTTOM - v * STEP)
            vm.mover(f"q_Hw.{v}", 0, -v * DIGIT * STEP / 2)
        vm.lookup("q_box_down", [*[f"sub {Hl[v]} by q_Hz.{v};" for v in D], *[f"sub {x} by {y};" for x, y in shift.items()]])
        vm.lookup("q_box_far_down", [f"sub {Hh[v]} by q_Hw.{v} q_Hw.{v};" for v in D])
        self.tidy("q_over", [*self.TL.set, *self.TH.set])


# Shapes


def near(values):
    """The most likely ones first."""
    return sorted(values, key=lambda v: (abs(v), v))


def cut_out(draw):
    """The same outline the other way round, which makes a hole of it."""
    def cut(pen):
        record = DecomposingRecordingPen(None)
        draw(record)
        path = []
        for op, points in record.value:
            if op != "closePath":
                path.append((op, *points))
                continue
            pen.moveTo(path[-1][-1])
            for before, (kind, *points) in zip(path[-2::-1], path[:0:-1]):
                getattr(pen, kind)(*points[-2::-1], before[-1])
            pen.closePath()
            path = []
    return cut


def flat(x0, x1, y, width=THIN):
    return rect(x0, y - width / 2, x1, y + width / 2)


def dashes(x0, x1, y, width=THIN, start=None, stop=None):
    """A dashed line that starts and ends with half a dash, so that two of them make one. start, stop: only what's between."""
    if x1 - x0 < DASH[0]:
        return flat(x0, x1, y, width)
    n = max(1, round((x1 - x0) / sum(DASH)))
    period = (x1 - x0) / n
    on = period * DASH[0] / sum(DASH)
    start, stop = x0 - 10 if start is None else start, x1 + 10 if stop is None else stop
    spans = [(max(start, x0 + i * period - on / 2 - 10 * (i == 0)), min(stop, x0 + i * period + on / 2 + 10 * (i == n))) for i in range(n + 1)]
    spans[0], spans[-1] = (max(start, x0 - 10), spans[0][1]), (spans[-1][0], min(stop, x1 + 10))
    return union(*[rect(a, y - width / 2, b, y + width / 2) for a, b in spans if b - a > 40])


def tip(x, y, way, kind):
    """What's at the end of an arrow that points right (1) or left (-1): a head, a cross or an open head."""
    if kind == "t":
        return poly((x, y), (x - way * HEAD, y + HEAD_HALF), (x - way * HEAD, y - HEAD_HALF))
    if kind == "x":
        a, x = 200, x - way * 330
        return union(stroke([(x - a, y - a), (x + a, y + a)], LINE), stroke([(x - a, y + a), (x + a, y - a)], LINE))
    a, b = 380, 250
    return stroke([(x - way * a, y + b), (x - way * 30, y), (x - way * a, y - b)], LINE)


STOPS = {"t": HEAD * .8, "x": 0, "o": 30}  # the line ends that far before the tip


def arrow_line(w, line, left, right):
    """The part of an arrow above one gap, to the left from the pen."""
    x0 = -w - THIN / 2 if left == "0" else -w + STOPS[left]  # the pieces overlap where they cross a lifeline, so that doesn't show
    x1 = THIN / 2 if right == "0" else -STOPS[right]
    tips = [tip(x, ARROW, way, kind) for x, way, kind in ((-w, -1, left), (0, 1, right)) if kind != "0"]
    if line == "d":
        return union(dashes(-w, 0, ARROW, LINE, None if left == "0" else x0, None if right == "0" else x1), *tips)
    return union(flat(x0, x1, ARROW, LINE), *tips)


def loop(line, end, start):
    """A message to oneself."""
    r, w, hi, lo = 420, LOOP_WIDE, LOOP_HIGH, LOOP_LOW
    k = r * (1 - K)
    points = [(STOPS[start] if start != "0" else 0, hi), *bezier((w - r, hi), (w - k, hi), (w, hi - k), (w, hi - r), 8), *bezier((w, lo + r), (w, lo + k), (w - k, lo), (w - r, lo), 8),
              (STOPS[end] if end != "0" else 0, lo)]
    tips = [tip(0, y, -1, kind) for y, kind in ((lo, end), (hi, start)) if kind != "0"]
    return union(stroke(points, LINE, DASH if line == "d" else None), *tips)


def corner(x, y):
    """The folded corner of a note, at its top right."""
    b = BORDER
    return union(stroke([(x - FOLD, y - b / 2), (x - b / 2, y - FOLD)], b), stroke([(x - FOLD, y), (x - FOLD, y - FOLD), (x, y - FOLD)], b))


def note_layers(w, fill, line):
    lo, hi, b, x = NOTE_LOW, NOTE_HIGH, BORDER, w / 2
    outer = [(-x, lo), (-x, hi), (x - FOLD, hi), (x, hi - FOLD), (x, lo)]
    inner = [(-x + b, lo + b), (-x + b, hi - b), (x - FOLD - b * .4, hi - b), (x - b, hi - FOLD - b * .4), (x - b, lo + b)]
    return [(poly(*inner), fill), (union(poly(*outer), poly(*inner, hole=True), stroke([(x - FOLD, hi - b / 2), (x - FOLD, hi - FOLD), (x - b / 2, hi - FOLD)], b)), line)]


def edge_layers(side, kind, depth, w, soft, fill):
    """What's left of the first participant, or right of the last one with that one's lifeline."""
    lines, fills = [], []
    high = {"P": "message", "N": "message", "A": "start", "E": "else", "R": "rect", "Z": "end"}[kind]
    top = ROW[high] * STEP + JOIN
    level = {"A": depth, "E": depth, "R": depth, "Z": depth + 1}.get(kind)  # the section whose line this is
    x_of = lambda d: inset(d) if side == "l" else w - inset(d)  # noqa
    lines += [rect(x_of(d) - THIN / 2, -JOIN, x_of(d) + THIN / 2, top) for d in range(1, depth + 1) if d != level or kind == "E"]
    if level:
        x = x_of(level)
        if kind == "E":
            lines.append(dashes(x, w, SPLIT) if side == "l" else dashes(0, x, SPLIT))
        else:
            lines.append(bracket(x, {"A": BAND, "R": RECT_TOP, "Z": FOOT}[kind], w + JOIN if side == "l" else -JOIN, kind != "Z", top))
        if kind in "AE":
            lo, hi = (BAND_LOW, BAND) if kind == "A" else (SPLIT_LOW, SPLIT)
            fills.append(rect(x, lo, w, hi) if side == "l" else rect(0, lo, x, hi))
    if side == "z":
        holes_ = {"N": (NOTE_LOW, NOTE_HIGH), "A": (BAND_LOW, BAND), "E": (SPLIT_LOW, SPLIT)}.get(kind)
        spans = [(-JOIN, holes_[0]), (holes_[1], top)] if holes_ else [(-JOIN, top)]
        lines += [rect(-THIN / 2, a, THIN / 2, b) for a, b in spans]
    return [(union(*fills), fill)] * bool(fills) + [(union(*lines), soft)] * bool(lines)


def bracket(x, y, far, down, top):
    """The corner where the side of a section meets its top line, or its bottom line."""
    r, way, turn = 180, 1 if far > x else -1, -1 if down else 1
    k = r * (1 - K)
    return stroke([(far, y), *bezier((x + way * r, y), (x + way * k, y), (x, y + turn * k), (x, y + turn * r), 8), (x, -JOIN if down else top)], THIN)


def stub(where):
    """The lifeline from a box to the first row, or from the last one."""
    lo, hi = MIDDLE - TALL, MIDDLE + TALL
    return rect(-THIN / 2, TOP - JOIN, THIN / 2, lo) if where == "T" else rect(-THIN / 2, hi, THIN / 2, hi + lo - TOP + JOIN)


def box_layers(w, where, fill, edge, soft):
    x, b, lo, hi = w / 2, BORDER, MIDDLE - TALL, MIDDLE + TALL
    return [(rect(-x + b, lo + b, x - b, hi - b, 250 - b), fill), (stub(where), soft), (ring(-x, lo, x, hi, 250, b), edge)]


def man_layers(where, edge, soft):
    """An actor, with room for the name below."""
    s, r, top = 90, 320, MIDDLE + TALL - 110
    neck, hip = top - 2 * r, top - 2 * r - 610
    body = [ring(-r, neck, r, top, r, s), stroke([(0, neck + 10), (0, hip)], s), stroke([(-560, neck - 200), (560, neck - 200)], s), stroke([(-430, hip - 480), (0, hip), (430, hip - 480)], s)]
    return [(stub(where), soft), (union(*body), edge)]


def build(stem, until=None, woff2=True):
    vm = VM("Mermaid Sequence", base="sans", about="Mermaid sequence diagrams, laid out by the font.", units=500, palettes=PALETTES)
    Sequence().program(vm, until)
    if not until:
        vm.quiet_spaces()
    vm.save(stem, woff2=woff2)
    return vm


if __name__ == "__main__":
    import time
    start = time.time()
    vm = build(Path(__file__).resolve().parent.parent / "fonts" / "MermaidSequence")
    print(f"{len(vm.order)} glyphs, {len(vm.program)} passes, {vm.subtables} subtables, {vm.ttf.stat().st_size // 1024} KB, "
          f"{vm.ttf.with_suffix('.woff2').stat().st_size // 1024} KB woff2, {time.time() - start:.0f}s")
